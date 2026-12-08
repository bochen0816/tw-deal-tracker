"""產生靜態網站到 site/。

- index.html：今日降價清單（官方特價中＋近 7 天本站偵測到的降價），可排序、篩選、搜尋
- p/<code>.html：商品頁（目前價格、原價、歷史最低、價格走勢圖、前往官網）
- all.json：全商品精簡資料（搜尋用）
- sitemap.xml、robots.txt
"""
from __future__ import annotations

import csv
import html
import json
import math
import os
import re
import shutil
import sys
from urllib.parse import quote
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(__file__))
from scan_page import SCAN_CSS, scan_body  # noqa: E402

TW = timezone(timedelta(hours=8))
PREVIEW = bool(os.environ.get("PREVIEW"))  # 預覽版：不給搜尋引擎收錄、頁面上方標示
RECENT_DAYS = 7


def _load_config() -> dict:
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "config.json")
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


CONFIG = _load_config()
SUBSCRIBE_URL = os.environ.get("SUBSCRIBE_URL", CONFIG.get("subscribe_url", ""))
# 網站名稱只在 config.json 改一處：網站、隱私權頁、通知信寄件人都用它
SITE_NAME = os.environ.get("SITE_NAME", CONFIG.get("site_name") or "降價雷達")
NAME_TENTATIVE = bool(CONFIG.get("name_is_tentative", True))
SITE_NAME_EN = CONFIG.get("site_name_en", "")
TAGLINE = CONFIG.get("tagline", "")
CONTACT_EMAIL = CONFIG.get("contact_email", "")
DEFAULT_BASE = "https://bochen0816.github.io/tw-deal-tracker"
# 網站網址：換成自己的網域時，改 config.json 的 site_url
SITE_BASE = (os.environ.get("SITE_BASE") or CONFIG.get("site_url") or DEFAULT_BASE).rstrip("/")
# 正式上線時才填；預覽版一律不載入，避免測試流量混進統計
GA_ID = "" if PREVIEW else (CONFIG.get("ga_id") or "").strip()
GSC_VERIFY = "" if PREVIEW else (CONFIG.get("search_console_verification") or "").strip()

DISCLAIMER = (
    "本站為個人製作的非官方網站，與好市多（Costco）無任何關係。"
    "價格資料每日自動更新一次，可能與官網即時價格有落差，實際價格與活動條件一律以官網為準。"
)


def esc(s) -> str:
    return html.escape("" if s is None else str(s), quote=True)


def money(v) -> str:
    if v is None:
        return "—"
    return f"${v:,.0f}"


def parse_utc(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None


def fmt_end(s: str | None) -> str:
    d = parse_utc(s)
    return d.astimezone(TW).strftime("%m/%d %H:%M") if d else ""


def safe_json(obj) -> str:
    """嵌入 <script> 用：避免 </script> 等字串提前結束標籤。"""
    return (json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
            .replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026"))


def compute_deals(state: dict, today: str, now: datetime) -> list[dict]:
    today_d = datetime.strptime(today, "%Y-%m-%d").date()
    deals = []
    for code, r in state.items():
        price = r.get("price")
        if r.get("last_seen") != today or price is None:
            continue
        base = r.get("base_price")
        promo = r.get("promo_amount")
        end = parse_utc(r.get("promo_end"))
        promo_active = bool(promo) and (end is None or end > now)
        drop_pct = None
        prev = r.get("prev_price")
        changed = r.get("changed_on")
        if prev and changed and price < prev:
            days = (today_d - datetime.strptime(changed, "%Y-%m-%d").date()).days
            if 0 <= days < RECENT_DAYS:
                drop_pct = round((prev - price) / prev * 100, 1)
        if not promo_active and drop_pct is None:
            continue
        promo_pct = round(promo / base * 100, 1) if promo_active and base else None
        is_low = r.get("max_price") is not None and r.get("min_price") == price and r["max_price"] > price
        deals.append({
            "c": code, "n": r.get("name") or "", "p": price, "b": base,
            "a": promo if promo_active else None, "ap": promo_pct,
            "e": r.get("promo_end") if promo_active else None, "ef": fmt_end(r.get("promo_end")) if promo_active else "",
            "pp": prev if drop_pct is not None else None, "d": drop_pct, "dc": changed if drop_pct is not None else None,
            "low": is_low, "g": r.get("group") or "", "k": category_key(r.get("url")), "ch": "o", "im": img_key(r.get("image")),
        })
    deals.sort(key=lambda x: -(max(x["ap"] or 0, x["d"] or 0)))
    return deals


def compute_store_deals(items: list[dict], state: dict, today: str) -> list[dict]:
    """會員護照的賣場特價 → 與線上特價相同格式的清單（ch="s"）。只收尚未結束的。"""
    best: dict[str, dict] = {}
    for it in items:
        if it.get("channel") != "store" or not it.get("end") or it["end"] < today:
            continue
        code = next((c for c in it["codes"] if c in state), it["codes"][0])
        r = state.get(code) or {}
        status = "now" if it["start"] <= today else "next"
        original, discount, price, fixed = it["original"], it["discount"], it["price"], None
        # 賣場與線上同一檔期的折扣金額相同：線上折扣已上線且金額不同時，以線上（每日更新）為準
        ps, pe = parse_utc(r.get("promo_start")), parse_utc(r.get("promo_end"))
        if (it.get("online_also") and r.get("promo_amount") and ps and pe
                and ps.astimezone(TW).strftime("%Y-%m-%d") == it["start"]
                and pe.astimezone(TW).strftime("%Y-%m-%d") == it["end"]
                and r["promo_amount"] != discount and 0 < r["promo_amount"] < original):
            fixed = discount
            discount = r["promo_amount"]
            price = original - discount
        d = {
            "ch": "s", "c": code, "n": r.get("name") or it.get("name") or f"商品 {code}",
            "p": price, "b": original, "a": discount, "fx": fixed,
            "ap": round(discount / original * 100, 1) if original else None,
            "e": f"{it['end']}T15:59:59Z",  # 台灣時間當天 23:59:59
            "sd": it["start"], "ed": it["end"], "st": status, "wk": bool(it.get("weekday_only")),
            "oa": bool(it.get("online_also")), "k": category_key(r.get("url")), "pg": bool(r),
            "im": img_key(r.get("image")),
            "pp": None, "d": None, "dc": None, "low": False, "g": "",
        }
        old = best.get(code)
        # 同一商品有多個檔期：優先顯示進行中的，其次最早開始的
        if old is None or (d["st"], d["sd"]) < (old["st"], old["sd"]):
            best[code] = d
    deals = list(best.values())
    deals.sort(key=lambda x: -(x["ap"] or 0))
    return deals


def build_lookup(state: dict, deals: list[dict], today: str) -> dict[str, list]:
    """首頁「追蹤想買的商品」查詢用：{編號: [名稱, 圖片路徑, 線上價格或 None, 目前特價說明或 ""]}"""
    notes: dict[str, list[str]] = defaultdict(list)
    for d in deals:
        if d["ch"] == "s":
            when = "賣場特價中" if d.get("st") == "now" else f"賣場 {d['sd'][5:].replace('-', '/')} 起特價"
            notes[d["c"]].append(f"{when} {money(d['p'])}")
        elif d.get("a"):
            notes[d["c"]].append(f"線上特價中 {money(d['p'])}")
        elif d.get("d"):
            notes[d["c"]].append(f"線上最近降價 {money(d['p'])}")
    out: dict[str, list] = {}
    for code, r in state.items():
        price = r.get("price") if r.get("last_seen") == today else None
        out[code] = [r.get("name") or "", img_key(r.get("image")), price, "，".join(notes.get(code, []))]
    for d in deals:
        if d["c"] not in out:
            out[d["c"]] = [d["n"], d.get("im") or "", None, "，".join(notes.get(d["c"], []))]
    return out


# 開放一般搜尋引擎與 AI 爬蟲（讓 AI 回答時能引用本站）。預覽版另有 noindex 標記。
AI_BOTS = ["GPTBot", "OAI-SearchBot", "ChatGPT-User", "ClaudeBot", "Claude-SearchBot", "Claude-User",
           "PerplexityBot", "Perplexity-User", "Google-Extended", "Applebot-Extended", "Bingbot"]
ROBOTS_TXT = ("User-agent: *\nAllow: /\n\n" + "".join(f"User-agent: {b}\nAllow: /\n\n" for b in AI_BOTS)
              + "Sitemap: {sitemap}\n")


def site_status(meta: dict, state: dict, deals: list[dict], store: list[dict], store_items: list[dict], today: str) -> dict:
    """給後台每天檢查用：資料日期、數量、會員護照狀態。"""
    ends = [it.get("end") for it in store_items if it.get("channel") == "store" and it.get("end")]
    return {
        "date_tw": today,
        "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "products_checked": meta.get("unique_count") or len(state),
        "products_listed": sum(1 for r in state.values() if r.get("last_seen") == today and r.get("price") is not None),
        "online_deals": sum(1 for d in deals if d.get("a")),
        "store_now": sum(1 for d in store if d["st"] == "now"),
        "store_next": sum(1 for d in store if d["st"] == "next"),
        "store_items_parsed": len(store_items),
        "store_latest_end": max(ends) if ends else "",
        "store_sources": sorted({it.get("source") for it in store_items if it.get("source")}),
    }


def deals_for_notify(deals: list[dict]) -> dict[str, list[dict]]:
    """給 Email 通知用的特價資料：{商品編號: [特價...]}，賣場與線上可能同時存在。"""
    out: dict[str, list[dict]] = defaultdict(list)
    for d in deals:
        if d["ch"] == "o" and not (d.get("a") or d.get("d")):
            continue
        if d["ch"] == "o":
            end_dt = parse_utc(d.get("e"))
            end = end_dt.astimezone(TW).strftime("%Y-%m-%d") if end_dt else ""
            was = d.get("b") if d.get("a") else d.get("pp")
        else:
            end, was = d.get("ed", ""), d.get("b")
        out[d["c"]].append({"c": d["c"], "n": d["n"], "p": d["p"], "b": was, "ch": d["ch"],
                            "st": d.get("st", "now"), "sd": d.get("sd", ""), "end": end, "wk": bool(d.get("wk")),
                            "im": d.get("im") or "", "k": d.get("k") or "other"})
    return dict(out)


def load_store_history(path: str) -> dict[str, list[dict]]:
    """data/store_history.csv → {商品編號: [每一期的特價, 新的在前]}。"""
    out: dict[str, list[dict]] = defaultdict(list)
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            try:
                rec = {"sd": row["start"], "ed": row["end"], "p": float(row["price"]),
                       "b": float(row["original"]) if row.get("original") else None,
                       "a": float(row["discount"]) if row.get("discount") else None,
                       "ch": row.get("channel") or "", "wk": row.get("weekday_only") == "1"}
            except (KeyError, ValueError):
                continue
            for c in (row.get("codes") or "").split():
                out[c].append(rec)
    for c in out:
        seen, uniq = set(), []
        for r in sorted(out[c], key=lambda r: (r["sd"], r["ed"]), reverse=True):
            k = (r["sd"], r["ed"], r["p"], r["ch"])
            if k not in seen:
                seen.add(k); uniq.append(r)
        out[c] = uniq
    return dict(out)


def load_community_history(path: str) -> dict[str, list[dict]]:
    """data/community_history.csv → {商品編號: [網友分享過的特價]}，格式與賣場特價紀錄相同（ch=community）。"""
    out: dict[str, list[dict]] = defaultdict(list)
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            try:
                p = float(row["price"]); o = float(row["original"]) if row.get("original") else None
                out[row["code"]].append({"sd": "", "ed": row["end"], "p": p, "b": o,
                                         "a": (o - p) if o and o > p else None, "ch": "community", "wk": False,
                                         "k": int(row.get("count") or 1), "st": (row.get("stores") or "").split(),
                                         "fs": row.get("first_seen") or ""})
            except (KeyError, ValueError):
                continue
    return dict(out)


def load_reports(url: str | None) -> list[dict]:
    """從通知後台讀目前有效的「拍價格牌回報」。讀不到就當作沒有，不影響網站產生。"""
    if not url:
        return []
    import urllib.request
    try:
        with urllib.request.urlopen(url + ("&" if "?" in url else "?") + "a=reports", timeout=25) as r:
            items = json.loads(r.read().decode("utf-8")).get("items", [])
    except Exception as e:  # noqa: BLE001
        print(f"讀取網友回報失敗，略過：{e}")
        return []
    out = []
    for x in items:
        if re.fullmatch(r"\d{6,7}", str(x.get("c", ""))) and isinstance(x.get("p"), (int, float)) and x["p"] > 0 \
                and re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(x.get("e", ""))):
            out.append(x)
    return out


def plausible_report(rep_: dict, r: dict | None) -> bool:
    """自動過濾：跟官網價格差太多、原價比特價低的登錄不顯示（多半是辨識或輸入錯誤）。"""
    o = rep_.get("o")
    if o and o < rep_["p"]:
        return False
    if not r:
        return True
    base = r.get("base_price") or r.get("price")
    if not base:
        return True
    if not base * 0.2 <= rep_["p"] <= base * 1.2:
        return False
    # 特價牌上的原價應該跟官網原價差不多（賣場與線上價格可能略有不同）
    return not o or base * 0.6 <= o <= base * 1.5


def load_hidden(url: str | None) -> list[tuple]:
    """後台的隱藏清單（管理者手動＋錯誤回報累積自動）：[(編號, 價格或 None, 到期日或 None)]。讀不到就當作沒有。"""
    if not url:
        return []
    import urllib.request
    try:
        with urllib.request.urlopen(url + ("&" if "?" in url else "?") + "a=hidden", timeout=25) as r:
            items = json.loads(r.read().decode("utf-8")).get("items", [])
    except Exception as e:  # noqa: BLE001
        print(f"讀取隱藏清單失敗，略過：{e}")
        return []
    out = []
    for x in items:
        if isinstance(x, list) and len(x) == 3 and re.fullmatch(r"\d{6,7}", str(x[0])):
            out.append((str(x[0]), int(x[1]) if isinstance(x[1], (int, float)) and x[1] else None,
                        str(x[2]) if x[2] and re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(x[2])) else None))
    return out


