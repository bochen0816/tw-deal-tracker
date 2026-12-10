<script>{
const f = document.getElementById('fb-form'), msg = document.getElementById('fb-msg'), KEY = f.dataset.key;
const q = new URLSearchParams(location.search);
if (q.get('type')) f.type.value = q.get('type');
f.page.value = q.get('from') || document.referrer.replace(/^https?:\/\/[^/]+/, '') || '';
const say = (t, err) => { msg.textContent = t; msg.className = 'msg' + (err ? ' err' : ''); };
const ERR = {too_short: '內容至少寫 3 個字。', too_long: '內容太長了，請精簡到 2000 字內。', bad_email: 'email 格式不對，不想填可以留空。',
             captcha: '系統判斷可能是機器人，請重新整理頁面再試一次。', busy: '今天的回饋太多了，請明天再試。'};
f.addEventListener('submit', async e => {
  e.preventDefault();
  const btn = f.querySelector('button'); btn.disabled = true; say('送出中…');
  try {
    let token = '';
    if (KEY && window.grecaptcha) token = await new Promise(r => grecaptcha.ready(() => grecaptcha.execute(KEY, {action: 'feedback'}).then(r)));
    const body = {a: 'feedback', type: f.type.value, message: f.message.value, email: f.email.value.trim(), page: f.page.value, hp: f.website.value, token};
    const res = await fetch(f.dataset.url, {method: 'POST', headers: {'Content-Type': 'text/plain;charset=utf-8'}, body: JSON.stringify(body)});
    const j = await res.json().catch(() => ({ok: true}));
    if (!j.ok) { say(ERR[j.error] || '送出失敗，請稍後再試。', true); btn.disabled = false; return; }
    window.gtag && gtag('event', 'feedback_submit', {feedback_type: body.type});   // GA 事件：意見回饋
    f.reset(); say(body.email ? '收到了，謝謝！需要回覆時會寄到你留的信箱。' : '收到了，謝謝你的意見！');
  } catch (_) { say('送出失敗，請稍後再試。', true); }
  btn.disabled = false;
});
}</script>