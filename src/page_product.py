"""商品頁：結論、價格紀錄分頁、降價通知表單、結構化資料。"""
from __future__ import annotations

import math
import os
from datetime import datetime, timedelta

from charts import svg_chart, svg_periods
from community import FLAG_JS, community_box
from layout import page
from site_config import CAT_LABELS_ALL, IMG_BASE, img_src, en_name, SITE_BASE, SITE_NAME, SUBSCRIBE_URL, TW, _md, category_key, esc, fmt_end, money, parse_utc, safe_json, RECAPTCHA_SITE_KEY
from site_config import asset


TABS_JS = asset("tabs.js")


TAB_INTRO = [
    "<p class='tabintro'>好市多官方「會員護照」的賣場特價，全台賣場同價，一期一期公布。</p>",
    "<p class='tabintro'>好市多官網「線上購物」的價格，本站每天記錄。</p>",
    "<p class='tabintro'>網友在賣場拍特價牌登錄的價格。跟會員護照同一個特價的，會標「同會員護照」。</p>",
]


def hist_tabs(store_html: str, online_html: str, comm_html: str, store_live: bool, n_comm: int) -> str:
    """商品頁價格紀錄：賣場特價／線上價格／網友登錄 三個分頁，預設顯示正在特價的那邊。"""
    tabs = [("會員護照", TAB_INTRO[0] + store_html), ("線上價格", TAB_INTRO[1] + online_html),
            ("網友登錄" + (f" <span class='cnt'>{n_comm}</span>" if n_comm else ""), TAB_INTRO[2] + comm_html)]
    sel = 0 if store_live else 1
    bar = "".join(f'<button type="button" role="tab" id="tab{i}" aria-controls="tp{i}" aria-selected="{str(i == sel).lower()}"'
                  f'{"" if i == sel else " tabindex=\"-1\""}>{t}</button>' for i, (t, _) in enumerate(tabs))
    panels = "".join(f'<div role="tabpanel" id="tp{i}" aria-labelledby="tab{i}"{"" if i == sel else " hidden"}>{h}</div>'
                     for i, (_, h) in enumerate(tabs))
    return f'<div class="hists"><div class="tabs"><div class="tabbar" role="tablist" aria-label="價格紀錄">{bar}</div>{panels}</div></div>{TABS_JS}{FLAG_JS}'


def store_compare(rows: list[dict], today: str) -> str:
    """會員護照：這一期（或最近一期）跟以前比，一句話講結論。rows 已依結束日由新到舊排序。"""
    if len(rows) < 2:
        return ""
    cur, prev = rows[0], rows[1]
    low = min(rows, key=lambda r: r["p"])
    label = "這期" if cur["sd"] and cur["sd"] <= today <= cur["ed"] else ("下一期" if cur["sd"] > today else "最近一期")
    diff = prev["p"] - cur["p"]
    vs = (f"比上一期（{_md(prev['sd'] or prev['ed'])}）便宜 {money(diff)}" if diff > 0 else
          f"比上一期（{_md(prev['sd'] or prev['ed'])}）貴 {money(-diff)}" if diff < 0 else "跟上一期一樣")
    best = ("，是本站記錄以來最低" if cur["p"] <= low["p"] else
            f"；最低是 {_md(low['sd'] or low['ed'])} 那期的 {money(low['p'])}")
    return (f"<p class='cmpline'><b>{label} {money(cur['p'])}，{vs}{best}。</b>"
            f"<span class='fine'>本站記錄以來共 {len(rows)} 期。</span></p>")


def store_history_box(rows: list[dict], today: str) -> str:
    """賣場特價紀錄（官方）：會員護照每一期。網友登錄另有一框，不混在一起。"""
    rows = sorted([r for r in rows if r["ch"] == "store"], key=lambda r: (r["ed"], r["sd"]), reverse=True)
    if not rows:
        body = "<p class='fine'>本站開始記錄以來，這件還沒上過會員護照的賣場特價。</p>"
    else:
        trs = ""
        for r in rows[:12]:
            when = f"{r['sd'].replace('-', '/')}–{_md(r['ed'])}" if r["sd"] else f"至 {_md(r['ed'])}"
            tag = "（進行中）" if r["sd"] and r["sd"] <= today <= r["ed"] else ("（即將開始）" if r["sd"] > today else "")
            off = f"，省 {money(r['a'])}" if r.get("a") else ""
            wk = "，平日限定" if r["wk"] else ""
            trs += f"<tr><td>{esc(when)}{tag}</td><td>{money(r['p'])}<span class='fine'>{off}{wk}</span></td></tr>"
        body = store_compare(rows, today) + svg_periods(rows, today) + f"<table class='changes'>{trs}</table>"
    return (f"<div class='chartbox'><h3>會員護照特價紀錄</h3>{body}"
            "<p class='fine'>資料來源：好市多會員護照。只記錄有上會員護照的期間；平常的賣場價格官網沒有公開。"
            "本站從 2026/11/30 開始保存。</p></div>")


