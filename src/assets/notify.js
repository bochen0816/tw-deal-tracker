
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
    show('已送出。第一次使用的話，請到信箱點「確認訂閱」（沒看到請查垃圾郵件）。下次特價或再降價時會寄信給你。');
    f.reset();
  } catch (err) {
    show('送出失敗，請稍後再試。', true);
  } finally { btn.disabled = false; }
});
