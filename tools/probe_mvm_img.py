"""試作（完成後刪除）：用 mvm.save_photos 切出全部商品照片到 probe/ 檢查。"""
import json, re, sys
sys.path.insert(0, "src")
import requests
import mvm

s = requests.Session(); s.headers["User-Agent"] = "Mozilla/5.0 (compatible; tw-deal-tracker/1.0)"
site = "https://www.costco.com.tw"
html = s.get(site + "/savings", timeout=60).text
n = 0
for path in sorted(set(re.findall(r"/mediapermalink/fy\d+p\d+-[\w-]*pdf", html))):
    data = s.get(site + path, timeout=180).content
    its = mvm.parse_pages(mvm.extract_words(data))
    codes = {c for it in its for c in it["codes"]}
    n += mvm.save_photos(data, its, codes, "probe")
print("saved", n)
# rerun