def verdict(r: dict, today: str, now: datetime) -> tuple[str, list[str]]:
    """商品頁「現在買划算嗎？」：只陳述資料，不做保證。"""
    price = r.get("price")
    if r.get("store_only"):
        return "官網沒有販售，只在賣場", ["好市多官網沒有販售這件商品，只能到賣場買（可以用商品編號找）。"]
    if r.get("last_seen") != today:
        return "今天官網沒有列出這件商品", ["可能已經下架或暫時缺貨，下面是之前記錄到的價格。"]
    if price is None:
        return "官網需要登入才看得到價格", ["這件商品的價格不公開，本站沒有記錄。"]
    points = []
    end = parse_utc(r.get("promo_end"))
    promo = r.get("promo_amount")
    promo_active = bool(promo) and (end is None or end > now)
    if promo_active:
        base = r.get("base_price")
        pct = f"（{promo / base * 100:.0f}%）" if base else ""
        points.append(f"線上正在特價，比原價便宜 {money(promo)}{pct}，{fmt_end(r.get('promo_end'))} 前有效。")
        if end and end - now <= timedelta(days=2):
            points.append("活動快結束了。")
        say = "線上特價中"
    elif r.get("prev_price") and r["prev_price"] > price:
        points.append(f"線上 {r.get('changed_on')} 降價，比之前便宜 {money(r['prev_price'] - price)}。")
        say = "線上最近有降價"
    else:
        points.append("線上目前沒有特價。")
        say = "線上是一般價格"
    first = r.get("first_seen") or today
    days = (datetime.strptime(today, "%Y-%m-%d") - datetime.strptime(first, "%Y-%m-%d")).days + 1
    mn, mx = r.get("min_price"), r.get("max_price")
    if days < 14:
        points.append(f"本站從 {first} 開始記錄這件商品，目前只有 {days} 天資料，還看不出長期價格高低。")
    elif mn is not None and price <= mn and mx and mx > price:
        points.append(f"這是本站記錄 {days} 天以來的最低價。")
        say = "線上是本站記錄最低價"
    elif mn is not None and price > mn:
        points.append(f"比本站記錄的最低價 {money(mn)} 貴 {money(price - mn)}，不急的話可以再等等。")
    else:
        points.append(f"這 {days} 天價格都沒有變。")
    return say, points


def _left_text(end: datetime | None, now: datetime) -> tuple[str, bool]:
    if not end:
        return "", False
    left = (end - now).total_seconds() / 86400
    return ("今天結束" if left < 1 else f"剩 {math.ceil(left)} 天"), left <= 2


NOTIFY_JS = asset("mail_notice.js") + asset("notify.js")


def notify_form(code: str, name: str, with_script: bool = True, root: str = "../") -> str:
    form = (f'<form class="notify-form" data-url="{esc(SUBSCRIBE_URL)}" data-key="{esc(RECAPTCHA_SITE_KEY)}" data-code="{esc(code)}" data-name="{esc(name)}" novalidate>'
            f'<input name="email" type="email" inputmode="email" autocomplete="email" placeholder="你的 email" aria-label="Email" required>'
            f'<button type="submit">通知我</button></form>'
            f'<p class="consent">送出即表示你同意依<a href="{{ROOT}}privacy.html">隱私權與通知說明</a>處理你的 email。<a href="{{ROOT}}notify.html">通知怎麼用</a>'
            + ('（第一次訂閱會用 Google reCAPTCHA 防止機器人）' if RECAPTCHA_SITE_KEY else '') + '</p>'
            f'<p class="msg" role="status" aria-live="polite"></p>')
    form = form.replace("{ROOT}", root)
    return (f'<section class="notify"><h3>下次特價或再降價時通知我</h3>'
            f'<p class="fine" style="margin:0">輸入 email 就好，不用註冊。現在的特價不會再寄，只通知之後的新特價或再降價；每封信都能取消。</p>'
            f'{form}{f"<script>{NOTIFY_JS}</script>" if with_script else ""}</section>')


