/**
 * 特價 Email 通知：純邏輯（不碰試算表、不寄信），可在 node 上測試（tests/gas_logic.test.js）。
 * Apps Script 與 node 都能執行：不使用 import/export。
 */

var EMAIL_RE = /^[^\s@<>()[\]\\,;:"]+@[^\s@<>()[\]\\,;:"]+\.[A-Za-z]{2,}$/;
var MAX_SUBS_PER_EMAIL = 50;
var CONFIRM_RESEND_MS = 10 * 60 * 1000;
var CONFIRM_PER_DAY = 30;   // 全站每天最多寄幾封確認／管理連結信（免費 Gmail 每天約 100 封，要留給降價通知）

/** 寫進試算表的使用者文字：開頭是 = + - @ 時加單引號，避免被當成公式執行（公式可能把其他格的資料傳到外部）。 */
function safeCell(t) {
  return typeof t === 'string' && /^[=+\-@]/.test(t) ? "'" + t : t;
}

function normalizeEmail(s) {
  if (typeof s !== 'string') return null;
  var e = s.trim().toLowerCase();
  if (e.length > 254 || !EMAIL_RE.test(e)) return null;
  return e;
}

function validCode(c) {
  return typeof c === 'string' && /^\d{3,9}$/.test(c);
}

function escapeHtml(s) {
  return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
    return {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c];
  });
}

function money(v) {
  return '$' + Math.round(v).toString().replace(/\B(?=(\d{3})+(?!\d))/g, ',');
}

/** 同一件商品可能同時有賣場與線上特價；任何一個變了（價格或期限）就算新的通知。 */
function dealKey(list) {
  return list.map(function (d) { return d.ch + ':' + d.p + ':' + (d.end || ''); }).sort().join('|');
}

/** 訂閱當下的特價（若有）：記成「已通知」，之後只通知新特價或再降價。 */
function currentKey(dealsByCode, code) {
  var list = dealsByCode && dealsByCode[code];
  return list && list.length ? dealKey(list) : '';
}

/** 可以再寄確認信嗎？（避免被拿來對別人信箱狂寄） */
function canResendConfirm(lastSentIso, nowMs) {
  if (!lastSentIso) return true;
  var t = Date.parse(lastSentIso);
  return isNaN(t) || nowMs - t >= CONFIRM_RESEND_MS;
}

/**
 * subs: [{row, email, code, status, lastKey}]；dealsByCode: {code: [deal...]}
 * 回傳 {byEmail: {email: [{code, deals}]}, updates: [{row, key}]}
 * 規則：只通知 active 的訂閱；同一個特價（key 相同）只通知一次。
 */
/**
 * 這次的特價跟上次記錄（lastKey）比，有哪些「值得通知」的變化？回傳 [{kind, ch, text}]，空陣列＝不寄。
 * - new：某個通路（賣場／線上）原本沒有特價，現在有了
 * - lower：價格比上次通知的更低（再降價）
 * - renew：同價格，但上次那檔已經過期（新的一期又特價）
 * - extend：同價格，截止日延後（延長特價）
 * 特價結束一邊、變貴：不寄，只更新紀錄（之後跌回較低價時才會再寄）。
 */
var CHANGE_ORDER = {lower: 0, 'new': 1, renew: 2, extend: 3};
function dealChanges(deals, lastKey, today) {
  var prev = {};
  String(lastKey || '').split('|').forEach(function (part) {
    var m = part.split(':');
    if (m.length < 2 || isNaN(Number(m[1]))) return;
    var p = prev[m[0]] || (prev[m[0]] = {p: Infinity, end: ''});
    p.p = Math.min(p.p, Number(m[1]));
    if ((m[2] || '') > p.end) p.end = m[2] || '';
  });
  var out = [];
  deals.forEach(function (d) {
    var p = prev[d.ch], where = d.ch === 's' ? '賣場（會員護照）' : '線上';
    if (!p) out.push({kind: 'new', ch: d.ch, text: where + '新特價 ' + money(d.p)});
    else if (d.p < p.p) out.push({kind: 'lower', ch: d.ch, text: where + '再降價：比上次通知便宜 ' + money(p.p - d.p) + '（' + money(p.p) + ' → ' + money(d.p) + '）'});
    else if (d.p === p.p && p.end && today && p.end < today) out.push({kind: 'renew', ch: d.ch, text: where + '又特價了：新的一期，同樣 ' + money(d.p) + (d.end ? '，到 ' + md_(d.end) : '')});
    else if (d.p === p.p && d.end && p.end && d.end > p.end) out.push({kind: 'extend', ch: d.ch, text: where + '特價延長：截止日從 ' + md_(p.end) + ' 延到 ' + md_(d.end) + '，價格不變 ' + money(d.p)});
  });
  return out.sort(function (a, b) { return CHANGE_ORDER[a.kind] - CHANGE_ORDER[b.kind]; });
}

