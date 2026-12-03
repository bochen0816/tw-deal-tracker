import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import threads as th

PRODUCTS = {"162416": {"base_price": 3989, "price": 3239}, "145327": {"base_price": 2289, "price": 1869}}


def post(text, i="1", ts="2026-12-03T10:00:00+0000"):
    return {"id": i, "text": text, "permalink": f"https://www.threads.com/@x/post/{i}", "timestamp": ts}


def test_parse_full_width_and_sale_keyword():
    r = th.pick_report(post("好市多內湖店 飛利浦咖啡機 １６２４１６ 原價３９８９ 特價＄２９９９ 衝了"), PRODUCTS)
    assert r == {"id": "1", "c": "162416", "p": 2999, "store": "內湖店", "t": "2026-12-03",
                 "url": "https://www.threads.com/@x/post/1"}


def test_store_three_chars_and_price_with_unit():
    r = th.pick_report(post("今天costco北台中店 145327 炒鍋 只要1,699元"), PRODUCTS)
    assert r["store"] == "北台中店" and r["p"] == 1699


def test_rejects_ambiguous_or_unknown():
    assert th.pick_report(post("好市多 這個很好吃 $299"), PRODUCTS) is None              # 沒有編號
    assert th.pick_report(post("162416 和 145327 都特價 $1999"), PRODUCTS) is None      # 兩個編號
    assert th.pick_report(post("999999 特價 $199"), PRODUCTS) is None                   # 不在商品清單
    assert th.pick_report(post("162416 好用推推"), PRODUCTS) is None                     # 沒有價格
    assert th.pick_report(post("162416 特價 $99"), PRODUCTS) is None                     # 價格離譜
    assert th.pick_report(post("162416 特價 $2999 在本店看到"), PRODUCTS)["store"] is None  # 沒有「好市多」不猜分店


def test_merge_dedup_and_expire():
    old = [{"id": "a", "c": "1", "p": 1, "t": "2026-11-20", "url": "u"},
           {"id": "b", "c": "1", "p": 1, "t": "2026-12-01", "url": "u"}]
    new = [{"id": "b", "c": "1", "p": 2, "t": "2026-12-01", "url": "u"},
           {"id": "c", "c": "1", "p": 3, "t": "2026-12-03", "url": "u"}]
    out = th.merge(old, new, "2026-12-03")
    assert [r["id"] for r in out] == ["c", "b"] and out[1]["p"] == 2


def test_main_without_token_only_prunes(tmp_path, monkeypatch):
    monkeypatch.delenv("THREADS_TOKEN", raising=False)
    out = tmp_path / "c.json"
    out.write_text(json.dumps({"items": [{"id": "a", "c": "1", "p": 1, "t": "2020-01-01", "url": "u"}]}), encoding="utf-8")
    assert th.main(str(out)) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["items"] == []