def store_box(sd: dict | None) -> str:
    if not sd:
        return ""
    when = f"{_md(sd['sd'])}–{_md(sd['ed'])}" + ("，平日限定（週六日不適用）" if sd["wk"] else "")
    status = "進行中" if sd["st"] == "now" else f"{_md(sd['sd'])} 開始"
    also = "<p class='note'>線上購物也有優惠，售價以官網為準。</p>" if sd["oa"] else ""
    if sd.get("fx") is not None:
        also += (f"<p class='note'>會員護照 PDF 印的折扣是 {money(sd['fx'])}，與官網同期線上折扣 {money(sd['a'])} 不同，"
                 "這裡採用官網線上的金額。</p>")
    return (f"<div class='storebox'><p class='lbl'>賣場特價，{esc(status)}</p>"
            f"<div class='big sale'>{money(sd['p'])}<s>{money(sd['b'])}</s></div>"
            f"<p class='note'>省 {money(sd['a'])}（{sd['ap']:.0f}%），優惠期間 {esc(when)}。會員護照賣場售價，各賣場以現場為準。</p>"
            f"{also}</div>")


def summary_sentence(r: dict, today: str, now: datetime, store_deal: dict | None) -> str:
    """可以被直接引用的一句話：寫清楚日期、通路、價格與期限。"""
    parts = []
    if store_deal:
        when = "" if store_deal["st"] == "now" else f"{_md(store_deal['sd'])} 起"
        parts.append(f"賣場售價 {money(store_deal['p'])}（會員護照特價，{when}至 {_md(store_deal['ed'])}）")
    price = r.get("price") if r.get("last_seen") == today else None
    if r.get("store_only"):
        parts.append("官網沒有販售，只在賣場")
    elif price is not None:
        end = parse_utc(r.get("promo_end"))
        promo = bool(r.get("promo_amount")) and (end is None or end > now)
        tail = f"（特價至 {end.astimezone(TW).strftime('%m/%d')}）" if promo and end else ""
        parts.append(f"線上售價 {money(price)}{tail}")
    elif r.get("last_seen") != today:
        parts.append("今天官網未列出（可能已下架或缺貨）")
    else:
        parts.append("線上未公開價格")
    return f"截至 {today.replace('-', '/')}，好市多「{r.get('name') or ''}」的{'，'.join(parts)}。"


def product_jsonld(code: str, r: dict, today: str, now: datetime, store_deal: dict | None, canonical: str) -> str:
    """結構化資料（Product／Offer）。價格是好市多的售價，賣家標示為好市多。"""
    offers = []
    seller = {"@type": "Organization", "name": "Costco 好市多"}
    if r.get("price") is not None and r.get("last_seen") == today:
        o = {"@type": "Offer", "price": round(r["price"]), "priceCurrency": "TWD", "url": r.get("url"),
             "availability": "https://schema.org/InStock" if r.get("available", True) else "https://schema.org/OutOfStock",
             "seller": seller}
        end = parse_utc(r.get("promo_end"))
        if r.get("promo_amount") and end and end > now:
            o["priceValidUntil"] = end.astimezone(TW).strftime("%Y-%m-%d")
        offers.append(o)
    if store_deal:
        offers.append({"@type": "Offer", "price": round(store_deal["p"]), "priceCurrency": "TWD",
                       "priceValidUntil": store_deal["ed"], "availability": "https://schema.org/InStoreOnly",
                       "seller": seller, "description": "會員護照賣場售價"})
    product = {"@type": "Product", "name": r.get("name") or "", "sku": code, "url": canonical}
    en = en_name(r.get("url"), r.get("name"))
    if en:
        product["alternateName"] = en
    if r.get("image"):
        product["image"] = r["image"]
    if offers:
        product["offers"] = offers if len(offers) > 1 else offers[0]
    graph = {"@context": "https://schema.org",
             "@graph": [{"@type": "WebPage", "url": canonical, "dateModified": today, "name": r.get("name") or ""}, product]}
    return f'<script type="application/ld+json">{safe_json(graph)}</script>'


