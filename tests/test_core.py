"""核心邏輯測試：不連網，使用依 2026-11-26 實際官網資料欄位製作的範例。"""
import json
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import build_site  # noqa: E402
import history  # noqa: E402
import scraper  # noqa: E402

RAW = {
    "code": "157668",
    "name": "Oasis Super Pro 桌上型多溫氣泡開飲機 IF-3FIZZ01K",
    "englishName": "Oasis Super Pro Tabletop",
    "basePrice": {"currencyIso": "TWD", "value": 15699.0},
    "price": {"currencyIso": "TWD", "value": 12499.0},
    "discountPrice": {"currencyIso": "TWD", "value": 3200.0},
    "discountStartDate": "2026-11-22T16:00:00.000Z",
    "discountEndDate": "2026-11-29T15:59:59.999Z",
    "couponDiscount": {"discountValue": 3200.0},
    "hidePriceValue": False,
    "url": "/Oasis/p/157668",
    "images": [{"format": "results-webp", "url": "/medias/x.webp"}],
    "deliveryName": "黑色購物週",
    "purchasable": True,
}
NOW = datetime(2026, 11, 26, 6, 0, tzinfo=timezone.utc)


def test_normalize_price_fields():
    n = scraper.normalize(RAW)
    assert n["price"] == 12499.0
    assert n["base_price"] == 15699.0
    assert n["promo_amount"] == 3200.0  # discountPrice 是折扣金額
    assert n["base_price"] - n["promo_amount"] == n["price"]
    assert n["url"] == "https://www.costco.com.tw/Oasis/p/157668"
    assert n["image"] == "https://www.costco.com.tw/medias/x.webp"


def test_normalize_hidden_price_and_missing_code():
    assert scraper.normalize({**RAW, "hidePriceValue": True})["price"] is None
    assert scraper.normalize({"name": "x"}) is None
    n = scraper.normalize({**RAW, "url": None, "discountPrice": None, "couponDiscount": None})
    assert n["url"] == "https://www.costco.com.tw/p/157668"
    assert n["promo_amount"] is None


def test_history_update_new_change_and_unchanged():
    p = scraper.normalize(RAW)
    s1, rows = history.update({}, [p], "2026-11-24")
    assert rows == [("2026-11-24", "157668", 12499.0)]
    assert s1["157668"]["min_price"] == 12499.0 and s1["157668"]["prev_price"] is None
    s2, rows = history.update(s1, [p], "2026-11-25")
    assert rows == []  # 價格沒變不記錄
    cheaper = {**p, "price": 11999.0}
    s3, rows = history.update(s2, [cheaper], "2026-11-26")
    assert rows == [("2026-11-26", "157668", 11999.0)]
    r = s3["157668"]
    assert r["prev_price"] == 12499.0 and r["changed_on"] == "2026-11-26"
    assert r["min_price"] == 11999.0 and r["max_price"] == 12499.0
    assert s1["157668"]["price"] == 12499.0  # 原狀態未被修改


def test_compute_deals_promo_and_drop():
    p = scraper.normalize(RAW)
    state, _ = history.update({}, [p], "2026-11-26")
    deals = build_site.compute_deals(state, "2026-11-26", NOW)
    assert len(deals) == 1 and deals[0]["ap"] == 20.4 and deals[0]["d"] is None
    # 活動結束後不算官方特價
    later = datetime(2026, 11, 30, tzinfo=timezone.utc)
    assert build_site.compute_deals(state, "2026-11-26", later) == []
    # 本站偵測到的降價（無官方活動）
    nopromo = {**p, "promo_amount": None}
    s, _ = history.update({}, [nopromo], "2026-11-20")
    s, _ = history.update(s, [{**nopromo, "price": 10000.0}], "2026-11-24")
    s, _ = history.update(s, [{**nopromo, "price": 10000.0}], "2026-11-26")  # 今天仍在架上、價格不變
    d = build_site.compute_deals(s, "2026-11-26", NOW)
    assert d[0]["d"] == 20.0 and d[0]["low"] is True and d[0]["dc"] == "2026-11-24"
    # 超過 7 天的降價不列入
    s, _ = history.update(s, [{**nopromo, "price": 10000.0}], "2026-12-05")
    assert build_site.compute_deals(s, "2026-12-05", NOW) == []


def test_compute_deals_skips_missing_today():
    p = scraper.normalize(RAW)
    state, _ = history.update({}, [p], "2026-11-25")
    assert build_site.compute_deals(state, "2026-11-26", NOW) == []


