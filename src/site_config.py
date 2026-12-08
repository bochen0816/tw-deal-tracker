"""設定與共用小工具：網站名稱、網址、格式化金額、分類、圖片網址。"""
from __future__ import annotations

import html
import json
import os
import re
from datetime import datetime, timedelta, timezone


ASSET_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")


def asset(name: str) -> str:
    """讀取 src/assets/ 裡的 CSS／JS 檔。"""
    with open(os.path.join(ASSET_DIR, name), encoding="utf-8") as f:
        return f.read()


TW = timezone(timedelta(hours=8))


PREVIEW = bool(os.environ.get("PREVIEW"))  # 預覽版：不給搜尋引擎收錄、頁面上方標示


RECENT_DAYS = 7


def _load_config() -> dict:
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "config.json")
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


CONFIG = _load_config()


SUBSCRIBE_URL = os.environ.get("SUBSCRIBE_URL", CONFIG.get("subscribe_url", ""))


# 網站名稱只在 config.json 改一處：網站、隱私權頁、通知信寄件人都用它
SITE_NAME = os.environ.get("SITE_NAME", CONFIG.get("site_name") or "降價雷達")


NAME_TENTATIVE = bool(CONFIG.get("name_is_tentative", True))


SITE_NAME_EN = CONFIG.get("site_name_en", "")


TAGLINE = CONFIG.get("tagline", "")


CONTACT_EMAIL = CONFIG.get("contact_email", "")


DEFAULT_BASE = "https://bochen0816.github.io/tw-deal-tracker"


# 網站網址：換成自己的網域時，改 config.json 的 site_url
SITE_BASE = (os.environ.get("SITE_BASE") or CONFIG.get("site_url") or DEFAULT_BASE).rstrip("/")


# 正式上線時才填；預覽版一律不載入，避免測試流量混進統計
GA_ID = "" if PREVIEW else (CONFIG.get("ga_id") or "").strip()


GSC_VERIFY = "" if PREVIEW else (CONFIG.get("search_console_verification") or "").strip()
# reCAPTCHA v3 網站金鑰（公開的那一把；秘密金鑰只放在通知後台的指令碼屬性 RECAPTCHA_SECRET）
RECAPTCHA_SITE_KEY = (CONFIG.get("recaptcha_site_key") or "").strip()


DISCLAIMER = (
    "本站為個人製作的非官方網站，與好市多（Costco）無任何關係。"
    "價格資料每日自動更新一次，可能與官網即時價格有落差，實際價格與活動條件一律以官網為準。"
)


def esc(s) -> str:
    return html.escape("" if s is None else str(s), quote=True)


def money(v) -> str:
    if v is None:
        return "—"
    return f"${v:,.0f}"


def parse_utc(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None


def fmt_end(s: str | None) -> str:
    d = parse_utc(s)
    return d.astimezone(TW).strftime("%m/%d %H:%M") if d else ""


def safe_json(obj) -> str:
    """嵌入 <script> 用：避免 </script> 等字串提前結束標籤。"""
    return (json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
            .replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026"))


CAT_LABELS = {
    "Food-Dining": "美食飲品",
    "Furniture-Kitchen": "家具廚房",
    "Televisions-Appliances": "家電電視",
    "Digital-Mobile": "3C 數位",
    "Health-Beauty": "保健美妝",
    "Clothing-Accessories": "服飾配件",
    "Household-Baby-Toys": "居家婦幼",
    "Sports-Lifestyle": "運動休閒",
    "Jewelry-Gold": "珠寶黃金",
    "Office-School": "辦公文具",
    "Lawn-Garden": "戶外庭園",
    "Tire": "汽車輪胎",
}


def category_key(url: str | None) -> str:
    """從官網商品網址取第一層分類，例如 /Food-Dining/.../p/123 → Food-Dining。"""
    if not url:
        return "other"
    path = url.split("costco.com.tw/", 1)[-1].split("/")
    if "p" in path:
        path = path[: path.index("p")]
    key = path[0] if len(path) > 1 else ""
    return key if key in CAT_LABELS else "other"


CAT_LABELS_ALL = {**CAT_LABELS, "other": "其他"}


IMG_BASE = "https://www.costco.com.tw/medias/sys_master/images/"


def img_src(im: str, root: str = "") -> str:
    """商品圖：官網圖接回 IMG_BASE；「so/」開頭是本站從會員護照切的賣場限定商品照片。"""
    return f"{root}img/{im}" if im.startswith("so/") else IMG_BASE + im


def store_photo(code: str) -> str:
    """官網沒有照片的賣場限定商品，若有從會員護照切下的照片，回傳 im 用的路徑。"""
    import os
    return f"so/{code}.webp" if os.path.exists(os.path.join("data", "store_img", f"{code}.webp")) else ""


_EN_SKIP = {"tire", "tires", "product"}


def en_name(url: str | None, name: str | None = "") -> str:
    """英文品名：取自官網商品網址（…/Truffle-Soy-Sauce-500-ml-X-2-Bottle/p/100495）。

    官網中文品名常是翻譯過的，有人只記得英文；網址的英文名稱不用另外抓。太短、通用字（tire）或與中文品名相同時不顯示。
    """
    m = re.search(r"/([^/]+)/p/[^/]+$", url or "")
    if not m:
        return ""
    en = m.group(1).replace("-", " ")
    # 網址會吃掉小數點（1.36 公斤 → 136 kg），容量、數量交給中文品名，英文只留名稱
    en = re.sub(r"(?i)\bX\s*\d+(\s+[A-Za-z]+)?\b", " ", en)
    en = re.sub(r"(?i)\b\d+\s*(kg|g|mg|ml|l|cl|cm|mm|m|oz|lb|lbs|cc|w|mah|inch|in|count|ct|pack|pk|pcs|piece|pieces|"
                r"sheet|sheets|roll|rolls|bag|bags|can|cans|bottle|bottles|box|boxes|capsule|capsules|tablet|tablets|"
                r"pair|pairs|set|sets)\b", " ", en)
    en = re.sub(r"\b\d+(kw|w|v|gb|tb|mah|hz|kg|g|ml|l|cm|mm|m|oz|lb|cc)\b", " ", en, flags=re.I)   # 21kW（原 2.1kW）
    en = re.sub(r"\s+", " ", en).strip()
    if len(en) < 4 or en.lower() in _EN_SKIP or not re.search(r"[A-Za-z]{2}", en):
        return ""
    if en.lower() == re.sub(r"[^\w ]", "", (name or "")).strip().lower():
        return ""
    return en


def img_key(url: str | None) -> str:
    """商品圖網址縮短成路徑（減少資料量），前端再接回 IMG_BASE。"""
    if url and url.startswith(IMG_BASE):
        return url[len(IMG_BASE):]
    return ""


def _md(s: str) -> str:
    return s[5:].replace("-", "/")
