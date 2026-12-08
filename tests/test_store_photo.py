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


def test_avoid_text():
    img = (40, 100, 120, 200)
    # 照片上方有 ITEM 編號：往下縮到文字下方
    item = [["ITEM", 20, 60, 98, 106, 7]]
    assert mvm.avoid_text((35, 95, 125, 205), img, item) == (35, 108, 125, 205)
    # 照片左邊整排品名（酒瓶旁的文字）：左邊往右縮
    side = [["紅酒", 36, 70, 96, 110, 9], ["750ML", 36, 70, 120, 130, 7], ["160514", 36, 70, 135, 145, 7]]
    assert mvm.avoid_text((35, 95, 125, 205), img, side) == (73, 95, 125, 205)
    # 照片下半部的標籤不管
    assert mvm.avoid_text((35, 95, 125, 205), img, [["線上購物", 40, 90, 190, 198, 7]]) == (35, 95, 125, 205)


def test_avoid_text_title_and_side():
    img = (40, 100, 120, 220)
    words = [["EVODIA 艾弗迪 紅酒", 36, 110, 96, 108, 12],      # 標題橫跨照片上方
             ["750ML", 36, 70, 115, 125, 7], ["160514", 36, 70, 150, 160, 7]]   # 左邊一排
    assert mvm.avoid_text((35, 95, 125, 225), img, words) == (73, 110, 125, 225)
