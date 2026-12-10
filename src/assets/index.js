
{
const DEALS = JSON.parse(document.getElementById('deal-data').textContent);
const CATS = JSON.parse(document.getElementById('cat-data').textContent);
const IMG = 'https://www.costco.com.tw/medias/sys_master/images/';
const imgSrc = im => im.startsWith('so/') ? 'img/' + im : IMG + im;   // so/：本站從會員護照切的照片
// 只在賣場賣、官網沒有照片的商品：用文字圖說明
const STORE_PH = '<span class="none storeonly"><span class="so-icon">🏬</span><b>賣場限定</b><small>官網沒有販售<br>請到好市多賣場購買</small></span>';
const NOW = Date.now(), DAY = 864e5, PER = 48;
const $ = s => document.querySelector(s);
const fmt = v => v == null ? '' : '$' + Math.round(v).toLocaleString('en-US');
const esc = s => String(s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const left = d => d.e ? (Date.parse(d.e) - NOW) / DAY : null;
const saving = d => d.a || (d.pp ? d.pp - d.p : 0);
const md = s => s ? s.slice(5).replace('-', '/') : '';
const SCOPES = {
  store:     {ch: 's', label: '進行中',   test: d => d.ch === 's' && d.st === 'now'},
  storenext: {ch: 's', label: '即將開始', test: d => d.ch === 's' && d.st === 'next'},
  promo:     {ch: 'o', label: '特價中',   test: d => d.ch === 'o' && d.a},
  soon:      {ch: 'o', label: '即將結束', test: d => d.ch === 'o' && d.a && left(d) !== null && left(d) <= 7},
  drop:      {ch: 'o', label: '最近降價', test: d => d.ch === 'o' && d.d},
  all:       {ch: 'o', label: '所有商品', test: () => true},
  user:      {ch: 'u', label: '進行中',   test: d => d.ch === 'u'},
};
const CH = {s: '會員護照特價（賣場）', o: '線上特價', u: '網友登錄的賣場實價'};
const DEFAULT = DEALS.some(SCOPES.store.test) ? 'store' : DEALS.some(SCOPES.storenext.test) ? 'storenext' : 'promo';
const SORTS = {
  pct:   d => -(d.ap || d.d || 0),
  save:  d => -saving(d),
  end:   d => d.st === 'next' ? Date.parse(d.sd) : d.e ? Date.parse(d.e) : 9e15,
  price: d => d.p,
};
let ALL = null, loading = false;
const st = {scope: DEFAULT, cat: '', q: '', sort: 'pct', page: 1};

function readHash() {
  const h = new URLSearchParams(location.hash.slice(1));
  if (SCOPES[h.get('scope')]) st.scope = h.get('scope');
  if (h.get('cat') && CATS[h.get('cat')]) st.cat = h.get('cat');
  if (h.get('q')) st.q = h.get('q');
  if (SORTS[h.get('sort')]) st.sort = h.get('sort');
  const pg = parseInt(h.get('page'), 10);
  if (pg > 1) st.page = pg;
}
function writeHash() {
  const h = new URLSearchParams();
  if (st.scope !== DEFAULT) h.set('scope', st.scope);
  if (st.cat) h.set('cat', st.cat);
  if (st.q) h.set('q', st.q);
  if (st.sort !== 'pct') h.set('sort', st.sort);
  if (st.page > 1) h.set('page', st.page);
  const s = h.toString();
  history.replaceState(null, '', s ? '#' + s : location.pathname);
}
function source() {
  if (st.scope !== 'all') return DEALS;
  if (ALL) return ALL;
  if (!loading) { loading = true; fetch('all.json').then(r => r.json()).then(j => { ALL = j; render(); }); }
  return null;
}
const norm = s => s.toLowerCase().replace(/['’`]/g, '').replace(/[-_/]+/g, ' ');
function matchQ(d) {
  if (!st.q) return true;
  // 中文品名、英文品名、商品編號都能搜；英文忽略大小寫與撇號（L'Original＝LOriginal）
  const n = norm(d.n + ' ' + (d.en || '') + ' ' + d.c);
  return norm(st.q).split(/\s+/).filter(Boolean).every(t => n.includes(t));
}
// 兩邊都特價時，折扣標籤照較便宜的那邊算
function badgePct(d, pct, was) {
  if (!d.alt) return pct ? Math.round(pct) : 0;
  const best = d.alt.p < d.p ? {p: d.alt.p, b: d.alt.b} : {p: d.p, b: was};
  return best.b ? Math.round((best.b - best.p) / best.b * 100) : 0;
}
function card(d) {
  if (d.ch === 'u') return userCard(d);
  const href = d.ch === 's' && !d.pg ? `https://www.costco.com.tw/search?text=${encodeURIComponent(d.c)}` : `p/${encodeURIComponent(d.c)}.html`;
  const ext = href.startsWith('http') ? ' target="_blank" rel="nofollow noopener"' : '';
  const pct = d.ap || d.d;
  const was = d.a ? d.b : d.pp;
  const dm = d.im && d.im.startsWith('so/');   // 照片取自會員護照 DM
  const img = d.im ? `<img${dm ? ' class="dm"' : ''} src="${esc(imgSrc(d.im))}" alt="" loading="lazy" decoding="async">` : (d.so ? STORE_PH : '<span class="none">沒有照片</span>');
  let meta = '', urgent = false;
  const l = left(d);
  if (d.ch === 's' && d.st === 'next') meta = `${md(d.sd)} 開始`;
  else if (l !== null && d.a) { meta = l < 1 ? '今天結束' : `剩 ${Math.ceil(l)} 天`; urgent = l <= 2; }
  else if (d.d) meta = `${md(d.dc)} 降價，便宜 ${fmt(d.pp - d.p)}`;
  else if (d.low) meta = '本站紀錄最低價';
  return `<a class="card" href="${href}"${ext}>
<div class="ph">${img}${badgePct(d, pct, was) ? `<span class="badge">-${badgePct(d, pct, was)}%</span>` : ''}${d.wk ? '<span class="flag">平日限定</span>' : ''}${d.so && d.im ? '<span class="sotag">賣場限定・官網沒賣</span>' : ''}</div>
<div class="name">${esc(d.n)}</div>${d.en ? `<div class="en" lang="en">${esc(d.en)}</div>` : ''}
${priceBlock(d, was)}
${meta ? `<div class="meta${urgent ? ' urgent' : ''}">${meta}</div>` : ''}</a>`;
}
// 賣場（會員護照）、線上同時特價：卡片上兩個價格都標，較便宜的放上面
function priceBlock(d, was) {
  if (!d.alt) return `<div class="price${was ? ' sale' : ''}">${fmt(d.p)}${was ? `<s>${fmt(was)}</s>` : ''}</div>`;
  const lab = {s: '賣場', o: '線上'};
  const rows = [{ch: d.ch, p: d.p, b: was}, {ch: d.alt.ch, p: d.alt.p, b: d.alt.b}].sort((x, y) => x.p - y.p);
  const diff = rows[1].p - rows[0].p;
  return '<div class="dual">' + rows.map((r, i) => `<div class="drow${i ? '' : ' best'}"><span class="chtag">${lab[r.ch]}</span><b>${fmt(r.p)}</b>${r.b ? `<s>${fmt(r.b)}</s>` : ''}</div>`).join('')
    + `<div class="dnote">${diff > 0 ? `${lab[rows[0].ch]}比${lab[rows[1].ch]}便宜 ${fmt(diff)}` : '賣場、線上同價'}</div></div>`;
}
function userCard(d) {
  const img = d.im ? `<img src="${esc(imgSrc(d.im))}" alt="" loading="lazy" decoding="async">` : '<span class="none">沒有照片</span>';
  const l = left(d), meta = l === null ? '' : l < 1 ? '今天結束' : `剩 ${Math.ceil(l)} 天`;
  const inner = `<div class="ph">${img}${d.ap ? `<span class="badge">-${Math.round(d.ap)}%</span>` : ''}<span class="flag share">網友登錄</span></div>
<div class="name">${esc(d.n)}</div>
<div class="price${d.a ? ' sale' : ''}">${fmt(d.p)}${d.a ? `<s>${fmt(d.b)}</s>` : ''}</div>
${meta ? `<div class="meta${l <= 2 ? ' urgent' : ''}">${meta}</div>` : ''}<div class="meta">${d.sto ? esc(d.sto) + '・' : ''}${d.cnt} 人登錄</div>`;
  return d.pg ? `<a class="card" href="p/${encodeURIComponent(d.c)}.html">${inner}</a>`
    : `<div class="card">${inner}<div class="meta">官網沒有這件，品名取自特價牌</div></div>`;
}
function renderTabs() {
  const ch = SCOPES[st.scope].ch;
  document.querySelectorAll('.seg button').forEach(b => b.setAttribute('aria-pressed', b.dataset.ch === ch));
  $('#title').textContent = CH[ch];
  $('#chnote').hidden = ch !== 'u';
  $('#scopes').innerHTML = Object.entries(SCOPES).filter(([, s]) => s.ch === ch).map(([k, s]) => {
    const n = k === 'all' ? '' : `<small>${DEALS.filter(s.test).length}</small>`;
    return `<button data-scope="${k}" aria-pressed="${k === st.scope}">${s.label}${n}</button>`;
  }).join('');
}
function render() {
  writeHash();
  renderTabs();
  $('#sort').value = st.sort;
  if ($('#q').value !== st.q) $('#q').value = st.q;
  const src = source();
  if (!src) { $('#grid').innerHTML = '<div class="empty">正在載入所有商品…</div>'; $('#pager').innerHTML = ''; return; }
  const scoped = src.filter(d => SCOPES[st.scope].test(d) && matchQ(d));
  const counts = {};
  scoped.forEach(d => counts[d.k] = (counts[d.k] || 0) + 1);
  const keys = Object.keys(CATS).filter(k => counts[k]);
  $('#cats').innerHTML = [`<button data-cat="" aria-pressed="${!st.cat}">全部分類</button>`]
    .concat(keys.map(k => `<button data-cat="${k}" aria-pressed="${st.cat === k}">${esc(CATS[k])}<small>${counts[k]}</small></button>`)).join('');
  const list = scoped.filter(d => !st.cat || d.k === st.cat).sort((a, b) => SORTS[st.sort](a) - SORTS[st.sort](b));
  const scopeName = CH[SCOPES[st.scope].ch] + SCOPES[st.scope].label;
  const pages = Math.max(1, Math.ceil(list.length / PER));
  if (st.page > pages) st.page = pages;
  const filtered = st.scope !== DEFAULT || st.cat || st.q;
  $('#status').innerHTML = `<span>共 ${list.length.toLocaleString('en-US')} 件${pages > 1 ? `，第 ${st.page} / ${pages} 頁` : ''}</span>` +
    (filtered ? '<button id="reset">清除篩選</button>' : '');
  if (!list.length) {
    let offer;
    if (st.scope === 'drop' && !st.q && !st.cat)
      offer = `<p>每天比對價格，比前一次便宜的商品會出現在這裡。</p><button class="more-link" data-go="promo">先看特價中的商品 ›</button>`;
    else if (st.scope === 'store' && !st.q && !st.cat && DEALS.some(SCOPES.storenext.test))
      offer = `<p>這一期賣場特價還沒開始。</p><button class="more-link" data-go="storenext">看即將開始的賣場特價 ›</button>`;
    else if (st.scope === 'user' && !st.q && !st.cat)
      offer = `<p>目前還沒有網友登錄進行中的賣場價格。</p><a class="more-link" href="scan.html">在賣場看到特價？拍一張登錄 ›</a>`;
    else if (st.q && st.scope !== 'all')
      offer = `<p>在「${scopeName}」裡找不到「${esc(st.q)}」。</p><button class="more-link" data-go="all">改搜尋所有商品 ›</button>`;
    else offer = '<p>沒有符合條件的商品，試試其他關鍵字或分類。</p>';
    $('#grid').innerHTML = `<div class="empty">${offer}</div>`;
  } else {
    $('#grid').innerHTML = list.slice((st.page - 1) * PER, st.page * PER).map(card).join('');
  }
  $('#pager').innerHTML = pagerHTML(st.page, pages);
}
function pageNums(cur, total) {
  // 顯示第一頁、最後一頁、目前頁前後各一頁，其餘用「…」
  const keep = new Set([1, total, cur - 1, cur, cur + 1]);
  if (cur <= 3) [2, 3, 4].forEach(n => keep.add(n));
  if (cur >= total - 2) [total - 1, total - 2, total - 3].forEach(n => keep.add(n));
  const nums = [...keep].filter(n => n >= 1 && n <= total).sort((a, b) => a - b);
  const out = [];
  nums.forEach((n, i) => {
    const gap = i ? n - nums[i - 1] : 1;
    if (gap === 2) out.push(n - 1);  // 只隔一頁就直接顯示，不用「…」
    else if (gap > 2) out.push('…');
    out.push(n);
  });
  return out;
}
function pagerHTML(cur, total) {
  if (total <= 1) return '';
  const btn = (n, label, cls = '') => `<button class="${cls}" data-page="${n}"${n === cur && !cls ? ' aria-current="page"' : ''}${cls && (n < 1 || n > total) ? ' disabled' : ''}>${label}</button>`;
  return btn(cur - 1, '‹ 上一頁', 'step') +
    pageNums(cur, total).map(n => n === '…' ? '<span class="gap">…</span>' : btn(n, n)).join('') +
    btn(cur + 1, '下一頁 ›', 'step');
}
function goChannel(ch) {
  st.scope = ch === 's' ? (DEALS.some(SCOPES.store.test) ? 'store' : 'storenext') : ch === 'u' ? 'user' : 'promo';
  st.cat = ''; st.page = 1; render();
}
let timer;
let gaTimer;
$('#q').addEventListener('input', e => {
  clearTimeout(timer); timer = setTimeout(() => { st.q = e.target.value.trim(); st.page = 1; render(); }, 150);
  // GA 事件：搜尋（停止打字 1.5 秒後才記一次，避免每個字都記）
  clearTimeout(gaTimer); gaTimer = setTimeout(() => { const q = e.target.value.trim(); if (q.length >= 2) window.gtag && gtag('event', 'search', {search_term: q}); }, 1500);
});
$('#sort').addEventListener('change', e => { st.sort = e.target.value; st.page = 1; render(); });
$('.seg').addEventListener('click', e => { const b = e.target.closest('button'); if (b) goChannel(b.dataset.ch); });
$('#scopes').addEventListener('click', e => { const b = e.target.closest('button'); if (!b) return; st.scope = b.dataset.scope; st.cat = ''; st.page = 1; if (st.scope === 'soon' || st.scope === 'storenext') st.sort = 'end'; render(); });
$('#cats').addEventListener('click', e => { const b = e.target.closest('button'); if (!b) return; st.cat = b.dataset.cat; st.page = 1; render(); });
$('#pager').addEventListener('click', e => {
  const b = e.target.closest('button[data-page]');
  if (!b || b.disabled) return;
  st.page = +b.dataset.page; render();
  document.getElementById('status').scrollIntoView({block: 'start'});
});
document.addEventListener('click', e => {
  const t = e.target;
  if (t.id === 'reset') { Object.assign(st, {scope: DEFAULT, cat: '', q: '', sort: 'pct', page: 1}); render(); }
  if (t.dataset && t.dataset.go) { st.scope = t.dataset.go; st.cat = ''; st.page = 1; render(); }
  if (t.dataset && t.dataset.goch) { goChannel(t.dataset.goch); }
});
readHash();
render();
}
