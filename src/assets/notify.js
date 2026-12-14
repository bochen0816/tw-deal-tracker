// 開始輸入 email 時先叫醒通知後台（Apps Script 閒置後第一次要多等幾秒），送出時就比較快
document.addEventListener('focusin', e => {
  const f = e.target.closest && e.target.closest('form.notify-form');
  if (!f || !f.dataset.url || f.dataset.warm) return;
  f.dataset.warm = '1';
  fetch(f.dataset.url + '?a=ping').catch(() => {});
  // reCAPTCHA 只在有人開始輸入 email 時才載入，不拖慢每一頁
  if (f.dataset.key && !window.grecaptcha && !document.getElementById('recaptcha-js')) {
    const s = document.createElement('script'); s.id = 'recaptcha-js'; s.async = true;
    s.src = 'https://www.google.com/recaptcha/api.js?render=' + encodeURIComponent(f.dataset.key);
    document.head.appendChild(s);
  }
});
function recaptchaToken(key) {
  return new Promise(done => {
    const t = setTimeout(() => done(''), 3000);
    const go = () => { try { grecaptcha.ready(() => grecaptcha.execute(key, {action: 'subscribe'}).then(x => { clearTimeout(t); done(x); }, () => done(''))); } catch (e) { done(''); } };
    if (window.grecaptcha) return go();
    let n = 0; const iv = setInterval(() => { if (window.grecaptcha) { clearInterval(iv); go(); } else if (++n > 25) clearInterval(iv); }, 100);
  });
}
document.addEventListener('submit', async e => {
  const f = e.target.closest('form.notify-form');
  if (!f) return;
  e.preventDefault();
  const msg = f.parentElement.querySelector('.msg');
  const show = (t, err) => { msg.textContent = t; msg.className = 'msg' + (err ? ' err' : ''); };
  const email = f.email.value.trim();
  if (!/^[^\s@]+@[^\s@]+\.[A-Za-z]{2,}$/.test(email)) { show('Email 格式好像不對，再確認一下。', true); return; }
  if (!f.dataset.url) { show('通知功能準備中，即將開放。', true); return; }
  const btn = f.querySelector('button'), label = btn.textContent;
  btn.disabled = true; btn.textContent = '送出中…'; show('');
  const root = (f.closest('[data-root]') || {dataset: {}}).dataset.root || (location.pathname.includes('/p/') ? '../' : '');
  const listLine = () => {   // 查看目前追蹤哪些商品（原本的「寄管理連結」功能）
    const p = document.createElement('p'); p.className = 'mn-tail';
    p.append('想看目前追蹤了哪些商品？到「');
    const a = document.createElement('a'); a.href = root + 'notify.html#manage'; a.textContent = '查看或取消追蹤';
    p.append(a, '」輸入 email，追蹤清單會寄到你的信箱。');
    msg.appendChild(p);
  };
  // 這台裝置之前確認過的信箱：先顯示「已加入」，背景再跟後台確認（後台約 2–4 秒）
  const quick = await isConfirmed(email);
  const okMsg = added => {
    show(added ? '✓ 已加入追蹤。這個信箱之前已經確認過，不用再收確認信；之後這件特價或再降價時會寄信給你。'
               : '✓ 這件商品已經在追蹤了，不會重複加入。');
    listLine();
  };
  if (quick) { okMsg(true); btn.disabled = false; btn.textContent = label; f.reset(); }
  else show('送出中…約 2–3 秒');
  let r = null, token = '';
  // 已確認過的信箱不需要 reCAPTCHA（後台只對第一次出現的信箱檢查）；最多等 3 秒，拿不到也照送
  if (!quick && f.dataset.key) token = await recaptchaToken(f.dataset.key);
  try {
    const res = await fetch(f.dataset.url, {method: 'POST', headers: {'Content-Type': 'text/plain;charset=utf-8'},
      body: JSON.stringify({email, code: f.dataset.code, name: f.dataset.name, token})});
    try { r = await res.json(); } catch (err) { r = null; }
  } catch (err) {
    show(quick ? '剛才沒有加入成功（連不上通知後台），請再送出一次。' : '送出失敗，請檢查網路後再試一次。', true);
    btn.disabled = false; btn.textContent = label; return;
  }
  btn.disabled = false; btn.textContent = label;
  // GA 事件：追蹤商品（status：active＝已確認的信箱直接生效、pending＝等確認信）
  if (r && r.ok) window.gtag && gtag('event', r.added === false ? 'subscribe_duplicate' : 'subscribe', {item_id: f.dataset.code, sub_status: r.status});
  if (r && !r.ok) {
    show({too_many: '這個信箱追蹤的商品已達上限（50 件），請先停止追蹤一些再加。',
          bad_email: 'Email 格式好像不對，再確認一下。',
          captcha: '系統判斷可能是機器人，請重新整理頁面再試一次。',
          mail_limit: '今天寄出的確認信已達上限，請明天再試。已確認過的信箱不受影響。',
          busy: '系統忙碌中，請稍後再試一次。'}[r.error] || '沒有加入成功，請稍後再試。', true);
    return;
  }
  if (r && r.status === 'active') {
    markConfirmed(email, true);
    if (!quick || !r.added) okMsg(r.added);
    if (!quick) f.reset();
    return;
  }
  if (r && r.status === 'pending') markConfirmed(email, false);
  if (r && r.status === 'pending' && !r.mailed) {
    mailNotice(msg, email, '還差一步：到信箱點「確認訂閱」', '確認信剛剛已經寄到',
      '為了不重複寄信，10 分鐘內不會再寄一次。確認後，這件商品也會一起開始追蹤。');
  } else {
    mailNotice(msg, email, '最後一步：到信箱點「確認訂閱」', '我們剛寄了一封確認信到',
      '確認後，下次特價或再降價就會寄信給你；之後再追蹤其他商品不用再確認。7 天內沒確認，這筆訂閱會自動刪除。');
  }
  listLine(); f.reset();
});
