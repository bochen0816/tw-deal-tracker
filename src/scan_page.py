"""「拍價格牌查價」頁面：在手機上拍好市多價格牌 → 瀏覽器內辨識 → 比價 → 可順便回報。

照片只在使用者的手機（瀏覽器）裡處理，不會上傳；回報只送出商品編號、價格、期限、分店（選填）。
文字辨識用 tesseract.js（英文模型，數字與英文品名夠用、檔案小）。
"""
from __future__ import annotations

import os

_HERE = os.path.dirname(__file__)
with open(os.path.join(_HERE, "scan_parse.js"), encoding="utf-8") as _f:
    SCAN_PARSE_JS = _f.read()

TESSERACT_SRC = "https://cdn.jsdelivr.net/npm/tesseract.js@7.0.0/dist/tesseract.min.js"

SCAN_CSS = """
.scan{max-width:640px;margin:0 auto;padding:40px 0 64px}
.scan h1{font-size:clamp(30px,5vw,44px);line-height:1.1;margin:0 0 10px;letter-spacing:-.02em}
.scan .lead{color:var(--muted);font-size:17px;margin:0 0 22px}
.scan .acts{display:flex;gap:10px;flex-wrap:wrap}
.scan .acts button,.scan .primary{font:600 17px var(--font);border:0;border-radius:980px;padding:13px 24px;cursor:pointer}
.scan .primary{background:var(--btn);color:#fff}.scan .ghost{background:var(--tile);color:var(--ink)}
.cam{position:relative;margin-top:16px;border-radius:18px;overflow:hidden;background:#000;aspect-ratio:3/4;max-height:70vh}
.cam video{width:100%;height:100%;object-fit:cover;display:block}
.cam .frame{position:absolute;left:6%;right:6%;top:22%;aspect-ratio:4/3;border:3px solid #fff;border-radius:12px;box-shadow:0 0 0 9999px rgba(0,0,0,.45)}
.cam .tip{position:absolute;left:0;right:0;top:10%;text-align:center;color:#fff;font-size:15px}
.cam .shot{position:absolute;left:50%;bottom:22px;transform:translateX(-50%);width:68px;height:68px;border-radius:50%;border:5px solid #fff;background:rgba(255,255,255,.35);cursor:pointer}
.crop{margin-top:16px}.crop canvas{width:100%;border-radius:14px;touch-action:none;cursor:crosshair;display:block}
.crop p{color:var(--muted);font-size:15px}
.prog{margin:18px 0;color:var(--muted)}
.res{margin-top:20px;background:var(--tile);border-radius:18px;padding:20px}
.res .prod{display:flex;gap:14px;align-items:center;margin-bottom:12px}
.res .prod img{width:72px;height:72px;object-fit:contain;background:#fff;border-radius:12px}
.res .prod b{font-size:17px}
.res .verdict-line{font-size:19px;font-weight:600;margin:10px 0}
.res .verdict-line.good{color:var(--sale)}
.res .grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;margin:14px 0}
.res label{display:flex;flex-direction:column;font-size:13px;color:var(--muted);gap:4px}
.res input,.res select{font:16px var(--font);padding:10px 12px;border:1px solid var(--line);border-radius:10px;background:#fff;color:var(--ink)}
.res .full{grid-column:1/-1}
.res .warn{color:#b25000;font-size:14px}
.res .consent{font-size:13px;color:var(--muted);margin:10px 0}
.scan .alt{margin:12px 0 0;font-size:15px}.scan .alt label{color:var(--link);cursor:pointer}
.scan .desk-note{background:var(--tile);border-radius:14px;padding:14px 16px;font-size:15px}
.scan .perks{list-style:none;padding:0;margin:0 0 24px;display:grid;gap:12px}
.scan .perks li{display:grid;gap:2px;padding-left:14px;border-left:3px solid #fff4d6}
.scan .perks b{font-size:15px}.scan .perks span{font-size:14px;color:var(--muted)}
.scan .cmp{background:#fff;border-radius:14px;padding:14px 16px;margin:12px 0}
.scan .cmp h3{font-size:14px;font-weight:600;color:var(--muted);margin:0 0 6px}
.scan .cmp p{margin:2px 0}.scan .cmp .verdict-line{font-size:17px;margin:2px 0 6px}.scan .verdict-line.bad{color:#9a6200}
.scan .cmp-note{font-size:12px;color:var(--muted);margin-top:8px!important}
.scan .privacy-line{font-size:13px;color:var(--muted);margin:8px 0 0}
.scan .msg{margin-top:12px}.scan .msg.err{color:var(--sale)}
@media (max-width:480px){.res .grid{grid-template-columns:1fr 1fr}}
"""

