"""試作：從會員護照 PDF 切出每件商品的照片，輸出到 probe/ 讓人工檢查準不準（試作完就刪）。"""
import io, json, os, re, sys
sys.path.insert(0, "src")
import requests, pdfplumber
import mvm

def find_photo(page, box, boxes):
    """同一欄、在商品文字上方（或左右相鄰）的嵌入圖片；排除跟其他商品文字重疊的。回傳 (x0, top, x1, bottom) 或 None。"""
    x0, top, x1, bot = box
    cands = []
    for im in page.images:
        ix0, itop, ix1, ibot = im["x0"], im["top"], im["x1"], im["bottom"]
        w, h = ix1 - ix0, ibot - itop
        if w < 40 or h < 40 or w > page.width * 0.9:   # 太小（圖示）或整頁背景
            continue
        overlap = max(0, min(ix1, x1 + 30) - max(ix0, x0 - 30)) / w
        above = top - 260 < ibot <= top + 20 and overlap > 0.5
        if not above:
            continue
        if any(b is not box and ix0 < b[2] and ix1 > b[0] and itop < b[3] and ibot > b[1] for b in boxes):
            continue
        cands.append((top - ibot, w * h, (ix0, itop, ix1, ibot)))
    if not cands:
        return None
    cands.sort(key=lambda c: (c[0], -c[1]))
    return cands[0][2]

def main():
    site = "https://www.costco.com.tw"
    s = requests.Session(); s.headers["User-Agent"] = "Mozilla/5.0 (compatible; tw-deal-tracker/1.0)"
    html = s.get(site + "/savings", timeout=60).text
    pdfs = sorted(set(re.findall(r"/mediapermalink/fy\d+p\d+-[\w-]*pdf", html)))
    os.makedirs("probe", exist_ok=True)
    rows = []
    for path in pdfs:
        data = s.get(site + path, timeout=180).content
        items = mvm.parse_pages(mvm.extract_words(data))
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            for pno in sorted({it["page"] for it in items}):
                page = pdf.pages[pno - 1]
                on = [it for it in items if it["page"] == pno]
                boxes = [it["box"] for it in on]
                if len(rows) < 400 and pno in (3, 4, 9):
                    page.to_image(resolution=60).save(f"probe/page{pno}.png")
                    with open(f"probe/page{pno}.json", "w") as fj:
                        json.dump({"w": page.width, "h": page.height,
                                   "images": [[round(i["x0"]), round(i["top"]), round(i["x1"]), round(i["bottom"])] for i in page.images],
                                   "items": [[it["codes"][0], it["name"][:16]] + it["box"] for it in on]}, fj, ensure_ascii=False)
                for it in on:
                    bb = find_photo(page, it["box"], boxes)
                    code = it["codes"][0]
                    if bb:
                        img = page.crop(bb).to_image(resolution=110)
                        img.save(f"probe/{code}.png")
                    rows.append({"code": code, "name": it["name"], "page": pno, "photo": bool(bb), "box": it["box"], "img": bb})
    with open("probe/index.json", "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)
    print(len(rows), "items;", sum(r["photo"] for r in rows), "with photo")

if __name__ == "__main__":
    main()