def test_build_site_outputs_and_escaping(tmp_path):
    evil = {**RAW, "code": "999", "name": "</script><script>alert(1)</script>&好"}
    prods = [scraper.normalize(RAW), scraper.normalize(evil)]
    state, rows = history.update({}, prods, "2026-11-26")
    hist = {}
    for d, c, v in rows:
        hist.setdefault(c, []).append((d, v))
    out = tmp_path / "site"
    stats = build_site.build(state, hist, {"date_tw": "2026-11-26"}, str(out), now=NOW)
    assert stats == {"deals": 2, "store": 0, "products": 2, "listed": 2}
    index = (out / "index.html").read_text(encoding="utf-8")
    assert index.count("</script>") == 5  # 只有本站自己的五個 script（特價資料、分類、清單、追蹤、通知）
    assert "<script>alert(1)" not in index
    assert "非官方" in index
    prod = (out / "p" / "999.html").read_text(encoding="utf-8")
    assert "<script>alert" not in prod and "&lt;/script&gt;" in prod
    assert "<svg" in (out / "p" / "157668.html").read_text(encoding="utf-8")
    assert len(json.loads((out / "all.json").read_text(encoding="utf-8"))) == 2
    assert "157668.html" in (out / "sitemap.xml").read_text(encoding="utf-8")
    assert (out / ".nojekyll").exists() and (out / "style.css").exists()
    assert f"style.css?v={build_site.CSS_VER}" in index and "<style>" not in index


def test_svg_chart_single_point():
    svg = build_site.svg_chart([("2026-11-26", 100.0)], "2026-11-26")
    assert svg.startswith("<svg") and "$100" in svg
    # 第一天線段必須有長度（曾經發生只有一天資料時線條看不見）
    import re
    d = re.search(r"d='M([\d.]+),[\d.]+H([\d.]+)", svg)
    assert d and float(d.group(2)) - float(d.group(1)) > 100


def test_category_key_from_url():
    f = build_site.category_key
    assert f("https://www.costco.com.tw/Sports-Lifestyle/Camping-Outdoors/Coolers/Igloo/p/1872201") == "Sports-Lifestyle"
    assert f("https://www.costco.com.tw/Food-Dining/x/p/1") == "Food-Dining"
    assert f("https://www.costco.com.tw/Penfolds/p/1") == "other"  # 品牌頁等非主分類
    assert f("https://www.costco.com.tw/p/1") == "other"
    assert f(None) == "other"


def test_verdict_texts():
    p = scraper.normalize(RAW)
    state, _ = history.update({}, [p], "2026-11-26")
    say, pts = build_site.verdict(state["157668"], "2026-11-26", NOW)
    assert say == "線上特價中" and "$3,200" in pts[0] and "只有 1 天資料" in pts[-1]
    # 下架
    say, _ = build_site.verdict(state["157668"], "2026-11-27", NOW)
    assert "沒有列出" in say
    # 追蹤夠久、比最低價貴
    r = {**state["157668"], "promo_amount": None, "first_seen": "2026-10-01", "min_price": 11000.0, "max_price": 12499.0}
    say, pts = build_site.verdict(r, "2026-11-26", NOW)
    assert say == "線上是一般價格" and "貴 $1,499" in pts[-1]
    # 追蹤夠久、是最低價
    r = {**r, "min_price": 12499.0, "max_price": 13000.0}
    say, _ = build_site.verdict(r, "2026-11-26", NOW)
    assert say == "線上是本站記錄最低價"


def test_product_page_related_and_search_data(tmp_path):
    a = scraper.normalize(RAW)
    b = scraper.normalize({**RAW, "code": "2", "name": "同類商品", "url": "/Oasis/p/2"})
    c = scraper.normalize({**RAW, "code": "3", "name": "沒特價", "discountPrice": None, "couponDiscount": None})
    state, rows = history.update({}, [a, b, c], "2026-11-26")
    out = tmp_path / "site"
    build_site.build(state, {}, {"date_tw": "2026-11-26"}, str(out), now=NOW)
    page_a = (out / "p" / "157668.html").read_text(encoding="utf-8")
    assert "現在買划算嗎" in page_a and "到好市多官網購買" in page_a and "剩 4 天" in page_a
    allj = {d["c"]: d for d in json.loads((out / "all.json").read_text(encoding="utf-8"))}
    assert allj["157668"]["a"] == 3200.0 and allj["3"]["a"] is None and "k" in allj["3"]
    index = (out / "index.html").read_text(encoding="utf-8")
    assert "一次看完" in index and 'class="facts"' in index and 'class="seg"' in index
    assert allj["157668"]["im"] == "x.webp" or allj["157668"]["im"] == ""  # 測試圖片不在官網圖片路徑下
    page_img = (out / "p" / "157668.html").read_text(encoding="utf-8")
    assert 'class="ph"' in page_img


