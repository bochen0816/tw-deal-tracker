// 寄信後的醒目提示：顯示寄到哪個信箱（方便發現打錯），並列出找不到信時要看的地方
function mailNotice(box, email, title, sentTo, tail) {
  const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text) n.textContent = text; return n; };
  box.className = 'msg mail-notice'; box.textContent = '';
  box.appendChild(el('p', 'mn-title', '✉️ ' + title));
  const p = el('p', '', sentTo + '：'); p.appendChild(el('b', '', email)); p.appendChild(document.createTextNode('信箱打錯了？重新輸入送出一次就好。'));
  box.appendChild(p);
  box.appendChild(el('p', 'mn-sub', '找不到信？'));
  const ul = el('ul');
  ['Gmail 請看「促銷內容」或「最新快訊」分頁', '查一下垃圾郵件', '在信箱搜尋「先別買」'].forEach(t => ul.appendChild(el('li', '', t)));
  box.appendChild(ul);
  if (tail) box.appendChild(el('p', 'mn-tail', tail));
  box.setAttribute('role', 'status');
  box.scrollIntoView({behavior: 'smooth', block: 'nearest'});
}

// 記住「這台裝置上哪些 email 已經確認過訂閱」，下次訂閱可以馬上顯示結果。
// 只存 email 的雜湊值（看不出原本的 email），不存 email 本身。
var OK_KEY = 'waitbuy-ok';
async function emailKey(email) {
  try {
    const buf = await crypto.subtle.digest('SHA-256', new TextEncoder().encode('waitbuy:' + email.trim().toLowerCase()));
    return Array.from(new Uint8Array(buf).slice(0, 8), b => b.toString(16).padStart(2, '0')).join('');
  } catch (e) { return ''; }
}
function okList() { try { return JSON.parse(localStorage.getItem(OK_KEY) || '[]'); } catch (e) { return []; } }
async function markConfirmed(email, yes) {
  const k = await emailKey(email); if (!k) return;
  const l = okList().filter(x => x !== k); if (yes) l.push(k);
  try { localStorage.setItem(OK_KEY, JSON.stringify(l.slice(-20))); } catch (e) { /* 無痕模式等略過 */ }
}
async function isConfirmed(email) { const k = await emailKey(email); return !!k && okList().includes(k); }