def is_hidden(code: str, price, end: str, hidden: list[tuple]) -> bool:
    """價格或到期日空白代表「這件（這個價格）全部隱藏」。"""
    return any(c == str(code) and (p is None or int(p) == int(price)) and (e is None or e == end) for c, p, e in hidden)


COMMUNITY_NOTE = ("來源：網友在賣場拍特價牌登錄，系統自動辨識與檢查，沒有人工查證，可能有誤，僅供參考；"
                  "實際價格、庫存與活動以賣場現場為準。不會因此寄送通知。")


def _report_line(r: dict, name: str | None = None, root: str = "../", link: bool = True) -> str:
    end = r["e"][5:].replace("-", "/")
    was = f"（原價 {money(r['o'])}，省 {money(r['o'] - r['p'])}）" if r.get("o") and r["o"] > r["p"] else ""
    stores = "、".join(esc(x) for x in (r.get("s") or [])[:3])
    meta = f"至 {esc(end)}" + (f"・{stores}" if stores else "") + f"・{int(r.get('k') or 1)} 人登錄"
    item = ""
    if name:
        item = (f"<a href='{root}p/{esc(r['c'])}.html'>{esc(name)}</a> " if link
                else f"<span>{esc(name)}<span class='fine'>（官網沒有這件）</span></span> ")
    return f"<li>{item}<b>{money(r['p'])}</b><span class='fine'>{was} {meta}</span></li>"


def community_box(reports: list[dict], past: list[dict] | None = None, today: str = "", code: str = "",
                  official: list[dict] | None = None) -> str:
    """商品頁「網友實價登錄」：進行中＋已到期的網友登錄，和官方紀錄分開。沒有資料也顯示，邀請登錄。"""
    rows = [dict(r, live=True) for r in reports]
    seen = {(int(r["p"]), r["e"]) for r in reports}
    for h in past or []:
        if h["ed"] < today and (int(h["p"]), h["ed"]) not in seen:
            rows.append({"p": h["p"], "o": h.get("b"), "e": h["ed"], "s": h.get("st") or [], "k": h.get("k") or 1,
                         "live": False})
    rows.sort(key=lambda r: r["e"], reverse=True)
    if not rows:
        body = ("<p class='fine'>還沒有人登錄這件的賣場價格。</p>"
                "<p><a class='more-link' href='../scan.html'>在賣場看到這件特價？拍一張登錄 ›</a></p>")
    else:
        trs = ""
        for r in rows[:12]:
            when = f"至 {_md(r['e'])}" + ("（進行中）" if r["live"] else "（已結束）")
            off = f"，省 {money(r['o'] - r['p'])}" if r.get("o") and r["o"] > r["p"] else ""
            where = "、".join(esc(x) for x in (r.get("s") or [])[:2])
            key = f"{int(r['p'])}|{r['e']}"
            same = any(o["ch"] == "store" and int(o["p"]) == int(r["p"]) and (o["sd"] or "") <= r["e"] <= o["ed"]
                       for o in official or [])
            if same:
                where = (where + "・" if where else "") + "<b class='same'>同會員護照</b>"
            trs += (f"<tr><td>{esc(when)}</td><td>{money(r['p'])}<span class='fine'>{off}"
                    f"{'・' + where if where else ''}・{int(r.get('k') or 1)} 人</span>"
                    f"<button type='button' class='flagbtn' data-k='{esc(key)}'>回報錯誤</button></td></tr>")
        body = (f"<table class='changes'>{trs}</table>"
                "<p><a class='more-link' href='../scan.html'>在賣場看到特價？拍一張登錄 ›</a></p>")
    flag_ui = ("" if not rows else
               "<div class='flagform' hidden><p>這筆登錄哪裡不對？</p><div class='reasons'>"
               + "".join(f"<button type='button' data-r='{x}'>{x}</button>" for x in ("價格不對", "商品不對", "特價已經沒了", "其他"))
               + "</div><p class='fine'>回報不會記錄你是誰。累積 3 次以上會自動從網站隱藏，管理者也會檢查。</p></div>")
    return (f"<div class='chartbox community' data-code='{esc(code)}' data-url='{esc(SUBSCRIBE_URL or '')}'><h3>網友實價登錄（僅供參考）</h3>{body}{flag_ui}"
            f"<p class='fine'>{COMMUNITY_NOTE}</p></div>")


FLAG_JS = r"""<script>{
const box = document.querySelector('.chartbox.community'), url = box && box.dataset.url;
if (box && url) {
  const form = box.querySelector('.flagform'), msg = form && form.querySelector('p');
  let done = []; try { done = JSON.parse(localStorage.getItem('waitbuy-flags') || '[]'); } catch (_) {}
  let cur = null, row = null;
  box.querySelectorAll('.flagbtn').forEach(b => {
    if (done.includes(box.dataset.code + '|' + b.dataset.k)) { b.textContent = '已回報'; b.disabled = true; }
    b.onclick = () => {
      if (row) row.remove();
      cur = b; row = document.createElement('tr'); const td = document.createElement('td'); td.colSpan = 2;
      msg.textContent = '這筆登錄哪裡不對？'; form.hidden = false; td.appendChild(form); row.appendChild(td);
      b.closest('tr').after(row);
    };
  });
  form.querySelectorAll('[data-r]').forEach(r => r.onclick = async () => {
    const [p, e] = cur.dataset.k.split('|');
    form.querySelectorAll('button').forEach(x => x.disabled = true);
    try {
      await fetch(url, {method: 'POST', mode: 'no-cors', headers: {'Content-Type': 'text/plain;charset=utf-8'},
        body: JSON.stringify({a: 'flag', code: box.dataset.code, price: p, end: e, reason: r.dataset.r})});
      done.push(box.dataset.code + '|' + cur.dataset.k);
      try { localStorage.setItem('waitbuy-flags', JSON.stringify(done.slice(-200))); } catch (_) {}
      cur.textContent = '已回報，謝謝'; cur.disabled = true;
      form.hidden = true; box.appendChild(form); row.remove(); row = null;
    } catch (_) { msg.textContent = '送出失敗，請稍後再試。'; }
    form.querySelectorAll('button').forEach(x => x.disabled = false);
  });
}
}</script>"""


TABS_JS = """<script>document.querySelectorAll('.tabs').forEach(t=>{const b=[...t.querySelectorAll('[role=tab]')],p=[...t.querySelectorAll('[role=tabpanel]')];
const go=i=>{b.forEach((x,j)=>{x.setAttribute('aria-selected',j===i);x.tabIndex=j===i?0:-1});p.forEach((x,j)=>x.hidden=j!==i)};
b.forEach((x,i)=>{x.onclick=()=>go(i);x.onkeydown=e=>{const d=e.key==='ArrowRight'?1:e.key==='ArrowLeft'?-1:0;if(d){const k=(i+d+b.length)%b.length;go(k);b[k].focus()}}})})</script>"""


TAB_INTRO = [
    "<p class='tabintro'>好市多官方「會員護照」的賣場特價，全台賣場同價，一期一期公布。</p>",
    "<p class='tabintro'>好市多官網「線上購物」的價格，本站每天記錄。</p>",
    "<p class='tabintro'>網友在賣場拍特價牌登錄的價格。跟會員護照同一個特價的，會標「同會員護照」。</p>",
]


def hist_tabs(store_html: str, online_html: str, comm_html: str, store_live: bool, n_comm: int) -> str:
    """商品頁價格紀錄：賣場特價／線上價格／網友登錄 三個分頁，預設顯示正在特價的那邊。"""
    tabs = [("會員護照", TAB_INTRO[0] + store_html), ("線上價格", TAB_INTRO[1] + online_html),
            ("網友登錄" + (f" <span class='cnt'>{n_comm}</span>" if n_comm else ""), TAB_INTRO[2] + comm_html)]
    sel = 0 if store_live else 1
    bar = "".join(f'<button type="button" role="tab" id="tab{i}" aria-controls="tp{i}" aria-selected="{str(i == sel).lower()}"'
                  f'{"" if i == sel else " tabindex=\"-1\""}>{t}</button>' for i, (t, _) in enumerate(tabs))
    panels = "".join(f'<div role="tabpanel" id="tp{i}" aria-labelledby="tab{i}"{"" if i == sel else " hidden"}>{h}</div>'
                     for i, (_, h) in enumerate(tabs))
    return f'<div class="hists"><div class="tabs"><div class="tabbar" role="tablist" aria-label="價格紀錄">{bar}</div>{panels}</div></div>{TABS_JS}{FLAG_JS}'


def store_compare(rows: list[dict], today: str) -> str:
    """會員護照：這一期（或最近一期）跟以前比，一句話講結論。rows 已依結束日由新到舊排序。"""
    if len(rows) < 2:
        return ""
    cur, prev = rows[0], rows[1]
    low = min(rows, key=lambda r: r["p"])
    label = "這期" if cur["sd"] and cur["sd"] <= today <= cur["ed"] else ("下一期" if cur["sd"] > today else "最近一期")
    diff = prev["p"] - cur["p"]
    vs = (f"比上一期（{_md(prev['sd'] or prev['ed'])}）便宜 {money(diff)}" if diff > 0 else
          f"比上一期（{_md(prev['sd'] or prev['ed'])}）貴 {money(-diff)}" if diff < 0 else "跟上一期一樣")
    best = ("，是本站記錄以來最低" if cur["p"] <= low["p"] else
            f"；最低是 {_md(low['sd'] or low['ed'])} 那期的 {money(low['p'])}")
    return (f"<p class='cmpline'><b>{label} {money(cur['p'])}，{vs}{best}。</b>"
            f"<span class='fine'>本站記錄以來共 {len(rows)} 期。</span></p>")


def store_history_box(rows: list[dict], today: str) -> str:
    """賣場特價紀錄（官方）：會員護照每一期。網友登錄另有一框，不混在一起。"""
    rows = sorted([r for r in rows if r["ch"] == "store"], key=lambda r: (r["ed"], r["sd"]), reverse=True)
    if not rows:
        body = "<p class='fine'>本站開始記錄以來，這件還沒上過會員護照的賣場特價。</p>"
    else:
        trs = ""
        for r in rows[:12]:
            when = f"{r['sd'].replace('-', '/')}–{_md(r['ed'])}" if r["sd"] else f"至 {_md(r['ed'])}"
            tag = "（進行中）" if r["sd"] and r["sd"] <= today <= r["ed"] else ("（即將開始）" if r["sd"] > today else "")
            off = f"，省 {money(r['a'])}" if r.get("a") else ""
            wk = "，平日限定" if r["wk"] else ""
            trs += f"<tr><td>{esc(when)}{tag}</td><td>{money(r['p'])}<span class='fine'>{off}{wk}</span></td></tr>"
        body = store_compare(rows, today) + svg_periods(rows, today) + f"<table class='changes'>{trs}</table>"
    return (f"<div class='chartbox'><h3>會員護照特價紀錄</h3>{body}"
            "<p class='fine'>資料來源：好市多會員護照。只記錄有上會員護照的期間；平常的賣場價格官網沒有公開。"
            "本站從 2026/11/30 開始保存。</p></div>")


