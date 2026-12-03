"""探測：PTT 量販店板（hypermall）最近的好市多文章，能取出多少「價格／商品編號／分店」。

只印統計數字，不印文章內容。
PTT robots.txt 對一般程式（User-agent: *）為 Allow，Content-Signal: search=yes, ai-train=no。
本程式用明確的 User-Agent、每次請求間隔 1.5 秒，只讀列表頁與好市多相關文章。
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
from collections import Counter

import requests

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import threads as th  # 沿用同一套解析規則（商品編號、價格、分店）

BASE = "https://www.ptt.cc"
BOARD = "hypermall"
UA = "waitbuy-bot/0.1 (+https://bochen0816.github.io/tw-deal-tracker/)"
PAGES = int(os.environ.get("PROBE_PAGES", "15"))
COSTCO = re.compile(r"好市多|好事多|costco|コストコ", re.I)

s = requests.Session()
s.headers["User-Agent"] = UA
s.cookies.set("over18", "1", domain="www.ptt.cc")


def get(url):
    time.sleep(1.5)
    r = s.get(url, timeout=20)
    return r.status_code, r.text


def main():
    with open("data/products.json", encoding="utf-8") as f:
        products = json.load(f)
    code, html = get(f"{BASE}/bbs/{BOARD}/index.html")
    print("列表頁 HTTP", code, "長度", len(html))
    if code != 200:
        return 0
    m = re.search(r'href="/bbs/%s/index(\d+)\.html">&lsaquo; 上頁' % BOARD, html)
    last = int(m.group(1)) + 1 if m else None
    pages = [html] + [get(f"{BASE}/bbs/{BOARD}/index{n}.html")[1] for n in range(last - 1, last - PAGES, -1)] if last else [html]
    arts = []
    for p in pages:
        for href, title in re.findall(r'<div class="title">\s*<a href="(/bbs/%s/M\.[^"]+\.html)">([^<]+)</a>' % BOARD, p):
            arts.append((href, title))
    dates = re.findall(r'<div class="date">\s*([\d/]+)</div>', "".join(pages))
    costco = [(h, t) for h, t in arts if COSTCO.search(t)]
    kinds = Counter((re.match(r"\[([^\]]+)\]", t) or [None, "無分類"])[1] for _, t in costco)
    print(f"讀了 {len(pages)} 頁列表、{len(arts)} 篇文章，日期範圍約 {dates[-1] if dates else '?'} ~ {dates[0] if dates else '?'}")
    print(f"標題提到好市多：{len(costco)} 篇；分類：{dict(kinds)}")
    stat = Counter()
    for href, _ in costco[:60]:
        c, body = get(BASE + href)
        if c != 200:
            stat["讀取失敗"] += 1
            continue
        main_text = body.split('<span class="f2">※ 發信站')[0]
        main_text = re.sub(r"<[^>]+>", " ", main_text)
        info = th.parse_post(main_text)
        known = [x for x in info["codes"] if x in products]
        stat["已讀"] += 1
        stat["有價格"] += bool(info["sale"] or info["prices"])
        stat["有商品編號(任何)"] += bool(info["codes"])
        stat["有已知商品編號"] += bool(known)
        stat["有分店"] += bool(info["store"])
        rep = th.pick_report({"id": href, "text": main_text, "permalink": BASE + href, "timestamp": ""}, products)
        stat["符合收錄規則"] += bool(rep)
    print("內文統計（最多 60 篇）：", dict(stat))
    return 0


if __name__ == "__main__":
    sys.exit(main())
