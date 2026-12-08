<script>{
// 信件裡的「確認訂閱／管理我的追蹤／取消」都連到這頁，由這頁在背景向通知後台處理
const box = document.getElementById('my'), API = box.dataset.url, q = new URLSearchParams(location.search);
const t = q.get('t') || '', a = q.get('a') || 'manage', code = q.get('c') || '';
const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; };
const call = (act, c) => fetch(API + '?' + new URLSearchParams({a: act, t, fmt: 'json', ...(c ? {c} : {})}))
  .then(r => r.json()).catch(() => ({ok: false, error: 'network'}));
const ERR = {no_token: '連結不完整，請從信件裡的連結開啟。', not_found: '找不到這個訂閱：連結可能已失效，或資料已經刪除。',
             network: '連不上通知後台，請稍後重新整理。'};
function show(title, lines, items) {
  box.textContent = '';
  box.appendChild(el('h1', '', title));
  (lines || []).forEach(l => box.appendChild(el('p', 'lead', l)));
  if (!items) return;
  box.appendChild(el('h2', '', '目前追蹤的商品'));
  if (!items.length) box.appendChild(el('p', 'fine', '目前沒有追蹤任何商品。'));
  const ul = el('ul', 'mylist');
  items.forEach(it => {
    const li = el('li'), link = el('a', '', it.name); link.href = 'p/' + encodeURIComponent(it.code) + '.html';
    li.appendChild(link);
    if (it.pending) li.appendChild(el('span', 'fine', '（尚未確認）'));
    const b = el('button', 'linkbtn', '取消追蹤'); b.type = 'button';
    b.onclick = async () => { b.disabled = true; const r = await call('unsub', it.code);
      r.ok ? show('已取消追蹤', ['「' + it.name + '」不會再寄通知給你，相關資料已刪除。'], r.items) : fail(r); };
    li.appendChild(b); ul.appendChild(li);
  });
  box.appendChild(ul);
  const all = el('button', 'linkbtn danger', '取消全部通知並刪除我的資料'); all.type = 'button';
  all.onclick = () => confirmAll();
  box.appendChild(el('p')).appendChild(all);
  box.appendChild(el('p', 'fine', '之後要查看或取消，可以用確認信裡的「管理我的追蹤」，或任何一封通知信下方的連結。'));
}
function fail(r) { show('沒辦法完成', [ERR[r.error] || '發生錯誤，請稍後再試。']); }
function confirmAll() {
  box.textContent = '';
  box.appendChild(el('h1', '', '取消全部通知？'));
  box.appendChild(el('p', 'lead', '會刪除你的 email 和所有追蹤的商品，之後不會再收到任何特價通知。'));
  const b = el('button', 'primary', '確定取消全部'); b.type = 'button';
  b.onclick = async () => { b.disabled = true; const r = await call('unsuball');
    r.ok ? show('已取消全部通知', ['不會再寄任何特價通知，你的 email 與追蹤清單已全部刪除。']) : fail(r); };
  const back = el('a', 'more-link', '不要取消，回到追蹤清單 ›'); back.href = 'my.html?' + new URLSearchParams({a: 'manage', t});
  box.appendChild(b); box.appendChild(el('p')).appendChild(back);
}
(async () => {
  if (!t) return fail({error: 'no_token'});
  if (a === 'unsuball') return confirmAll();          // 取消全部要再按一次確認，避免誤點
  const r = await call(a === 'confirm' || a === 'unsub' ? a : 'manage', code);
  if (!r.ok) return fail(r);
  if (r.done === 'confirm') show('訂閱完成 🎉', ['之後追蹤的商品有新特價或再降價時，會寄信到 ' + r.email + '。'], r.items);
  else if (r.done === 'unsub') show('已取消追蹤', ['這件商品不會再寄通知給你，相關資料已刪除。'], r.items);
  else show('你的追蹤清單', ['通知會寄到 ' + r.email + '。'], r.items);
})();
}</script>