def build_product(code: str, r: dict, hist: list[tuple[str, float]], today: str, now: datetime,
                  out_dir: str, related: list[dict], store_deal: dict | None = None,
                  store_hist: list[dict] | None = None, reports: list[dict] | None = None,
                  past_reports: list[dict] | None = None) -> None:
    price, base = r.get("price"), r.get("base_price")
    end = parse_utc(r.get("promo_end"))
    promo_active = bool(r.get("promo_amount")) and (end is None or end > now)
    cat = CAT_LABELS_ALL[category_key(r.get("url"))]
    en = en_name(r.get("url"), r.get("name"))   # 英文品名（取自官網網址）
    online_note = ""
    if promo_active:
        lt, urgent = _left_text(end, now)
        pct = f"（{r['promo_amount'] / base * 100:.0f}%）" if base else ""
        online_note = (f"<p class='fine' style='margin-top:4px'>省 {money(r['promo_amount'])}{pct}，"
                       f"{esc(fmt_end(r.get('promo_end')))} 前有效"
                       f"{'，' + esc(lt) if lt else ''}。</p>")
    was = f"<s>{money(base)}</s>" if promo_active and base and base != price else ""
    say, points = verdict(r, today, now)
    if store_deal:
        when = "進行中" if store_deal["st"] == "now" else f"{_md(store_deal['sd'])} 開始"
        points.insert(0, f"會員護照特價{when}：賣場售價 {money(store_deal['p'])}，省 {money(store_deal['a'])}，"
                         f"到 {_md(store_deal['ed'])}（官方公布，全台賣場適用）。")
        say = "會員護照特價中" if store_deal["st"] == "now" else f"會員護照 {_md(store_deal['sd'])} 起特價"
    pts = "".join(f"<li>{esc(p)}</li>" for p in points)
    # 賣場特價紀錄：與上方同一期的，採用相同的校正後金額（PDF 與官網線上折扣不同時以官網為準）
    shist = [dict(h) for h in (store_hist or [])]
    if store_deal:
        for h in shist:
            if h["sd"] == store_deal["sd"] and h["ed"] == store_deal["ed"] and h["ch"] == "store":
                h["p"], h["a"] = store_deal["p"], store_deal["a"]
    changes = sorted(hist, reverse=True)[:8]
    table = ""
    if len(changes) > 1:
        table = "<table class='changes'>" + "".join(
            f"<tr><td>{esc(d)}</td><td>{money(v)}</td></tr>" for d, v in changes) + "</table>"
    rel = ""
    if related:
        rel = ('<section class="related"><h2>同分類的其他特價</h2><div class="grid">' +
               "".join(_static_card(d, now) for d in related) + "</div></section>")
    img = (f"<img src='{esc(r['image'])}' alt='{esc(r.get('name'))}'>" if r.get("image")
           else (f"<img class='dm' src='../img/{esc(r['photo'])}' alt='{esc(r.get('name'))}（會員護照上的商品照片）'>"
                 "<span class='sotag'>賣場限定・官網沒賣</span><span class='dmsrc'>照片取自好市多會員護照</span>") if r.get("photo")
           else ("<span class='none storeonly'><span class='so-icon'>🏬</span><b>賣場限定</b><small>官網沒有販售<br>請到好市多賣場購買</small></span>" if r.get("store_only") else "<span class='none'>沒有照片</span>"))
    price_html = (f"<div class='big{' sale' if was else ''}'>{money(price)}{was}</div>" if price is not None
                  else "<div class='big'>官網未公開</div>")
    if r.get("store_only"):   # 官網沒有販售，只在賣場：不顯示線上價格與購買按鈕
        online_html = (f"<p class='lbl'>線上購物</p><p class='fine'>這件商品好市多官網沒有販售，只在賣場。"
                       f"商品編號 {esc(code)}，到賣場可以用編號找。</p>")
    else:
        online_html = f"""<p class="lbl">線上購物售價</p>
    {price_html}{online_note}
    <a class="buy" href="{esc(r.get('url'))}" rel="nofollow noopener" target="_blank">到好市多官網購買</a>
    <p class="fine">會開啟好市多官網，價格與活動以官網為準。商品編號 {esc(code)}</p>"""
    body = f"""<div class="wrap"><a class="back" href="../index.html#deals">‹ 回到特價清單</a>
<div class="prod">
  <div class="ph">{img}</div>
  <div>
    <div class="crumb">{esc(cat)}</div>
    <h1>{esc(r.get('name'))}</h1>{f'<p class="en-name" lang="en">{esc(en)}</p>' if en else ""}
    <p class="summary">{esc(summary_sentence(r, today, now, store_deal))}</p>
    {store_box(store_deal)}
    {online_html}
    {notify_form(code, r.get('name') or '')}
  </div>
</div>
<section class="verdict">
  <div><h2>現在買划算嗎？</h2><p class="say">{esc(say)}</p><ul>{pts}</ul></div>
  {hist_tabs(store_history_box(shist, today),
             f"""<div class="chartbox"><h3>線上價格紀錄</h3>{svg_chart(hist, today)}{table}
    <p class="fine">資料來源：好市多官網（線上購物）。價格只在變動時記錄，從本站開始追蹤那天算起。</p></div>""",
             community_box(reports or [], past_reports, today, code, shist),
             store_live=bool(store_deal), n_comm=len(reports or []) + sum(1 for h in past_reports or [] if h["ed"] < today))}
</section>
{rel}</div>{product_jsonld(code, r, today, now, store_deal, f"{SITE_BASE}/p/{code}.html")}"""
    desc = f"{r.get('name')} 目前 {money(price)}。{say}。附每日價格紀錄。"
    with open(os.path.join(out_dir, f"{code}.html"), "w", encoding="utf-8") as f:
        f.write(page(f"{r.get('name')}{'（' + en + '）' if en else ''}｜價格紀錄｜{SITE_NAME}", body, desc, f"{SITE_BASE}/p/{code}.html", "../"))


