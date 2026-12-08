
{
const $ = s => document.querySelector(s);
const IMG = 'https://www.costco.com.tw/medias/sys_master/images/';
const imgSrc = im => im.startsWith('so/') ? 'img/' + im : IMG + im;
const fmt = v => '$' + Math.round(v).toLocaleString('en-US');
const esc = s => String(s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
let LOOKUP = null;
function parseCode(s) {
  s = (s || '').trim();
  const m = s.match(/\/p\/(\d{3,9})(?:[/?#]|$)/);
  if (m) return m[1];
  const d = s.replace(/[\s#]/g, '');
  return /^\d{3,9}$/.test(d) ? d : null;
}
function formFor(code, name) {
  const tpl = document.getElementById('notify-tpl').innerHTML;
  return tpl.split('__CODE__').join(esc(code)).split('__NAME__').join(esc(name));
}
$('#track-find').addEventListener('submit', async e => {
  e.preventDefault();
  const msg = $('#track-msg'), box = $('#track-result');
  const code = parseCode($('#track-q').value);
  box.hidden = true; msg.className = 'msg';
  if (!code) { msg.textContent = '請貼上好市多商品網址（網址裡有 /p/ 和一串數字），或輸入商品編號數字。'; msg.className = 'msg err'; return; }
  msg.textContent = '查詢中…';
  try { LOOKUP = LOOKUP || await fetch('lookup.json').then(r => r.json()); }
  catch (err) { msg.textContent = '查詢失敗，請稍後再試。'; msg.className = 'msg err'; return; }
  const hit = LOOKUP[code];
  msg.textContent = '';
  if (hit) {
    const [name, img, price, deal] = hit;
    box.innerHTML = `<div class="trackcard"><div class="ph">${img ? `<img src="${esc(imgSrc(img))}" alt="">` : '<span class="none">沒有照片</span>'}</div>
<div><p class="lbl">是這件嗎？商品編號 ${esc(code)}</p><a class="tname" href="p/${encodeURIComponent(code)}.html">${esc(name)}</a>
<div class="tprice">${price != null ? '線上 ' + fmt(price) : '線上未公開價格'}</div>
${deal ? `<p class="fine">${esc(deal)}。現在的特價不會再寄，下次特價或再降價才通知。</p>` : '<p class="fine">目前沒有特價，有特價時會通知你。</p>'}
</div></div>` + formFor(code, name);
  } else {
    box.innerHTML = `<div class="trackcard none-found"><div><p class="lbl">商品編號 ${esc(code)}</p>
<p>線上商品裡找不到這個編號，可能是只在賣場販售的商品，或編號輸入錯誤。</p>
<p class="fine">仍可以訂閱：只要它出現在會員護照的賣場特價，一樣會通知你。請先確認編號沒有打錯。</p></div></div>` + formFor(code, '商品 ' + code);
  }
  box.hidden = false;
});
}