def test_index_ids_unique(tmp_path):
    """曾發生：分類按鈕區與分類資料用了同一個 id，導致清單完全顯示不出來。"""
    import re
    from collections import Counter
    state, _ = history.update({}, [scraper.normalize(RAW)], "2026-11-26")
    out = tmp_path / "site"
    build_site.build(state, {}, {"date_tw": "2026-11-26", "unique_count": 10083}, str(out), now=NOW)
    index = (out / "index.html").read_text(encoding="utf-8")
    ids = Counter(re.findall(r'\bid="([^"]+)"', index))
    assert [k for k, v in ids.items() if v > 1] == []
    # 程式裡用到的 id 都要存在
    js_ids = set(re.findall(r"getElementById\('([^']+)'\)", index)) | set(re.findall(r"\$\('#([\w-]+)'\)", index))
    js_ids -= {'recaptcha-js'}   # 程式動態建立的元素
    assert js_ids <= set(ids), js_ids - set(ids)
    assert "10,083 件" in index


def _store_item(**kw):
    base = {"codes": ["157668"], "name": "PDF 品名", "original": 4389, "discount": 900, "price": 3489,
            "channel": "store", "online_also": True, "start": "2026-11-30", "end": "2026-12-20", "weekday_only": False}
    base.update(kw)
    return base


def test_compute_store_deals_status_and_filters():
    state, _ = history.update({}, [scraper.normalize(RAW)], "2026-11-26")
    items = [
        _store_item(),                                                      # 即將開始
        _store_item(codes=["555"], start="2026-11-01", end="2026-11-22"),   # 已結束 → 不收
        _store_item(codes=["777"], channel="online"),                       # 線上限定 → 不在賣場清單
        _store_item(codes=["888"], start="2026-11-20", end="2026-11-28", weekday_only=True),  # 進行中
    ]
    out = {d["c"]: d for d in build_site.compute_store_deals(items, state, "2026-11-26")}
    assert set(out) == {"157668", "888"}
    a = out["157668"]
    assert a["st"] == "next" and a["n"] == RAW["name"] and a["pg"] is True and a["ap"] == 20.5
    assert a["e"] == "2026-12-20T15:59:59Z"  # 台灣時間 12/20 23:59:59
    b = out["888"]
    assert b["st"] == "now" and b["wk"] is True and b["pg"] is True and b["n"] == "PDF 品名"   # 官網沒賣的也有本站頁面


def test_build_with_store_deals(tmp_path):
    state, _ = history.update({}, [scraper.normalize(RAW)], "2026-11-26")
    out = tmp_path / "site"
    stats = build_site.build(state, {}, {"date_tw": "2026-11-26"}, str(out), now=NOW,
                             store_items=[_store_item(), _store_item(codes=["888"])])
    assert stats["store"] == 2
    index = (out / "index.html").read_text(encoding="utf-8")
    assert 'data-ch="s"' in index and "賣場特價（11/30 起）" in index
    page = (out / "p" / "157668.html").read_text(encoding="utf-8")
    assert "storebox" in page and "會員護照特價11/30 開始" in page and "$3,489" in page


def test_store_discount_corrected_by_online_same_period():
    """官網 11/30 檔期頁寫省 $860、PDF 印 $850：線上同檔期折扣上線後以線上金額校正。"""
    online = {**RAW, "discountPrice": {"value": 860.0}, "couponDiscount": None,
              "discountStartDate": "2026-11-29T16:00:00.000Z", "discountEndDate": "2026-12-20T15:59:59.999Z"}
    state, _ = history.update({}, [scraper.normalize(online)], "2026-11-30")
    item = _store_item(original=3999, discount=850, price=3149)
    d = build_site.compute_store_deals([item], state, "2026-11-30")[0]
    assert (d["a"], d["p"], d["fx"]) == (860.0, 3139.0, 850)
    # 檔期不同（例如黑色購物週的線上折扣）就不校正
    other = {**online, "discountStartDate": "2026-11-22T16:00:00.000Z", "discountEndDate": "2026-11-29T15:59:59.999Z"}
    state2, _ = history.update({}, [scraper.normalize(other)], "2026-11-26")
    d2 = build_site.compute_store_deals([item], state2, "2026-11-26")[0]
    assert (d2["a"], d2["p"], d2["fx"]) == (850, 3149, None)
    box = build_site.store_box(d)
    assert "PDF 印的折扣是 $850" in box


