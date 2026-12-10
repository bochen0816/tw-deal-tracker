<script>{
const box = document.querySelector('.chartbox.community'), url = box && box.dataset.url;
const form = box && box.querySelector('.flagform');   // 沒有網友登錄的商品頁沒有這個表單
if (box && url && form) {
  const msg = form.querySelector('p');
  let done = []; try { done = JSON.parse(localStorage.getItem('waitbuy-flags') || '[]'); } catch (_) {}
  let cur = null, row = null;
  box.querySelectorAll('.flagbtn').forEach(b => {
    if (done.includes(box.dataset.code + '|' + b.dataset.k)) { b.textContent = '已回報'; b.disabled = true; }
    b.onclick = () => {
      if (row) row.remove();
      cur = b; row = document.createElement('tr'); const td = document.createElement('td'); td.colSpan = 2;
      msg.textContent = '這筆登錄哪裡不對？'; form.hidden = false; td.appendChild(form); row.appendChild(td);
      b.closest('tr').after(row);
    };
  });
  form.querySelectorAll('[data-r]').forEach(r => r.onclick = async () => {
    const [p, e] = cur.dataset.k.split('|');
    form.querySelectorAll('button').forEach(x => x.disabled = true);
    try {
      await fetch(url, {method: 'POST', mode: 'no-cors', headers: {'Content-Type': 'text/plain;charset=utf-8'},
        body: JSON.stringify({a: 'flag', code: box.dataset.code, price: p, end: e, reason: r.dataset.r})});
      done.push(box.dataset.code + '|' + cur.dataset.k);
      try { localStorage.setItem('waitbuy-flags', JSON.stringify(done.slice(-200))); } catch (_) {}
      cur.textContent = '已回報，謝謝'; cur.disabled = true;
      window.gtag && gtag('event', 'flag_report', {item_id: box.dataset.code, reason: r.dataset.r});   // GA 事件：回報錯誤
      form.hidden = true; box.appendChild(form); row.remove(); row = null;
    } catch (_) { msg.textContent = '送出失敗，請稍後再試。'; }
    form.querySelectorAll('button').forEach(x => x.disabled = false);
  });
}
}</script>