SCAN_JS = r"""
(function () {
  const root = document.getElementById('scan');
  const URL_ = root.dataset.url;
  const $ = s => root.querySelector(s);
  const money = v => '$' + Math.round(v).toLocaleString('en-US');
  let lookup = null, deals = {}, ref = {}, src = 'camera', stream = null, worker = null, photoTime = null;

  // 以手機為主：電腦上提示改用手機
  if (!window.matchMedia('(pointer: coarse)').matches) {
    const n = $('#desk-note'); n.hidden = false; n.querySelector('.url').textContent = location.href.replace(/[?#].*$/, '');
  }
  const msg = (t, err) => { const m = $('#scan-msg'); m.textContent = t || ''; m.className = 'msg' + (err ? ' err' : ''); };
  const prog = t => { const p = $('#scan-prog'); p.hidden = !t; p.textContent = t || ''; };

  async function loadData() {
    if (lookup) return lookup;
    const [l, d, rf] = await Promise.all([fetch('lookup.json').then(r => r.json()), fetch('deals.json').then(r => r.json()).catch(() => ({})),
      fetch('ref.json').then(r => r.json()).catch(() => ({}))]);
    lookup = l; deals = d; ref = rf;
  }

  loadData().catch(() => {});
  function stopCam() { if (stream) { stream.getTracks().forEach(t => t.stop()); stream = null; } $('#cam').hidden = true; }

  $('#btn-cam').addEventListener('click', async () => {
    msg(''); reset();
    try {
      stream = await navigator.mediaDevices.getUserMedia({video: {facingMode: {ideal: 'environment'}, width: {ideal: 1920}, height: {ideal: 1440}}, audio: false});
      const v = $('#cam video'); v.srcObject = stream; await v.play();
      $('#cam').hidden = false; src = 'camera'; photoTime = Date.now();
    } catch (e) { msg('沒辦法開啟相機。請確認瀏覽器允許使用相機，或改用「選擇照片」。', true); }
  });

  // 只取取景框裡的部分（video 以 object-fit:cover 顯示，要換算回影像座標）
  $('#cam .shot').addEventListener('click', () => {
    const v = $('#cam video'), box = $('#cam').getBoundingClientRect(), fr = $('#cam .frame').getBoundingClientRect();
    const scale = Math.max(box.width / v.videoWidth, box.height / v.videoHeight);
    const ox = (box.width - v.videoWidth * scale) / 2, oy = (box.height - v.videoHeight * scale) / 2;
    const sx = (fr.left - box.left - ox) / scale, sy = (fr.top - box.top - oy) / scale;
    const sw = fr.width / scale, sh = fr.height / scale;
    const c = document.createElement('canvas'); c.width = Math.round(sw); c.height = Math.round(sh);
    c.getContext('2d').drawImage(v, sx, sy, sw, sh, 0, 0, c.width, c.height);
    stopCam(); run(c);
  });

  // 選照片：讓使用者把價格牌框起來
  $('#file').addEventListener('change', e => {
    const f = e.target.files[0]; if (!f) return;
    msg(''); reset(); stopCam(); src = 'photo'; photoTime = f.lastModified || null;
    const img = new Image();
    img.onload = () => showCrop(img);
    img.src = URL.createObjectURL(f);
  });

  function showCrop(img) {
    const wrap = $('#crop'), cv = wrap.querySelector('canvas'), ctx = cv.getContext('2d');
    const k = Math.min(1, 1400 / img.width); cv.width = Math.round(img.width * k); cv.height = Math.round(img.height * k);
    let sel = null, start = null;
    const draw = () => { ctx.drawImage(img, 0, 0, cv.width, cv.height);
      if (sel) { ctx.fillStyle = 'rgba(0,0,0,.45)'; ctx.fillRect(0, 0, cv.width, cv.height);
        ctx.drawImage(img, sel.x / k, sel.y / k, sel.w / k, sel.h / k, sel.x, sel.y, sel.w, sel.h);
        ctx.strokeStyle = '#fff'; ctx.lineWidth = 3; ctx.strokeRect(sel.x, sel.y, sel.w, sel.h); } };
    const pos = e => { const r = cv.getBoundingClientRect(); return {x: (e.clientX - r.left) * cv.width / r.width, y: (e.clientY - r.top) * cv.height / r.height}; };
    cv.onpointerdown = e => { start = pos(e); cv.setPointerCapture(e.pointerId); };
    cv.onpointermove = e => { if (!start) return; const p = pos(e);
      sel = {x: Math.min(start.x, p.x), y: Math.min(start.y, p.y), w: Math.abs(p.x - start.x), h: Math.abs(p.y - start.y)}; draw(); };
    cv.onpointerup = () => { start = null; };
    wrap.querySelector('button').onclick = () => {
      if (!sel || sel.w < 40 || sel.h < 30) { msg('請先用手指把特價牌框起來。', true); return; }
      const c = document.createElement('canvas'); c.width = Math.round(sel.w / k); c.height = Math.round(sel.h / k);
      c.getContext('2d').drawImage(img, sel.x / k, sel.y / k, c.width, c.height, 0, 0, c.width, c.height);
      wrap.hidden = true; run(c);
    };
    wrap.hidden = false; draw();
  }

  // 前處理：放大、灰階、拉對比；另做黑白版與「黃底友善」版（黃色螢光底在藍色通道會變暗）
  function variants(c) {
    const W = 1400, H = Math.round(c.height * W / c.width);
    const base = document.createElement('canvas'); base.width = W; base.height = H;
    const bx = base.getContext('2d'); bx.drawImage(c, 0, 0, W, H);
    const d = bx.getImageData(0, 0, W, H).data, n = W * H;
    const gray = new Float32Array(n), rg = new Float32Array(n);
    for (let i = 0; i < n; i++) { const r = d[4 * i], g = d[4 * i + 1], b = d[4 * i + 2];
      gray[i] = .299 * r + .587 * g + .114 * b; rg[i] = .299 * r + .701 * g; }
    const stretch = a => { let lo = 255, hi = 0; for (let i = 0; i < n; i += 7) { if (a[i] < lo) lo = a[i]; if (a[i] > hi) hi = a[i]; }
      const s = hi > lo ? 255 / (hi - lo) : 1; for (let i = 0; i < n; i++) a[i] = (a[i] - lo) * s; return a; };
    const mk = (a, th) => { const o = document.createElement('canvas'); o.width = W; o.height = H;
      const ox = o.getContext('2d'), im = ox.createImageData(W, H);
      for (let i = 0; i < n; i++) { const v = th ? (a[i] > th ? 255 : 0) : a[i]; im.data[4 * i] = im.data[4 * i + 1] = im.data[4 * i + 2] = v; im.data[4 * i + 3] = 255; }
      ox.putImageData(im, 0, 0); return o; };
    stretch(gray); stretch(rg);
    return [mk(gray), mk(rg), mk(gray, 140)];
  }

  async function run(c) {
    $('#scan-acts').hidden = true;
    try {
      prog('準備辨識工具…（第一次需要下載，約幾秒）');
      await loadData();
      if (!worker) worker = await Tesseract.createWorker('eng');
      const texts = []; let r = null, step = 0;
      outer: for (const v of variants(c)) for (const psm of ['6', '11']) {
        step++; prog('辨識中…（' + step + '/6）');
        await worker.setParameters({tessedit_pageseg_mode: psm});
        texts.push((await worker.recognize(v)).data.text);
        r = ScanParse.parseTag(texts, k => !!lookup[k]);
        if (ScanParse.isComplete(r)) break outer;
      }
      prog('');
      show(r || {});
    } catch (e) { prog(''); msg('辨識失敗，請再試一次，或靠近一點、避開反光。', true); }
    $('#scan-acts').hidden = false;
  }

  function reset() { $('#result').hidden = true; $('#crop').hidden = true; }

  function show(r) {
    const f = $('#result form');
    f.code.value = r.code || ''; f.original.value = r.original || ''; f.discount.value = r.discount || '';
    f.price.value = r.price || ''; f.end.value = r.end || ''; f.pname.value = r.name || '';
    try { f.store.value = localStorage.getItem('waitbuy-store') || ''; } catch (_) { f.store.value = ''; }
    $('#result').hidden = false;
    if (!r.code || !r.price) msg('有些欄位沒認出來，請對照特價牌補上。', true);
    else if (r.confidence !== 'high') msg('價格不太確定，請對照特價牌確認。', true);
    else msg('');
    update();
    $('#result').scrollIntoView({behavior: 'smooth', block: 'start'});
  }

  function num(v) { const n = Number(String(v || '').replace(/[^\d]/g, '')); return n || null; }

  function update() {
    const f = $('#result form'), code = f.code.value.trim(), price = num(f.price.value);
    const orig = num(f.original.value), disc = num(f.discount.value);
    if (orig && price && !f.discount.value) f.discount.value = orig - price;
    const info = lookup && lookup[code];
    const prod = $('#result .prod'), off = [], usr = [];
    const md = x => x.slice(5).replace('-', '/');
    if (info) {
      prod.innerHTML = (info[1] ? '<img alt="" src="' + root.dataset.img + info[1] + '">' : '') + '<div><b></b><br><a class="more-link" href="p/' + code + '.html">看價格紀錄、設定降價通知 ›</a></div>';
      prod.querySelector('b').textContent = info[0];
      f.pname.parentElement.hidden = true;
      if (price && info[2]) {
        const diff = info[2] - price;
        off.push([diff > 0 ? '比線上便宜 ' + money(diff) : diff < 0 ? '比線上貴 ' + money(-diff) : '跟線上一樣價', diff > 0 ? 'good' : diff < 0 ? 'bad' : '']);
        off.push(['線上售價 ' + money(info[2])]);
      } else if (!info[2]) off.push(['線上目前沒有販售這件']);
      (deals[code] || []).filter(x => x.ch === 's').forEach(x => off.push(['會員護照特價 ' + money(x.p) + (x.end ? '，至 ' + md(x.end) : '') + (price && x.p < price ? '（比這張更便宜）' : '')]));
    } else {
      prod.innerHTML = code ? '<div><b>官網沒有這件商品</b><br><span class="fine">可能只在賣場販售。請確認下方的英文品名。</span></div>' : '';
      f.pname.parentElement.hidden = !code;
      if (code) off.push(['官網沒有這件，無法跟官網比價']);
    }
    const rf = ref[code] || {};
    if (rf.m) off.push(['會員護照以前最低 ' + money(rf.m[0]) + '（' + md(rf.m[1]) + ' 結束那期）' + (price && rf.m[0] < price ? '，這次沒有比較便宜' : price && rf.m[0] > price ? '，這次更便宜' : '')]);
    const others = (rf.u || []).filter(u => !(price && u[0] === price && u[1] === f.end.value));
    if (code && price) {
      if (!others.length) usr.push(['還沒有網友登錄過這件的其他價格，你是第一個', '']);
      else {
        const low = others.reduce((a, b) => b[0] < a[0] ? b : a);
        usr.push(low[0] < price ? ['網友登錄過更低價 ' + money(low[0]) + '，比這張便宜 ' + money(price - low[0]), 'bad']
          : low[0] === price ? ['跟網友登錄過的最低價一樣', ''] : ['比網友登錄過的都便宜', 'good']);
        others.slice(0, 4).forEach(u => usr.push([money(u[0]) + '・' + (u[4] ? '至 ' + md(u[1]) + '（進行中）' : md(u[1]) + ' 結束') + (u[3] ? '・' + u[3].split(' ').slice(0, 2).join('、') : '') + '・' + u[2] + ' 人登錄']));
      }
    }
    const warn = [];
    if (orig && disc && price && orig - disc !== price) warn.push('原價 − 折扣 ≠ 特價，請再對一次數字。');
    const today = new Date(Date.now() + 8 * 3600e3).toISOString().slice(0, 10);
    if (f.end.value && f.end.value < today) warn.push('這張特價牌的特價已經結束，無法登錄。');
    const old = src === 'photo' && photoTime && Date.now() - photoTime > 3 * 86400e3;
    if (old) warn.push('這張照片超過 3 天，只能查看比價，不能登錄。');
    const box = $('#result .lines'); box.innerHTML = '';
    const block = (title, rows, note) => {
      if (!rows.length) return;
      const d = document.createElement('div'); d.className = 'cmp';
      const h = document.createElement('h3'); h.textContent = title; d.appendChild(h);
      rows.forEach(([t, tone], i) => { const p = document.createElement('p'); p.className = i === 0 && tone !== undefined ? 'verdict-line ' + tone : 'fine'; p.textContent = t; d.appendChild(p); });
      if (note) { const n = document.createElement('p'); n.className = 'cmp-note'; n.textContent = note; d.appendChild(n); }
      box.appendChild(d);
    };
    block('跟官網比', off, '資料來源：好市多官網與會員護照。');
    block('跟網友登錄比', usr, '網友登錄沒有人工查證，可能有誤，僅供參考；實際以賣場現場為準。');
    $('#result .warn').textContent = warn.join(' ');
    $('#btn-report').disabled = !URL_ || !/^\d{6,7}$/.test(code) || !price || warn.length > 0;
  }
  $('#result form').addEventListener('input', update);

  $('#btn-report').addEventListener('click', async () => {
    const f = $('#result form');
    const body = {a: 'report', code: f.code.value.trim(), name: f.pname.value.trim(), original: num(f.original.value),
      discount: num(f.discount.value), price: num(f.price.value), end: f.end.value, store: f.store.value, src};
    try { localStorage.setItem('waitbuy-store', f.store.value); } catch (_) {}
    $('#btn-report').disabled = true;
    try {
      await fetch(URL_, {method: 'POST', mode: 'no-cors', headers: {'Content-Type': 'text/plain;charset=utf-8'}, body: JSON.stringify(body)});
      window.gtag && gtag('event', 'report_price', {item_id: body.code, store: body.store});   // GA 事件：實價登錄
      msg('已登錄，謝謝！網站白天每 3 小時更新，下次更新後就會出現在首頁和商品頁；特價結束後會留在商品頁的網友實價登錄。');
    } catch (e) { msg('送出失敗，請稍後再試。', true); $('#btn-report').disabled = false; }
  });
})();
"""