def test_pagination_replaces_load_more():
    """改成換頁：不再有「載入更多」；hidden 一定要能隱藏元素（曾因 display:block 蓋過 hidden 出錯）。"""
    assert "[hidden]{display:none!important}" in build_site.CSS
    js = build_site.INDEX_JS
    assert "#more" not in js and "shown" not in js
    assert "function pagerHTML" in js and "st.page = 1" in js



def test_image_key_roundtrip():
    url = "https://www.costco.com.tw/medias/sys_master/images/hfb/hc6/379631841509406.webp"
    assert build_site.img_key(url) == "hfb/hc6/379631841509406.webp"
    assert build_site.IMG_BASE + build_site.img_key(url) == url
    assert build_site.img_key(None) == "" and build_site.img_key("https://elsewhere/x.png") == ""


def test_notify_form_and_deals_json(tmp_path):
    state, _ = history.update({}, [scraper.normalize(RAW)], "2026-11-26")
    out = tmp_path / "site"
    build_site.build(state, {}, {"date_tw": "2026-11-26"}, str(out), now=NOW,
                     store_items=[_store_item(start="2026-11-20", end="2026-12-20")])
    page = (out / "p" / "157668.html").read_text(encoding="utf-8")
    assert 'class="notify-form"' in page and 'data-code="157668"' in page and "下次特價或再降價時通知我" in page
    deals = json.loads((out / "deals.json").read_text(encoding="utf-8"))
    chans = sorted(d["ch"] for d in deals["157668"])
    assert chans == ["o", "s"]  # 同一件商品賣場＋線上都有特價
    online = next(d for d in deals["157668"] if d["ch"] == "o")
    assert online["end"] == "2026-11-29" and online["b"] == 15699.0 and online["p"] == 12499.0
    store = next(d for d in deals["157668"] if d["ch"] == "s")
    assert (store["p"], store["b"], store["end"], store["st"]) == (3489, 4389, "2026-12-20", "now")
    priv = (out / "privacy.html").read_text(encoding="utf-8")
    assert "取消訂閱" in priv and "隱私權與通知說明" in (out / "index.html").read_text(encoding="utf-8")


def test_notify_email_regex_not_double_escaped():
    """網頁上的 email 檢查：反斜線若被重複跳脫，正常 email 會全部被擋掉。"""
    assert r"/^[^\s@]+@[^\s@]+\.[A-Za-z]{2,}$/" in build_site.NOTIFY_JS


def test_lookup_json_for_tracking(tmp_path):
    state, _ = history.update({}, [scraper.normalize(RAW)], "2026-11-26")
    out = tmp_path / "site"
    build_site.build(state, {}, {"date_tw": "2026-11-26"}, str(out), now=NOW,
                     store_items=[_store_item(codes=["777"], start="2026-11-20", end="2026-12-20")])
    lk = json.loads((out / "lookup.json").read_text(encoding="utf-8"))
    name, img, price, note = lk["157668"]
    assert name == RAW["name"] and price == 12499.0 and "線上特價中" in note
    assert lk["777"][0] == "PDF 品名" and lk["777"][2] is None and "賣場特價中 $3,489" in lk["777"][3]  # 只在賣場的商品
    index = (out / "index.html").read_text(encoding="utf-8")
    assert 'id="track"' in index and 'id="notify-tpl"' in index and "__CODE__" in index


def test_aeo_summary_jsonld_sitemap_robots(tmp_path):
    state, _ = history.update({}, [scraper.normalize(RAW)], "2026-11-26")
    out = tmp_path / "site"
    build_site.build(state, {}, {"date_tw": "2026-11-26"}, str(out), now=NOW,
                     store_items=[_store_item(start="2026-11-30", end="2026-12-20")])
    page = (out / "p" / "157668.html").read_text(encoding="utf-8")
    import re
    s = re.search(r'<p class="summary">(.*?)</p>', page).group(1)
    assert s.startswith("截至 2026/11/26，好市多「") and "賣場售價 $3,489（會員護照特價，11/30 起至 12/20）" in s
    assert "線上售價 $12,499（特價至 11/29）" in s
    ld = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', page, re.S).group(1))
    prod = ld["@graph"][1]
    assert prod["sku"] == "157668" and len(prod["offers"]) == 2
    assert {o["price"] for o in prod["offers"]} == {12499, 3489}
    assert ld["@graph"][0]["dateModified"] == "2026-11-26"
    assert "<lastmod>2026-11-26</lastmod>" in (out / "sitemap.xml").read_text(encoding="utf-8")
    robots = (out / "robots.txt").read_text(encoding="utf-8")
    assert "User-agent: GPTBot\nAllow: /" in robots and "User-agent: ClaudeBot\nAllow: /" in robots