/** 相容舊名稱：有值得通知的變化嗎？ */
function isBetterDeal(deals, lastKey, today) { return dealChanges(deals, lastKey, today).length > 0; }

var CHANGE_TAG = {lower: '再降價', 'new': '新特價', renew: '又特價了', extend: '特價延長'};

function pickNotifications(subs, dealsByCode, today) {
  var byEmail = {}, updates = [];
  subs.forEach(function (s) {
    if (s.status !== 'active') return;
    var deals = dealsByCode[s.code];
    if (!deals || !deals.length) return;
    var key = dealKey(deals);
    if (key === s.lastKey) return;
    var why = dealChanges(deals, s.lastKey, today), send = why.length > 0;
    if (send) (byEmail[s.email] = byEmail[s.email] || []).push({code: s.code, deals: deals, why: why});
    updates.push({row: s.row, key: key, send: send});
  });
  return {byEmail: byEmail, updates: updates};
}

function dealLine(d) {
  var where = d.ch === 's' ? '賣場' : '線上';
  var was = d.b ? '（原價 ' + money(d.b) + '，省 ' + money(d.b - d.p) + '）' : '';
  var when = d.ch === 's' && d.st === 'next' ? '，' + d.sd.slice(5).replace('-', '/') + ' 開始' : '';
  var end = d.end ? '，到 ' + d.end.slice(5).replace('-', '/') : '';
  var wk = d.wk ? '，平日限定' : '';
  return where + ' ' + money(d.p) + was + when + end + wk;
}

var IMG_BASE = 'https://www.costco.com.tw/medias/sys_master/images/';
var PENDING_TTL_MS = 7 * 24 * 3600 * 1000;

function md_(s) { return s ? s.slice(5).replace('-', '/') : ''; }
function pct_(d) { return d.b ? Math.round((d.b - d.p) / d.b * 100) : 0; }
function bestDeal(list) { return list.slice().sort(function (a, b) { return a.p - b.p; })[0]; }

/** 「賣場特價，省 $860（22%），到 12/20」 */
function mainLine(d) {
  var kind = d.ch === 's' ? '賣場特價' : (d.b ? '線上特價' : '線上降價');
  var save = d.b ? '，省 ' + money(d.b - d.p) + '（' + pct_(d) + '%）' : '';
  var when = d.ch === 's' && d.st === 'next' ? '，' + md_(d.sd) + ' 開始' : '';
  var end = d.end ? '，到 ' + md_(d.end) : '';
  return kind + save + when + end + (d.wk ? '，平日限定' : '');
}

/** 賣場與線上同時有價格時的比價句。 */
function compareLine(list) {
  var s = list.filter(function (d) { return d.ch === 's'; })[0], o = list.filter(function (d) { return d.ch === 'o'; })[0];
  if (!s || !o) return '';
  var diff = o.p - s.p;
  if (diff > 0) return '線上 ' + money(o.p) + '，賣場便宜 ' + money(diff);
  if (diff < 0) return '賣場 ' + money(s.p) + '，線上便宜 ' + money(-diff);
  return '賣場與線上同價';
}

