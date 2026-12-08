"""網友實價登錄：讀取、過濾（自動、錯誤回報、管理者隱藏）、比價資料、商品頁的網友登錄區塊。"""
from __future__ import annotations

import csv
import json
import os
import re
from collections import defaultdict

from site_config import SUBSCRIBE_URL, _md, esc, money
from site_config import asset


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


FLAG_JS = asset("flag.js")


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