def test_privacy_notice_has_required_items_and_consent(tmp_path):
    """個資法第 8 條應告知事項：蒐集者、目的、類別、期間／地區／對象／方式、權利、不提供的影響。"""
    state, _ = history.update({}, [scraper.normalize(RAW)], "2026-11-26")
    out = tmp_path / "site"
    build_site.build(state, {}, {"date_tw": "2026-11-26"}, str(out), now=NOW)
    priv = (out / "privacy.html").read_text(encoding="utf-8")
    for h in ["一、誰蒐集你的資料", "二、蒐集的目的", "三、蒐集哪些資料", "四、使用的期間、地區、對象與方式",
              "五、你的權利與行使方式", "六、不提供資料的影響"]:
        assert h in priv, h
    assert "立即刪除" in priv and "7 天" in priv and "台灣以外" in priv
    page = (out / "p" / "157668.html").read_text(encoding="utf-8")
    assert 'class="consent"' in page and 'href="../privacy.html"' in page
    index = (out / "index.html").read_text(encoding="utf-8")
    assert 'href="privacy.html">隱私權與通知說明</a>處理你的 email' in index  # 首頁追蹤表單（樣板）


def test_ga_and_search_console_only_when_configured(tmp_path, monkeypatch):
    state, _ = history.update({}, [scraper.normalize(RAW)], "2026-11-26")
    out = tmp_path / "a"
    build_site.build(state, {}, {"date_tw": "2026-11-26"}, str(out), now=NOW)
    page = (out / "index.html").read_text(encoding="utf-8")
    assert "googletagmanager" not in page and "google-site-verification" not in page
    assert "不使用追蹤 Cookie" in (out / "privacy.html").read_text(encoding="utf-8")
    assert not (out / "CNAME").exists()  # 預設網址是 github.io，不寫 CNAME
    def setcfg(name, value):   # 設定值被拆到多個模組使用，每個模組都要換
        for m in list(sys.modules.values()):
            if getattr(m, "__file__", "") and "/src/" in m.__file__ and hasattr(m, name):
                monkeypatch.setattr(m, name, value)
    setcfg("GA_ID", "G-TEST123")
    setcfg("GSC_VERIFY", "abc")
    setcfg("SITE_BASE", "https://example.tw")
    out = tmp_path / "b"
    build_site.build(state, {}, {"date_tw": "2026-11-26"}, str(out), now=NOW)
    page = (out / "p" / "157668.html").read_text(encoding="utf-8")
    assert "gtag/js?id=G-TEST123" in page and 'name="google-site-verification" content="abc"' in page
    priv = (out / "privacy.html").read_text(encoding="utf-8")
    assert "網站流量統計" in priv and "gaoptout" in priv and "不使用追蹤 Cookie" not in priv
    assert (out / "CNAME").read_text() == "example.tw\n"
    assert "https://example.tw/p/157668.html" in (out / "sitemap.xml").read_text(encoding="utf-8")
    setcfg("GA_ID", "G-1');alert(1)//")  # 格式不對就不輸出
    assert "googletagmanager" not in build_site.head_extras()


def test_store_history_box(tmp_path):
    csvp = tmp_path / "h.csv"
    csvp.write_text(
        "first_seen,codes,name,channel,online_also,original,discount,price,start,end,weekday_only,source\n"
        "2026-11-30,157668 157669,x,store,,3989,500,3489,2026-11-30,2026-12-20,,s\n"
        "2026-11-30,157668,x,store,,3989,300,3689,2026-10-26,2026-11-20,1,s\n"
        "2026-11-30,157668,x,store,,3989,300,3689,2026-10-26,2026-11-20,1,s\n", encoding="utf-8")
    h = build_site.load_store_history(str(csvp))
    assert [r["p"] for r in h["157668"]] == [3489, 3689] and "157669" in h
    state, _ = history.update({}, [scraper.normalize(RAW)], "2026-11-26")
    out = tmp_path / "site"
    build_site.build(state, {}, {"date_tw": "2026-11-26"}, str(out), now=NOW, store_hist=h)
    page = (out / "p" / "157668.html").read_text(encoding="utf-8")
    assert "會員護照特價紀錄" in page and "class='seg'" in page and "2026/11/30–12/20（即將開始）" in page and "2026/10/26–11/20" in page
    assert "平日限定" in page and "資料來源：好市多會員護照" in page and "資料來源：好市多官網（線上購物）" in page
    out2 = tmp_path / "s2"
    build_site.build(state, {}, {"date_tw": "2026-11-26"}, str(out2), now=NOW)
    assert "還沒上過會員護照的賣場特價" in (out2 / "p" / "157668.html").read_text(encoding="utf-8")