/** 同類也在特價：與第一件商品同分類、使用者沒追蹤的，折扣最多的前 n 件。 */
function pickRelated(dealsByCode, items, n) {
  var mine = {};
  items.forEach(function (it) { mine[it.code] = true; });
  var k = items[0].deals[0].k;
  var pool = Object.keys(dealsByCode).filter(function (c) { return !mine[c]; }).map(function (c) {
    var b = bestDeal(dealsByCode[c]);
    return {c: c, n: b.n, p: b.p, b: b.b, im: b.im, k: b.k, pct: pct_(b)};
  }).filter(function (d) { return d.pct > 0; });
  var same = k && k !== 'other' ? pool.filter(function (d) { return d.k === k; }) : [];
  var list = (same.length >= n ? same : pool).sort(function (a, b) { return b.pct - a.pct; });
  return list.slice(0, n);
}

/** 未確認超過 7 天的訂閱要刪除（資料最小化）。 */
function isStalePending(status, createdIso, nowMs) {
  if (status !== 'pending') return false;
  var t = Date.parse(createdIso);
  return !isNaN(t) && nowMs - t > PENDING_TTL_MS;
}

function img_(im, size, radius) {
  return im ? '<img src="' + escapeHtml(IMG_BASE + im) + '" width="' + size + '" height="' + size + '" alt="" ' +
    'style="display:block;width:' + size + 'px;height:' + size + 'px;object-fit:contain;background:#f5f5f7;border-radius:' + radius + 'px">'
    : '<div style="width:' + size + 'px;height:' + size + 'px;background:#f5f5f7;border-radius:' + radius + 'px"></div>';
}

/**
 * 通知信：主旨寫商品與價格；每件商品有照片、價格、比價與「看價格紀錄和比價」按鈕；下方同類特價。
 * opts: {siteBase, token, appUrl, senderName, related: [...], test: bool}
 */
/** 今天折扣最大的 n 件（兩邊都特價的優先），測試信示範用。 */
function topDeals(dealsByCode, n) {
  return Object.keys(dealsByCode).map(function (code) {
    var b = bestDeal(dealsByCode[code]);
    return {code: code, deals: dealsByCode[code], pct: b.b ? (b.b - b.p) / b.b : 0, both: dealsByCode[code].length > 1 ? 1 : 0};
  }).sort(function (a, b) { return (b.both - a.both) || (b.pct - a.pct); }).slice(0, n)
    .map(function (x) { return {code: x.code, deals: x.deals}; });
}

/**
 * 後台「寄測試信」：依輸入挑出要放進信裡的商品。
 * query：留白＝今天特價；數字＝商品編號；其他＝訂閱者 email（可只打一部分）。
 * 回傳 {items, note} 或 {error}。
 */
function pickTestItems(query, subs, dealsByCode) {
  var q = String(query || '').trim().toLowerCase();
  if (!q) return {items: topDeals(dealsByCode, 2), note: '用今天折扣最大的特價示範。'};
  if (/^\d{3,9}$/.test(q)) {
    if (!dealsByCode[q]) return {error: '商品 ' + q + ' 目前沒有特價，產生不出通知信。'};
    return {items: [{code: q, deals: dealsByCode[q]}], note: '商品 ' + q + ' 的通知信。'};
  }
  var emails = [];
  subs.forEach(function (s) { if (s.email.indexOf(q) >= 0 && emails.indexOf(s.email) < 0) emails.push(s.email); });
  var exact = emails.filter(function (e) { return e === q; });
  if (exact.length) emails = exact;
  if (!emails.length) return {error: '找不到符合「' + query + '」的訂閱者。'};
  if (emails.length > 1) return {error: '有 ' + emails.length + ' 位訂閱者符合，請打得更完整：\n' + emails.slice(0, 8).join('\n') + (emails.length > 8 ? '\n…' : '')};
  var email = emails[0];
  var codes = subs.filter(function (s) { return s.email === email; }).map(function (s) { return s.code; });
  var items = codes.filter(function (c) { return dealsByCode[c]; }).map(function (c) { return {code: c, deals: dealsByCode[c]}; });
  if (!items.length) return {items: topDeals(dealsByCode, 2), email: email,
    note: email + ' 追蹤的 ' + codes.length + ' 件目前都沒有特價，改用今天的特價示範版面。'};
  return {items: items, email: email, note: email + ' 追蹤 ' + codes.length + ' 件，其中 ' + items.length + ' 件現在有特價。'};
}

