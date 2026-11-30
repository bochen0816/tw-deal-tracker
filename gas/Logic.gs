/**
 * 特價 Email 通知：純邏輯（不碰試算表、不寄信），可在 node 上測試（tests/gas_logic.test.js）。
 * Apps Script 與 node 都能執行：不使用 import/export。
 */

var EMAIL_RE = /^[^\s@<>()[\]\\,;:"]+@[^\s@<>()[\]\\,;:"]+\.[A-Za-z]{2,}$/;
var MAX_SUBS_PER_EMAIL = 50;
var CONFIRM_RESEND_MS = 10 * 60 * 1000;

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
function pickNotifications(subs, dealsByCode) {
  var byEmail = {}, updates = [];
  subs.forEach(function (s) {
    if (s.status !== 'active') return;
    var deals = dealsByCode[s.code];
    if (!deals || !deals.length) return;
    var key = dealKey(deals);
    if (key === s.lastKey) return;
    (byEmail[s.email] = byEmail[s.email] || []).push({code: s.code, deals: deals});
    updates.push({row: s.row, key: key});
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

/** 一封信列出這個人所有有特價的追蹤商品。 */
function renderEmail(items, opts) {
  var site = opts.siteBase, token = encodeURIComponent(opts.token), app = opts.appUrl;
  var first = items[0].deals[0].n;
  var subject = '特價通知：' + first + (items.length > 1 ? ' 等 ' + items.length + ' 件' : '');
  var rows = items.map(function (it) {
    var n = it.deals[0].n;
    var link = site + '/p/' + encodeURIComponent(it.code) + '.html';
    var unsub = app + '?a=unsub&t=' + token + '&c=' + encodeURIComponent(it.code);
    var lines = it.deals.map(function (d) {
      return '<div style="color:#d70015;font-weight:600">' + escapeHtml(dealLine(d)) + '</div>';
    }).join('');
    return '<tr><td style="padding:14px 0;border-bottom:1px solid #e5e5ea">' +
      '<a href="' + escapeHtml(link) + '" style="color:#1d1d1f;font-size:16px;text-decoration:none">' + escapeHtml(n) + '</a>' +
      lines +
      '<div style="font-size:12px;margin-top:4px"><a href="' + escapeHtml(unsub) + '" style="color:#6e6e73">不再追蹤這件</a></div>' +
      '</td></tr>';
  }).join('');
  var manage = app + '?a=manage&t=' + token;
  var html = '<div style="font-family:-apple-system,BlinkMacSystemFont,\'PingFang TC\',\'Noto Sans TC\',sans-serif;max-width:560px;margin:0 auto;color:#1d1d1f">' +
    '<p style="font-size:15px">你追蹤的商品有特價：</p>' +
    '<table style="width:100%;border-collapse:collapse">' + rows + '</table>' +
    '<p style="font-size:12px;color:#6e6e73;margin-top:20px">價格以好市多官網與賣場現場為準。' +
    '<a href="' + escapeHtml(manage) + '" style="color:#0066cc">管理追蹤清單</a>　' +
    '<a href="' + escapeHtml(app + '?a=unsuball&t=' + token) + '" style="color:#0066cc">取消全部通知</a></p>' +
    '<p style="font-size:12px;color:#6e6e73">' + escapeHtml(opts.senderName) + '（非好市多官方）</p></div>';
  var text = '你追蹤的商品有特價：\n\n' + items.map(function (it) {
    return it.deals[0].n + '\n' + it.deals.map(dealLine).join('\n') + '\n' + site + '/p/' + it.code + '.html';
  }).join('\n\n') + '\n\n管理追蹤清單：' + manage + '\n取消全部通知：' + app + '?a=unsuball&t=' + token;
  return {subject: subject, html: html, text: text};
}

if (typeof module !== 'undefined') {
  module.exports = {normalizeEmail: normalizeEmail, validCode: validCode, escapeHtml: escapeHtml, dealKey: dealKey,
    canResendConfirm: canResendConfirm, currentKey: currentKey, pickNotifications: pickNotifications, renderEmail: renderEmail, dealLine: dealLine,
    MAX_SUBS_PER_EMAIL: MAX_SUBS_PER_EMAIL};
}