def test_store_history_uses_corrected_amount(tmp_path):
    """同一期在紀錄裡也要用校正後的金額，避免同一頁出現兩個價格。"""
    item = _store_item(start="2026-11-26", end="2026-12-20")
    state, _ = history.update({}, [scraper.normalize(RAW)], "2026-11-26")
    deal = build_site.compute_store_deals([item], state, "2026-11-26")[0]
    hist = {"157668": [{"sd": "2026-11-26", "ed": "2026-12-20", "p": deal["p"] + 10, "a": deal["a"] - 10,
                        "b": deal["b"], "ch": "store", "wk": False}]}
    out = tmp_path / "site"
    build_site.build(state, {}, {"date_tw": "2026-11-26"}, str(out), now=NOW, store_items=[item], store_hist=hist)
    page = (out / "p" / "157668.html").read_text(encoding="utf-8")
    box = page.split("會員護照特價紀錄")[1]
    assert build_site.money(deal["p"]) in box and build_site.money(deal["p"] + 10) not in box


def test_brand_mark_class_not_reused():
    """標誌的 Buy 不能用到既有的 .buy（官網購買按鈕）樣式。"""
    mark = build_site.brand_mark()
    assert "class='buy'" not in mark and "waitbuy" in mark and "class='dot'" in mark


def test_notify_help_page(tmp_path):
    state, _ = history.update({}, [scraper.normalize(RAW)], "2026-11-26")
    out = tmp_path / "site"
    build_site.build(state, {}, {"date_tw": "2026-11-26"}, str(out), now=NOW)
    page = (out / "notify.html").read_text(encoding="utf-8")
    for s in ["訂閱步驟", "確認訂閱", "垃圾郵件", "會收到什麼信", "一天最多一封", 'id="manage"', "manage-form", "取消訂閱"]:
        assert s in page, s
    assert page.count("<script>") == 1 and "a: 'manage'" in page
    idx = (out / "index.html").read_text(encoding="utf-8")
    assert 'href="notify.html#manage"' in idx and "沒收到確認信怎麼辦" in idx
    assert "notify.html" in (out / "sitemap.xml").read_text(encoding="utf-8")
    assert "notify.html#manage" in (out / "privacy.html").read_text(encoding="utf-8")


def test_community_reports(tmp_path):
    state, _ = history.update({}, [scraper.normalize(RAW)], "2026-11-26")
    base = state["157668"].get("base_price") or state["157668"]["price"]
    p = round(base * 0.8)
    reps = [{"c": "157668", "n": "", "o": base, "a": base - p, "p": p, "e": "2026-12-06", "s": ["內湖店", "<b>"], "k": 2, "t": "2026-11-25", "cam": True},
            {"c": "157668", "p": 1, "e": "2026-12-06", "k": 1, "t": "2026-11-25"},                 # 價格離譜：不顯示
            {"c": "157668", "p": p, "e": "2026-11-20", "k": 1, "t": "2026-11-19"},                 # 已過期：不顯示
            {"c": "164647", "n": "DYSON AIR PURIFIER", "o": 10999, "a": 1700, "p": 9299, "e": "2026-12-06", "s": [], "k": 1, "t": "2026-11-25"}]
    out = tmp_path / "site"
    build_site.build(state, {}, {"date_tw": "2026-11-26"}, str(out), now=NOW, community=reps)
    page = (out / "p" / "157668.html").read_text(encoding="utf-8")
    box = page.split("網友實價登錄（僅供參考）")[1].split("</div>")[0]
    assert build_site.money(p) in box and "至 12/06" in box and "內湖店" in box and "2 人" in box and "進行中" in box
    assert "<b>、" not in box and "&lt;b&gt;" in box and "$1<" not in box and "11/20" not in box
    assert "以賣場現場為準" in page
    idx = (out / "index.html").read_text(encoding="utf-8")
    data = json.loads(idx.split('id="deal-data">')[1].split("</script>")[0])
    users = [d for d in data if d["ch"] == "u"]
    assert {d["c"] for d in users} == {"157668", "164647"}
    assert next(d for d in users if d["c"] == "157668")["pg"] is True
    assert next(d for d in users if d["c"] == "164647")["pg"] is False and "DYSON" in idx
    assert 'data-ch="u"' in idx and "網友登錄<small>2</small>" in idx and "userCard" in idx
    out2 = tmp_path / "s2"
    build_site.build(state, {}, {"date_tw": "2026-11-26"}, str(out2), now=NOW)
    p2 = (out2 / "p" / "157668.html").read_text(encoding="utf-8")
    assert "網友實價登錄（僅供參考）" in p2 and "還沒有人登錄這件" in p2   # 沒資料也顯示
    assert "網友登錄<small>0</small>" in (out2 / "index.html").read_text(encoding="utf-8")


