"""試作：從會員護照 PDF 切出每件商品的照片，輸出到 probe/ 讓人工檢查準不準（試作完就刪）。"""
import io, json, os, re, sys
sys.path.insert(0, "src")
import requests, pdfplumber
import mvm

def find_photo(page, box, boxes):
    """中心點落在商品照片區域（ITEM 行以下、價格欄左邊）的嵌入圖片，合併成一個範圍；找不到回傳 None。"""
    x0, top, x1, bot = box
    hits = []
    for im in page.images:
        ix0, itop, ix1, ibot = im["x0"], im["top"], im["x1"], im["bottom"]
        if ix1 - ix0 < 15 or ibot - itop < 15 or ix1 - ix0 > page.width * 0.5:
            continue
        cx, cy = (ix0 + ix1) / 2, (itop + ibot) / 2
        if x0 <= cx <= x1 and top <= cy <= bot:
            hits.append((max(ix0, x0), max(itop, top - 10), min(ix1, x1), min(ibot, bot)))
    if not hits:
        return None
    u = (min(h[0] for h in hits), min(h[1] for h in hits), max(h[2] for h in hits), max(h[3] for h in hits))
    if u[2] - u[0] < 30 or u[3] - u[1] < 30:
        return None
    return u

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
