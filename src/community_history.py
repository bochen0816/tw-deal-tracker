"""網友分享的賣場特價紀錄：把每天讀到的分享累積保存，到期後後台刪除也不會消失。

- 從通知後台讀目前有效的分享（與網站產生時相同的資料）
- 追加或更新 data/community_history.csv；同一筆（商品編號＋特價＋到期日）只記一列，
  人數與分店取最新的值
- 只追加、不刪除。商品頁「賣場特價紀錄」會把過期的分享列成「網友分享」，供之後比價參考
- 讀不到後台就什麼都不做，不影響其他更新
"""
from __future__ import annotations

import csv
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_site import SUBSCRIBE_URL, load_reports  # noqa: E402

TW = timezone(timedelta(hours=8))
FIELDS = ["first_seen", "last_seen", "code", "name", "original", "price", "end", "stores", "count"]


def load_rows(path: str) -> list[dict]:
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def key(code, price, end) -> tuple:
    return (str(code), str(int(float(price))), str(end))


def merge(rows: list[dict], reports: list[dict], today: str) -> tuple[list[dict], int]:
    """把分享併進紀錄，回傳（新的紀錄, 新增幾筆）。"""
    idx = {key(r["code"], r["price"], r["end"]): r for r in rows}
    added = 0
    for rep in reports:
        k = key(rep["c"], rep["p"], rep["e"])
        stores = " ".join(str(s).replace(" ", "") for s in (rep.get("s") or []))
        cnt = int(rep.get("k") or 1)
        if k in idx:
            r = idx[k]
            r["last_seen"] = today
            if cnt >= int(r.get("count") or 1):
                r["count"], r["stores"] = str(cnt), stores or r.get("stores", "")
            continue
        r = {"first_seen": str(rep.get("t") or today)[:10], "last_seen": today, "code": str(rep["c"]),
             "name": str(rep.get("n") or ""), "original": str(int(rep["o"])) if rep.get("o") else "",
             "price": str(int(rep["p"])), "end": rep["e"], "stores": stores, "count": str(cnt)}
        rows.append(r)
        idx[k] = r
        added += 1
    rows.sort(key=lambda r: (r["end"], r["code"]))
    return rows, added


def save(path: str, rows: list[dict]) -> None:
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows({k: r.get(k, "") for k in FIELDS} for r in rows)


def main(path: str = "data/community_history.csv") -> int:
    reports = load_reports(os.environ.get("REPORTS_URL") or SUBSCRIBE_URL)
    if not reports:
        print("沒有讀到網友分享，紀錄不變")
        return 0
    today = datetime.now(TW).strftime("%Y-%m-%d")
    rows, added = merge(load_rows(path), reports, today)
    save(path, rows)
    print(f"網友分享紀錄：新增 {added} 筆，共 {len(rows)} 筆")
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
