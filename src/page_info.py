"""說明頁：通知怎麼用、隱私權。"""
from __future__ import annotations


from site_config import CONTACT_EMAIL, GA_ID, RECAPTCHA_SITE_KEY, SITE_NAME, SUBSCRIBE_URL, asset, esc


MANAGE_JS = asset("mail_notice.js") + asset("manage.js")


def notify_help_body() -> str:
    """特價通知的使用說明＋「管理我的追蹤」表單。"""
    return f"""<div class="wrap legal">
<h1>特價通知怎麼用</h1>
<p>不用註冊。留下 email，你追蹤的好市多商品有新特價或再降價時，寄信通知你。</p>

<h2>訂閱步驟</h2>
<ol>
<li><b>選商品</b>：在商品頁按「通知我」上方的欄位，或在<a href="index.html#track">首頁「追蹤想買的商品」</a>貼上好市多官網的商品網址、輸入賣場價格牌上的商品編號。</li>
<li><b>輸入 email，按「通知我」</b>。</li>
<li><b>到信箱按「確認訂閱」</b>：只有第一次需要。沒收到請查「垃圾郵件」或「促銷內容」，找到後按「這不是垃圾郵件」，之後的通知比較不會被擋。7 天內沒確認，資料會自動刪除。</li>
<li><b>等通知</b>：確認後就完成了。同一個 email 之後再追蹤其他商品，不用再確認。</li>
</ol>

<h2>會收到什麼信</h2>
<ul>
<li>只通知<b>之後</b>的新特價或再降價。訂閱當下已經在特價的，不會另外寄信。</li>
<li>同一個特價只通知一次；特價結束後再特價，或特價中又降價，才會再寄。</li>
<li>一天最多一封，好幾件商品同一天特價時合併成一封，每天早上寄出。</li>
<li>信裡有特價價格、賣場和線上比價、特價到哪天，以及價格紀錄的連結。不會寄廣告。</li>
</ul>

<h2 id="manage">查看或取消追蹤</h2>
<ul>
<li><b>通知信下方</b>：「不再追蹤這件」「管理追蹤清單」「取消訂閱」，按下就生效。</li>
<li><b>確認信</b>：裡面的「管理我的追蹤」可以看到目前追蹤的所有商品，每件都能取消。</li>
<li><b>找不到信</b>：在下面輸入 email，我們把管理連結寄到這個信箱。為了保護隱私，追蹤清單只會寄到信箱，不會直接顯示在網頁上。</li>
</ul>
<section class="notify manage">
<form class="manage-form" data-url="{esc(SUBSCRIBE_URL)}" novalidate>
<input name="email" type="email" inputmode="email" autocomplete="email" placeholder="訂閱時用的 email" aria-label="Email" required>
<button type="submit">寄管理連結給我</button></form>
<p class="msg" role="status" aria-live="polite"></p>
</section>
<p><b>停止追蹤</b>：不再通知某幾件（可以勾選多件，也可以全選），email 會保留，之後追蹤新商品不用再確認。<br><b>取消訂閱</b>：刪除你的 email 和所有追蹤資料，之後不會再收到任何信；想再收通知要重新確認 email。</p>

<h2>其他</h2>
<ul>
<li>一個 email 最多追蹤 50 件商品。</li>
<li>價格每天清晨更新一次；實際價格、庫存與活動條件以好市多官網和賣場現場為準。</li>
<li>資料怎麼處理，請看<a href="privacy.html">隱私權與通知說明</a>。</li>
</ul>
</div>
<script>{MANAGE_JS}</script>"""


FEEDBACK_JS = asset("feedback.js")
MY_JS = asset("my.js")


def my_body() -> str:
    """信件連結的落地頁：確認訂閱、查看與取消追蹤（在背景呼叫通知後台，信裡不放 script.google.com）。"""
    return (f'<div class="wrap"><section class="mypage" id="my" data-url="{esc(SUBSCRIBE_URL)}" aria-live="polite">'
            '<h1>處理中…</h1><p class="lead">正在連線到通知後台，請稍候。</p></section></div>'
            '<noscript><div class="wrap"><p>這個頁面需要開啟 JavaScript。</p></div></noscript>' + MY_JS)


def feedback_body() -> str:
    """意見回饋表單：類型、內容（必填）、email（選填）；隱藏欄位擋機器人，有設定金鑰時加 reCAPTCHA v3。"""
    types = "".join(f"<option>{t}</option>" for t in ("資料錯誤", "功能建議", "使用問題", "其他"))
    cap = (f'<script src="https://www.google.com/recaptcha/api.js?render={esc(RECAPTCHA_SITE_KEY)}" async defer></script>'
           if RECAPTCHA_SITE_KEY else "")
    cap_note = ("<p class='fine'>本表單使用 Google reCAPTCHA 防止機器人，適用 Google 的"
                "<a href='https://policies.google.com/privacy'>隱私權政策</a>與<a href='https://policies.google.com/terms'>服務條款</a>。</p>"
                if RECAPTCHA_SITE_KEY else "")
    return f"""<div class="wrap"><section class="feedback">
<h1>意見回饋</h1>
<p class="lead">看到資料錯誤、辨識不準，或有想要的功能，都可以告訴我們。</p>
<form id="fb-form" data-url="{esc(SUBSCRIBE_URL)}" data-key="{esc(RECAPTCHA_SITE_KEY)}">
  <label>類型<select name="type">{types}</select></label>
  <label>內容<textarea name="message" rows="6" maxlength="2000" required placeholder="例如：某件商品的價格跟賣場不一樣、拍照辨識錯了哪個數字…"></textarea></label>
  <label>email（選填，想要回覆再填）<input name="email" type="email" autocomplete="email" maxlength="120"></label>
  <input type="hidden" name="page">
  <label class="hp" aria-hidden="true">網站<input name="website" tabindex="-1" autocomplete="off"></label>
  <p><button type="submit" class="primary">送出</button></p>
  <p class="msg" id="fb-msg" role="status" aria-live="polite"></p>
  <p class="fine">只會收到你填的內容、選填的 email，以及你從哪一頁點進來。email 只用來回覆這則意見，詳見<a href="privacy.html#feedback">隱私權說明</a>。</p>
  {cap_note}
</form></section></div>{cap}{FEEDBACK_JS}"""