def test_scan_page(tmp_path):
    state, _ = history.update({}, [scraper.normalize(RAW)], "2026-11-26")
    out = tmp_path / "site"
    build_site.build(state, {}, {"date_tw": "2026-11-26"}, str(out), now=NOW)
    page = (out / "scan.html").read_text(encoding="utf-8")
    for x in ["好市多賣場實價登錄", "登錄這個價格", "btn-cam", 'type="file"', "parseTag", "tesseract.js@7.0.0", "a: 'report'", "不會上傳", "僅供參考"]:
        assert x in page, x
    assert 'href="scan.html"' in (out / "index.html").read_text(encoding="utf-8")
    assert "scan.html" in (out / "sitemap.xml").read_text(encoding="utf-8")
    assert "賣場實價登錄" in (out / "privacy.html").read_text(encoding="utf-8")


def test_load_reports_failure_is_ignored(monkeypatch):
    assert build_site.load_reports(None) == []
    assert build_site.load_reports("http://127.0.0.1:9/none") == []


def test_community_history_merge_and_page(tmp_path):
    import community_history as ch
    reps = [{"c": "157668", "p": 799, "o": 999, "e": "2026-11-20", "s": ["中和店"], "k": 1, "t": "2026-11-15"}]
    rows, added = ch.merge([], reps, "2026-11-15")
    assert added == 1
    reps[0].update(k=3, s=["中和店", "內湖店"])
    rows, added = ch.merge(rows, reps, "2026-11-16")
    assert added == 0 and rows[0]["count"] == "3" and rows[0]["last_seen"] == "2026-11-16"
    path = tmp_path / "c.csv"
    ch.save(str(path), rows)
    hist = build_site.load_community_history(str(path))
    assert hist["157668"][0]["a"] == 200
    box = build_site.community_box([], hist["157668"], "2026-11-26")
    assert "$799" in box and "3 人" in box and "已結束" in box and "省 $200" in box
    assert "$799" not in build_site.store_history_box(hist["157668"], "2026-11-26")   # 官方紀錄不混入


def test_build_ref():
    state = {"157668": {"price": 999, "base_price": 999}}
    store_hist = {"157668": [{"ch": "store", "p": 749.0, "ed": "2026-11-20", "sd": "2026-11-01"},
                             {"ch": "store", "p": 699.0, "ed": "2026-12-20", "sd": "2026-12-01"}]}
    comm_hist = {"157668": [{"p": 799.0, "ed": "2026-11-10", "k": 2, "st": ["中和店"]},
                            {"p": 9.0, "ed": "2026-11-11", "k": 1, "st": []}]}   # 不合理的價格略過
    active = [{"c": "157668", "p": 779, "e": "2026-12-10", "k": 1, "s": ["內湖店"]}]
    ref = build_site.build_ref(state, store_hist, active, comm_hist, "2026-12-01")
    assert ref["157668"]["m"] == [749, "2026-11-20"]          # 只看已結束的會員護照期別
    assert ref["157668"]["u"] == [[779, "2026-12-10", 1, "內湖店", 1], [799, "2026-11-10", 2, "中和店", 0]]