/* ===== 信件共用版型（跟網站一致：橄欖綠 logo、灰底白卡片、圓角按鈕）===== */
var MAIL_FONT = "font-family:-apple-system,BlinkMacSystemFont,'PingFang TC','Noto Sans TC','Microsoft JhengHei',sans-serif";

/** 圓角按鈕；dark=true 是黑色（同網站「通知我」），否則藍色（同網站主要連結按鈕）。 */
function mailButton(href, label, dark) {
  return '<a href="' + escapeHtml(href) + '" style="display:inline-block;background:' + (dark ? '#1d1d1f' : '#0071e3') +
    ';color:#ffffff;padding:12px 26px;border-radius:980px;text-decoration:none;font-size:16px;font-weight:600">' + escapeHtml(label) + '</a>';
}

/**
 * 包住信件內容：上方 logo（用表格與色塊畫，不靠圖片，信箱一定看得到）、中間白色卡片、下方說明與連結。
 * opts: {siteBase, senderName, preheader, footerLinks: [[文字, 網址], ...]}
 */
function mailShell(inner, opts) {
  var site = opts.siteBase, name = opts.senderName || '先別買';
  var bar = '<span style="display:inline-block;width:4px;height:13px;background:#ffffff;border-radius:2px;margin:0 1.5px;vertical-align:middle"></span>';
  var logo = '<table role="presentation" cellpadding="0" cellspacing="0"><tr>' +
    '<td style="width:30px;height:30px;background:#86965b;border-radius:9px;text-align:center;vertical-align:middle;line-height:30px">' + bar + bar + '</td>' +
    '<td style="padding-left:9px;' + MAIL_FONT + ';font-size:21px;font-weight:800;color:#1d1d1f;letter-spacing:-.02em">waitbuy<span style="color:#86965b">.</span></td>' +
    '<td style="padding-left:10px;' + MAIL_FONT + ';font-size:14px;font-weight:600;color:#1d1d1f;border-left:1px solid #d2d2d7">&nbsp;&nbsp;' + escapeHtml(name) + '</td>' +
    '</tr></table>';
  var links = (opts.footerLinks || []).concat([['隱私權說明', site + '/privacy.html']]).map(function (l) {
    return '<a href="' + escapeHtml(l[1]) + '" style="color:#0066cc;text-decoration:none">' + escapeHtml(l[0]) + '</a>';
  }).join('　');
  return '<div style="display:none;max-height:0;overflow:hidden">' + escapeHtml(opts.preheader || '') + '</div>' +
    '<div style="background:#f5f5f7;padding:24px 12px;' + MAIL_FONT + ';color:#1d1d1f">' +
    '<div style="max-width:560px;margin:0 auto">' +
    '<a href="' + escapeHtml(site + '/?ref=mail') + '" style="text-decoration:none;display:inline-block;margin:0 0 16px 4px">' + logo + '</a>' +
    '<div style="background:#ffffff;border-radius:18px;padding:28px 24px;font-size:16px;line-height:1.6">' + inner + '</div>' +
    '<div style="font-size:12px;color:#86868b;line-height:1.8;padding:16px 8px 0">' +
    '價格以好市多官網與賣場現場為準。' + escapeHtml(name) + '為個人製作的非官方網站，與好市多（Costco）無關。<br>' + links + '</div>' +
    '</div></div>';
}

