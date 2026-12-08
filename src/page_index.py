"""首頁：特價清單、追蹤商品。"""
from __future__ import annotations

import os

from community import COMMUNITY_NOTE
from layout import SEARCH_ICON, page
from page_product import NOTIFY_JS, notify_form
from site_config import CAT_LABELS_ALL, SITE_BASE, SITE_NAME, TAGLINE, esc, safe_json
from site_config import asset


INDEX_JS = asset("index.js")


TRACK_JS = asset("track.js")


def build_index(deals: list[dict], meta: dict, root_out: str, stats: dict, recent: list[dict] | None = None) -> None:
    """deals 包含線上（ch=o）與賣場（ch=s）特價；recent（網友登錄、進行中）轉成 ch=u 一起放進清單。"""
    users = []
    for r in recent or []:
        o, p = r.get("o"), r["p"]
        a = o - p if o and o > p else None
        users.append({"c": r["c"], "n": r["n"], "p": p, "b": o, "a": a, "ap": round(a / o * 100, 1) if a else None,
                      "e": r["e"], "pp": None, "d": None, "low": False, "k": r.get("cat") or "other", "im": r.get("im") or "",
                      "ch": "u", "pg": bool(r.get("in_list")), "cnt": int(r.get("k") or 1),
                      "sto": "、".join(str(x) for x in (r.get("s") or [])[:2])})
    deals = deals + users
    date_show = meta.get("date_tw", "").replace("-", "/")
    n_store = stats["store_now"] or stats["store_next"]
    store_note = "" if stats["store_now"] else (f"（{stats['store_next_start'][5:].replace('-', '/')} 起）"
                                                 if stats["store_next"] else "")
    body = f"""
<div class="wrap">
<section class="hero">
  <h1>好市多的特價，<br>一次看完。</h1>
  <p>賣場會員護照優惠和線上購物特價，每天清晨自動整理。折多少、什麼時候結束，都寫清楚。</p>
  <div class="go"><a class="more-link" href="#deals" data-goch="s">看會員護照特價 ›</a><a class="more-link" href="#deals" data-goch="o">看線上特價 ›</a><a class="more-link" href="scan.html">賣場實價登錄 ›</a></div>
  <ul class="facts">
    <li><b>{n_store:,} 件</b><span>賣場特價{esc(store_note)}</span></li>
    <li><b>{stats['promo']:,} 件</b><span>線上特價</span></li>
    <li><b>{stats['max_pct']:.0f}%</b><span>最高折扣</span></li>
  </ul>
</section>

<section class="track" id="track">
  <h2>追蹤想買的商品</h2>
  {f"<p class='tagline'>{esc(TAGLINE)}</p>" if TAGLINE else ""}
  <p>貼上好市多官網的商品網址，或輸入賣場價格牌上的商品編號。下次特價或再降價時，寄信通知你。</p>
  <form class="trackfind" id="track-find">
    <input id="track-q" type="text" inputmode="url" autocomplete="off" placeholder="例如 162416，或貼上商品網址" aria-label="商品網址或編號">
    <button type="submit">查詢</button>
  </form>
  <p class="msg" id="track-msg" role="status" aria-live="polite"></p>
  <div id="track-result" hidden></div>
  <p class="tracklinks"><a href="notify.html">通知怎麼用</a><a href="notify.html#manage">查看或取消我的追蹤</a></p>
</section>

<section id="deals" class="tools">
  <div class="seg" role="group" aria-label="通路">
    <button data-ch="s" aria-pressed="false">會員護照<small>{n_store}</small></button>
    <button data-ch="o" aria-pressed="false">線上特價<small>{stats['promo']}</small></button>
    <button data-ch="u" aria-pressed="false">網友登錄<small>{len(users)}</small></button>
  </div>
  <div class="head">
    <h2 id="title">會員護照特價（賣場）</h2>
    <div class="textlinks" id="scopes" role="group" aria-label="顯示範圍"></div>
  </div>
  <p class="chnote" id="chnote" hidden>{COMMUNITY_NOTE} <a href="scan.html">在賣場看到特價？拍一張登錄 ›</a></p>
  <div class="row2">
    <label class="search">{SEARCH_ICON}<input id="q" type="search" placeholder="搜尋商品：中英文品名或編號，例如 咖啡、Kirkland" aria-label="搜尋商品" autocomplete="off"></label>
    <select id="sort" class="sort" aria-label="排序方式">
      <option value="pct">折扣最多</option><option value="save">省最多錢</option>
      <option value="end">最快結束</option><option value="price">價格低到高</option>
    </select>
  </div>
  <div class="textlinks cats" id="cats" role="group" aria-label="商品分類"></div>
</section>
<div class="status" id="status"></div>
<div class="grid" id="grid"></div>
<nav class="pager" id="pager" aria-label="分頁"></nav>
</div>


<section class="band" id="how"><div class="wrap">
  <h2>怎麼用</h2>
  <div class="three">
    <div><h3>每天自動檢查</h3><p>每天清晨檢查好市多官網的會員護照，和線上購物 {stats['total']:,} 件商品的價格。資料日期 {esc(date_show)}。</p></div>
    <div><h3>挑出特價與降價</h3><p>把正在特價、或比之前便宜的商品挑出來，標出省多少、還剩幾天。</p></div>
    <div><h3>看值不值得買</h3><p>線上價格每天記錄，賣場特價每一期都保存，兩邊分開看，再到官網下單。</p></div>
  </div>
</div></section>

<div class="wrap">
<section class="faq" id="faq">
  <h2>常見問題</h2>
  <details><summary>這是好市多的官方網站嗎？</summary><p>不是。這是個人製作的整理網站，和好市多沒有任何關係，也不賣東西。要買請點商品頁的「到好市多官網購買」。</p></details>
  <details><summary>賣場特價的資料從哪裡來？</summary><p>來自好市多官網公布的會員護照（會員皮夾）優惠，列出的是官方標示的賣場售價與優惠期間。各賣場的庫存、實際售價以現場為準；標示「平日限定」的商品，週六日不適用。</p></details>
  <details><summary>價格準嗎？</summary><p>每天清晨更新一次，白天官網若調整價格，這裡要到隔天才會反映。實際價格和活動條件以好市多官網為準。</p></details>
  <details><summary>為什麼有些商品找不到？</summary><p>賣場商品只收錄會員護照上的優惠品項；線上商品只收錄不用登入就看得到價格的。賣場平常的價格、需要登入才看得到的價格，這裡都沒有。</p></details>
  <details><summary>怎麼收到特價通知？</summary><p>在商品頁或上面「追蹤想買的商品」輸入 email，按「通知我」，第一次要到信箱按「確認訂閱」。之後有新特價或再降價就寄信給你，訂閱當下已經在特價的不另外寄，同一個特價只通知一次，一天最多一封。<a href="notify.html">完整說明</a></p></details>
  <details><summary>沒收到確認信怎麼辦？</summary><p>先查 Gmail 的「促銷內容」「最新快訊」分頁和「垃圾郵件」，或在信箱搜尋「先別買」；找到後按「這不是垃圾郵件」。幾分鐘後還是沒有，請確認 email 有沒有打錯，再訂閱一次（10 分鐘內不會重寄）。</p></details>
  <details><summary>怎麼看我追蹤了哪些商品、怎麼取消？</summary><p>用確認信裡的「管理我的追蹤」，或通知信下方的連結。找不到信的話，到<a href="notify.html#manage">特價通知說明頁</a>輸入 email，我們會把管理連結寄給你。取消全部會刪除你的 email 和追蹤資料。</p></details>
  <details><summary>什麼是「實價登錄」？</summary><p>在賣場看到特價，用手機打開<a href="scan.html">實價登錄</a>拍下特價牌，系統會自動認出商品編號、原價、折扣和期限，確認後按「登錄這個價格」。你會馬上看到比線上便宜多少、會員護照有沒有更低價；登錄的價格會留在商品頁，之後大家要買之前都能拿來比價。照片只在你的手機上辨識，不會上傳，也不會公開你的任何資料。</p></details>
  <details><summary>網友登錄的價格準嗎？</summary><p>都是網友在賣場拍的特價牌，系統會自動檢查（商品編號、原價減折扣等於特價、特價期限還沒過、價格跟官網差不多），但沒有人工查證，所以標示「僅供參考」，並顯示幾個人登錄過。登錄後，網站白天每 3 小時更新一次就會出現。首頁到期自動下架（牌子沒寫期限的保留 7 天），之後會留在商品頁的「網友實價登錄」，和官方紀錄分開，方便之後比價。看到錯的，可以在商品頁按「回報錯誤」，累積 3 次以上會自動隱藏，管理者也會檢查。實際以賣場現場為準。</p></details>
  <details><summary>價格紀錄為什麼很短？</summary><p>本站從 2026/11/26 開始記錄線上價格、2026/11/30 開始保存會員護照的賣場特價，之後持續累積。記錄越久，越能看出現在的價格是高還是低、多久特價一次。</p></details>
</section>

</div>
<script type="application/json" id="deal-data">{safe_json(deals)}</script>
<script type="application/json" id="cat-data">{safe_json(CAT_LABELS_ALL)}</script>
<script>{INDEX_JS}</script>
<script>{TRACK_JS}</script>
<script>{NOTIFY_JS}</script>
<template id="notify-tpl">{notify_form("__CODE__", "__NAME__", with_script=False, root="")}</template>
"""
    desc = (f"好市多賣場特價 {n_store} 件、線上特價 {stats['promo']} 件，最高折 {stats['max_pct']:.0f}%。"
            "每天自動整理會員護照與線上購物優惠，標出省多少、還剩幾天，附價格紀錄。")
    with open(os.path.join(root_out, "index.html"), "w", encoding="utf-8") as f:
        f.write(page(f"好市多特價整理（賣場＋線上）｜{SITE_NAME}", body, desc, SITE_BASE + "/", ""))
