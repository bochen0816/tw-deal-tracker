document.addEventListener('submit', async e => {
  const f = e.target.closest('form.notify-form');
  if (!f) return;
  e.preventDefault();
  const msg = f.parentElement.querySelector('.msg');
  const show = (t, err) => { msg.textContent = t; msg.className = 'msg' + (err ? ' err' : ''); };
  const email = f.email.value.trim();
  if (!/^[^\s@]+@[^\s@]+\.[A-Za-z]{2,}$/.test(email)) { show('Email 格式好像不對，再確認一下。', true); return; }
  if (!f.dataset.url) { show('通知功能準備中，即將開放。', true); return; }
  const btn = f.querySelector('button'); btn.disabled = true;
  try {
    await fetch(f.dataset.url, {method: 'POST', mode: 'no-cors', headers: {'Content-Type': 'text/plain;charset=utf-8'},
      body: JSON.stringify({email, code: f.dataset.code, name: f.dataset.name})});
    mailNotice(msg, email, '最後一步：到信箱點「確認訂閱」',
      '我們剛寄了一封確認信到', '確認後，下次特價或再降價就會寄信給你；之前已經確認過這個信箱的話，不用再確認。7 天內沒確認，這筆訂閱會自動刪除。');
    f.reset();
  } catch (err) {
    show('送出失敗，請稍後再試。', true);
  } finally { btn.disabled = false; }
});