/** 確認信（訂閱後寄出）。 */
function renderConfirmEmail(name, opts) {
  var link = opts.myUrl + '?a=confirm&t=' + encodeURIComponent(opts.token);
  var manage = opts.myUrl + '?a=manage&t=' + encodeURIComponent(opts.token);
  var inner = '<div style="font-size:14px;color:#6e6e73;margin-bottom:6px">最後一步</div>' +
    '<div style="font-size:24px;font-weight:700;line-height:1.3;margin-bottom:14px">確認你的特價通知</div>' +
    '<div>你在「' + escapeHtml(opts.senderName) + '」訂閱了這件商品的特價通知：</div>' +
    '<div style="background:#f5f5f7;border-radius:12px;padding:12px 16px;margin:12px 0 20px;font-weight:600">' + escapeHtml(name) + '</div>' +
    '<div style="margin-bottom:22px">' + mailButton(link, '確認訂閱', true) + '</div>' +
    '<div style="font-size:14px;color:#6e6e73">確認後，下次特價或再降價就會寄信給你。之後要查看或取消：' +
    '<a href="' + escapeHtml(manage) + '" style="color:#0066cc">管理我的追蹤</a>（請保留這封信）。</div>' +
    '<div style="font-size:13px;color:#86868b;margin-top:14px">如果不是你訂閱的，忽略這封信就好；7 天內沒有確認，這筆資料會自動刪除。</div>';
  return {
    subject: '請確認特價通知（' + (name || '好市多商品') + '）',
    html: mailShell(inner, {siteBase: opts.siteBase, senderName: opts.senderName, preheader: '按一下「確認訂閱」，之後有新特價就會通知你'}),
    text: '你在「' + opts.senderName + '」訂閱了這件商品的特價通知：' + name +
      '\n\n請開啟下面的連結確認，之後有新特價或再降價就會寄信給你：\n' + link + '\n\n之後要查看或取消追蹤：' + manage +
      '\n\n如果不是你訂閱的，忽略這封信就好；7 天內沒有確認，這筆資料會自動刪除。',
  };
}

/** 追蹤清單信（在網站輸入 email 要求查看時寄出）。 */
function renderManageEmail(names, opts) {
  var link = opts.myUrl + '?a=manage&t=' + encodeURIComponent(opts.token);
  var list = names.length ? '<table role="presentation" cellpadding="0" cellspacing="0" style="width:100%;margin:12px 0 20px">' +
    names.map(function (n) { return '<tr><td style="padding:10px 0;border-bottom:1px solid #e5e5ea">' + escapeHtml(n) + '</td></tr>'; }).join('') + '</table>'
    : '<div style="margin:12px 0 20px;color:#6e6e73">目前沒有追蹤任何商品。</div>';
  var inner = '<div style="font-size:24px;font-weight:700;line-height:1.3;margin-bottom:6px">你的特價追蹤清單</div>' +
    '<div style="color:#6e6e73">你在「' + escapeHtml(opts.senderName) + '」追蹤的商品：</div>' + list +
    '<div style="margin-bottom:18px">' + mailButton(link, '查看或取消追蹤', false) + '</div>' +
    '<div style="font-size:13px;color:#86868b">如果不是你本人要求的，忽略這封信就好，你的追蹤不會有任何改變。</div>';
  return {
    subject: '你的特價追蹤清單（' + opts.senderName + '）',
    html: mailShell(inner, {siteBase: opts.siteBase, senderName: opts.senderName, preheader: '查看或取消你追蹤的商品'}),
    text: '你在「' + opts.senderName + '」追蹤的商品：\n' + (names.length ? names.map(function (n) { return '・' + n; }).join('\n') : '（目前沒有追蹤任何商品）') +
      '\n\n查看或取消追蹤：' + link + '\n\n如果不是你本人要求的，請忽略這封信，你的追蹤不會有任何改變。',
  };
}

