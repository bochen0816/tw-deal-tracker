// 開始輸入 email 時先叫醒通知後台（Apps Script 閒置後第一次要多等幾秒），送出時就比較快
document.addEventListener('focusin', e => {
  const f = e.target.closest && e.target.closest('form.notify-form');
  if (!f || !f.dataset.url || f.dataset.warm) return;
  f.dataset.warm = '1';
  fetch(f.dataset.url + '?a=ping').catch(() => {});
});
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
  let r = null;
  try {
    const res = await fetch(f.dataset.url, {method: 'POST', headers: {'Content-Type': 'text/plain;charset=utf-8'},
      body: JSON.stringify({email, code: f.dataset.code, name: f.dataset.name})});
    try { r = await res.json(); } catch (err) { r = null; }
  } catch (err) {
    show('送出失敗，請檢查網路後再試一次。', true); btn.disabled = false; btn.textContent = label; return;
  }
  btn.disabled = false; btn.textContent = label;
  if (r && !r.ok) {
    show(r.error === 'too_many' ? '這個信箱追蹤的商品已達上限（50 件），請先取消一些再加。'
      : r.error === 'bad_email' ? 'Email 格式好像不對，再確認一下。' : '送出失敗，請稍後再試。', true);
    return;
  }
  if (r && r.status === 'active') {
    show(r.added ? '✓ 已加入追蹤。這個信箱之前已經確認過，不用再收確認信；之後這件特價或再降價時會寄信給你。'
                 : '✓ 這件商品已經在追蹤了，不會重複加入。');
    listLine(); f.reset(); return;
  }
  if (r && r.status === 'pending' && !r.mailed) {
    mailNotice(msg, email, '還差一步：到信箱點「確認訂閱」', '確認信剛剛已經寄到',
      '為了不重複寄信，10 分鐘內不會再寄一次。確認後，這件商品也會一起開始追蹤。');
  } else {
    mailNotice(msg, email, '最後一步：到信箱點「確認訂閱」', '我們剛寄了一封確認信到',
      '確認後，下次特價或再降價就會寄信給你；之後再追蹤其他商品不用再確認。7 天內沒確認，這筆訂閱會自動刪除。');
  }
  listLine(); f.reset();
});