def privacy_body() -> str:
    """依個資法第 8 條應告知事項撰寫：蒐集者、目的、類別、期間／地區／對象／方式、權利、不提供的影響。"""
    cookie_note = ("網站使用 Google Analytics 統計瀏覽情形，詳見下方「網站流量統計」。" if GA_ID
                   else "網站本身不使用追蹤 Cookie。")
    ga_section = ("" if not GA_ID else
                  "<h2>網站流量統計</h2><p>本站使用 Google Analytics 了解網站的使用情形（例如瀏覽了哪些頁面、從哪裡連進來），"
                  "它會用 Cookie 記錄匿名的瀏覽資料，不會取得你的姓名或 email，也不會和特價通知的資料連結。"
                  "資料由 Google 處理，可能存放在台灣以外。你可以在瀏覽器封鎖 Cookie，或安裝 "
                  "<a href=\"https://tools.google.com/dlpage/gaoptout\" rel=\"noopener\">Google Analytics 停用外掛程式</a> 拒絕統計，"
                  "不影響網站使用。</p>")
    contact = (f'寄信到 <a href="mailto:{esc(CONTACT_EMAIL)}">{esc(CONTACT_EMAIL)}</a>，或' if CONTACT_EMAIL else "")
    return f"""<div class="wrap legal">
<h1>隱私權與通知說明</h1>
<p>本站「{esc(SITE_NAME)}」是個人製作的好市多特價整理網站，與好市多（Costco）沒有任何關係。以下說明「有特價時通知我」功能如何處理你的資料。</p>
<h2>一、誰蒐集你的資料</h2>
<p>{esc(SITE_NAME)}（個人經營）。聯絡方式：{contact}直接回覆任一封通知信。</p>
<h2>二、蒐集的目的</h2>
<p>寄送你追蹤商品的特價通知，以及第一次訂閱的確認信。不會用來寄廣告，也不會用在其他目的。</p>
<h2>三、蒐集哪些資料</h2>
<ul><li>你填寫的 email。</li><li>你追蹤的商品編號與名稱、訂閱狀態、訂閱時間。</li></ul>
<p>不需要註冊，不蒐集姓名、電話、地址或付款資料。{cookie_note}</p>
<h2>四、使用的期間、地區、對象與方式</h2>
<ul><li>期間：從訂閱開始，到你取消為止。取消訂閱時，你的 email 會立即刪除；送出後 7 天內沒有確認的訂閱，會自動刪除。</li>
<li>地區：資料存放在 Google 的雲端服務（Google 試算表），伺服器可能位於台灣以外。</li>
<li>對象：只有本站使用。不會出售、出租或提供給第三方；Google 僅提供存放與寄信服務。</li>
<li>方式：每天比對特價資料，有新的特價或再降價時，用 Gmail 寄信給你。</li></ul>
<h2>賣場實價登錄</h2>
<p>照片只在你的手機（瀏覽器）裡辨識，不會上傳到本站或任何地方。選擇「登錄這個價格」時，只會送出商品編號、價格、原價、折扣、特價期限與分店（選填），不包含你的 email、帳號、位置或照片，也不會記錄是誰登錄。登錄的價格會公開顯示在網站上；到期後從後台刪除，但商品、價格、期限、分店與登錄人數會保留在商品頁的「網友實價登錄」，作為價格參考。辨識工具（tesseract.js）的程式與語言檔從 jsDelivr 下載。</p>
<p>按「回報錯誤」時，只會送出商品編號、價格、到期日與你選的原因，不會記錄你是誰。你的瀏覽器會記住哪幾筆你回報過，避免重複回報。</p>
<h2 id="feedback">意見回饋</h2>
<p>填寫<a href="feedback.html">意見回饋</a>時，會收到你選的類型、內容、選填的 email，以及你從哪一頁點進來。email 只用來回覆這則意見，不會加入特價通知，也不會提供給第三方。資料存放在本站管理者的 Google 試算表，保存一年後自動刪除；想提早刪除，可以再用意見回饋告訴我們。為了防止機器人，表單可能使用 Google reCAPTCHA，Google 會依其隱私權政策處理相關資訊。</p>
<h2>五、你的權利與行使方式</h2>
<p>依個人資料保護法第 3 條，你可以查詢或請求閱覽、請求製給複製本、請求補充或更正、請求停止蒐集處理或利用、請求刪除你的資料。</p>
<ul><li>每封通知信都有「管理追蹤清單」「不再追蹤這件」「取消訂閱」連結，按下就生效；確認信裡有「管理我的追蹤」。</li>
<li>找不到信時，到<a href="notify.html#manage">特價通知說明頁</a>輸入 email，管理連結會寄到你的信箱。</li>
<li>其他請求請{contact or "直接"}回覆任一封通知信，我們會盡快處理。</li></ul>
<h2>六、不提供資料的影響</h2>
<p>是否提供 email 由你自由決定。不提供只是收不到特價通知，網站其他功能都可以照常使用。</p>
{ga_section}
<h2>資料來源</h2>
<p>商品、價格與照片來自好市多官網公開資訊與會員護照；實際價格、庫存與活動條件以好市多官網與賣場現場為準。</p>
</div>"""
