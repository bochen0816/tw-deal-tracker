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
