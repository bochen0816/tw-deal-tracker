"""特價資料：線上特價、會員護照特價、統計數字、價格紀錄讀取、給通知用的資料。"""
from __future__ import annotations

import csv
import os
from collections import defaultdict
from datetime import datetime, timezone

from site_config import RECENT_DAYS, TW, category_key, fmt_end, img_key, money, parse_utc, store_photo, en_name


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
            "low": is_low, "g": r.get("group") or "", "k": category_key(r.get("url")), "ch": "o", "im": img_key(r.get("image")), "en": en_name(r.get("url"), r.get("name")),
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
            "oa": bool(it.get("online_also")), "k": category_key(r.get("url")), "pg": True,   # 官網沒賣的也有本站頁面
            "im": img_key(r.get("image")) if r else store_photo(code), "so": not r,
            "en": en_name(r.get("url"), r.get("name")) if r else "",   # so＝只在賣場賣、官網沒有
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
