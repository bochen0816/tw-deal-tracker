import mvm


def test_find_photo_union_of_images_in_cell():
    box = [4, 600, 180, 750]          # ITEM 行以下、價格欄左邊
    imgs = [(9, 632, 97, 719, "a"), (47, 632, 134, 719, "b"),   # 同一格的兩張圖：合併
            (200, 632, 280, 719, "x"),                          # 隔壁欄
            (10, 300, 90, 380, "y"),                            # 上面那格
            (20, 700, 25, 705, "dot")]                          # 太小（圖示）
    (u, hits) = mvm.find_photo(imgs, box)
    assert u == (9, 632, 134, 719)
    assert {h[4] for h in hits} == {"a", "b"}


def test_find_photo_none():
    assert mvm.find_photo([(200, 632, 280, 719, "x")], [4, 600, 180, 750]) is None


def test_en_name_from_url():
    from site_config import en_name
    assert en_name("https://www.costco.com.tw/x/Truffle-Soy-Sauce-500-ml-X-2-Bottle/p/100495", "皇家松露") == "Truffle Soy Sauce"
    # 網址吃掉小數點（1.36 kg → 136 kg）：容量數量不放英文名
    assert en_name("https://www.costco.com.tw/x/Kirkland-Signature-Colombian-Supremo-Coffee-Bean-136-kg/p/1", "") == "Kirkland Signature Colombian Supremo Coffee Bean"
    assert en_name("https://www.costco.com.tw/x/SOTO-21kW-Foldable-Stove/p/1", "") == "SOTO Foldable Stove"
    assert en_name("https://www.costco.com.tw/x/tire/p/1", "") == ""
    assert en_name(None) == ""