def scan_body(subscribe_url: str, img_base: str, esc) -> str:
    return f"""<div class="wrap"><section class="scan" id="scan" data-url="{esc(subscribe_url)}" data-img="{esc(img_base)}">
<h1>好市多賣場實價登錄</h1>
<p class="lead">看到特價拍一張，幫大家登錄；要買之前，先查別人登錄過的價格。系統自動認出商品和價格，不用打字。</p>
<ul class="perks">
<li><b>馬上比價</b><span>拍完分兩邊比：跟官網（線上價、會員護照）比，也跟網友登錄過的價格比</span></li>
<li><b>網站幫你記下來</b><span>特價結束後也會留在商品頁的「網友實價登錄」，下次再特價可以對照哪次比較便宜</span></li>
<li><b>其他會員也看得到</b><span>大家出門前就知道哪家分店有這個特價</span></li>
</ul>
<p class="desk-note" id="desk-note" hidden>這個功能請用<b>手機</b>開啟：在賣場打開 <span class="url"></span>，或從選單點「實價登錄」。</p>
<div class="acts" id="scan-acts">
  <button type="button" class="primary" id="btn-cam">開相機拍特價牌</button>
</div>
<p class="alt"><label>或從相簿選剛拍的照片<input id="file" type="file" accept="image/*" hidden></label></p>
<p class="privacy-line">按下登錄，就是同意把這筆價格（商品、價格、期限、分店）保存在網站上，公開給大家比價。照片只在你的手機上辨識、不會上傳，也不會記錄你是誰。</p>
<div class="cam" id="cam" hidden><video playsinline muted></video><div class="tip">把整張特價牌放進白框裡</div><div class="frame"></div>
  <button type="button" class="shot" aria-label="拍照"></button></div>
<div class="crop" id="crop" hidden><p>用手指把特價牌框起來</p><canvas></canvas>
  <p><button type="button" class="primary">辨識框起來的部分</button></p></div>
<p class="prog" id="scan-prog" hidden></p>
<p class="msg" id="scan-msg" role="status" aria-live="polite"></p>
<div class="res" id="result" hidden>
  <div class="prod"></div>
  <div class="lines"></div>
  <form onsubmit="return false">
    <div class="grid">
      <label>商品編號<input name="code" inputmode="numeric" autocomplete="off"></label>
      <label>特價（售價）<input name="price" inputmode="numeric" autocomplete="off"></label>
      <label>原價<input name="original" inputmode="numeric" autocomplete="off"></label>
      <label>折扣<input name="discount" inputmode="numeric" autocomplete="off"></label>
      <label>特價到哪天（牌子上有寫才填）<input name="end" type="date"></label>
      <label>哪家分店（選填）<select name="store"><option value="">不填</option><option>內湖店</option><option>北投店</option><option>汐止店</option><option>中和店</option><option>新莊店</option><option>南崁店</option><option>中壢店</option><option>新竹店</option><option>台中店</option><option>北屯店</option><option>嘉義店</option><option>台南店</option><option>北高雄店</option><option>高雄店</option></select></label>
      <label class="full" hidden>品名（英文，牌子上那行）<input name="pname" maxlength="60"></label>
    </div>
  </form>
  <p class="warn"></p>
  <p class="fine"><a href="feedback.html?type=資料錯誤&amp;from=scan">辨識不準或比價怪怪的？告訴我們 ›</a></p>
  <p class="consent">按「登錄這個價格」，代表同意把這筆價格保存在網站上，公開給大家比價（含到期後的紀錄）。不會上傳照片，也不會記錄你是誰。系統會自動檢查，但沒有人工查證，網站上會標示「僅供參考」。</p>
  <p><button type="button" class="primary" id="btn-report">登錄這個價格</button></p>
</div>
</section></div>
<script>{SCAN_PARSE_JS}</script>
<script src="{TESSERACT_SRC}" defer></script>
<script>window.addEventListener('DOMContentLoaded', function () {{ {SCAN_JS} }});</script>"""
