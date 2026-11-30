import csv, json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import store_history as sh

ITEM = {"codes": ["162416"], "name": "咖啡機", "original": 3989, "discount": 850, "price": 3139,
        "channel": "store", "online_also": True, "start": "2026-11-26", "end": "2026-12-20",
        "weekday_only": False, "page": 3, "source": "https://x/pdf"}


def test_merge_dedup_and_keep_old(tmp_path):
    src, out = tmp_path / "s.json", tmp_path / "h.csv"
    src.write_text(json.dumps({"items": [ITEM, dict(ITEM)]}), encoding="utf-8")
    sh.main(str(src), str(out)); sh.main(str(src), str(out))
    rows = list(csv.DictReader(open(out, encoding="utf-8")))
    assert len(rows) == 1 and rows[0]["codes"] == "162416" and rows[0]["price"] == "3139"
    # 新一期公布：舊的不刪，新的追加
    nxt = dict(ITEM, start="2027-01-05", end="2027-01-25", price=3289, discount=700)
    src.write_text(json.dumps({"items": [nxt]}), encoding="utf-8")
    sh.main(str(src), str(out))
    rows = list(csv.DictReader(open(out, encoding="utf-8")))
    assert [r["price"] for r in rows] == ["3139", "3289"]


def test_skip_incomplete():
    assert sh.merge([], [dict(ITEM, codes=[]), dict(ITEM, price=None)], "2026-11-30") == []