function renderEmail(items, opts) {
  var site = opts.siteBase, token = encodeURIComponent(opts.token || '');
  var app = opts.myUrl || (site + '/my.html');   // 連結指向自己網站，不放 script.google.com
  var first = bestDeal(items[0].deals);
  var short = first.n.length > 22 ? first.n.slice(0, 22) + '…' : first.n;
  // 主旨開頭標出這次是哪種變化（再降價／新特價／又特價了／特價延長）
  var w0 = (items[0].why || [])[0];
  var verb = !w0 ? '降到 ' + money(first.p)
    : w0.kind === 'extend' ? '特價延長到 ' + md_(bestDeal(items[0].deals).end)
    : w0.kind === 'lower' ? '再降到 ' + money(first.p) : '特價 ' + money(first.p);
  var subject = (opts.test ? '[測試] ' : '') + (w0 ? '【' + CHANGE_TAG[w0.kind] + '】' : '') + short + (w0 ? ' ' : '') + verb +
    (items.length > 1 ? ' 等 ' + items.length + ' 件特價' : (first.b && (!w0 || w0.kind !== 'extend') ? '（省 ' + money(first.b - first.p) + '）' : ''));
  var pre = mainLine(first) + (compareLine(items[0].deals) ? '，' + compareLine(items[0].deals) : '');

  var blocks = items.map(function (it) {
    var b = bestDeal(it.deals);
    var url = site + '/p/' + encodeURIComponent(it.code) + '.html?ref=mail';
    var lines = it.deals.map(function (d) {
      return '<div style="font-size:13px;color:#6e6e73;margin-top:2px">' + escapeHtml(mainLine(d)) + '</div>';
    }).join('');
    var cmp = compareLine(it.deals);
    var unsub = app + '?a=unsub&t=' + token + '&c=' + encodeURIComponent(it.code);
    var why = (it.why || []);
    var tag = why.length ? '<div style="margin-bottom:4px"><span style="display:inline-block;font-size:12px;font-weight:600;color:#ffffff;background:' +
      (why[0].kind === 'extend' ? '#1d1d1f' : '#d70015') + ';border-radius:6px;padding:2px 8px">' + escapeHtml(CHANGE_TAG[why[0].kind]) + '</span></div>' : '';
    var whyHtml = why.map(function (w) {
      return '<div style="font-size:14px;color:#1d1d1f;font-weight:600;margin-top:4px">' + escapeHtml(w.text) + '</div>';
    }).join('');
    return '<tr><td style="padding:18px 0;border-bottom:1px solid #e5e5ea">' +
      '<table role="presentation" cellpadding="0" cellspacing="0" style="width:100%"><tr>' +
      '<td style="width:120px;vertical-align:top"><a href="' + escapeHtml(url) + '">' + img_(b.im, 108, 12) + '</a></td>' +
      '<td style="vertical-align:top;padding-left:14px">' + tag +
      '<a href="' + escapeHtml(url) + '" style="color:#1d1d1f;font-size:16px;font-weight:600;text-decoration:none;line-height:1.35">' + escapeHtml(b.n) + '</a>' +
      '<div style="margin-top:6px"><span style="font-size:24px;font-weight:600;color:#d70015">' + money(b.p) + '</span>' +
      (b.b ? ' <span style="font-size:14px;color:#86868b;text-decoration:line-through">' + money(b.b) + '</span>' : '') + '</div>' +
      whyHtml + lines + (cmp ? '<div style="font-size:13px;color:#1d1d1f;margin-top:2px">' + escapeHtml(cmp) + '</div>' : '') +
      '<div style="margin-top:12px">' + mailButton(url, '看價格紀錄和比價', false) + '</div>' +
      '<div style="font-size:12px;margin-top:8px"><a href="' + escapeHtml(unsub) + '" style="color:#86868b">不再追蹤這件</a></div>' +
      '</td></tr></table></td></tr>';
  }).join('');

  var rel = opts.related || [];
  var relHtml = rel.length ? '<div style="margin-top:26px"><div style="font-size:15px;font-weight:600;margin-bottom:10px">同類也在特價</div>' +
    '<table role="presentation" cellpadding="0" cellspacing="0" style="width:100%"><tr>' +
    rel.map(function (d) {
      var u = site + '/p/' + encodeURIComponent(d.c) + '.html?ref=mail';
      return '<td style="width:33%;vertical-align:top;padding-right:10px"><a href="' + escapeHtml(u) + '" style="text-decoration:none;color:#1d1d1f">' +
        img_(d.im, 150, 10) + '<div style="font-size:12px;margin-top:6px;line-height:1.35">' + escapeHtml(d.n.length > 26 ? d.n.slice(0, 26) + '…' : d.n) + '</div>' +
        '<div style="font-size:13px;color:#d70015;font-weight:600">' + money(d.p) + (d.pct ? '　-' + d.pct + '%' : '') + '</div></a></td>';
    }).join('') + '</tr></table>' +
    '<div style="text-align:center;margin-top:14px"><a href="' + escapeHtml(site + '/?ref=mail#deals') + '" style="color:#0066cc;font-size:14px;text-decoration:none">看今天全部特價 ›</a></div></div>' : '';

  var manage = app + '?a=manage&t=' + token;
  var inner = (opts.test ? '<div style="background:#fff8e1;border-radius:8px;padding:8px 12px;font-size:12px;color:#7a5200;margin-bottom:12px">這是後台寄出的測試信，用今天的真實特價產生。</div>' : '') +
    '<div style="font-size:22px;font-weight:700;line-height:1.3">你追蹤的商品特價了</div>' +
    '<table role="presentation" cellpadding="0" cellspacing="0" style="width:100%;border-collapse:collapse">' + blocks + '</table>' +
    relHtml;
  var html = mailShell(inner, {siteBase: site, senderName: opts.senderName, preheader: pre,
    footerLinks: [['管理追蹤清單', manage], ['取消訂閱', app + '?a=unsuball&t=' + token]]});

  var text = '你追蹤的商品特價了\n\n' + items.map(function (it) {
    var b = bestDeal(it.deals);
    return ((it.why || []).length ? '【' + CHANGE_TAG[it.why[0].kind] + '】' : '') + b.n + '\n' + money(b.p) + (b.b ? '（原價 ' + money(b.b) + '）' : '') + '\n' +
      (it.why || []).map(function (w) { return w.text + '\n'; }).join('') + it.deals.map(mainLine).join('\n') +
      (compareLine(it.deals) ? '\n' + compareLine(it.deals) : '') + '\n看價格紀錄和比價：' + site + '/p/' + it.code + '.html?ref=mail';
  }).join('\n\n') + '\n\n管理追蹤清單：' + manage + '\n取消訂閱（刪除 email）：' + app + '?a=unsuball&t=' + token;
  return {subject: subject, html: html, text: text};
}

