"""網友回報：用 Threads 官方 API 搜尋公開貼文，找出「好市多賣場現場價格」的分享。

原則（使用者確認過的設計）：
- 只用官方 API（keyword_search），不爬網頁。需要 Meta 核准 threads_keyword_search，
  未核准前 API 只會回傳自己帳號的貼文。沒有 THREADS_TOKEN 時整個步驟略過。
- 寧可少、不要錯：貼文裡要有「一個」我們商品清單裡存在的商品編號，加上一個合理的價格，才收錄。
  只有照片、看不出是哪件、同一篇多個編號的，都不收。
- 只存事實與原文連結：商品編號、價格、分店（若有寫）、貼文日期、原文網址。
  不存帳號名稱、不存全文、不存照片。
- 7 天後自動過期；網友回報不觸發 Email 通知。

輸出 data/community.json：{"updated": ISO, "items": [{id, c, p, store, t, url}]}
"""
from __future__ import annotations

import json
import os
import re
import sys
import unicodedata
from datetime import datetime, timedelta, timezone

TW = timezone(timedelta(hours=8))
API = os.environ.get("THREADS_API", "https://graph.threads.com/v1.0/keyword_search")
QUERIES = ["好市多", "costco", "好市多 特價", "好市多 便宜", "costco 特價"]
KEEP_DAYS = 7

CODE_RE = re.compile(r"(?<![\d$.,/])(\d{6,7})(?![\d,.])")
PRICE_RE = re.compile(r"(?:NT\$|\$)\s*(\d{1,3}(?:,\d{3})+|\d{2,6})|(\d{1,3}(?:,\d{3})+|\d{2,6})\s*(?:元|塊)")
SALE_RE = re.compile(r"(?:特價|只要|剩|現在|折後|優惠價|售價|賣)\s*(?:NT\$|\$)?\s*(\d{1,3}(?:,\d{3})+|\d{2,6})")
STORE_RE = re.compile(r"(?:好市多|costco)\s*([\u4e00-\u9fff]{2,4}?)店")
NOT_STORE = {"商店", "門店", "本店", "分店", "全店", "賣店", "各店", "每店", "這店", "那店", "此店", "實體", "網路", "線上"}


def _num(s: str) -> int:
    return int(s.replace(",", ""))


def normalize_text(s: str) -> str:
    """全形轉半形（＄１２９９ → $1299），統一小寫英文。"""
    return unicodedata.normalize("NFKC", s or "").lower()


def parse_post(text: str) -> dict:
    """從貼文取出候選的商品編號、價格、分店。"""
    t = normalize_text(text)
    codes = list(dict.fromkeys(CODE_RE.findall(t)))
    sale = [_num(x) for x in SALE_RE.findall(t)]
    prices = [_num(a or b) for a, b in PRICE_RE.findall(t)]
    # 價格的數字不能被當成商品編號（例如 $129900 這種罕見寫法）
    price_strs = {str(p) for p in prices + sale}
    codes = [c for c in codes if c not in price_strs]
    store = None
    for m in STORE_RE.finditer(t):
        name = m.group(1)
        if name not in NOT_STORE and not any(w in name for w in NOT_STORE):
            store = name + "店"
            break
    return {"codes": codes, "sale": sale, "prices": prices, "store": store}


def pick_report(post: dict, products: dict) -> dict | None:
    """一篇貼文 → 一筆回報；不夠明確就回傳 None。"""
    info = parse_post(post.get("text", ""))
    known = [c for c in info["codes"] if c in products]
    if len(known) != 1:
        return None
    code = known[0]
    cands = info["sale"] or info["prices"]
    if not cands:
        return None
    price = info["sale"][-1] if info["sale"] else min(cands)
    base = products[code].get("base_price") or products[code].get("price")
    if base and not (base * 0.2 <= price <= base * 1.2):
        return None  # 跟官網價格差太多，多半是抓錯數字
    ts = post.get("timestamp") or ""
    return {"id": str(post.get("id")), "c": code, "p": price, "store": info["store"],
            "t": ts[:10], "url": post.get("permalink")}


def merge(old: list[dict], new: list[dict], today: str) -> list[dict]:
    """合併、依貼文 id 去重、刪掉超過 7 天的。新的在前。"""
    cutoff = (datetime.fromisoformat(today) - timedelta(days=KEEP_DAYS)).date().isoformat()
    seen, out = set(), []
    for r in sorted(new + old, key=lambda r: r.get("t") or "", reverse=True):
        if r["id"] in seen or not r.get("t") or r["t"] < cutoff or not r.get("url"):
            continue
        seen.add(r["id"])
        out.append(r)
    return out


def fetch_posts(token: str, queries=QUERIES) -> list[dict]:
    import requests
    posts = {}
    for q in queries:
        r = requests.get(API, params={"q": q, "search_type": "RECENT", "limit": 100,
                                      "fields": "id,text,permalink,timestamp,media_type",
                                      "access_token": token}, timeout=30)
        if r.status_code != 200:
            # 不印出 token；只印錯誤摘要
            print(f"搜尋「{q}」失敗：HTTP {r.status_code} {r.text[:200]}")
            continue
        for p in r.json().get("data", []):
            posts[p["id"]] = p
    return list(posts.values())


def main(out: str = "data/community.json") -> int:
    today = datetime.now(TW).date().isoformat()
    old = []
    if os.path.exists(out):
        with open(out, encoding="utf-8") as f:
            old = json.load(f).get("items", [])
    token = os.environ.get("THREADS_TOKEN", "").strip()
    new = []
    if not token:
        print("沒有 THREADS_TOKEN，略過搜尋（只清理過期的回報）")
    else:
        with open("data/products.json", encoding="utf-8") as f:
            products = json.load(f)
        posts = fetch_posts(token)
        new = [r for r in (pick_report(p, products) for p in posts) if r]
        print(f"Threads：取得 {len(posts)} 篇，收錄 {len(new)} 筆")
    items = merge(old, new, today)
    with open(out, "w", encoding="utf-8") as f:
        json.dump({"updated": datetime.now(TW).isoformat(timespec="seconds"), "items": items},
                  f, ensure_ascii=False, indent=1)
    print(f"網友回報：目前 {len(items)} 筆（{KEEP_DAYS} 天內）")
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
