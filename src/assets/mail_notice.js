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
