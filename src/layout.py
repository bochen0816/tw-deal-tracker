"""共用版面：頁首頁尾、樣式、logo、robots.txt。"""
from __future__ import annotations

import os
import re
import sys
from urllib.parse import quote

from site_config import DISCLAIMER, GA_ID, GSC_VERIFY, NAME_TENTATIVE, PREVIEW, SITE_NAME, SITE_NAME_EN, esc
from site_config import asset
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from scan_page import SCAN_CSS  # noqa: E402


# 開放一般搜尋引擎與 AI 爬蟲（讓 AI 回答時能引用本站）。預覽版另有 noindex 標記。
AI_BOTS = ["GPTBot", "OAI-SearchBot", "ChatGPT-User", "ClaudeBot", "Claude-SearchBot", "Claude-User",
           "PerplexityBot", "Perplexity-User", "Google-Extended", "Applebot-Extended", "Bingbot"]


ROBOTS_TXT = ("User-agent: *\nAllow: /\n\n" + "".join(f"User-agent: {b}\nAllow: /\n\n" for b in AI_BOTS)
              + "Sitemap: {sitemap}\n")


FONTS = "https://fonts.googleapis.com/css2?family=Nunito:wght@800&family=Noto+Sans+TC:wght@400;500;600&display=swap"


CSS = asset("style.css")


# 樣式改了就換版本號，避免瀏覽器沿用舊的快取樣式
CSS = CSS + SCAN_CSS


CSS_VER = __import__("hashlib").sha1(CSS.encode("utf-8")).hexdigest()[:8]


SEARCH_ICON = ('<svg viewBox="0 0 16 16" aria-hidden="true"><circle cx="7" cy="7" r="5.2" fill="none" '
               'stroke="currentColor" stroke-width="1.6"/><path d="M11 11l3.5 3.5" stroke="currentColor" '
               'stroke-width="1.6" stroke-linecap="round"/></svg>')


MARK_SVG = ('<svg viewBox="0 0 32 32" aria-hidden="true"><rect width="32" height="32" rx="9" fill="#86965b"/>'
            '<rect x="10" y="9" width="4" height="14" rx="2" fill="#fff"/><rect x="18" y="9" width="4" height="14" rx="2" fill="#fff"/></svg>')


FAVICON = "data:image/svg+xml," + quote(MARK_SVG.replace('<svg ', '<svg xmlns="http://www.w3.org/2000/svg" ', 1))


def brand_mark() -> str:
    """標誌：橄欖綠圓角方塊＋暫停符號、圓體小寫 waitbuy＋綠色圓點，旁邊小字中文名。"""
    mark = MARK_SVG.replace("<svg ", "<svg class='mark' ", 1)
    if SITE_NAME_EN:
        return (f"{mark}<span class='en'>{esc(SITE_NAME_EN)}<i class='dot'></i></span>"
                f"<span class='zh'>{esc(SITE_NAME)}</span>")
    return f"{mark}<span class='en'>{esc(SITE_NAME)}</span>"


def head_extras() -> str:
    out = ""
    if GSC_VERIFY:
        out += f'\n<meta name="google-site-verification" content="{esc(GSC_VERIFY)}">'
    if GA_ID and re.fullmatch(r"G-[A-Z0-9]+", GA_ID):
        out += (f'\n<script async src="https://www.googletagmanager.com/gtag/js?id={GA_ID}"></script>'
                f"<script>window.dataLayer=window.dataLayer||[];function gtag(){{dataLayer.push(arguments)}}"
                f"gtag('js',new Date());gtag('config','{GA_ID}');</script>")
    return out


def page(title: str, body: str, desc: str, canonical: str, root: str) -> str:
    return f"""<!doctype html>
<html lang="zh-Hant-TW"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{esc(desc)}">
<link rel="canonical" href="{esc(canonical)}">\n<link rel="icon" href="{FAVICON}">{'<meta name="robots" content="noindex,nofollow">' if PREVIEW else ''}
<meta property="og:title" content="{esc(title)}"><meta property="og:description" content="{esc(desc)}">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="{FONTS}">
<link rel="stylesheet" href="{root}style.css?v={CSS_VER}">{head_extras()}</head>
<body>{'<div class="preview-bar">預覽版：測試中的版本，確認沒問題後才會更新到正式網站</div>' if PREVIEW else ''}
<header class="nav"><div class="wrap"><a class="brand" href="{root}index.html">{brand_mark()}</a>
<nav><a href="{root}index.html#deals">特價</a><a href="{root}index.html#track">追蹤商品</a><a class="opt" href="{root}index.html#how">怎麼用</a><a class="opt" href="{root}index.html#faq">常見問題</a><a class="navpage" href="{root}scan.html">實價登錄</a></nav></div></header>
<main>{body}</main>
<footer><div class="wrap"><p>{esc(DISCLAIMER)}</p><p>商品照片與資料來源：好市多官網。{esc(SITE_NAME) + " 為暫定名稱。" if NAME_TENTATIVE else ""}<a href="{root}notify.html" style="color:var(--link);margin-left:8px">特價通知怎麼用</a><a href="{root}privacy.html" style="color:var(--link);margin-left:8px">隱私權與通知說明</a><a href="{root}feedback.html" style="color:var(--link);margin-left:8px">意見回饋</a></p></div></footer>
</body></html>"""
