/**
 * 特價 Email 通知：Apps Script 部分（試算表、寄信、網頁回應）。
 *
 * 部署方式（見 gas/README.md）：
 *   1. 用網站專用 Gmail 建立 Apps Script 專案，貼上 Logic.gs、Code.gs、appsscript.json
 *   2. 執行 setup()（第一次會要求授權：由帳號本人按「允許」）
 *   3. 部署為網頁應用程式：執行身分「我」、存取權「任何人」
 *   4. 把網頁應用程式網址設成網站的 SUBSCRIBE_URL
 *
 * 試算表只存：email、追蹤的商品編號、狀態、時間。
 */

var SHEET_SUBS = 'subs';     // email | code | name | status | created | lastKey
var SHEET_EMAILS = 'emails'; // email | token | confirmed | created | lastConfirmSent

function cfg_() {
  var p = PropertiesService.getScriptProperties();
  var site = (p.getProperty('SITE_BASE') || 'https://bochen0816.github.io/tw-deal-tracker').replace(/\/$/, '');
  return {
    siteBase: site,
    dealsUrl: p.getProperty('DEALS_URL') || site + '/deals.json',
    senderName: p.getProperty('SENDER_NAME') || '降價雷達',
    appUrl: ScriptApp.getService().getUrl(),
  };
}

function book_() {
  var p = PropertiesService.getScriptProperties();
  var id = p.getProperty('SHEET_ID');
  if (id) return SpreadsheetApp.openById(id);
  var ss = SpreadsheetApp.create('特價通知訂閱清單');
  p.setProperty('SHEET_ID', ss.getId());
  return ss;
}

function sheet_(name, header) {
  var ss = book_();
  var sh = ss.getSheetByName(name);
  if (!sh) {
    sh = ss.insertSheet(name);
    sh.appendRow(header);
    sh.setFrozenRows(1);
  }
  return sh;
}

function subsSheet_() { return sheet_(SHEET_SUBS, ['email', 'code', 'name', 'status', 'created', 'lastKey']); }
function emailsSheet_() { return sheet_(SHEET_EMAILS, ['email', 'token', 'confirmed', 'created', 'lastConfirmSent']); }

/** 第一次部署時手動執行一次：建立試算表與每日排程。 */
function setup() {
  subsSheet_();
  emailsSheet_();
  var ss = book_();
  var def = ss.getSheetByName('工作表1') || ss.getSheetByName('Sheet1');
  if (def && ss.getSheets().length > 2) ss.deleteSheet(def);
  ScriptApp.getProjectTriggers().forEach(function (t) {
    if (t.getHandlerFunction() === 'daily') ScriptApp.deleteTrigger(t);
  });
  // 網站每天台灣時間 04:17 開始更新，約 05:00 前完成；06 點檢查並寄信
  ScriptApp.newTrigger('daily').timeBased().everyDays(1).atHour(6).create();
  Logger.log('試算表：' + ss.getUrl());
}

function findEmail_(sh, email) {
  var v = sh.getDataRange().getValues();
  for (var i = 1; i < v.length; i++) if (v[i][0] === email) return {row: i + 1, token: v[i][1], confirmed: v[i][2] === true, lastSent: v[i][4]};
  return null;
}

/** 特價資料（快取 30 分鐘，避免每次訂閱都下載）。讀不到時當作沒有特價。 */
function dealsCached_() {
  var cache = CacheService.getScriptCache(), hit = cache.get('deals');
  if (hit) return JSON.parse(hit);
  try {
    var res = UrlFetchApp.fetch(cfg_().dealsUrl, {muteHttpExceptions: true});
    if (res.getResponseCode() !== 200) return {};
    var txt = res.getContentText();
    if (txt.length < 95000) cache.put('deals', txt, 1800);  // 快取單筆上限約 100KB
    return JSON.parse(txt);
  } catch (err) {
    return {};
  }
}

function json_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}