/* ===== 網友回報（拍價格牌）===== */
var REPORT_KEEP_DAYS = 7;      // 價格牌沒有期限時保留幾天
var REPORT_MAX_AHEAD = 60;     // 期限最多幾天後（防亂填）
var REPORTS_PER_DAY = 300;     // 全站每天最多收幾筆
var REPORTS_PER_CODE_DAY = 10; // 同一件商品每天最多收幾筆

function addDays_(ymd, n) {
  var d = new Date(ymd + 'T00:00:00Z');
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
}

function toInt_(v) {
  if (v === null || v === undefined || v === '') return null;
  var n = Number(String(v).replace(/[,\s]/g, ''));
  return isFinite(n) && Math.floor(n) === n ? n : NaN;
}

/**
 * 檢查一筆回報；today 為台灣日期 YYYY-MM-DD。
 * 回傳 {ok:true, rec} 或 {ok:false, error}。rec 只含公開顯示需要的欄位，不含任何個人資料。
 */
function validateReport(b, today) {
  var code = String(b.code || '').trim();
  if (!validCode(code)) return {ok: false, error: 'bad_code'};
  var price = toInt_(b.price), original = toInt_(b.original), discount = toInt_(b.discount);
  if (!(price > 0 && price <= 500000)) return {ok: false, error: 'bad_price'};
  if (isNaN(original) || isNaN(discount)) return {ok: false, error: 'bad_price'};
  if (original !== null && discount !== null && original - discount !== price) return {ok: false, error: 'price_mismatch'};
  if (original !== null && original < price) return {ok: false, error: 'price_mismatch'};
  var end = String(b.end || '').trim();
  if (end) {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(end)) return {ok: false, error: 'bad_date'};
    if (end < today) return {ok: false, error: 'expired'};
    if (end > addDays_(today, REPORT_MAX_AHEAD)) return {ok: false, error: 'bad_date'};
  } else {
    end = addDays_(today, REPORT_KEEP_DAYS);
  }
  var store = String(b.store || '').replace(/[<>"'&\s]/g, '').slice(0, 10);
  var name = String(b.name || '').replace(/[<>]/g, '').trim().slice(0, 60);
  var src = b.src === 'camera' ? 'camera' : 'photo';
  return {ok: true, rec: {code: code, name: name, original: original, discount: discount === null && original !== null ? original - price : discount,
                          price: price, end: end, store: store, src: src}};
}

function reportKey(rec) { return rec.code + '|' + rec.price + '|' + rec.end; }

var FLAG_REASONS = ['價格不對', '商品不對', '特價已經沒了', '其他'];
var FLAGS_PER_DAY = 200;      // 全站每天最多收幾筆錯誤回報
var FLAG_AUTO_HIDE = 3;       // 至少幾次回報才自動隱藏（且要多於登錄人數）

/** 檢查一筆「回報錯誤」：只收商品編號、價格、到期日、原因，不含個人資料。 */
function validateFlag(b) {
  var code = String(b.code || '').trim(), price = toInt_(b.price), end = String(b.end || '').trim();
  if (!validCode(code)) return {ok: false, error: 'bad_code'};
  if (!(price > 0 && price <= 500000)) return {ok: false, error: 'bad_price'};
  if (!/^\d{4}-\d{2}-\d{2}$/.test(end)) return {ok: false, error: 'bad_date'};
  var reason = FLAG_REASONS.indexOf(b.reason) >= 0 ? b.reason : '其他';
  return {ok: true, rec: {code: code, price: price, end: end, reason: reason}};
}

var FEEDBACK_TYPES = ['資料錯誤', '功能建議', '使用問題', '其他'];
var FEEDBACK_PER_DAY = 100;     // 全站每天最多收幾則意見回饋
var FEEDBACK_KEEP_DAYS = 365;   // 意見回饋保存一年後刪除
var RECAPTCHA_MIN_SCORE = 0.5;  // reCAPTCHA v3 分數低於這個當成機器人

/**
 * 檢查一則意見回饋。hp 是隱藏欄位（真人看不到），有填就是機器人。
 * 回傳 {ok:true, rec} 或 {ok:false, error}。
 */
function validateFeedback(b) {
  if (b.hp) return {ok: false, error: 'spam'};
  var msg = String(b.message || '').trim();
  if (msg.length < 3) return {ok: false, error: 'too_short'};
  if (msg.length > 2000) return {ok: false, error: 'too_long'};
  var type = FEEDBACK_TYPES.indexOf(b.type) >= 0 ? b.type : '其他';
  var email = '';
  if (b.email) { email = normalizeEmail(b.email); if (!email) return {ok: false, error: 'bad_email'}; }
  var page = String(b.page || '').replace(/[^\w\-./?=&%#]/g, '').slice(0, 200);
  return {ok: true, rec: {type: type, message: msg, email: email, page: page}};
}

/** reCAPTCHA v3 驗證結果是否通過（官方 siteverify 回傳的 JSON）。 */
function recaptchaPassed(r, action) {
  return !!(r && r.success && r.action === action && Number(r.score) >= RECAPTCHA_MIN_SCORE);
}

/** 錯誤回報次數夠多（至少 FLAG_AUTO_HIDE 次，且多於登錄人數）就自動隱藏。 */
function shouldAutoHide(flagCount, reportCount) {
  return flagCount >= Math.max(FLAG_AUTO_HIDE, (reportCount || 0) + 1);
}

if (typeof module !== 'undefined') {
  module.exports = {safeCell: safeCell, normalizeEmail: normalizeEmail, validCode: validCode, escapeHtml: escapeHtml, dealKey: dealKey,
    canResendConfirm: canResendConfirm, currentKey: currentKey, mainLine: mainLine, compareLine: compareLine,
    pickRelated: pickRelated, isStalePending: isStalePending, bestDeal: bestDeal, pickNotifications: pickNotifications, isBetterDeal: isBetterDeal, dealChanges: dealChanges, renderEmail: renderEmail, dealLine: dealLine, topDeals: topDeals, pickTestItems: pickTestItems, validateReport: validateReport, reportKey: reportKey, validateFlag: validateFlag, shouldAutoHide: shouldAutoHide, validateFeedback: validateFeedback, recaptchaPassed: recaptchaPassed, mailShell: mailShell, renderConfirmEmail: renderConfirmEmail, renderManageEmail: renderManageEmail, addDays_: addDays_,
    MAX_SUBS_PER_EMAIL: MAX_SUBS_PER_EMAIL};
}
