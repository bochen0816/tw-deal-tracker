"""賣場特價紀錄：把每一期會員護照的特價累積保存，不會因新一期公布而消失。

- 讀 data/store_deals.json（mvm.py 產生，只有目前 PDF 的內容）
- 追加到 data/store_history.csv；同一檔特價（商品編號＋期間＋售價＋通路）只記一次
- 只追加、不刪除，舊的期別永久保留
"""
from __future__ import annotations

import csv
import json
import os
import sys
from datetime import datetime, timedelta, timezone

TW = timezone(timedelta(hours=8))
FIELDS = ["first_seen", "codes", "name", "channel", "online_also", "original", "discount", "price",
          "start", "end", "weekday_only", "source"]


def row_key(r: dict) -> tuple:
    codes = r["codes"] if isinstance(r["codes"], str) else " ".join(r["codes"])
    return (codes, str(r.get("start") or ""), str(r.get("end") or ""), str(r.get("price")), r.get("channel") or "")


def load_rows(path: str) -> list[dict]:
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def merge(existing: list[dict], items: list[dict], today: str) -> list[dict]:
    """回傳要新增的列（不重複）。"""
    seen = {row_key(r) for r in existing}
    new = []
    for it in items:
        if not it.get("codes") or it.get("price") is None:
            continue
        k = row_key(it)
        if k in seen:
            continue
        seen.add(k)
        new.append({
            "first_seen": today, "codes": " ".join(it["codes"]), "name": it.get("name", ""),
            "channel": it.get("channel", ""), "online_also": "1" if it.get("online_also") else "",
            "original": it.get("original", ""), "discount": it.get("discount", ""), "price": it["price"],
            "start": it.get("start") or "", "end": it.get("end") or "",
            "weekday_only": "1" if it.get("weekday_only") else "", "source": it.get("source", ""),
        })
    return new


def main(src: str = "data/store_deals.json", out: str = "data/store_history.csv") -> int:
    if not os.path.exists(src):
        print("沒有 store_deals.json，略過")
        return 0
    with open(src, encoding="utf-8") as f:
        items = json.load(f).get("items", [])
    existing = load_rows(out)
    new = merge(existing, items, datetime.now(TW).strftime("%Y-%m-%d"))
    write_header = not os.path.exists(out)
    with open(out, "a", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if write_header:
            w.writeheader()
        w.writerows(new)
    print(f"賣場特價紀錄：新增 {len(new)} 筆，累計 {len(existing) + len(new)} 筆")
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
