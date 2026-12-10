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
// 記住這台裝置上已確認的信箱（只存雜湊值），商品頁訂閱時可以馬上顯示結果；跟 mail_notice.js 同一套
async function markConfirmed(email, yes) {
  try {
    const buf = await crypto.subtle.digest('SHA-256', new TextEncoder().encode('waitbuy:' + email.trim().toLowerCase()));
    const k = Array.from(new Uint8Array(buf).slice(0, 8), b => b.toString(16).padStart(2, '0')).join('');
    const l = JSON.parse(localStorage.getItem('waitbuy-ok') || '[]').filter(x => x !== k); if (yes) l.push(k);
    localStorage.setItem('waitbuy-ok', JSON.stringify(l.slice(-20)));
  } catch (e) { /* 舊瀏覽器、無痕模式略過 */ }
}
// 先更新畫面，背景再跟後台確認（後台約 2–4 秒）；失敗就還原清單並說明哪些沒處理成功
let EMAIL = '';
function saveInBackground(promise, items, names) {
  const s = el('p', 'fine syncing', '正在儲存…'); box.appendChild(s);
  promise.then(r => {
    if (r.ok) { s.textContent = '已儲存 ✓'; s.classList.add('done'); window.gtag && gtag('event', 'unsubscribe_item', {count: names.length}); return; }
    show('沒有停止追蹤成功', [(ERR[r.error] || '發生錯誤，請稍後再試。') + ' 「' + names.join('」「') + '」還在追蹤中，可以再試一次。'], items);
    box.querySelector('h1').classList.add('err-title');
  });
}
function show(title, lines, items) {
  box.textContent = '';
  box.appendChild(el('h1', '', title));
  (lines || []).forEach(l => box.appendChild(el('p', 'lead', l)));
  if (!items) return;
  box.appendChild(el('h2', '', '目前追蹤的商品'));
  if (!items.length) box.appendChild(el('p', 'fine', '目前沒有追蹤任何商品。你的 email 會保留：之後在商品頁按「通知我」就直接追蹤，不用再確認。'));
  // 勾選後一次取消；每件旁邊的「取消追蹤」可以單獨取消
  const bar = el('div', 'mybar'), allBox = el('input'), allLbl = el('label', 'fine');
  allBox.type = 'checkbox'; allLbl.appendChild(allBox); allLbl.append(' 全選');
  // 「取消勾選」容易被看成「把勾勾拿掉」：動作按鈕寫「停止追蹤」，另外有「清除勾選」，送出前再確認一次
  const many = el('button', 'linkbtn danger', '停止追蹤勾選的商品'); many.type = 'button'; many.disabled = true;
  const clear = el('button', 'linkbtn', '清除勾選'); clear.type = 'button'; clear.hidden = true;
  const barMsg = el('span', 'fine err');
  bar.append(allLbl, many, clear, barMsg);
  if (items.length > 1) box.appendChild(bar);
  const ul = el('ul', 'mylist'), boxes = [];
  const sync = () => {
    const n = boxes.filter(x => x.checked).length;
    many.disabled = !n; many.textContent = n ? `停止追蹤勾選的 ${n} 件` : '停止追蹤勾選的商品';
    clear.hidden = !n;
    allBox.checked = n > 0 && n === boxes.length;
  };
  clear.onclick = () => { boxes.forEach(x => { x.checked = false; }); sync(); };
  allBox.onchange = () => { boxes.forEach(x => { x.checked = allBox.checked; }); sync(); };
  many.onclick = () => {
    const picked = items.filter((it, i) => boxes[i].checked);
    if (picked.length) confirmMany(picked);
  };
  // 確認畫面：列出要停止追蹤的商品，按「確定」才送出
  function confirmMany(picked) {
    box.textContent = '';
    box.appendChild(el('h1', '', `停止追蹤這 ${picked.length} 件？`));
    box.appendChild(el('p', 'lead', '之後這些商品特價或降價時，不會再寄信給你' + (picked.length < items.length ? '，其他商品照常通知。' : '。')));
    box.appendChild(el('p', 'fine', '你的 email 會保留：之後在商品頁按「通知我」就直接追蹤，不用再確認。'));
    const ul2 = el('ul', 'mylist'); picked.forEach(it => ul2.appendChild(el('li', '', it.name))); box.appendChild(ul2);
    const go = el('button', 'primary danger', `確定停止追蹤 ${picked.length} 件`); go.type = 'button';
    const back = el('button', 'linkbtn', '先不要，回到清單'); back.type = 'button';
    const m = el('p', 'fine err');
    back.onclick = () => show('你的追蹤清單', [], items);
    go.onclick = () => {
      const p = call('unsubmany', picked.map(it => it.code).join(','));
      show('已停止追蹤', ['已停止追蹤 ' + picked.length + ' 件商品，不會再寄這些商品的通知。', '你的 email 會保留：之後在商品頁按「通知我」就直接追蹤，不用再確認。'],
           items.filter(x => !picked.includes(x)));
      saveInBackground(p, items, picked.map(x => x.name));
    };
    box.appendChild(go); box.appendChild(el('p')).appendChild(back); box.appendChild(m);
  }

  items.forEach(it => {
    const li = el('li');
    if (items.length > 1) {
      const cb = el('input', 'mycheck'); cb.type = 'checkbox'; cb.setAttribute('aria-label', '勾選 ' + it.name);
      cb.onchange = sync; boxes.push(cb); li.appendChild(cb);
    }
    const link = el('a', '', it.name); link.href = 'p/' + encodeURIComponent(it.code) + '.html';
    li.appendChild(link);
    if (it.pending) li.appendChild(el('span', 'fine', '（尚未確認）'));
    const b = el('button', 'linkbtn', '停止追蹤'); b.type = 'button';
    const msg = el('span', 'fine err');
    b.onclick = () => {
      const p = call('unsub', it.code);
      show('已停止追蹤', ['「' + it.name + '」不會再寄通知給你。'], items.filter(x => x !== it));
      saveInBackground(p, items, [it.name]);
    };
    li.appendChild(b); li.appendChild(msg); ul.appendChild(li);
  });
  box.appendChild(ul);
  box.appendChild(el('p', 'fine', '之後要查看或停止追蹤，可以用確認信裡的「管理我的追蹤」，或任何一封通知信下方的連結。'));
  // 「取消訂閱」跟上面的「停止追蹤」分開：這個會刪除 email，之後要再收通知得重新確認
  const sec = el('section', 'unsubbox');
  sec.appendChild(el('h2', '', '取消訂閱'));
  sec.appendChild(el('p', 'unsub-lead', '不想再收到任何信時使用。'));
  const facts = el('ul', 'unsub-list');
  ['刪除你的 email 和全部追蹤紀錄', '之後不會再收到任何信', '想再收通知，要重新確認 email'].forEach(t => facts.appendChild(el('li', '', t)));
  sec.appendChild(facts);
  const tip = el('p', 'unsub-tip');
  tip.append('只想少追蹤幾件？用上方的「停止追蹤」就好，email 會保留。');
  sec.appendChild(tip);
  const all = el('button', 'unsub-btn', '取消訂閱並刪除資料'); all.type = 'button';
  all.onclick = () => confirmAll();
  sec.appendChild(all);
  box.appendChild(sec);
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
  box.appendChild(el('h1', '', '取消訂閱？'));
  box.appendChild(el('p', 'lead', '會刪除你的 email 和所有追蹤的商品，之後不會再收到任何信。以後想再收通知，要重新輸入 email 並確認。'));
  box.appendChild(el('p', 'fine', '只想停止追蹤某些商品、email 先留著的話，回到追蹤清單勾選後按「停止追蹤」。'));
  const b = el('button', 'primary', '確定取消訂閱'); b.type = 'button';
  b.onclick = async () => { b.disabled = true; const r = await call('unsuball');
    if (r.ok && EMAIL) markConfirmed(EMAIL, false);
    if (r.ok) window.gtag && gtag('event', 'unsubscribe_all');   // GA 事件：取消訂閱
    r.ok ? show('已取消訂閱', ['你的 email 與追蹤清單已全部刪除，不會再收到任何信。']) : fail(r); };
  const back = el('a', 'more-link', '先不要，回到追蹤清單 ›'); back.href = listUrl();
  box.appendChild(b); box.appendChild(el('p')).appendChild(back);
}
(async () => {
  if (!t) return fail({error: 'no_token'});
  if (a === 'unsuball') return confirmAll();          // 取消訂閱要再按一次確認，避免誤點
  const r = await call(a === 'confirm' || a === 'unsub' ? a : 'manage', code);
  if (!r.ok) return fail(r);
  EMAIL = r.email || '';
  if (EMAIL && (r.done === 'confirm' || (r.items.length && !r.items.some(i => i.pending)))) markConfirmed(EMAIL, true);
  // 網址換成「查看清單」：重新整理或按上一頁回來時，不會重複執行確認／取消
  try { history.replaceState(null, '', listUrl()); } catch (e) { /* 舊瀏覽器略過 */ }
  if (r.done === 'confirm') show('訂閱完成 🎉', ['之後追蹤的商品有新特價或再降價時，會寄信到 ' + r.email + '。'], r.items);
  else if (r.done === 'unsub') show('已停止追蹤', ['這件商品不會再寄通知給你。'], r.items);
  else show('你的追蹤清單', ['通知會寄到 ' + r.email + '。'], r.items);
})();
}</script>