/** 網站表單送出：{email, code, name}（Content-Type: text/plain，避免 CORS 預檢）。 */
function doPost(e) {
  var lock = LockService.getScriptLock();
  lock.waitLock(20000);
  try {
    var body = {};
    try { body = JSON.parse(e.postData.contents); } catch (err) { return json_({ok: false, error: 'bad_request'}); }
    var email = normalizeEmail(body.email), code = String(body.code || '');
    var name = String(body.name || '').slice(0, 120);
    if (!email) return json_({ok: false, error: 'bad_email'});
    if (!validCode(code)) return json_({ok: false, error: 'bad_code'});

    var es = emailsSheet_(), ss = subsSheet_(), now = new Date();
    var rec = findEmail_(es, email);
    if (!rec) {
      es.appendRow([email, Utilities.getUuid(), false, now.toISOString(), '']);
      rec = findEmail_(es, email);
    }
    var rows = ss.getDataRange().getValues(), mine = 0, found = 0;
    for (var i = 1; i < rows.length; i++) {
      if (rows[i][0] !== email) continue;
      if (rows[i][3] !== 'removed') mine++;
      if (rows[i][1] === code) found = i + 1;
    }
    if (!found && mine >= MAX_SUBS_PER_EMAIL) return json_({ok: false, error: 'too_many'});
    var status = rec.confirmed ? 'active' : 'pending';
    var key = currentKey(dealsCached_(), code);  // 現在的特價不寄，只通知之後的
    if (found) {
      var prev = rows[found - 1][3];
      if (prev === 'removed') ss.getRange(found, 3, 1, 4).setValues([[name, status, rows[found - 1][4], key]]);
      else ss.getRange(found, 3, 1, 2).setValues([[name, status]]);
    } else {
      ss.appendRow([email, code, name, status, now.toISOString(), key]);
    }
    if (!rec.confirmed && canResendConfirm(rec.lastSent ? String(rec.lastSent) : '', now.getTime())) {
      sendConfirm_(email, rec.token, name);
      es.getRange(rec.row, 5).setValue(now.toISOString());
    }
    return json_({ok: true, status: status});
  } finally {
    lock.releaseLock();
  }
}

function sendConfirm_(email, token, name) {
  var c = cfg_();
  var link = c.appUrl + '?a=confirm&t=' + encodeURIComponent(token);
  MailApp.sendEmail({
    to: email,
    name: c.senderName,
    subject: '請確認特價通知（' + (name || '好市多商品') + '）',
    body: '有人用這個信箱在「' + c.senderName + '」訂閱了好市多商品的特價通知：' + name +
      '\n\n確認訂閱請開啟：' + link + '\n\n如果不是你本人，請忽略這封信，不會再收到任何通知。',
    htmlBody: '<div style="font-family:-apple-system,BlinkMacSystemFont,\'PingFang TC\',\'Noto Sans TC\',sans-serif;max-width:520px;color:#1d1d1f">' +
      '<p>有人用這個信箱在「' + escapeHtml(c.senderName) + '」訂閱了好市多商品的特價通知：</p>' +
      '<p style="font-weight:600">' + escapeHtml(name) + '</p>' +
      '<p><a href="' + escapeHtml(link) + '" style="display:inline-block;background:#0071e3;color:#fff;padding:10px 22px;border-radius:980px;text-decoration:none">確認訂閱</a></p>' +
      '<p style="font-size:13px;color:#6e6e73">如果不是你本人，請忽略這封信，不會再收到任何通知。</p></div>',
  });
}

function page_(title, html) {
  var c = cfg_();
  return HtmlService.createHtmlOutput(
    '<meta name="viewport" content="width=device-width,initial-scale=1">' +
    '<div style="font-family:-apple-system,BlinkMacSystemFont,\'PingFang TC\',\'Noto Sans TC\',sans-serif;max-width:560px;margin:48px auto;padding:0 20px;color:#1d1d1f">' +
    '<h1 style="font-size:28px;font-weight:600">' + escapeHtml(title) + '</h1>' + html +
    '<p style="margin-top:32px"><a href="' + escapeHtml(c.siteBase) + '/" target="_top" style="color:#0066cc">回到' + escapeHtml(c.senderName) + ' ›</a></p></div>'
  ).setTitle(title);
}

