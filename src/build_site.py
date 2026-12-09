"""產生靜態網站到 site/。

- index.html：今日降價清單（官方特價中＋近 7 天本站偵測到的降價），可排序、篩選、搜尋
- p/<code>.html：商品頁（目前價格、原價、歷史最低、價格走勢圖、前往官網）
- all.json：全商品精簡資料（搜尋用）
- sitemap.xml、robots.txt

程式拆在幾個模組（見各檔開頭說明）；這個檔案只負責把整個網站依序產生出來。
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
from collections import defaultdict
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from site_config import *  # noqa: F401,F403  （對外相容：舊程式與測試仍可用 build_site.xxx）
from deals import *  # noqa: F401,F403  （對外相容：舊程式與測試仍可用 build_site.xxx）
from charts import *  # noqa: F401,F403  （對外相容：舊程式與測試仍可用 build_site.xxx）
from community import *  # noqa: F401,F403  （對外相容：舊程式與測試仍可用 build_site.xxx）
from layout import *  # noqa: F401,F403  （對外相容：舊程式與測試仍可用 build_site.xxx）
from page_product import *  # noqa: F401,F403  （對外相容：舊程式與測試仍可用 build_site.xxx）
from page_index import *  # noqa: F401,F403  （對外相容：舊程式與測試仍可用 build_site.xxx）
from page_info import *  # noqa: F401,F403  （對外相容：舊程式與測試仍可用 build_site.xxx）
from scan_page import scan_body  # noqa: F401
from site_config import _md  # noqa: F401
from page_product import _left_text, _static_card  # noqa: F401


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
    link_channels(store, deals)
    by_cat: dict[str, list[dict]] = defaultdict(list)
    seen: dict[str, dict] = {}
    for d in store + deals:
        if (d["a"] or d["d"]) and d.get("pg", True):
            # 同一件賣場、線上都在特價：同分類清單只放一張（價格較低的那張，卡片上兩個價格都標）
            old = seen.get(d["c"])
            if old is not None:
                if d["p"] < old["p"]:
                    by_cat[old["k"]][by_cat[old["k"]].index(old)] = d
                    seen[d["c"]] = d
                continue
            seen[d["c"]] = d
            by_cat[d["k"]].append(d)
    listed = []
    for code, r in state.items():
        if r.get("last_seen") == today and r.get("price") is not None:
            d = by_code.get(code) or {"c": code, "n": r.get("name") or "", "p": r["price"], "b": r.get("base_price"),
                                      "a": None, "ap": None, "e": None, "pp": None, "d": None,
                                      "low": False, "k": category_key(r.get("url")), "im": img_key(r.get("image")),
                                      "en": en_name(r.get("url"), r.get("name"))}
            listed.append({k: d.get(k) for k in ("c", "n", "p", "b", "a", "ap", "e", "pp", "d", "dc", "low", "k", "im", "en")
                           if k != "en" or d.get("en")})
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
    # 只在賣場賣、官網沒有的會員護照特價：也產生本站商品頁（沒有線上價格，不連到官網）
    store_only = [d for d in store if d["c"] not in state]
    for d in store_only:
        r = {"name": d["n"], "price": None, "base_price": None, "url": None, "image": None, "store_only": True,
             "photo": d.get("im") or ""}
        build_product(d["c"], r, [], today, now, pdir, [], store_by_code.get(d["c"]),
                      (store_hist or {}).get(d["c"], []), [], [])
    # 從會員護照切下的賣場限定商品照片
    if os.path.isdir("data/store_img"):
        os.makedirs(os.path.join(out, "img", "so"), exist_ok=True)
        for fn in os.listdir("data/store_img"):
            if fn.endswith(".webp"):
                shutil.copyfile(os.path.join("data/store_img", fn), os.path.join(out, "img", "so", fn))
    with open(os.path.join(out, "all.json"), "w", encoding="utf-8") as f:
        json.dump(listed, f, ensure_ascii=False, separators=(",", ":"))
    urls = [(SITE_BASE + "/", today), (SITE_BASE + "/privacy.html", today), (SITE_BASE + "/notify.html", today), (SITE_BASE + "/scan.html", today), (SITE_BASE + "/feedback.html", today)] + [
        (f"{SITE_BASE}/p/{c}.html", state[c].get("last_seen") or today) for c in sorted(state)] + [
        (f"{SITE_BASE}/p/{d['c']}.html", today) for d in store_only]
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
    with open(os.path.join(out, "my.html"), "w", encoding="utf-8") as f:
        f.write(page(f"我的特價追蹤｜{SITE_NAME}", my_body(), "確認訂閱、查看或取消特價通知。",
                     f"{SITE_BASE}/my.html", "").replace("<head>", '<head><meta name="robots" content="noindex">', 1))
    with open(os.path.join(out, "feedback.html"), "w", encoding="utf-8") as f:
        f.write(page(f"意見回饋｜{SITE_NAME}", feedback_body(), "回報資料錯誤、辨識不準，或提供功能建議。",
                     f"{SITE_BASE}/feedback.html", ""))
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


def link_channels(store: list[dict], deals: list[dict]) -> None:
    """同一件商品賣場（會員護照進行中）與線上同時特價時，在兩邊的資料都記下另一邊的價格（alt）。"""
    online = {d["c"]: d for d in deals if d.get("a")}
    for s in store:
        o = online.get(s["c"])
        if s.get("st") == "now" and o:
            s["alt"] = {"ch": "o", "p": o["p"], "b": o.get("b")}
            o["alt"] = {"ch": "s", "p": s["p"], "b": s.get("b")}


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