def test_hidden_and_flag(tmp_path):
    hidden = [("157668", 799, "2026-12-06"), ("164647", None, None)]
    assert build_site.is_hidden("157668", 799, "2026-12-06", hidden)
    assert not build_site.is_hidden("157668", 779, "2026-12-06", hidden)
    assert build_site.is_hidden("164647", 1, "2030-01-01", hidden)          # 只填編號＝這件全部隱藏
    # 自動過濾：原價比特價低、或原價跟官網差太多
    r = {"base_price": 1000, "price": 1000}
    assert not build_site.plausible_report({"p": 800, "o": 700}, r)
    assert not build_site.plausible_report({"p": 800, "o": 3000}, r)
    assert build_site.plausible_report({"p": 800, "o": 1000}, r)
    state, _ = history.update({}, [scraper.normalize(RAW)], "2026-11-26")
    base = state["157668"].get("base_price") or state["157668"]["price"]
    p1, p2 = round(base * 0.8), round(base * 0.85)
    reps = [{"c": "157668", "o": base, "p": p1, "e": "2026-12-06", "k": 1, "t": "2026-11-25"},
            {"c": "157668", "o": base, "p": p2, "e": "2026-12-07", "k": 1, "t": "2026-11-25"}]
    out = tmp_path / "site"
    build_site.build(state, {}, {"date_tw": "2026-11-26"}, str(out), now=NOW, community=reps,
                     hidden=[("157668", p1, "2026-12-06")])
    page = (out / "p" / "157668.html").read_text(encoding="utf-8")
    box = page.split("網友實價登錄（僅供參考）")[1].split("</table>")[0]
    assert build_site.money(p2) in box and build_site.money(p1) not in box
    assert f"data-k='{p2}|2026-12-07'" in page and "a: 'flag'" in page and "data-code='157668'" in page


def test_store_compare():
    rows = [{"ch": "store", "p": 579.0, "sd": "2026-11-30", "ed": "2026-12-20"},
            {"ch": "store", "p": 599.0, "sd": "2026-09-01", "ed": "2026-09-20"},
            {"ch": "store", "p": 549.0, "sd": "2026-06-01", "ed": "2026-06-20"}]
    t = build_site.store_compare(rows, "2026-12-08")
    assert "這期 $579" in t and "比上一期（09/01）便宜 $20" in t and "最低是 06/01 那期的 $549" in t and "共 3 期" in t
    assert build_site.store_compare(rows[:1], "2026-12-08") == ""
    assert "本站記錄以來最低" in build_site.store_compare(rows[:2], "2026-12-08")


def test_feedback_page(tmp_path, monkeypatch):
    import page_info
    monkeypatch.setattr(page_info, "RECAPTCHA_SITE_KEY", "")   # 先測沒設定金鑰的情況
    state, _ = history.update({}, [scraper.normalize(RAW)], "2026-11-26")
    out = tmp_path / "site"
    build_site.build(state, {}, {"date_tw": "2026-11-26"}, str(out), now=NOW)
    fb = (out / "feedback.html").read_text(encoding="utf-8")
    assert "意見回饋" in fb and 'name="website"' in fb and "a: 'feedback'" in fb and "recaptcha/api.js" not in fb
    assert 'href="feedback.html"' in (out / "index.html").read_text(encoding="utf-8")       # 頁尾連結
    assert "feedback.html?type=資料錯誤" in (out / "scan.html").read_text(encoding="utf-8")    # 實價登錄頁
    assert 'id="feedback"' in (out / "privacy.html").read_text(encoding="utf-8")
    monkeypatch.setattr(page_info, "RECAPTCHA_SITE_KEY", "site-key-123")
    html_ = page_info.feedback_body()
    assert "recaptcha/api.js?render=site-key-123" in html_ and 'data-key="site-key-123"' in html_ and "policies.google.com" in html_


def test_store_only_product_page(tmp_path):
    state, _ = history.update({}, [scraper.normalize(RAW)], "2026-11-26")
    items = [{"codes": ["160514"], "name": "EVODIA 艾弗迪 紅酒", "original": 569, "discount": 114, "price": 455,
              "channel": "store", "online_also": False, "start": "2026-11-20", "end": "2026-12-18", "weekday_only": True}]
    out = tmp_path / "site"
    build_site.build(state, {}, {"date_tw": "2026-11-26"}, str(out), now=NOW, store_items=items)
    page = (out / "p" / "160514.html").read_text(encoding="utf-8")
    assert "EVODIA 艾弗迪 紅酒" in page and "官網沒有販售，只在賣場" in page and "$455" in page
    assert "到好市多官網購買" not in page and "notify-form" in page and "可能已下架" not in page
    assert "p/160514.html" in (out / "sitemap.xml").read_text(encoding="utf-8")
