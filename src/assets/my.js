<script>{
// 信件裡的「確認訂閱／管理我的追蹤／取消」都連到這頁，由這頁在背景向通知後台處理
const box = document.getElementById('my'), API = box.dataset.url, q = new URLSearchParams(location.search);
const t = q.get('t') || '', a = q.get('a') || 'manage', code = q.get('c') || '';
const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; };
// 後台偶爾較慢：最多等 25 秒；回應不是 JSON（後台出錯的錯誤頁）也當作失敗，不讓畫面卡住
const call = (act, c) => {
  const ctl = new AbortController(), timer = setTimeout(() => ctl.abort(), 25000);
    // 商品編號用 code 傳給後台（Apps Script 不接受名為 c 的參數）；多件用逗號分隔
  return fetch(API + '?' + new URLSearchParams({a: act, t, fmt: 'json', ...(c ? {code: c} : {})}), {signal: ctl.signal})
    .then(r => r.text()).then(s => { try { return JSON.parse(s); } catch (e) { return {ok: false, error: 'server'}; } })
    .catch(e => ({ok: false, error: e.name === 'AbortError' ? 'timeout' : 'network'}))
    .finally(() => clearTimeout(timer));
};
const ERR = {no_token: '連結不完整，請從信件裡的連結開啟。', not_found: '找不到這個訂閱：連結可能已失效，或資料已經刪除。',
             network: '連不上通知後台，請檢查網路後再試一次。', timeout: '通知後台回應太慢，請再試一次。',
             busy: '系統忙碌中，請稍後再試一次。', server: '通知後台發生錯誤，請稍後再試一次。'};
const listUrl = () => 'my.html?' + new URLSearchParams({a: 'manage', t});
function show(title, lines, items) {
  box.textContent = '';
  box.appendChild(el('h1', '', title));
  (lines || []).forEach(l => box.appendChild(el('p', 'lead', l)));
  if (!items) return;
  box.appendChild(el('h2', '', '目前追蹤的商品'));
  if (!items.length) box.appendChild(el('p', 'fine', '目前沒有追蹤任何商品。'));
  // 勾選後一次取消；每件旁邊的「取消追蹤」可以單獨取消
  const bar = el('div', 'mybar'), allBox = el('input'), allLbl = el('label', 'fine');
  allBox.type = 'checkbox'; allLbl.appendChild(allBox); allLbl.append(' 全選');
  const many = el('button', 'linkbtn', '取消勾選的商品'); many.type = 'button'; many.disabled = true;
  const barMsg = el('span', 'fine err');
  bar.append(allLbl, many, barMsg);
  if (items.length > 1) box.appendChild(bar);
  const ul = el('ul', 'mylist'), boxes = [];
  const sync = () => {
    const n = boxes.filter(x => x.checked).length;
    many.disabled = !n; many.textContent = n ? `取消勾選的 ${n} 件` : '取消勾選的商品';
    allBox.checked = n > 0 && n === boxes.length;
  };
  allBox.onchange = () => { boxes.forEach(x => { x.checked = allBox.checked; }); sync(); };
  many.onclick = async () => {
    const picked = items.filter((it, i) => boxes[i].checked);
    if (!picked.length) return;
    many.disabled = true; many.textContent = '取消中…'; barMsg.textContent = '';
    const r = await call('unsubmany', picked.map(it => it.code).join(','));
    if (r.ok) return show('已取消追蹤', ['已取消 ' + picked.length + ' 件商品，不會再寄這些商品的通知。'], r.items);
    sync(); barMsg.textContent = '（' + (ERR[r.error] || '發生錯誤，請稍後再試。') + '）';
  };
  items.forEach(it => {
    const li = el('li');
    if (items.length > 1) {
      const cb = el('input', 'mycheck'); cb.type = 'checkbox'; cb.setAttribute('aria-label', '勾選 ' + it.name);
      cb.onchange = sync; boxes.push(cb); li.appendChild(cb);
    }
    const link = el('a', '', it.name); link.href = 'p/' + encodeURIComponent(it.code) + '.html';
    li.appendChild(link);
    if (it.pending) li.appendChild(el('span', 'fine', '（尚未確認）'));
    const b = el('button', 'linkbtn', '取消追蹤'); b.type = 'button';
    const msg = el('span', 'fine err');
    b.onclick = async () => {
      b.disabled = true; b.textContent = '取消中…'; msg.textContent = '';
      const r = await call('unsub', it.code);
      if (r.ok) return show('已取消追蹤', ['「' + it.name + '」不會再寄通知給你，相關資料已刪除。'], r.items);
      // 失敗時留在清單上，可以直接再按一次
      b.disabled = false; b.textContent = '再試一次'; msg.textContent = '（' + (ERR[r.error] || '發生錯誤，請稍後再試。') + '）';
    };
    li.appendChild(b); li.appendChild(msg); ul.appendChild(li);
  });
  box.appendChild(ul);
  const all = el('button', 'linkbtn danger', '取消全部通知並刪除我的資料'); all.type = 'button';
  all.onclick = () => confirmAll();
  box.appendChild(el('p')).appendChild(all);
  box.appendChild(el('p', 'fine', '之後要查看或取消，可以用確認信裡的「管理我的追蹤」，或任何一封通知信下方的連結。'));
}
function fail(r) {
  show('沒辦法完成', [ERR[r.error] || '發生錯誤，請稍後再試。']);
  if (r.error === 'no_token' || r.error === 'not_found') { box.appendChild(el('p')).appendChild(homeLink()); return; }
  const again = el('button', 'primary', '重新整理再試一次'); again.type = 'button';
  again.onclick = () => { location.href = listUrl(); };
  box.appendChild(again);
  box.appendChild(el('p')).appendChild(homeLink());
}
function homeLink() { const h = el('a', 'more-link', '回到先別買首頁 ›'); h.href = 'index.html'; return h; }
function confirmAll() {
  box.textContent = '';
  box.appendChild(el('h1', '', '取消全部通知？'));
  box.appendChild(el('p', 'lead', '會刪除你的 email 和所有追蹤的商品，之後不會再收到任何特價通知。'));
  const b = el('button', 'primary', '確定取消全部'); b.type = 'button';
  b.onclick = async () => { b.disabled = true; const r = await call('unsuball');
    r.ok ? show('已取消全部通知', ['不會再寄任何特價通知，你的 email 與追蹤清單已全部刪除。']) : fail(r); };
  const back = el('a', 'more-link', '不要取消，回到追蹤清單 ›'); back.href = listUrl();
  box.appendChild(b); box.appendChild(el('p')).appendChild(back);
}
(async () => {
  if (!t) return fail({error: 'no_token'});
  if (a === 'unsuball') return confirmAll();          // 取消全部要再按一次確認，避免誤點
  const r = await call(a === 'confirm' || a === 'unsub' ? a : 'manage', code);
  if (!r.ok) return fail(r);
  // 網址換成「查看清單」：重新整理或按上一頁回來時，不會重複執行確認／取消
  try { history.replaceState(null, '', listUrl()); } catch (e) { /* 舊瀏覽器略過 */ }
  if (r.done === 'confirm') show('訂閱完成 🎉', ['之後追蹤的商品有新特價或再降價時，會寄信到 ' + r.email + '。'], r.items);
  else if (r.done === 'unsub') show('已取消追蹤', ['這件商品不會再寄通知給你，相關資料已刪除。'], r.items);
  else show('你的追蹤清單', ['通知會寄到 ' + r.email + '。'], r.items);
})();
}</script>