/** 信裡的連結：確認、取消單件、取消全部、管理清單。 */
function doGet(e) {
  var a = (e.parameter.a || ''), token = (e.parameter.t || '');
  if (!token) return page_('連結不完整', '<p>請從通知信中的連結開啟。</p>');
  var es = emailsSheet_(), v = es.getDataRange().getValues(), rec = null;
  for (var i = 1; i < v.length; i++) if (v[i][1] === token) { rec = {row: i + 1, email: v[i][0]}; break; }
  if (!rec) return page_('找不到這個訂閱', '<p>連結可能已失效。</p>');
  var ss = subsSheet_(), rows = ss.getDataRange().getValues();

  if (a === 'confirm') {
    es.getRange(rec.row, 3).setValue(true);
    for (var j = 1; j < rows.length; j++) if (rows[j][0] === rec.email && rows[j][3] === 'pending') ss.getRange(j + 1, 4).setValue('active');
    return page_('訂閱完成', '<p>之後追蹤的商品有特價時，會寄信到 ' + escapeHtml(rec.email) + '。每封信都可以取消。</p>');
  }
  if (a === 'unsub') {
    var code = String(e.parameter.c || '');
    for (var k = 1; k < rows.length; k++) if (rows[k][0] === rec.email && String(rows[k][1]) === code) ss.getRange(k + 1, 4).setValue('removed');
    return page_('已取消追蹤', '<p>這件商品不會再寄通知給你。</p>');
  }
  if (a === 'unsuball') {
    for (var m = 1; m < rows.length; m++) if (rows[m][0] === rec.email) ss.getRange(m + 1, 4).setValue('removed');
    return page_('已取消全部通知', '<p>不會再寄任何特價通知到 ' + escapeHtml(rec.email) + '。</p>');
  }
  // manage
  var c = cfg_(), list = rows.filter(function (r, idx) { return idx > 0 && r[0] === rec.email && r[3] !== 'removed'; });
  var items = list.map(function (r) {
    return '<li style="margin:10px 0"><a href="' + escapeHtml(c.siteBase + '/p/' + r[1] + '.html') + '" target="_top" style="color:#1d1d1f">' + escapeHtml(r[2] || r[1]) + '</a>' +
      (r[3] === 'pending' ? '（尚未確認）' : '') +
      '　<a href="' + escapeHtml(c.appUrl + '?a=unsub&t=' + encodeURIComponent(token) + '&c=' + encodeURIComponent(r[1])) + '" target="_top" style="color:#0066cc">取消</a></li>';
  }).join('');
  return page_('你的追蹤清單', items ? '<ul style="padding-left:1.2em">' + items + '</ul>' : '<p>目前沒有追蹤任何商品。</p>');
}

/** 每天執行：比對特價，一人一封信。 */
function daily() {
  var c = cfg_();
  var res = UrlFetchApp.fetch(c.dealsUrl, {muteHttpExceptions: true});
  if (res.getResponseCode() !== 200) { Logger.log('讀不到特價資料：' + res.getResponseCode()); return; }
  var dealsByCode = JSON.parse(res.getContentText());

  var ss = subsSheet_(), rows = ss.getDataRange().getValues(), subs = [];
  for (var i = 1; i < rows.length; i++) subs.push({row: i + 1, email: rows[i][0], code: String(rows[i][1]), status: rows[i][3], lastKey: rows[i][5]});
  var picked = pickNotifications(subs, dealsByCode);

  var es = emailsSheet_(), ev = es.getDataRange().getValues(), tokens = {};
  for (var j = 1; j < ev.length; j++) tokens[ev[j][0]] = ev[j][1];

  var sentRows = {};
  Object.keys(picked.byEmail).forEach(function (email) {
    if (MailApp.getRemainingDailyQuota() < 1) { Logger.log('今日寄信額度用完，剩下的明天再寄'); return; }
    var mail = renderEmail(picked.byEmail[email], {siteBase: c.siteBase, token: tokens[email], appUrl: c.appUrl, senderName: c.senderName});
    MailApp.sendEmail({to: email, name: c.senderName, subject: mail.subject, body: mail.text, htmlBody: mail.html});
    picked.byEmail[email].forEach(function (it) { sentRows[email + '|' + it.code] = true; });
  });
  // 只有真的寄出的才記錄「已通知」，額度不足沒寄的明天會再試
  picked.updates.forEach(function (u) {
    var r = rows[u.row - 1];
    if (sentRows[r[0] + '|' + String(r[1])]) ss.getRange(u.row, 6).setValue(u.key);
  });
  Logger.log('寄出 ' + Object.keys(picked.byEmail).length + ' 封；剩餘額度 ' + MailApp.getRemainingDailyQuota());
}