def _static_card(d: dict, now: datetime) -> str:
    """商品頁「同分類的其他特價」：與首頁卡片相同的樣子（伺服器端產生）。"""
    pct = d.get("ap") or d.get("d")
    was = d["b"] if d.get("a") else d.get("pp")
    dm = (d.get("im") or "").startswith("so/")
    img = (f'<img{" class=\"dm\"" if dm else ""} src="{esc(img_src(d["im"], "../"))}" alt="" loading="lazy">'
           + ('<span class="sotag">賣場限定・官網沒賣</span>' if dm else "") if d.get("im")
           else ("<span class='none storeonly'><span class='so-icon'>🏬</span><b>賣場限定</b><small>官網沒有販售<br>請到好市多賣場購買</small></span>" if d.get("so") else '<span class="none">沒有照片</span>'))
    meta, urgent = "", False
    if d.get("ch") == "s" and d.get("st") == "next":
        meta = f"{_md(d['sd'])} 開始"
    elif d.get("a"):
        meta, urgent = _left_text(parse_utc(d.get("e")), now)
    elif d.get("d"):
        meta = f"{_md(d['dc'])} 降價，便宜 {money(d['pp'] - d['p'])}"
    flag = '<span class="flag">平日限定</span>' if d.get("wk") else ""
    badge = f'<span class="badge">-{round(pct)}%</span>' if pct else ""
    price_cls = "price sale" if was else "price"
    was_html = f"<s>{money(was)}</s>" if was else ""
    if d.get("alt"):   # 賣場、線上同時特價：一張卡標兩個價格
        rows = sorted([(d["ch"], d["p"], was), (d["alt"]["ch"], d["alt"]["p"], d["alt"].get("b"))], key=lambda x: x[1])
        lab = {"s": "賣場", "o": "線上"}
        if rows[0][2]:
            badge = f'<span class="badge">-{round((rows[0][2] - rows[0][1]) / rows[0][2] * 100)}%</span>'
        diff = rows[1][1] - rows[0][1]
        note = (f"{lab[rows[0][0]]}比{lab[rows[1][0]]}便宜 {money(diff)}" if diff > 0 else "賣場、線上同價")
        price_html = ('<div class="dual">' + "".join(
            f'<div class="drow{" best" if i == 0 else ""}"><span class="chtag">{lab[c]}</span><b>{money(p)}</b>'
            + (f"<s>{money(b)}</s>" if b else "") + "</div>" for i, (c, p, b) in enumerate(rows))
            + f'<div class="dnote">{note}</div></div>')
    else:
        price_html = f'<div class="{price_cls}">{money(d["p"])}{was_html}</div>'
    meta_cls = "meta urgent" if urgent else "meta"
    meta_html = f'<div class="{meta_cls}">{esc(meta)}</div>' if meta else ""
    return (f'<a class="card" href="{esc(d["c"])}.html"><div class="ph">{img}{badge}{flag}</div>'
            f'<div class="name">{esc(d["n"])}</div>'
            + (f'<div class="en" lang="en">{esc(d["en"])}</div>' if d.get("en") else "") +
            f'{price_html}{meta_html}</a>')