def load_history(path: str) -> dict[str, list[tuple[str, float]]]:
    h: dict[str, list[tuple[str, float]]] = defaultdict(list)
    if not os.path.exists(path):
        return h
    with open(path, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            try:
                h[row["code"]].append((row["date"], float(row["price"])))
            except (KeyError, ValueError):
                continue
    return h


def svg_chart(points: list[tuple[str, float]], today: str, width: int = 640, height: int = 200) -> str:
    """階梯式價格走勢圖（價格維持到下一次變動）。"""
    if not points:
        return "<p class='muted'>尚無價格紀錄。</p>"
    pts = sorted(points)
    if pts[-1][0] < today:
        pts = pts + [(today, pts[-1][1])]
    if len(pts) == 1:
        pts = pts + [(today, pts[0][1])]
    d0 = datetime.strptime(pts[0][0], "%Y-%m-%d")
    d1 = datetime.strptime(pts[-1][0], "%Y-%m-%d")
    span = max((d1 - d0).days, 1)
    prices = [p for _, p in pts]
    lo, hi = min(prices), max(prices)
    pad = (hi - lo) * 0.15 or max(hi * 0.05, 1)
    lo, hi = lo - pad, hi + pad
    L, R, T, B = 70, 16, 14, 30
    W, H = width - L - R, height - T - B

    def y(v):
        return T + (hi - v) / (hi - lo) * H

    if d0 == d1:
        # 只有一天資料：畫一條從左到右的水平線（否則線段長度為 0 看不見）
        xs = [L, L + W]
    else:
        xs = [L + (datetime.strptime(ds, "%Y-%m-%d") - d0).days / span * W for ds, _ in pts]
    path = [f"M{xs[0]:.1f},{y(pts[0][1]):.1f}"]
    for xv, (_, v) in zip(xs[1:], pts[1:]):
        path.append(f"H{xv:.1f}V{y(v):.1f}")
    mn, mx = min(prices), max(prices)
    labels = [(mx, money(mx))] if mn == mx else [(mx, money(mx)), (mn, money(mn))]
    ylab = "".join(
        f"<text x='{L - 8}' y='{y(v) + 4:.1f}' text-anchor='end' class='ax'>{esc(t)}</text>"
        f"<line x1='{L}' x2='{L + W}' y1='{y(v):.1f}' y2='{y(v):.1f}' class='grid'/>" for v, t in labels
    )
    xlab = (f"<text x='{L}' y='{height - 8}' class='ax'>{esc(pts[0][0])}</text>"
            f"<text x='{L + W}' y='{height - 8}' text-anchor='end' class='ax'>{esc(pts[-1][0])}</text>")
    return (f"<svg viewBox='0 0 {width} {height}' class='chart' role='img' aria-label='價格走勢圖'>"
            f"{ylab}{xlab}<path d='{''.join(path)}' class='line'/></svg>")


def svg_periods(rows: list[dict], today: str, width: int = 640, height: int = 170) -> str:
    """會員護照每一期畫成一段橫線（期間外沒有官方賣場價格，所以留白），虛線是原價，直線標出今天。"""
    rows = [r for r in rows if r.get("sd") and r.get("ed")]
    if not rows:
        return ""
    d = lambda s: datetime.strptime(s, "%Y-%m-%d")
    d0 = min(d(r["sd"]) for r in rows)
    d1 = max([d(r["ed"]) for r in rows] + [d(today)])
    span = max((d1 - d0).days, 1)
    bases = [r["b"] for r in rows if r.get("b")]
    prices = [r["p"] for r in rows] + bases
    lo, hi = min(prices), max(prices)
    pad = (hi - lo) * 0.2 or max(hi * 0.05, 1)
    lo, hi = lo - pad, hi + pad
    L, R, T, B = 70, 16, 14, 30
    W, H = width - L - R, height - T - B
    x = lambda s: L + (d(s) - d0).days / span * W
    y = lambda v: T + (hi - v) / (hi - lo) * H
    out = []
    if bases:
        b = max(bases)
        out.append(f"<line x1='{L}' x2='{L + W}' y1='{y(b):.1f}' y2='{y(b):.1f}' class='base'/>"
                   f"<text x='{L - 8}' y='{y(b) + 4:.1f}' text-anchor='end' class='ax'>原價 {esc(money(b))}</text>")
    for r in rows:
        x0, x1 = x(r["sd"]), max(x(r["ed"]), x(r["sd"]) + 4)
        out.append(f"<line x1='{x0:.1f}' x2='{x1:.1f}' y1='{y(r['p']):.1f}' y2='{y(r['p']):.1f}' class='seg'/>"
                   f"<text x='{x0:.1f}' y='{y(r['p']) - 8:.1f}' class='ax'>{esc(money(r['p']))}</text>")
    tx = x(today)
    out.append(f"<line x1='{tx:.1f}' x2='{tx:.1f}' y1='{T}' y2='{T + H}' class='today'/>"
               f"<text x='{tx:.1f}' y='{height - 8}' text-anchor='middle' class='ax'>今天</text>")
    if tx - L > 70:   # 標籤太近會重疊，就只留「今天」
        out.append(f"<text x='{L}' y='{height - 8}' class='ax'>{esc(d0.strftime('%Y-%m-%d'))}</text>")
    if L + W - tx > 70:
        out.append(f"<text x='{L + W}' y='{height - 8}' text-anchor='end' class='ax'>{esc(d1.strftime('%Y-%m-%d'))}</text>")
    return (f"<svg viewBox='0 0 {width} {height}' class='chart' role='img' aria-label='會員護照特價期間圖'>"
            + "".join(out) + "</svg>")


CAT_LABELS = {
    "Food-Dining": "美食飲品",
    "Furniture-Kitchen": "家具廚房",
    "Televisions-Appliances": "家電電視",
    "Digital-Mobile": "3C 數位",
    "Health-Beauty": "保健美妝",
    "Clothing-Accessories": "服飾配件",
    "Household-Baby-Toys": "居家婦幼",
    "Sports-Lifestyle": "運動休閒",
    "Jewelry-Gold": "珠寶黃金",
    "Office-School": "辦公文具",
    "Lawn-Garden": "戶外庭園",
    "Tire": "汽車輪胎",
}


def category_key(url: str | None) -> str:
    """從官網商品網址取第一層分類，例如 /Food-Dining/.../p/123 → Food-Dining。"""
    if not url:
        return "other"
    path = url.split("costco.com.tw/", 1)[-1].split("/")
    if "p" in path:
        path = path[: path.index("p")]
    key = path[0] if len(path) > 1 else ""
    return key if key in CAT_LABELS else "other"


CAT_LABELS_ALL = {**CAT_LABELS, "other": "其他"}

IMG_BASE = "https://www.costco.com.tw/medias/sys_master/images/"


def img_key(url: str | None) -> str:
    """商品圖網址縮短成路徑（減少資料量），前端再接回 IMG_BASE。"""
    if url and url.startswith(IMG_BASE):
        return url[len(IMG_BASE):]
    return ""


FONTS = "https://fonts.googleapis.com/css2?family=Nunito:wght@800&family=Noto+Sans+TC:wght@400;500;600&display=swap"

CSS = """
/* VOICE  安靜、俐落，像蘋果官網與精品電商：商品照片是主角，文字退後。
   IDEA   一排排擺在淺灰檯面上的商品，旁邊只有名字和價錢。
   COLOUR 白底、淺灰檯面 #f5f5f7、墨色字、特價紅、連結藍。
   TYPE   系統字（蘋果裝置用蘋方/SF），其他用 Noto Sans TC；字級少、粗細只用 400/500/600。
   LAYOUT 置中大標題 → 分段切換 → 商品格線（桌機 4 欄、手機 2 欄）。 */
:root{--bg:#fff;--tile:#f5f5f7;--ink:#1d1d1f;--muted:#6e6e73;--line:#d2d2d7;--link:#0066cc;
--sale:#d70015;--btn:#0071e3;
--font:-apple-system,BlinkMacSystemFont,"SF Pro Text","PingFang TC","Noto Sans TC","Microsoft JhengHei",sans-serif}
*{box-sizing:border-box;min-width:0}
[hidden]{display:none!important}
html{scroll-padding-top:64px}
body{margin:0;background:var(--bg);color:var(--ink);font:17px/1.47 var(--font);letter-spacing:-.01em;-webkit-font-smoothing:antialiased;overflow-x:clip}
a{color:inherit;text-decoration:none}
:focus-visible{outline:2px solid var(--btn);outline-offset:2px;border-radius:4px}
.wrap{max-width:1120px;margin:0 auto;padding:0 22px}
.preview-bar{background:#6e3ad6;color:#fff;text-align:center;font-size:13px;padding:6px 16px}

/* 頂端列 */
.nav{position:sticky;top:0;z-index:10;background:rgba(255,255,255,.82);backdrop-filter:saturate(180%) blur(20px);-webkit-backdrop-filter:saturate(180%) blur(20px);border-bottom:1px solid rgba(0,0,0,.08)}
.nav .wrap{display:flex;align-items:center;justify-content:space-between;height:48px}
.brand{flex:none;display:inline-flex;align-items:center;gap:8px;color:#2b2b26;text-decoration:none}
.brand .mark{width:26px;height:26px;flex:none;display:block}
.brand .en{font-family:'Nunito','Helvetica Neue',Arial,sans-serif;font-weight:800;font-size:22px;letter-spacing:-.02em;line-height:1}
.brand .dot{display:inline-block;width:.24em;height:.24em;border-radius:50%;background:#86965b;margin-left:.05em}
.brand .zh{font-size:13px;font-weight:600;letter-spacing:.25em;color:#2b2b26;padding-left:8px;border-left:1px solid #c7cfae;line-height:1}
.nav nav a{font-size:13px;color:var(--muted);margin-left:24px}
.nav nav a:hover{color:var(--ink)}

/* 開場 */
.hero{text-align:center;padding:72px 0 36px}
.hero h1{font-size:clamp(34px,6vw,56px);line-height:1.07;font-weight:600;letter-spacing:-.025em;margin:0 0 14px;text-wrap:balance}
.hero p{font-size:clamp(17px,2.2vw,21px);color:var(--muted);margin:0 auto;max-width:30em;text-wrap:balance}
.hero .go{margin-top:22px;display:flex;justify-content:center;gap:28px;flex-wrap:wrap}
.more-link{color:var(--link);font-size:17px;background:none;border:0;padding:0;font:inherit;cursor:pointer}
.more-link:hover{text-decoration:underline}
.facts{display:flex;justify-content:center;gap:clamp(24px,6vw,72px);margin:44px 0 0;padding:0;list-style:none;flex-wrap:wrap}
.facts li{text-align:center}
.facts b{display:block;font-size:28px;font-weight:600;letter-spacing:-.02em}
.facts span{font-size:13px;color:var(--muted)}

/* 切換與篩選 */
.tools{padding:40px 0 8px;border-top:1px solid var(--line);margin-top:40px}
.seg{display:flex;width:max-content;max-width:100%;margin:0 auto 28px;background:#e8e8ed;border-radius:10px;padding:3px}
.seg button{font:500 15px var(--font);border:0;background:none;color:var(--ink);padding:8px 26px;border-radius:8px;cursor:pointer}
.seg button[aria-pressed=true]{background:#fff;box-shadow:0 1px 4px rgba(0,0,0,.14)}
.seg small{color:var(--muted);font-size:13px;margin-left:6px}
.head{display:flex;align-items:flex-end;justify-content:space-between;gap:16px;flex-wrap:wrap}
.head h2{font-size:32px;font-weight:600;letter-spacing:-.02em;margin:0}
.textlinks{display:flex;gap:22px;overflow-x:auto;scrollbar-width:none;padding:2px 0}
.textlinks::-webkit-scrollbar{display:none}
.textlinks button{flex:none;font:inherit;font-size:14px;background:none;border:0;padding:0 0 4px;color:var(--muted);cursor:pointer;border-bottom:2px solid transparent}
.textlinks button[aria-pressed=true]{color:var(--ink);border-bottom-color:var(--ink)}
.textlinks small{font-size:12px;margin-left:3px}
.row2{display:flex;gap:12px;align-items:center;margin:20px 0 6px;flex-wrap:wrap}
.search{flex:1 1 260px;position:relative}
.search svg{position:absolute;left:12px;top:50%;transform:translateY(-50%);width:16px;height:16px;color:var(--muted)}
.search input{width:100%;font:16px var(--font);padding:11px 14px 11px 36px;border:0;border-radius:10px;background:var(--tile);color:var(--ink)}
.sort{font:14px var(--font);color:var(--ink);background:none;border:0;padding:8px 4px;cursor:pointer}
.cats{margin-top:14px}
.status{display:flex;justify-content:space-between;align-items:center;font-size:13px;color:var(--muted);margin:18px 0 18px;gap:12px}
.status button{font:inherit;background:none;border:0;color:var(--link);cursor:pointer;padding:0}

/* 商品格線 */
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:36px 20px}
.card{display:block}
.ph{position:relative;aspect-ratio:1/1;background:var(--tile);border-radius:14px;overflow:hidden;display:grid;place-items:center}
.ph img{width:74%;height:74%;object-fit:contain;mix-blend-mode:multiply;transition:transform .35s ease}
.card:hover .ph img{transform:scale(1.04)}
.ph .none{color:#b5b5ba;font-size:13px}
.badge{position:absolute;top:12px;left:12px;background:var(--sale);color:#fff;font-size:12px;font-weight:600;padding:2px 7px;border-radius:4px}
.flag{position:absolute;top:12px;right:12px;background:#fff;color:var(--ink);font-size:11px;padding:2px 8px;border-radius:980px}
.name{margin-top:12px;font-size:14px;line-height:1.43;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.price{margin-top:4px;font-size:15px;font-weight:600;white-space:nowrap}
.price.sale{color:var(--sale)}
.price s{color:var(--muted);font-weight:400;font-size:13px;margin-left:6px}
.meta{font-size:12px;color:var(--muted);margin-top:2px}
.meta.urgent{color:var(--sale)}
.pager{display:flex;justify-content:center;align-items:center;gap:4px;margin:48px 0 0;flex-wrap:wrap}
.pager button{font:15px var(--font);color:var(--ink);background:none;border:0;min-width:40px;height:40px;padding:0 10px;border-radius:980px;cursor:pointer}
.pager button:hover:not([disabled]):not([aria-current]){background:var(--tile)}
.pager button[aria-current=page]{background:var(--ink);color:#fff}
.pager button[disabled]{color:#c7c7cc;cursor:default}
.pager .gap{color:var(--muted);min-width:24px;text-align:center}
.pager .step{color:var(--link)}
.empty{grid-column:1/-1;text-align:center;color:var(--muted);padding:48px 16px;background:var(--tile);border-radius:14px}
.empty p{margin:0 0 10px}

/* 說明、常見問題、頁尾 */
.band{background:var(--tile);margin-top:88px;padding:64px 0}
.band h2{font-size:32px;font-weight:600;letter-spacing:-.02em;margin:0 0 28px;text-align:center}
.three{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:28px}
.three h3{font-size:19px;font-weight:600;margin:0 0 6px}
.three p{margin:0;color:var(--muted);font-size:15px}
.tracklinks{display:flex;gap:18px;justify-content:center;flex-wrap:wrap;font-size:14px;margin-top:10px}
.legal ol{padding-left:1.3em}.legal ol li{margin:8px 0}
.notify.manage{margin:12px 0 16px}
.track>p.tagline{color:var(--muted);letter-spacing:.12em;margin:0 auto 8px}
.faq{max-width:720px;margin:64px auto 0}
.faq h2{font-size:32px;font-weight:600;letter-spacing:-.02em;margin:0 0 16px;text-align:center}
.faq details{border-bottom:1px solid var(--line);padding:16px 0}
.faq summary{font-weight:600;cursor:pointer;list-style:none;display:flex;justify-content:space-between;gap:12px}
.faq summary::-webkit-details-marker{display:none}
.faq summary::after{content:"+";color:var(--muted);font-weight:400;font-size:22px;line-height:1}
.faq details[open] summary::after{content:"−"}
.faq p{color:var(--muted);margin:8px 0 0;font-size:15px}
footer{background:var(--tile);margin-top:88px;padding:28px 0 40px;font-size:12px;color:var(--muted)}
footer p{margin:0 0 6px;max-width:60em}

/* 商品頁 */
.back{display:inline-block;margin:20px 0 4px;color:var(--link);font-size:14px}
.prod{display:grid;grid-template-columns:minmax(0,1.1fr) minmax(0,1fr);gap:48px;align-items:start;margin-top:12px}
.prod .ph{border-radius:20px}
.crumb{font-size:13px;color:var(--muted)}
.summary{font-size:15px;color:var(--muted);margin:-8px 0 18px}
.prod h1{font-size:clamp(26px,3.4vw,36px);font-weight:600;letter-spacing:-.02em;line-height:1.15;margin:4px 0 20px}
.lbl{font-size:13px;color:var(--muted);margin:0 0 2px}
.big{font-size:30px;font-weight:600;letter-spacing:-.02em}
.big.sale{color:var(--sale)}
.big s{font-size:17px;color:var(--muted);font-weight:400;margin-left:8px}
.storebox{border:1px solid var(--line);border-radius:14px;padding:16px 18px;margin:18px 0}
.storebox .note{font-size:13px;color:var(--muted);margin:6px 0 0}
.buy{display:inline-block;background:var(--btn);color:#fff;border-radius:980px;padding:12px 26px;font-size:17px;margin-top:22px}
.buy:hover{background:#0077ed}
.fine{font-size:12px;color:var(--muted);margin-top:10px}
.verdict{margin-top:64px;border-top:1px solid var(--line);padding-top:32px;display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.3fr);gap:48px}
.verdict h2{font-size:24px;font-weight:600;margin:0 0 6px;letter-spacing:-.02em}
.verdict .say{font-size:19px;font-weight:600;margin:0 0 10px}
.verdict ul{margin:0;padding-left:1.1em;color:var(--ink);font-size:15px}
.verdict li{margin:4px 0}
.chartbox{background:var(--tile);border-radius:18px;padding:20px}
.hists{display:grid;gap:16px;align-content:start}
.tabs{background:var(--tile);border-radius:18px;padding:6px 20px 20px}
.tabbar{display:flex;gap:4px;border-bottom:1px solid var(--line);margin:0 -4px 14px;overflow-x:auto;scrollbar-width:none}
.tabbar button{font:inherit;font-size:14px;color:var(--muted);background:none;border:0;padding:12px 10px 10px;cursor:pointer;
  border-bottom:2px solid transparent;margin-bottom:-1px;white-space:nowrap}
.tabbar button[aria-selected="true"]{color:var(--ink);font-weight:600;border-bottom-color:var(--ink)}
.tabbar button:focus-visible{outline:2px solid #0071e3;outline-offset:-2px;border-radius:6px}
.tabbar .cnt{display:inline-block;min-width:18px;padding:0 5px;border-radius:980px;background:#fff4d6;color:#7a5200;font-size:11px;font-weight:600;line-height:18px;text-align:center}
.tabs .chartbox,.tabs .chartbox.community{background:none;padding:0;border-radius:0}
.tabs .chartbox>h3{display:none}
.tabintro{font-size:13px;color:var(--muted);margin:0 0 12px}
.cmpline{margin:0 0 8px;font-size:15px}.cmpline .fine{display:block;font-size:12px;margin-top:2px}
.chart .seg{stroke:var(--ink);stroke-width:3;stroke-linecap:round}
.chart .base{stroke:var(--muted);stroke-dasharray:4 4;stroke-width:1}
.chart .today{stroke:#c7c7cc;stroke-width:1}
.same{font-weight:600;color:var(--ink)}
.flagbtn{font:inherit;font-size:12px;color:var(--muted);background:none;border:0;padding:0 0 0 8px;cursor:pointer;text-decoration:underline}
.flagbtn:disabled{text-decoration:none;cursor:default}
.flagform{background:#fff;border-radius:12px;padding:12px 14px;margin:6px 0;text-align:left}
.community .changes td:first-child{white-space:nowrap;padding-right:12px}
.flagform p{margin:0 0 8px;font-size:14px}.flagform .fine{margin:8px 0 0;font-size:12px}
.reasons{display:flex;flex-wrap:wrap;gap:8px}
.reasons button{font:inherit;font-size:13px;border:1px solid var(--line);background:#fff;border-radius:980px;padding:6px 12px;cursor:pointer}
.community{background:#f2f2ef}.community ul,.community-home ul{list-style:none;padding:0;margin:8px 0}
.community li,.community-home li{padding:6px 0;border-bottom:1px solid rgba(0,0,0,.06);font-size:15px}
.community li b,.community-home li b{margin-right:6px}.community .src,.community-home .src{font-size:13px;white-space:nowrap}
.community-home{margin:72px 0 0}.community-home .head h2{font-size:32px}
.community-home>.fine{margin:8px 0 24px;max-width:60em}
.flag.share{background:#fff4d6;color:#7a5200;font-weight:600}
.chnote{font-size:13px;color:var(--muted);background:#fff8e6;border-radius:12px;padding:10px 14px;margin:4px 0 16px}
.chnote a{white-space:nowrap}
.tag-share{display:inline-block;margin-left:6px;background:#fff4d6;color:#7a5200;font-size:11px;font-weight:600;padding:1px 7px;border-radius:980px;vertical-align:1px}
.chartbox h3{font-size:15px;font-weight:600;margin:0 0 6px}
.chart{width:100%;height:auto;display:block}
.chart .line{fill:none;stroke:var(--ink);stroke-width:2}
.chart .grid{stroke:var(--line)}
.chart .ax{fill:var(--muted);font-size:12px;font-family:var(--font)}
table.changes{width:100%;border-collapse:collapse;font-size:14px;margin-top:10px}
table.changes td{padding:6px 0;border-top:1px solid var(--line)}
table.changes td:last-child{text-align:right}
.track{background:var(--tile);border-radius:20px;padding:32px clamp(20px,4vw,48px);margin:8px 0 0;text-align:center}
.track h2{font-size:28px;font-weight:600;letter-spacing:-.02em;margin:0 0 6px}
.track>p{color:var(--muted);margin:0 auto;max-width:34em;font-size:15px}
.trackfind{display:flex;gap:8px;max-width:560px;margin:18px auto 0}
.trackfind input{flex:1;font:16px var(--font);padding:11px 14px;border:1px solid var(--line);border-radius:10px;background:#fff;color:var(--ink)}
.trackfind button{font:15px var(--font);background:var(--ink);color:#fff;border:0;border-radius:980px;padding:11px 22px;cursor:pointer}
.track .msg{font-size:14px;margin:10px 0 0}
.track .msg.err{color:var(--sale)}
#track-result{max-width:560px;margin:18px auto 0;text-align:left;background:#fff;border-radius:14px;padding:18px}
.trackcard{display:grid;grid-template-columns:96px minmax(0,1fr);gap:16px;align-items:center}
.trackcard.none-found{grid-template-columns:1fr}
.trackcard .ph{border-radius:10px}
.trackcard .ph img{width:80%;height:80%}
.tname{font-weight:600;display:block;line-height:1.35}
.tprice{font-size:15px;margin-top:2px}
#track-result .notify{margin-top:16px;padding-top:14px}
#track-result .notify h3{font-size:15px}
.notify{margin-top:28px;border-top:1px solid var(--line);padding-top:20px}
.notify h3{font-size:17px;font-weight:600;margin:0 0 4px}
.notify form{display:flex;gap:8px;margin-top:12px;flex-wrap:wrap}
.notify input{flex:1 1 200px;font:16px var(--font);padding:11px 14px;border:1px solid var(--line);border-radius:10px;background:#fff;color:var(--ink)}
.notify button{font:15px var(--font);background:var(--ink);color:#fff;border:0;border-radius:980px;padding:11px 22px;cursor:pointer}
.notify button[disabled]{opacity:.5;cursor:default}
.notify .msg{font-size:14px;margin:10px 0 0;color:var(--ink)}
.consent{font-size:12px;color:var(--muted);margin:8px 0 0}
.consent a{color:var(--link)}
.notify .msg.err{color:var(--sale)}
.legal{max-width:720px;margin:24px auto 0}
.legal h1{font-size:36px;font-weight:600;letter-spacing:-.02em;margin:24px 0 16px}
.legal h2{font-size:21px;font-weight:600;margin:28px 0 8px}
.legal p,.legal li{font-size:16px;color:var(--ink)}
.related{margin-top:72px}
.related h2{font-size:24px;font-weight:600;margin:0 0 20px;letter-spacing:-.02em}

@media (max-width:820px){
.pager button{min-width:36px;padding:0 6px}
.hero{padding:44px 0 24px}
.three{grid-template-columns:1fr}
.prod,.verdict{grid-template-columns:1fr;gap:24px}
.grid{grid-template-columns:repeat(2,minmax(0,1fr));gap:28px 12px}
.seg button{padding:8px 16px}
.nav nav a{margin-left:16px}
.head h2{font-size:26px}
}
@media (max-width:560px){
.nav nav{white-space:nowrap;overflow-x:auto;scrollbar-width:none;margin-left:4px}
.nav nav a{margin-left:10px}
.nav nav a.opt{display:none}
.brand{gap:5px}.brand .mark{width:24px;height:24px}.brand .en{font-size:18px}.brand .zh{letter-spacing:.04em;padding-left:5px}
}
@media (prefers-reduced-motion:reduce){.ph img{transition:none}.card:hover .ph img{transform:none}}
"""

# 樣式改了就換版本號，避免瀏覽器沿用舊的快取樣式
CSS = CSS + SCAN_CSS
CSS_VER = __import__("hashlib").sha1(CSS.encode("utf-8")).hexdigest()[:8]

SEARCH_ICON = ('<svg viewBox="0 0 16 16" aria-hidden="true"><circle cx="7" cy="7" r="5.2" fill="none" '
               'stroke="currentColor" stroke-width="1.6"/><path d="M11 11l3.5 3.5" stroke="currentColor" '
               'stroke-width="1.6" stroke-linecap="round"/></svg>')


MARK_SVG = ('<svg viewBox="0 0 32 32" aria-hidden="true"><rect width="32" height="32" rx="9" fill="#86965b"/>'
            '<rect x="10" y="9" width="4" height="14" rx="2" fill="#fff"/><rect x="18" y="9" width="4" height="14" rx="2" fill="#fff"/></svg>')


FAVICON = "data:image/svg+xml," + quote(MARK_SVG.replace('<svg ', '<svg xmlns="http://www.w3.org/2000/svg" ', 1))


def brand_mark() -> str:
    """標誌：橄欖綠圓角方塊＋暫停符號、圓體小寫 waitbuy＋綠色圓點，旁邊小字中文名。"""
    mark = MARK_SVG.replace("<svg ", "<svg class='mark' ", 1)
    if SITE_NAME_EN:
        return (f"{mark}<span class='en'>{esc(SITE_NAME_EN)}<i class='dot'></i></span>"
                f"<span class='zh'>{esc(SITE_NAME)}</span>")
    return f"{mark}<span class='en'>{esc(SITE_NAME)}</span>"


def head_extras() -> str:
    out = ""
    if GSC_VERIFY:
        out += f'\n<meta name="google-site-verification" content="{esc(GSC_VERIFY)}">'
    if GA_ID and re.fullmatch(r"G-[A-Z0-9]+", GA_ID):
        out += (f'\n<script async src="https://www.googletagmanager.com/gtag/js?id={GA_ID}"></script>'
                f"<script>window.dataLayer=window.dataLayer||[];function gtag(){{dataLayer.push(arguments)}}"
                f"gtag('js',new Date());gtag('config','{GA_ID}');</script>")
    return out


def page(title: str, body: str, desc: str, canonical: str, root: str) -> str:
    return f"""<!doctype html>
<html lang="zh-Hant-TW"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{esc(desc)}">
<link rel="canonical" href="{esc(canonical)}">\n<link rel="icon" href="{FAVICON}">{'<meta name="robots" content="noindex,nofollow">' if PREVIEW else ''}
<meta property="og:title" content="{esc(title)}"><meta property="og:description" content="{esc(desc)}">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="{FONTS}">
<link rel="stylesheet" href="{root}style.css?v={CSS_VER}">{head_extras()}</head>
<body>{'<div class="preview-bar">預覽版：測試中的版本，確認沒問題後才會更新到正式網站</div>' if PREVIEW else ''}
<header class="nav"><div class="wrap"><a class="brand" href="{root}index.html">{brand_mark()}</a>
<nav><a href="{root}index.html#deals">特價</a><a href="{root}scan.html">實價登錄</a><a href="{root}index.html#track">追蹤商品</a><a class="opt" href="{root}index.html#how">怎麼用</a><a class="opt" href="{root}index.html#faq">常見問題</a></nav></div></header>
<main>{body}</main>
<footer><div class="wrap"><p>{esc(DISCLAIMER)}</p><p>商品照片與資料來源：好市多官網。{esc(SITE_NAME) + " 為暫定名稱。" if NAME_TENTATIVE else ""}<a href="{root}notify.html" style="color:var(--link);margin-left:8px">特價通知怎麼用</a><a href="{root}privacy.html" style="color:var(--link);margin-left:8px">隱私權與通知說明</a></p></div></footer>
</body></html>"""


INDEX_JS = r"""
{
const DEALS = JSON.parse(document.getElementById('deal-data').textContent);
const CATS = JSON.parse(document.getElementById('cat-data').textContent);
const IMG = 'https://www.costco.com.tw/medias/sys_master/images/';
const NOW = Date.now(), DAY = 864e5, PER = 48;
const $ = s => document.querySelector(s);
const fmt = v => v == null ? '' : '$' + Math.round(v).toLocaleString('en-US');
const esc = s => String(s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const left = d => d.e ? (Date.parse(d.e) - NOW) / DAY : null;
const saving = d => d.a || (d.pp ? d.pp - d.p : 0);
const md = s => s ? s.slice(5).replace('-', '/') : '';
const SCOPES = {
  store:     {ch: 's', label: '進行中',   test: d => d.ch === 's' && d.st === 'now'},
  storenext: {ch: 's', label: '即將開始', test: d => d.ch === 's' && d.st === 'next'},
  promo:     {ch: 'o', label: '特價中',   test: d => d.ch === 'o' && d.a},
  soon:      {ch: 'o', label: '即將結束', test: d => d.ch === 'o' && d.a && left(d) !== null && left(d) <= 7},
  drop:      {ch: 'o', label: '最近降價', test: d => d.ch === 'o' && d.d},
  all:       {ch: 'o', label: '所有商品', test: () => true},
  user:      {ch: 'u', label: '進行中',   test: d => d.ch === 'u'},
};
const CH = {s: '會員護照特價（賣場）', o: '線上特價', u: '網友登錄的賣場實價'};
const DEFAULT = DEALS.some(SCOPES.store.test) ? 'store' : DEALS.some(SCOPES.storenext.test) ? 'storenext' : 'promo';
const SORTS = {
  pct:   d => -(d.ap || d.d || 0),
  save:  d => -saving(d),
  end:   d => d.st === 'next' ? Date.parse(d.sd) : d.e ? Date.parse(d.e) : 9e15,
  price: d => d.p,
};
let ALL = null, loading = false;
const st = {scope: DEFAULT, cat: '', q: '', sort: 'pct', page: 1};

function readHash() {
  const h = new URLSearchParams(location.hash.slice(1));
  if (SCOPES[h.get('scope')]) st.scope = h.get('scope');
  if (h.get('cat') && CATS[h.get('cat')]) st.cat = h.get('cat');
  if (h.get('q')) st.q = h.get('q');
  if (SORTS[h.get('sort')]) st.sort = h.get('sort');
  const pg = parseInt(h.get('page'), 10);
  if (pg > 1) st.page = pg;
}
function writeHash() {
  const h = new URLSearchParams();
  if (st.scope !== DEFAULT) h.set('scope', st.scope);
  if (st.cat) h.set('cat', st.cat);
  if (st.q) h.set('q', st.q);
  if (st.sort !== 'pct') h.set('sort', st.sort);
  if (st.page > 1) h.set('page', st.page);
  const s = h.toString();
  history.replaceState(null, '', s ? '#' + s : location.pathname);
}
function source() {
  if (st.scope !== 'all') return DEALS;
  if (ALL) return ALL;
  if (!loading) { loading = true; fetch('all.json').then(r => r.json()).then(j => { ALL = j; render(); }); }
  return null;
}
function matchQ(d) {
  if (!st.q) return true;
  const n = d.n.toLowerCase();
  return st.q.toLowerCase().split(/\s+/).every(t => n.includes(t));
}
function card(d) {
  if (d.ch === 'u') return userCard(d);
  const href = d.ch === 's' && !d.pg ? `https://www.costco.com.tw/search?text=${encodeURIComponent(d.c)}` : `p/${encodeURIComponent(d.c)}.html`;
  const ext = href.startsWith('http') ? ' target="_blank" rel="nofollow noopener"' : '';
  const pct = d.ap || d.d;
  const was = d.a ? d.b : d.pp;
  const img = d.im ? `<img src="${IMG}${esc(d.im)}" alt="" loading="lazy" decoding="async">` : '<span class="none">沒有照片</span>';
  let meta = '', urgent = false;
  const l = left(d);
  if (d.ch === 's' && d.st === 'next') meta = `${md(d.sd)} 開始`;
  else if (l !== null && d.a) { meta = l < 1 ? '今天結束' : `剩 ${Math.ceil(l)} 天`; urgent = l <= 2; }
  else if (d.d) meta = `${md(d.dc)} 降價，便宜 ${fmt(d.pp - d.p)}`;
  else if (d.low) meta = '本站紀錄最低價';
  return `<a class="card" href="${href}"${ext}>
<div class="ph">${img}${pct ? `<span class="badge">-${Math.round(pct)}%</span>` : ''}${d.wk ? '<span class="flag">平日限定</span>' : ''}</div>
<div class="name">${esc(d.n)}</div>
<div class="price${was ? ' sale' : ''}">${fmt(d.p)}${was ? `<s>${fmt(was)}</s>` : ''}</div>
${meta ? `<div class="meta${urgent ? ' urgent' : ''}">${meta}</div>` : ''}</a>`;
}
function userCard(d) {
  const img = d.im ? `<img src="${IMG}${esc(d.im)}" alt="" loading="lazy" decoding="async">` : '<span class="none">沒有照片</span>';
  const l = left(d), meta = l === null ? '' : l < 1 ? '今天結束' : `剩 ${Math.ceil(l)} 天`;
  const inner = `<div class="ph">${img}${d.ap ? `<span class="badge">-${Math.round(d.ap)}%</span>` : ''}<span class="flag share">網友登錄</span></div>
<div class="name">${esc(d.n)}</div>
<div class="price${d.a ? ' sale' : ''}">${fmt(d.p)}${d.a ? `<s>${fmt(d.b)}</s>` : ''}</div>
${meta ? `<div class="meta${l <= 2 ? ' urgent' : ''}">${meta}</div>` : ''}<div class="meta">${d.sto ? esc(d.sto) + '・' : ''}${d.cnt} 人登錄</div>`;
  return d.pg ? `<a class="card" href="p/${encodeURIComponent(d.c)}.html">${inner}</a>`
    : `<div class="card">${inner}<div class="meta">官網沒有這件，品名取自特價牌</div></div>`;
}
function renderTabs() {
  const ch = SCOPES[st.scope].ch;
  document.querySelectorAll('.seg button').forEach(b => b.setAttribute('aria-pressed', b.dataset.ch === ch));
  $('#title').textContent = CH[ch];
  $('#chnote').hidden = ch !== 'u';
  $('#scopes').innerHTML = Object.entries(SCOPES).filter(([, s]) => s.ch === ch).map(([k, s]) => {
    const n = k === 'all' ? '' : `<small>${DEALS.filter(s.test).length}</small>`;
    return `<button data-scope="${k}" aria-pressed="${k === st.scope}">${s.label}${n}</button>`;
  }).join('');
}
function render() {
  writeHash();
  renderTabs();
  $('#sort').value = st.sort;
  if ($('#q').value !== st.q) $('#q').value = st.q;
  const src = source();
  if (!src) { $('#grid').innerHTML = '<div class="empty">正在載入所有商品…</div>'; $('#pager').innerHTML = ''; return; }
  const scoped = src.filter(d => SCOPES[st.scope].test(d) && matchQ(d));
  const counts = {};
  scoped.forEach(d => counts[d.k] = (counts[d.k] || 0) + 1);
  const keys = Object.keys(CATS).filter(k => counts[k]);
  $('#cats').innerHTML = [`<button data-cat="" aria-pressed="${!st.cat}">全部分類</button>`]
    .concat(keys.map(k => `<button data-cat="${k}" aria-pressed="${st.cat === k}">${esc(CATS[k])}<small>${counts[k]}</small></button>`)).join('');
  const list = scoped.filter(d => !st.cat || d.k === st.cat).sort((a, b) => SORTS[st.sort](a) - SORTS[st.sort](b));
  const scopeName = CH[SCOPES[st.scope].ch] + SCOPES[st.scope].label;
  const pages = Math.max(1, Math.ceil(list.length / PER));
  if (st.page > pages) st.page = pages;
  const filtered = st.scope !== DEFAULT || st.cat || st.q;
  $('#status').innerHTML = `<span>共 ${list.length.toLocaleString('en-US')} 件${pages > 1 ? `，第 ${st.page} / ${pages} 頁` : ''}</span>` +
    (filtered ? '<button id="reset">清除篩選</button>' : '');
  if (!list.length) {
    let offer;
    if (st.scope === 'drop' && !st.q && !st.cat)
      offer = `<p>每天比對價格，比前一次便宜的商品會出現在這裡。</p><button class="more-link" data-go="promo">先看特價中的商品 ›</button>`;
    else if (st.scope === 'store' && !st.q && !st.cat && DEALS.some(SCOPES.storenext.test))
      offer = `<p>這一期賣場特價還沒開始。</p><button class="more-link" data-go="storenext">看即將開始的賣場特價 ›</button>`;
    else if (st.scope === 'user' && !st.q && !st.cat)
      offer = `<p>目前還沒有網友登錄進行中的賣場價格。</p><a class="more-link" href="scan.html">在賣場看到特價？拍一張登錄 ›</a>`;
    else if (st.q && st.scope !== 'all')
      offer = `<p>在「${scopeName}」裡找不到「${esc(st.q)}」。</p><button class="more-link" data-go="all">改搜尋所有商品 ›</button>`;
    else offer = '<p>沒有符合條件的商品，試試其他關鍵字或分類。</p>';
    $('#grid').innerHTML = `<div class="empty">${offer}</div>`;
  } else {
    $('#grid').innerHTML = list.slice((st.page - 1) * PER, st.page * PER).map(card).join('');
  }
  $('#pager').innerHTML = pagerHTML(st.page, pages);
}
function pageNums(cur, total) {
  // 顯示第一頁、最後一頁、目前頁前後各一頁，其餘用「…」
  const keep = new Set([1, total, cur - 1, cur, cur + 1]);
  if (cur <= 3) [2, 3, 4].forEach(n => keep.add(n));
  if (cur >= total - 2) [total - 1, total - 2, total - 3].forEach(n => keep.add(n));
  const nums = [...keep].filter(n => n >= 1 && n <= total).sort((a, b) => a - b);
  const out = [];
  nums.forEach((n, i) => {
    const gap = i ? n - nums[i - 1] : 1;
    if (gap === 2) out.push(n - 1);  // 只隔一頁就直接顯示，不用「…」
    else if (gap > 2) out.push('…');
    out.push(n);
  });
  return out;
}
function pagerHTML(cur, total) {
  if (total <= 1) return '';
  const btn = (n, label, cls = '') => `<button class="${cls}" data-page="${n}"${n === cur && !cls ? ' aria-current="page"' : ''}${cls && (n < 1 || n > total) ? ' disabled' : ''}>${label}</button>`;
  return btn(cur - 1, '‹ 上一頁', 'step') +
    pageNums(cur, total).map(n => n === '…' ? '<span class="gap">…</span>' : btn(n, n)).join('') +
    btn(cur + 1, '下一頁 ›', 'step');
}
function goChannel(ch) {
  st.scope = ch === 's' ? (DEALS.some(SCOPES.store.test) ? 'store' : 'storenext') : ch === 'u' ? 'user' : 'promo';
  st.cat = ''; st.page = 1; render();
}
let timer;
$('#q').addEventListener('input', e => { clearTimeout(timer); timer = setTimeout(() => { st.q = e.target.value.trim(); st.page = 1; render(); }, 150); });
$('#sort').addEventListener('change', e => { st.sort = e.target.value; st.page = 1; render(); });
$('.seg').addEventListener('click', e => { const b = e.target.closest('button'); if (b) goChannel(b.dataset.ch); });
$('#scopes').addEventListener('click', e => { const b = e.target.closest('button'); if (!b) return; st.scope = b.dataset.scope; st.cat = ''; st.page = 1; if (st.scope === 'soon' || st.scope === 'storenext') st.sort = 'end'; render(); });
$('#cats').addEventListener('click', e => { const b = e.target.closest('button'); if (!b) return; st.cat = b.dataset.cat; st.page = 1; render(); });
$('#pager').addEventListener('click', e => {
  const b = e.target.closest('button[data-page]');
  if (!b || b.disabled) return;
  st.page = +b.dataset.page; render();
  document.getElementById('status').scrollIntoView({block: 'start'});
});
document.addEventListener('click', e => {
  const t = e.target;
  if (t.id === 'reset') { Object.assign(st, {scope: DEFAULT, cat: '', q: '', sort: 'pct', page: 1}); render(); }
  if (t.dataset && t.dataset.go) { st.scope = t.dataset.go; st.cat = ''; st.page = 1; render(); }
  if (t.dataset && t.dataset.goch) { goChannel(t.dataset.goch); }
});
readHash();
render();
}
"""


def receipt_stats(deals: list[dict], store: list[dict], total: int) -> dict:
    promo = [d for d in deals if d["a"]]
    s_now = [d for d in store if d["st"] == "now"]
    s_next = [d for d in store if d["st"] == "next"]
    both = promo + store
    return {
        "promo": len(promo),
        "drop": sum(1 for d in deals if d["d"]),
        "store_now": len(s_now),
        "store_next": len(s_next),
        "store_next_start": min((d["sd"] for d in s_next), default=""),
        "max_pct": max((d["ap"] or 0 for d in both), default=0),
        "max_save": max((d["a"] or 0 for d in both), default=0),
        "total": total,
    }


TRACK_JS = r"""
{
const $ = s => document.querySelector(s);
const IMG = 'https://www.costco.com.tw/medias/sys_master/images/';
const fmt = v => '$' + Math.round(v).toLocaleString('en-US');
const esc = s => String(s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
let LOOKUP = null;
function parseCode(s) {
  s = (s || '').trim();
  const m = s.match(/\/p\/(\d{3,9})(?:[/?#]|$)/);
  if (m) return m[1];
  const d = s.replace(/[\s#]/g, '');
  return /^\d{3,9}$/.test(d) ? d : null;
}
function formFor(code, name) {
  const tpl = document.getElementById('notify-tpl').innerHTML;
  return tpl.split('__CODE__').join(esc(code)).split('__NAME__').join(esc(name));
}
$('#track-find').addEventListener('submit', async e => {
  e.preventDefault();
  const msg = $('#track-msg'), box = $('#track-result');
  const code = parseCode($('#track-q').value);
  box.hidden = true; msg.className = 'msg';
  if (!code) { msg.textContent = '請貼上好市多商品網址（網址裡有 /p/ 和一串數字），或輸入商品編號數字。'; msg.className = 'msg err'; return; }
  msg.textContent = '查詢中…';
  try { LOOKUP = LOOKUP || await fetch('lookup.json').then(r => r.json()); }
  catch (err) { msg.textContent = '查詢失敗，請稍後再試。'; msg.className = 'msg err'; return; }
  const hit = LOOKUP[code];
  msg.textContent = '';
  if (hit) {
    const [name, img, price, deal] = hit;
    box.innerHTML = `<div class="trackcard"><div class="ph">${img ? `<img src="${IMG}${esc(img)}" alt="">` : '<span class="none">沒有照片</span>'}</div>
<div><p class="lbl">是這件嗎？商品編號 ${esc(code)}</p><a class="tname" href="p/${encodeURIComponent(code)}.html">${esc(name)}</a>
<div class="tprice">${price != null ? '線上 ' + fmt(price) : '線上未公開價格'}</div>
${deal ? `<p class="fine">${esc(deal)}。現在的特價不會再寄，下次特價或再降價才通知。</p>` : '<p class="fine">目前沒有特價，有特價時會通知你。</p>'}
</div></div>` + formFor(code, name);
  } else {
    box.innerHTML = `<div class="trackcard none-found"><div><p class="lbl">商品編號 ${esc(code)}</p>
<p>線上商品裡找不到這個編號，可能是只在賣場販售的商品，或編號輸入錯誤。</p>
<p class="fine">仍可以訂閱：只要它出現在會員護照的賣場特價，一樣會通知你。請先確認編號沒有打錯。</p></div></div>` + formFor(code, '商品 ' + code);
  }
  box.hidden = false;
});
}
"""


def _share_card(r: dict, today: str) -> str:
    """首頁「網友分享的賣場特價」：與其他特價相同的卡片，右上角標「網友分享」。"""
    pct = (r["o"] - r["p"]) / r["o"] * 100 if r.get("o") and r["o"] > r["p"] else None
    img = (f'<img src="{IMG_BASE}{esc(r["im"])}" alt="" loading="lazy" decoding="async">' if r.get("im")
           else '<span class="none">沒有照片</span>')
    badge = f'<span class="badge">-{round(pct)}%</span>' if pct else ""
    was_html = f"<s>{money(r['o'])}</s>" if pct else ""
    left = (date.fromisoformat(r["e"]) - date.fromisoformat(today)).days
    when = "今天結束" if left < 1 else f"剩 {left} 天"
    stores = "、".join(esc(x) for x in (r.get("s") or [])[:2])
    who = (f"{stores}・" if stores else "") + f"{int(r.get('k') or 1)} 人登錄"
    inner = (f'<div class="ph">{img}{badge}<span class="flag share">網友登錄</span></div>'
             f'<div class="name">{esc(r["n"])}</div>'
             f'<div class="price{" sale" if pct else ""}">{money(r["p"])}{was_html}</div>'
             f'<div class="meta{" urgent" if left <= 2 else ""}">{when}</div><div class="meta">{who}</div>')
    if r.get("in_list", True):
        return f'<a class="card" href="p/{esc(r["c"])}.html">{inner}</a>'
    return f'<div class="card">{inner}<div class="meta">官網沒有這件，品名取自特價牌</div></div>'


def community_section(recent: list[dict], today: str = "") -> str:
    """首頁：網友分享的賣場特價（和官方特價清單分開，卡片樣式一致）。沒有分享就不顯示。"""
    if not recent:
        return ""
    today = today or min(r["e"] for r in recent)
    ordered = sorted(recent, key=lambda r: -((r["o"] - r["p"]) / r["o"] if r.get("o") and r["o"] > r["p"] else 0))
    cards = "".join(_share_card(r, today) for r in ordered[:8])
    return (f"<div class='wrap'><section class='community-home' id='community'>"
            f"<div class='head'><h2>網友登錄的賣場實價</h2>"
            f"<a class='more-link' href='scan.html'>在賣場看到特價？拍一張登錄 ›</a></div>"
            f"<p class='fine'>{COMMUNITY_NOTE}</p><div class='grid'>{cards}</div></section></div>")


def build_ref(state: dict, store_hist: dict, community: list[dict], community_hist: dict, today: str) -> dict:
    """實價登錄比價用：{編號: {"m": [會員護照過去最低價, 結束日], "u": [[價格, 到期日, 人數, 分店, 進行中]]}}。"""
    ref: dict[str, dict] = {}
    for code, rows in (store_hist or {}).items():
        past = [h for h in rows if h["ch"] == "store" and h["ed"] < today]
        if code in state and past:
            low = min(past, key=lambda h: (h["p"], h["ed"]))
            ref.setdefault(code, {})["m"] = [int(low["p"]), low["ed"]]
    users: dict[str, dict] = defaultdict(dict)
    for code, rows in (community_hist or {}).items():
        for h in rows:
            if plausible_report({"p": h["p"], "o": h.get("b")}, state.get(code)):
                users[code][(int(h["p"]), h["ed"])] = [int(h["p"]), h["ed"], h.get("k") or 1, " ".join(h.get("st") or []), 0]
    for rep_ in community or []:
        if rep_.get("e", "") >= today and plausible_report(rep_, state.get(rep_["c"])):
            users[rep_["c"]][(int(rep_["p"]), rep_["e"])] = [int(rep_["p"]), rep_["e"], int(rep_.get("k") or 1),
                                                           " ".join(rep_.get("s") or []), 1]
    for code, d in users.items():
        ref.setdefault(code, {})["u"] = sorted(d.values(), key=lambda x: x[1], reverse=True)[:6]
    return ref


def build_index(deals: list[dict], meta: dict, root_out: str, stats: dict, recent: list[dict] | None = None) -> None:
    """deals 包含線上（ch=o）與賣場（ch=s）特價；recent（網友登錄、進行中）轉成 ch=u 一起放進清單。"""
    users = []
    for r in recent or []:
        o, p = r.get("o"), r["p"]
        a = o - p if o and o > p else None
        users.append({"c": r["c"], "n": r["n"], "p": p, "b": o, "a": a, "ap": round(a / o * 100, 1) if a else None,
                      "e": r["e"], "pp": None, "d": None, "low": False, "k": r.get("cat") or "other", "im": r.get("im") or "",
                      "ch": "u", "pg": bool(r.get("in_list")), "cnt": int(r.get("k") or 1),
                      "sto": "、".join(str(x) for x in (r.get("s") or [])[:2])})
    deals = deals + users
    date_show = meta.get("date_tw", "").replace("-", "/")
    n_store = stats["store_now"] or stats["store_next"]
    store_note = "" if stats["store_now"] else (f"（{stats['store_next_start'][5:].replace('-', '/')} 起）"
                                                 if stats["store_next"] else "")
    body = f"""
<div class="wrap">
<section class="hero">
  <h1>好市多的特價，<br>一次看完。</h1>
  <p>賣場會員護照優惠和線上購物特價，每天清晨自動整理。折多少、什麼時候結束，都寫清楚。</p>
  <div class="go"><a class="more-link" href="#deals" data-goch="s">看會員護照特價 ›</a><a class="more-link" href="#deals" data-goch="o">看線上特價 ›</a><a class="more-link" href="scan.html">賣場實價登錄 ›</a></div>
  <ul class="facts">
    <li><b>{n_store:,} 件</b><span>賣場特價{esc(store_note)}</span></li>
    <li><b>{stats['promo']:,} 件</b><span>線上特價</span></li>
    <li><b>{stats['max_pct']:.0f}%</b><span>最高折扣</span></li>
  </ul>
</section>

<section class="track" id="track">
  <h2>追蹤想買的商品</h2>
  {f"<p class='tagline'>{esc(TAGLINE)}</p>" if TAGLINE else ""}
  <p>貼上好市多官網的商品網址，或輸入賣場價格牌上的商品編號。下次特價或再降價時，寄信通知你。</p>
  <form class="trackfind" id="track-find">
    <input id="track-q" type="text" inputmode="url" autocomplete="off" placeholder="例如 162416，或貼上商品網址" aria-label="商品網址或編號">
    <button type="submit">查詢</button>
  </form>
  <p class="msg" id="track-msg" role="status" aria-live="polite"></p>
  <div id="track-result" hidden></div>
  <p class="tracklinks"><a href="notify.html">通知怎麼用</a><a href="notify.html#manage">查看或取消我的追蹤</a></p>
</section>

<section id="deals" class="tools">
  <div class="seg" role="group" aria-label="通路">
    <button data-ch="s" aria-pressed="false">會員護照<small>{n_store}</small></button>
    <button data-ch="o" aria-pressed="false">線上特價<small>{stats['promo']}</small></button>
    <button data-ch="u" aria-pressed="false">網友登錄<small>{len(users)}</small></button>
  </div>
  <div class="head">
    <h2 id="title">會員護照特價（賣場）</h2>
    <div class="textlinks" id="scopes" role="group" aria-label="顯示範圍"></div>
  </div>
  <p class="chnote" id="chnote" hidden>{COMMUNITY_NOTE} <a href="scan.html">在賣場看到特價？拍一張登錄 ›</a></p>
  <div class="row2">
    <label class="search">{SEARCH_ICON}<input id="q" type="search" placeholder="搜尋商品，例如：衛生紙、咖啡" aria-label="搜尋商品" autocomplete="off"></label>
    <select id="sort" class="sort" aria-label="排序方式">
      <option value="pct">折扣最多</option><option value="save">省最多錢</option>
      <option value="end">最快結束</option><option value="price">價格低到高</option>
    </select>
  </div>
  <div class="textlinks cats" id="cats" role="group" aria-label="商品分類"></div>
</section>
<div class="status" id="status"></div>
<div class="grid" id="grid"></div>
<nav class="pager" id="pager" aria-label="分頁"></nav>
</div>


<section class="band" id="how"><div class="wrap">
  <h2>怎麼用</h2>
  <div class="three">
    <div><h3>每天自動檢查</h3><p>每天清晨檢查好市多官網的會員護照，和線上購物 {stats['total']:,} 件商品的價格。資料日期 {esc(date_show)}。</p></div>
    <div><h3>挑出特價與降價</h3><p>把正在特價、或比之前便宜的商品挑出來，標出省多少、還剩幾天。</p></div>
    <div><h3>看值不值得買</h3><p>線上價格每天記錄，賣場特價每一期都保存，兩邊分開看，再到官網下單。</p></div>
  </div>
</div></section>

<div class="wrap">
<section class="faq" id="faq">
  <h2>常見問題</h2>
  <details><summary>這是好市多的官方網站嗎？</summary><p>不是。這是個人製作的整理網站，和好市多沒有任何關係，也不賣東西。要買請點商品頁的「到好市多官網購買」。</p></details>
  <details><summary>賣場特價的資料從哪裡來？</summary><p>來自好市多官網公布的會員護照（會員皮夾）優惠，列出的是官方標示的賣場售價與優惠期間。各賣場的庫存、實際售價以現場為準；標示「平日限定」的商品，週六日不適用。</p></details>
  <details><summary>價格準嗎？</summary><p>每天清晨更新一次，白天官網若調整價格，這裡要到隔天才會反映。實際價格和活動條件以好市多官網為準。</p></details>
  <details><summary>為什麼有些商品找不到？</summary><p>賣場商品只收錄會員護照上的優惠品項；線上商品只收錄不用登入就看得到價格的。賣場平常的價格、需要登入才看得到的價格，這裡都沒有。</p></details>
  <details><summary>怎麼收到特價通知？</summary><p>在商品頁或上面「追蹤想買的商品」輸入 email，按「通知我」，第一次要到信箱按「確認訂閱」。之後有新特價或再降價就寄信給你，訂閱當下已經在特價的不另外寄，同一個特價只通知一次，一天最多一封。<a href="notify.html">完整說明</a></p></details>
  <details><summary>沒收到確認信怎麼辦？</summary><p>先查「垃圾郵件」和「促銷內容」，找到後按「這不是垃圾郵件」。幾分鐘後還是沒有，請確認 email 有沒有打錯，再訂閱一次（10 分鐘內不會重寄）。</p></details>
  <details><summary>怎麼看我追蹤了哪些商品、怎麼取消？</summary><p>用確認信裡的「管理我的追蹤」，或通知信下方的連結。找不到信的話，到<a href="notify.html#manage">特價通知說明頁</a>輸入 email，我們會把管理連結寄給你。取消全部會刪除你的 email 和追蹤資料。</p></details>
  <details><summary>什麼是「實價登錄」？</summary><p>在賣場看到特價，用手機打開<a href="scan.html">實價登錄</a>拍下特價牌，系統會自動認出商品編號、原價、折扣和期限，確認後按「登錄這個價格」。你會馬上看到比線上便宜多少、會員護照有沒有更低價；登錄的價格會留在商品頁，之後大家要買之前都能拿來比價。照片只在你的手機上辨識，不會上傳，也不會公開你的任何資料。</p></details>
  <details><summary>網友登錄的價格準嗎？</summary><p>都是網友在賣場拍的特價牌，系統會自動檢查（商品編號、原價減折扣等於特價、特價期限還沒過、價格跟官網差不多），但沒有人工查證，所以標示「僅供參考」，並顯示幾個人登錄過。登錄後，網站白天每 3 小時更新一次就會出現。首頁到期自動下架（牌子沒寫期限的保留 7 天），之後會留在商品頁的「網友實價登錄」，和官方紀錄分開，方便之後比價。看到錯的，可以在商品頁按「回報錯誤」，累積 3 次以上會自動隱藏，管理者也會檢查。實際以賣場現場為準。</p></details>
  <details><summary>價格紀錄為什麼很短？</summary><p>本站從 2026/11/26 開始記錄線上價格、2026/11/30 開始保存會員護照的賣場特價，之後持續累積。記錄越久，越能看出現在的價格是高還是低、多久特價一次。</p></details>
</section>

</div>
<script type="application/json" id="deal-data">{safe_json(deals)}</script>
<script type="application/json" id="cat-data">{safe_json(CAT_LABELS_ALL)}</script>
<script>{INDEX_JS}</script>
<script>{TRACK_JS}</script>
<script>{NOTIFY_JS}</script>
<template id="notify-tpl">{notify_form("__CODE__", "__NAME__", with_script=False, root="")}</template>
"""
    desc = (f"好市多賣場特價 {n_store} 件、線上特價 {stats['promo']} 件，最高折 {stats['max_pct']:.0f}%。"
            "每天自動整理會員護照與線上購物優惠，標出省多少、還剩幾天，附價格紀錄。")
    with open(os.path.join(root_out, "index.html"), "w", encoding="utf-8") as f:
        f.write(page(f"好市多特價整理（賣場＋線上）｜{SITE_NAME}", body, desc, SITE_BASE + "/", ""))


def verdict(r: dict, today: str, now: datetime) -> tuple[str, list[str]]:
    """商品頁「現在買划算嗎？」：只陳述資料，不做保證。"""
    price = r.get("price")
    if r.get("last_seen") != today:
        return "今天官網沒有列出這件商品", ["可能已經下架或暫時缺貨，下面是之前記錄到的價格。"]
    if price is None:
        return "官網需要登入才看得到價格", ["這件商品的價格不公開，本站沒有記錄。"]
    points = []
    end = parse_utc(r.get("promo_end"))
    promo = r.get("promo_amount")
    promo_active = bool(promo) and (end is None or end > now)
    if promo_active:
        base = r.get("base_price")
        pct = f"（{promo / base * 100:.0f}%）" if base else ""
        points.append(f"線上正在特價，比原價便宜 {money(promo)}{pct}，{fmt_end(r.get('promo_end'))} 前有效。")
        if end and end - now <= timedelta(days=2):
            points.append("活動快結束了。")
        say = "線上特價中"
    elif r.get("prev_price") and r["prev_price"] > price:
        points.append(f"線上 {r.get('changed_on')} 降價，比之前便宜 {money(r['prev_price'] - price)}。")
        say = "線上最近有降價"
    else:
        points.append("線上目前沒有特價。")
        say = "線上是一般價格"
    first = r.get("first_seen") or today
    days = (datetime.strptime(today, "%Y-%m-%d") - datetime.strptime(first, "%Y-%m-%d")).days + 1
    mn, mx = r.get("min_price"), r.get("max_price")
    if days < 14:
        points.append(f"本站從 {first} 開始記錄這件商品，目前只有 {days} 天資料，還看不出長期價格高低。")
    elif mn is not None and price <= mn and mx and mx > price:
        points.append(f"這是本站記錄 {days} 天以來的最低價。")
        say = "線上是本站記錄最低價"
    elif mn is not None and price > mn:
        points.append(f"比本站記錄的最低價 {money(mn)} 貴 {money(price - mn)}，不急的話可以再等等。")
    else:
        points.append(f"這 {days} 天價格都沒有變。")
    return say, points


def _md(s: str) -> str:
    return s[5:].replace("-", "/")


def _left_text(end: datetime | None, now: datetime) -> tuple[str, bool]:
    if not end:
        return "", False
    left = (end - now).total_seconds() / 86400
    return ("今天結束" if left < 1 else f"剩 {math.ceil(left)} 天"), left <= 2


NOTIFY_JS = r"""
document.addEventListener('submit', async e => {
  const f = e.target.closest('form.notify-form');
  if (!f) return;
  e.preventDefault();
  const msg = f.parentElement.querySelector('.msg');
  const show = (t, err) => { msg.textContent = t; msg.className = 'msg' + (err ? ' err' : ''); };
  const email = f.email.value.trim();
  if (!/^[^\s@]+@[^\s@]+\.[A-Za-z]{2,}$/.test(email)) { show('Email 格式好像不對，再確認一下。', true); return; }
  if (!f.dataset.url) { show('通知功能準備中，即將開放。', true); return; }
  const btn = f.querySelector('button'); btn.disabled = true;
  try {
    await fetch(f.dataset.url, {method: 'POST', mode: 'no-cors', headers: {'Content-Type': 'text/plain;charset=utf-8'},
      body: JSON.stringify({email, code: f.dataset.code, name: f.dataset.name})});
    show('已送出。第一次使用的話，請到信箱點「確認訂閱」（沒看到請查垃圾郵件）。下次特價或再降價時會寄信給你。');
    f.reset();
  } catch (err) {
    show('送出失敗，請稍後再試。', true);
  } finally { btn.disabled = false; }
});
"""


def notify_form(code: str, name: str, with_script: bool = True, root: str = "../") -> str:
    form = (f'<form class="notify-form" data-url="{esc(SUBSCRIBE_URL)}" data-code="{esc(code)}" data-name="{esc(name)}" novalidate>'
            f'<input name="email" type="email" inputmode="email" autocomplete="email" placeholder="你的 email" aria-label="Email" required>'
            f'<button type="submit">通知我</button></form>'
            f'<p class="consent">送出即表示你同意依<a href="{{ROOT}}privacy.html">隱私權與通知說明</a>處理你的 email。<a href="{{ROOT}}notify.html">通知怎麼用</a></p>'
            f'<p class="msg" role="status" aria-live="polite"></p>')
    form = form.replace("{ROOT}", root)
    return (f'<section class="notify"><h3>下次特價或再降價時通知我</h3>'
            f'<p class="fine" style="margin:0">輸入 email 就好，不用註冊。現在的特價不會再寄，只通知之後的新特價或再降價；每封信都能取消。</p>'
            f'{form}{f"<script>{NOTIFY_JS}</script>" if with_script else ""}</section>')


MANAGE_JS = r"""
document.addEventListener('submit', async e => {
  const f = e.target.closest('form.manage-form');
  if (!f) return;
  e.preventDefault();
  const msg = f.parentElement.querySelector('.msg');
  const show = (t, err) => { msg.textContent = t; msg.className = 'msg' + (err ? ' err' : ''); };
  const email = f.email.value.trim();
  if (!/^[^\s@]+@[^\s@]+\.[A-Za-z]{2,}$/.test(email)) { show('Email 格式好像不對，再確認一下。', true); return; }
  if (!f.dataset.url) { show('通知功能準備中，即將開放。', true); return; }
  const btn = f.querySelector('button'); btn.disabled = true;
  try {
    await fetch(f.dataset.url, {method: 'POST', mode: 'no-cors', headers: {'Content-Type': 'text/plain;charset=utf-8'},
      body: JSON.stringify({a: 'manage', email})});
    show('已送出。如果這個 email 有追蹤商品，幾分鐘內會收到「你的特價追蹤清單」，裡面有查看與取消的連結（沒看到請查垃圾郵件）。');
    f.reset();
  } catch (err) {
    show('送出失敗，請稍後再試。', true);
  } finally { btn.disabled = false; }
});
"""


def notify_help_body() -> str:
    """特價通知的使用說明＋「管理我的追蹤」表單。"""
    return f"""<div class="wrap legal">
<h1>特價通知怎麼用</h1>
<p>不用註冊。留下 email，你追蹤的好市多商品有新特價或再降價時，寄信通知你。</p>

<h2>訂閱步驟</h2>
<ol>
<li><b>選商品</b>：在商品頁按「通知我」上方的欄位，或在<a href="index.html#track">首頁「追蹤想買的商品」</a>貼上好市多官網的商品網址、輸入賣場價格牌上的商品編號。</li>
<li><b>輸入 email，按「通知我」</b>。</li>
<li><b>到信箱按「確認訂閱」</b>：只有第一次需要。沒收到請查「垃圾郵件」或「促銷內容」，找到後按「這不是垃圾郵件」，之後的通知比較不會被擋。7 天內沒確認，資料會自動刪除。</li>
<li><b>等通知</b>：確認後就完成了。同一個 email 之後再追蹤其他商品，不用再確認。</li>
</ol>

<h2>會收到什麼信</h2>
<ul>
<li>只通知<b>之後</b>的新特價或再降價。訂閱當下已經在特價的，不會另外寄信。</li>
<li>同一個特價只通知一次；特價結束後再特價，或特價中又降價，才會再寄。</li>
<li>一天最多一封，好幾件商品同一天特價時合併成一封，每天早上寄出。</li>
<li>信裡有特價價格、賣場和線上比價、特價到哪天，以及價格紀錄的連結。不會寄廣告。</li>
</ul>

<h2 id="manage">查看或取消追蹤</h2>
<ul>
<li><b>通知信下方</b>：「不再追蹤這件」「管理追蹤清單」「取消全部通知」，按下就生效。</li>
<li><b>確認信</b>：裡面的「管理我的追蹤」可以看到目前追蹤的所有商品，每件都能取消。</li>
<li><b>找不到信</b>：在下面輸入 email，我們把管理連結寄到這個信箱。為了保護隱私，追蹤清單只會寄到信箱，不會直接顯示在網頁上。</li>
</ul>
<section class="notify manage">
<form class="manage-form" data-url="{esc(SUBSCRIBE_URL)}" novalidate>
<input name="email" type="email" inputmode="email" autocomplete="email" placeholder="訂閱時用的 email" aria-label="Email" required>
<button type="submit">寄管理連結給我</button></form>
<p class="msg" role="status" aria-live="polite"></p>
</section>
<p>選「取消全部」會刪除你的 email 和所有追蹤資料，之後不會再收到任何信。</p>

<h2>其他</h2>
<ul>
<li>一個 email 最多追蹤 50 件商品。</li>
<li>價格每天清晨更新一次；實際價格、庫存與活動條件以好市多官網和賣場現場為準。</li>
<li>資料怎麼處理，請看<a href="privacy.html">隱私權與通知說明</a>。</li>
</ul>
</div>
<script>{MANAGE_JS}</script>"""


def privacy_body() -> str:
    """依個資法第 8 條應告知事項撰寫：蒐集者、目的、類別、期間／地區／對象／方式、權利、不提供的影響。"""
    cookie_note = ("網站使用 Google Analytics 統計瀏覽情形，詳見下方「網站流量統計」。" if GA_ID
                   else "網站本身不使用追蹤 Cookie。")
    ga_section = ("" if not GA_ID else
                  "<h2>網站流量統計</h2><p>本站使用 Google Analytics 了解網站的使用情形（例如瀏覽了哪些頁面、從哪裡連進來），"
                  "它會用 Cookie 記錄匿名的瀏覽資料，不會取得你的姓名或 email，也不會和特價通知的資料連結。"
                  "資料由 Google 處理，可能存放在台灣以外。你可以在瀏覽器封鎖 Cookie，或安裝 "
                  "<a href=\"https://tools.google.com/dlpage/gaoptout\" rel=\"noopener\">Google Analytics 停用外掛程式</a> 拒絕統計，"
                  "不影響網站使用。</p>")
    contact = (f'寄信到 <a href="mailto:{esc(CONTACT_EMAIL)}">{esc(CONTACT_EMAIL)}</a>，或' if CONTACT_EMAIL else "")
    return f"""<div class="wrap legal">
<h1>隱私權與通知說明</h1>
<p>本站「{esc(SITE_NAME)}」是個人製作的好市多特價整理網站，與好市多（Costco）沒有任何關係。以下說明「有特價時通知我」功能如何處理你的資料。</p>
<h2>一、誰蒐集你的資料</h2>
<p>{esc(SITE_NAME)}（個人經營）。聯絡方式：{contact}直接回覆任一封通知信。</p>
<h2>二、蒐集的目的</h2>
<p>寄送你追蹤商品的特價通知，以及第一次訂閱的確認信。不會用來寄廣告，也不會用在其他目的。</p>
<h2>三、蒐集哪些資料</h2>
<ul><li>你填寫的 email。</li><li>你追蹤的商品編號與名稱、訂閱狀態、訂閱時間。</li></ul>
<p>不需要註冊，不蒐集姓名、電話、地址或付款資料。{cookie_note}</p>
<h2>四、使用的期間、地區、對象與方式</h2>
<ul><li>期間：從訂閱開始，到你取消為止。取消全部通知時，你的 email 會立即刪除；送出後 7 天內沒有確認的訂閱，會自動刪除。</li>
<li>地區：資料存放在 Google 的雲端服務（Google 試算表），伺服器可能位於台灣以外。</li>
<li>對象：只有本站使用。不會出售、出租或提供給第三方；Google 僅提供存放與寄信服務。</li>
<li>方式：每天比對特價資料，有新的特價或再降價時，用 Gmail 寄信給你。</li></ul>
<h2>賣場實價登錄</h2>
<p>照片只在你的手機（瀏覽器）裡辨識，不會上傳到本站或任何地方。選擇「登錄這個價格」時，只會送出商品編號、價格、原價、折扣、特價期限與分店（選填），不包含你的 email、帳號、位置或照片，也不會記錄是誰登錄。登錄的價格會公開顯示在網站上；到期後從後台刪除，但商品、價格、期限、分店與登錄人數會保留在商品頁的「網友實價登錄」，作為價格參考。辨識工具（tesseract.js）的程式與語言檔從 jsDelivr 下載。</p>
<p>按「回報錯誤」時，只會送出商品編號、價格、到期日與你選的原因，不會記錄你是誰。你的瀏覽器會記住哪幾筆你回報過，避免重複回報。</p>
<h2>五、你的權利與行使方式</h2>
<p>依個人資料保護法第 3 條，你可以查詢或請求閱覽、請求製給複製本、請求補充或更正、請求停止蒐集處理或利用、請求刪除你的資料。</p>
<ul><li>每封通知信都有「管理追蹤清單」「不再追蹤這件」「取消全部通知」連結，按下就生效；確認信裡有「管理我的追蹤」。</li>
<li>找不到信時，到<a href="notify.html#manage">特價通知說明頁</a>輸入 email，管理連結會寄到你的信箱。</li>
<li>其他請求請{contact or "直接"}回覆任一封通知信，我們會盡快處理。</li></ul>
<h2>六、不提供資料的影響</h2>
<p>是否提供 email 由你自由決定。不提供只是收不到特價通知，網站其他功能都可以照常使用。</p>
{ga_section}
<h2>資料來源</h2>
<p>商品、價格與照片來自好市多官網公開資訊與會員護照；實際價格、庫存與活動條件以好市多官網與賣場現場為準。</p>
</div>"""



def store_box(sd: dict | None) -> str:
    if not sd:
        return ""
    when = f"{_md(sd['sd'])}–{_md(sd['ed'])}" + ("，平日限定（週六日不適用）" if sd["wk"] else "")
    status = "進行中" if sd["st"] == "now" else f"{_md(sd['sd'])} 開始"
    also = "<p class='note'>線上購物也有優惠，售價以官網為準。</p>" if sd["oa"] else ""
    if sd.get("fx") is not None:
        also += (f"<p class='note'>會員護照 PDF 印的折扣是 {money(sd['fx'])}，與官網同期線上折扣 {money(sd['a'])} 不同，"
                 "這裡採用官網線上的金額。</p>")
    return (f"<div class='storebox'><p class='lbl'>賣場特價，{esc(status)}</p>"
            f"<div class='big sale'>{money(sd['p'])}<s>{money(sd['b'])}</s></div>"
            f"<p class='note'>省 {money(sd['a'])}（{sd['ap']:.0f}%），優惠期間 {esc(when)}。會員護照賣場售價，各賣場以現場為準。</p>"
            f"{also}</div>")


def summary_sentence(r: dict, today: str, now: datetime, store_deal: dict | None) -> str:
    """可以被直接引用的一句話：寫清楚日期、通路、價格與期限。"""
    parts = []
    if store_deal:
        when = "" if store_deal["st"] == "now" else f"{_md(store_deal['sd'])} 起"
        parts.append(f"賣場售價 {money(store_deal['p'])}（會員護照特價，{when}至 {_md(store_deal['ed'])}）")
    price = r.get("price") if r.get("last_seen") == today else None
    if price is not None:
        end = parse_utc(r.get("promo_end"))
        promo = bool(r.get("promo_amount")) and (end is None or end > now)
        tail = f"（特價至 {end.astimezone(TW).strftime('%m/%d')}）" if promo and end else ""
        parts.append(f"線上售價 {money(price)}{tail}")
    elif r.get("last_seen") != today:
        parts.append("今天官網未列出（可能已下架或缺貨）")
    else:
        parts.append("線上未公開價格")
    return f"截至 {today.replace('-', '/')}，好市多「{r.get('name') or ''}」的{'，'.join(parts)}。"


def product_jsonld(code: str, r: dict, today: str, now: datetime, store_deal: dict | None, canonical: str) -> str:
    """結構化資料（Product／Offer）。價格是好市多的售價，賣家標示為好市多。"""
    offers = []
    seller = {"@type": "Organization", "name": "Costco 好市多"}
    if r.get("price") is not None and r.get("last_seen") == today:
        o = {"@type": "Offer", "price": round(r["price"]), "priceCurrency": "TWD", "url": r.get("url"),
             "availability": "https://schema.org/InStock" if r.get("available", True) else "https://schema.org/OutOfStock",
             "seller": seller}
        end = parse_utc(r.get("promo_end"))
        if r.get("promo_amount") and end and end > now:
            o["priceValidUntil"] = end.astimezone(TW).strftime("%Y-%m-%d")
        offers.append(o)
    if store_deal:
        offers.append({"@type": "Offer", "price": round(store_deal["p"]), "priceCurrency": "TWD",
                       "priceValidUntil": store_deal["ed"], "availability": "https://schema.org/InStoreOnly",
                       "seller": seller, "description": "會員護照賣場售價"})
    product = {"@type": "Product", "name": r.get("name") or "", "sku": code, "url": canonical}
    if r.get("image"):
        product["image"] = r["image"]
    if offers:
        product["offers"] = offers if len(offers) > 1 else offers[0]
    graph = {"@context": "https://schema.org",
             "@graph": [{"@type": "WebPage", "url": canonical, "dateModified": today, "name": r.get("name") or ""}, product]}
    return f'<script type="application/ld+json">{safe_json(graph)}</script>'


def build_product(code: str, r: dict, hist: list[tuple[str, float]], today: str, now: datetime,
                  out_dir: str, related: list[dict], store_deal: dict | None = None,
                  store_hist: list[dict] | None = None, reports: list[dict] | None = None,
                  past_reports: list[dict] | None = None) -> None:
    price, base = r.get("price"), r.get("base_price")
    end = parse_utc(r.get("promo_end"))
    promo_active = bool(r.get("promo_amount")) and (end is None or end > now)
    cat = CAT_LABELS_ALL[category_key(r.get("url"))]
    online_note = ""
    if promo_active:
        lt, urgent = _left_text(end, now)
        pct = f"（{r['promo_amount'] / base * 100:.0f}%）" if base else ""
        online_note = (f"<p class='fine' style='margin-top:4px'>省 {money(r['promo_amount'])}{pct}，"
                       f"{esc(fmt_end(r.get('promo_end')))} 前有效"
                       f"{'，' + esc(lt) if lt else ''}。</p>")
    was = f"<s>{money(base)}</s>" if promo_active and base and base != price else ""
    say, points = verdict(r, today, now)
    if store_deal:
        when = "進行中" if store_deal["st"] == "now" else f"{_md(store_deal['sd'])} 開始"
        points.insert(0, f"會員護照特價{when}：賣場售價 {money(store_deal['p'])}，省 {money(store_deal['a'])}，"
                         f"到 {_md(store_deal['ed'])}（官方公布，全台賣場適用）。")
        say = "會員護照特價中" if store_deal["st"] == "now" else f"會員護照 {_md(store_deal['sd'])} 起特價"
    pts = "".join(f"<li>{esc(p)}</li>" for p in points)
    # 賣場特價紀錄：與上方同一期的，採用相同的校正後金額（PDF 與官網線上折扣不同時以官網為準）
    shist = [dict(h) for h in (store_hist or [])]
    if store_deal:
        for h in shist:
            if h["sd"] == store_deal["sd"] and h["ed"] == store_deal["ed"] and h["ch"] == "store":
                h["p"], h["a"] = store_deal["p"], store_deal["a"]
    changes = sorted(hist, reverse=True)[:8]
    table = ""
    if len(changes) > 1:
        table = "<table class='changes'>" + "".join(
            f"<tr><td>{esc(d)}</td><td>{money(v)}</td></tr>" for d, v in changes) + "</table>"
    rel = ""
    if related:
        rel = ('<section class="related"><h2>同分類的其他特價</h2><div class="grid">' +
               "".join(_static_card(d, now) for d in related) + "</div></section>")
    img = (f"<img src='{esc(r['image'])}' alt='{esc(r.get('name'))}'>" if r.get("image")
           else "<span class='none'>沒有照片</span>")
    price_html = (f"<div class='big{' sale' if was else ''}'>{money(price)}{was}</div>" if price is not None
                  else "<div class='big'>官網未公開</div>")
    body = f"""<div class="wrap"><a class="back" href="../index.html#deals">‹ 回到特價清單</a>
<div class="prod">
  <div class="ph">{img}</div>
  <div>
    <div class="crumb">{esc(cat)}</div>
    <h1>{esc(r.get('name'))}</h1>
    <p class="summary">{esc(summary_sentence(r, today, now, store_deal))}</p>
    {store_box(store_deal)}
    <p class="lbl">線上購物售價</p>
    {price_html}{online_note}
    <a class="buy" href="{esc(r.get('url'))}" rel="nofollow noopener" target="_blank">到好市多官網購買</a>
    <p class="fine">會開啟好市多官網，價格與活動以官網為準。商品編號 {esc(code)}</p>
    {notify_form(code, r.get('name') or '')}
  </div>
</div>
<section class="verdict">
  <div><h2>現在買划算嗎？</h2><p class="say">{esc(say)}</p><ul>{pts}</ul></div>
  {hist_tabs(store_history_box(shist, today),
             f"""<div class="chartbox"><h3>線上價格紀錄</h3>{svg_chart(hist, today)}{table}
    <p class="fine">資料來源：好市多官網（線上購物）。價格只在變動時記錄，從本站開始追蹤那天算起。</p></div>""",
             community_box(reports or [], past_reports, today, code, shist),
             store_live=bool(store_deal), n_comm=len(reports or []) + sum(1 for h in past_reports or [] if h["ed"] < today))}
</section>
{rel}</div>{product_jsonld(code, r, today, now, store_deal, f"{SITE_BASE}/p/{code}.html")}"""
    desc = f"{r.get('name')} 目前 {money(price)}。{say}。附每日價格紀錄。"
    with open(os.path.join(out_dir, f"{code}.html"), "w", encoding="utf-8") as f:
        f.write(page(f"{r.get('name')}｜價格紀錄｜{SITE_NAME}", body, desc, f"{SITE_BASE}/p/{code}.html", "../"))


def _static_card(d: dict, now: datetime) -> str:
    """商品頁「同分類的其他特價」：與首頁卡片相同的樣子（伺服器端產生）。"""
    pct = d.get("ap") or d.get("d")
    was = d["b"] if d.get("a") else d.get("pp")
    img = (f'<img src="{IMG_BASE}{esc(d["im"])}" alt="" loading="lazy">' if d.get("im")
           else '<span class="none">沒有照片</span>')
    meta, urgent = "", False
    if d.get("ch") == "s" and d.get("st") == "next":
        meta = f"{_md(d['sd'])} 開始"
    elif d.get("a"):
        meta, urgent = _left_text(parse_utc(d.get("e")), now)
    elif d.get("d"):
        meta = f"{_md(d['dc'])} 降價，便宜 {money(d['pp'] - d['p'])}"
    flag = '<span class="flag">平日限定</span>' if d.get("wk") else ""
    badge = f'<span class="badge">-{round(pct)}%</span>' if pct else ""
    price_cls = "price sale" if was else "price"
    was_html = f"<s>{money(was)}</s>" if was else ""
    meta_cls = "meta urgent" if urgent else "meta"
    meta_html = f'<div class="{meta_cls}">{esc(meta)}</div>' if meta else ""
    return (f'<a class="card" href="{esc(d["c"])}.html"><div class="ph">{img}{badge}{flag}</div>'
            f'<div class="name">{esc(d["n"])}</div>'
            f'<div class="{price_cls}">{money(d["p"])}{was_html}</div>{meta_html}</a>')


def build(state: dict, history: dict, meta: dict, out: str, now: datetime | None = None,
          store_items: list[dict] | None = None, store_hist: dict | None = None,
          community: list[dict] | None = None, community_hist: dict | None = None,
          hidden: list[tuple] | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    today = meta["date_tw"]
    if hidden:   # 管理者隱藏或錯誤回報累積的網友登錄，網站上一律不顯示（資料保留，可隨時恢復）
        community = [x for x in community or [] if not is_hidden(x["c"], x["p"], x["e"], hidden)]
        community_hist = {c: [h for h in rows if not is_hidden(c, h["p"], h["ed"], hidden)]
                          for c, rows in (community_hist or {}).items()}
    if os.path.exists(out):
        shutil.rmtree(out)
    pdir = os.path.join(out, "p")
    os.makedirs(pdir)
    deals = compute_deals(state, today, now)
    store = compute_store_deals(store_items or [], state, today)
    store_by_code = {d["c"]: d for d in store}
    by_code = {d["c"]: d for d in deals}
    by_cat: dict[str, list[dict]] = defaultdict(list)
    for d in store + deals:
        if (d["a"] or d["d"]) and d.get("pg", True):
            by_cat[d["k"]].append(d)
    listed = []
    for code, r in state.items():
        if r.get("last_seen") == today and r.get("price") is not None:
            d = by_code.get(code) or {"c": code, "n": r.get("name") or "", "p": r["price"], "b": r.get("base_price"),
                                      "a": None, "ap": None, "e": None, "pp": None, "d": None,
                                      "low": False, "k": category_key(r.get("url")), "im": img_key(r.get("image"))}
            listed.append({k: d.get(k) for k in ("c", "n", "p", "b", "a", "ap", "e", "pp", "d", "dc", "low", "k", "im")})
    stats = receipt_stats(deals, store, meta.get("unique_count") or len(state))
    reports_by_code: dict[str, list[dict]] = defaultdict(list)
    recent = []
    for rep_ in sorted(community or [], key=lambda x: (x.get("t") or "", x.get("k") or 0), reverse=True):
        if rep_.get("e", "") < today or not plausible_report(rep_, state.get(rep_["c"])):
            continue
        if rep_["c"] in state:
            reports_by_code[rep_["c"]].append(rep_)
            recent.append(dict(rep_, n=state[rep_["c"]].get("name") or rep_["c"], in_list=True,
                               im=img_key(state[rep_["c"]].get("image")), cat=category_key(state[rep_["c"]].get("url"))))
        elif rep_.get("n"):
            recent.append(dict(rep_, in_list=False))
    build_index(store + deals, meta, out, stats, recent)
    for code, r in state.items():
        k = category_key(r.get("url"))
        related = [d for d in by_cat.get(k, []) if d["c"] != code][:4]
        build_product(code, r, history.get(code, []), today, now, pdir, related, store_by_code.get(code),
                      (store_hist or {}).get(code, []), reports_by_code.get(code, []),
                      [h for h in (community_hist or {}).get(code, []) if plausible_report({"p": h["p"], "o": h.get("b")}, r)])
    with open(os.path.join(out, "all.json"), "w", encoding="utf-8") as f:
        json.dump(listed, f, ensure_ascii=False, separators=(",", ":"))
    urls = [(SITE_BASE + "/", today), (SITE_BASE + "/privacy.html", today), (SITE_BASE + "/notify.html", today), (SITE_BASE + "/scan.html", today)] + [
        (f"{SITE_BASE}/p/{c}.html", state[c].get("last_seen") or today) for c in sorted(state)]
    with open(os.path.join(out, "sitemap.xml"), "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n')
        f.writelines(f"<url><loc>{esc(u)}</loc><lastmod>{esc(d)}</lastmod></url>\n" for u, d in urls)
        f.write("</urlset>\n")
    with open(os.path.join(out, "robots.txt"), "w", encoding="utf-8") as f:
        f.write(ROBOTS_TXT.format(sitemap=f"{SITE_BASE}/sitemap.xml"))
    host = re.sub(r"^https?://", "", SITE_BASE).split("/")[0]
    if not PREVIEW and not host.endswith("github.io"):
        with open(os.path.join(out, "CNAME"), "w", encoding="utf-8") as f:
            f.write(host + "\n")
    with open(os.path.join(out, "lookup.json"), "w", encoding="utf-8") as f:
        json.dump(build_lookup(state, store + deals, today), f, ensure_ascii=False, separators=(",", ":"))
    with open(os.path.join(out, "ref.json"), "w", encoding="utf-8") as f:
        json.dump(build_ref(state, store_hist or {}, community or [], community_hist or {}, today), f,
                  ensure_ascii=False, separators=(",", ":"))
    with open(os.path.join(out, "deals.json"), "w", encoding="utf-8") as f:
        json.dump(deals_for_notify(store + deals), f, ensure_ascii=False, separators=(",", ":"))
    with open(os.path.join(out, "status.json"), "w", encoding="utf-8") as f:
        json.dump(site_status(meta, state, deals, store, store_items or [], today), f, ensure_ascii=False)
    with open(os.path.join(out, "privacy.html"), "w", encoding="utf-8") as f:
        f.write(page(f"隱私權與通知說明｜{SITE_NAME}", privacy_body(), "本站如何處理特價通知的 email。",
                     f"{SITE_BASE}/privacy.html", ""))
    with open(os.path.join(out, "notify.html"), "w", encoding="utf-8") as f:
        f.write(page(f"特價通知怎麼用｜{SITE_NAME}", notify_help_body(),
                     "好市多特價 email 通知：怎麼訂閱、會收到什麼信、怎麼查看或取消追蹤。", f"{SITE_BASE}/notify.html", ""))
    with open(os.path.join(out, "scan.html"), "w", encoding="utf-8") as f:
        f.write(page(f"好市多賣場實價登錄｜{SITE_NAME}", scan_body(SUBSCRIBE_URL, IMG_BASE, esc),
                     "好市多賣場實價登錄：看到特價拍一張，系統自動辨識並保存；要買之前，先查網友登錄過的賣場價格。", f"{SITE_BASE}/scan.html", ""))
    with open(os.path.join(out, "style.css"), "w", encoding="utf-8") as f:
        f.write(CSS)
    open(os.path.join(out, ".nojekyll"), "w").close()
    return {"deals": len(deals), "store": len(store), "products": len(state), "listed": len(listed)}


def main() -> int:
    with open("data/products.json", encoding="utf-8") as f:
        state = json.load(f)
    with open("data/last_run.json", encoding="utf-8") as f:
        meta = json.load(f)
    store_items = []
    if os.path.exists("data/store_deals.json"):
        with open("data/store_deals.json", encoding="utf-8") as f:
            store_items = json.load(f).get("items", [])
    stats = build(state, load_history("data/history.csv"), meta, "site", store_items=store_items,
                  store_hist=load_store_history("data/store_history.csv"),
                  community=load_reports(os.environ.get("REPORTS_URL") or SUBSCRIBE_URL),
                  community_hist=load_community_history("data/community_history.csv"),
                  hidden=load_hidden(os.environ.get("REPORTS_URL") or SUBSCRIBE_URL))
    print(json.dumps(stats, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
