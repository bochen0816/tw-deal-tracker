/**
 * 特價 Email 通知＋管理後台（Apps Script，綁定在一份 Google 試算表上）。
 *
 * 部署方式見 gas/README.md。重點：
 *   - 用網站專用 Gmail 建立試算表 → 擴充功能 → Apps Script，貼上本資料夾檔案
 *   - 執行 setup()，帳號本人按「允許」
 *   - 部署為網頁應用程式（執行身分：我；存取權：任何人），網址填進網站 config.json
 *
 * 試算表分頁：
 *   subs   訂閱：email | code | name | status | created | lastKey
 *   emails 信箱：email | token | confirmed | created | lastConfirmSent
 *   狀態    後台總覽（每天自動更新）
 * 試算表上方選單「通知後台」：寄測試信給我、立即檢查網站狀態。
 */

var SHEET_SUBS = 'subs';
var SHEET_EMAILS = 'emails';
var SHEET_STATUS = '狀態';
var SHEET_REPORTS = 'reports';
var SHEET_HIDE = '隱藏網友登錄';   // 管理者手動填：要從網站拿掉的網友登錄
var SHEET_FLAGS = '錯誤回報';       // 網友按「回報錯誤」累積在這裡
var SHEET_FEEDBACK = '意見回饋';    // 網站的意見回饋表單

function cfg_() {
  var p = PropertiesService.getScriptProperties();
  var site = (p.getProperty('SITE_BASE') || 'https://bochen0816.github.io/tw-deal-tracker').replace(/\/$/, '');
  return {
    siteBase: site,
    dealsUrl: p.getProperty('DEALS_URL') || site + '/deals.json',
    statusUrl: p.getProperty('STATUS_URL') || site + '/status.json',
    senderName: p.getProperty('SENDER_NAME') || '先別買',
    adminEmail: p.getProperty('ADMIN_EMAIL') || Session.getEffectiveUser().getEmail(),
    appUrl: ScriptApp.getService().getUrl() || '',
  };
}

function book_() {
  var active = SpreadsheetApp.getActiveSpreadsheet();
  if (active) return active;
  var p = PropertiesService.getScriptProperties(), id = p.getProperty('SHEET_ID');
  if (id) return SpreadsheetApp.openById(id);
  var ss = SpreadsheetApp.create('特價通知後台');
  p.setProperty('SHEET_ID', ss.getId());
  return ss;
}

function sheet_(name, header) {
  var ss = book_(), sh = ss.getSheetByName(name);
  if (!sh) {
    sh = ss.insertSheet(name);
    if (header) { sh.appendRow(header); sh.setFrozenRows(1); }
  }
  return sh;
}
function reportsSheet_() { return sheet_(SHEET_REPORTS, ['key', 'code', 'name', 'original', 'discount', 'price', 'end', 'stores', 'count', 'first', 'last', 'src']); }

function todayTw_() { return Utilities.formatDate(new Date(), 'Asia/Taipei', 'yyyy-MM-dd'); }

/** 收一筆拍價格牌回報。同一件、同價格、同期限視為同一筆，只累計人數與分店。 */
function addReport_(b) {
  var today = todayTw_(), v = validateReport(b, today);
  if (!v.ok) return json_(v);
  var rec = v.rec, props = PropertiesService.getScriptProperties();
  var dayKey = 'rep:' + today, n = Number(props.getProperty(dayKey) || 0);
  if (n >= REPORTS_PER_DAY) return json_({ok: false, error: 'busy'});
  var sh = reportsSheet_(), rows = sh.getDataRange().getValues(), key = reportKey(rec), now = new Date().toISOString();
  var todayForCode = 0;
  for (var i = 1; i < rows.length; i++) {
    if (String(rows[i][1]) === rec.code && String(rows[i][10]).slice(0, 10) >= today) todayForCode++;
  }
  if (todayForCode >= REPORTS_PER_CODE_DAY) return json_({ok: false, error: 'busy'});
  props.setProperty(dayKey, String(n + 1));
  for (var j = 1; j < rows.length; j++) {
    if (rows[j][0] === key) {
      var stores = String(rows[j][7] || '').split(',').filter(String);
      if (rec.store && stores.indexOf(rec.store) < 0 && stores.length < 5) stores.push(rec.store);
      sh.getRange(j + 1, 8, 1, 4).setValues([[stores.join(','), Number(rows[j][8] || 1) + 1, rows[j][9], now]]);
      if (rec.src === 'camera' && rows[j][11] !== 'camera') sh.getRange(j + 1, 12).setValue('camera');
      return json_({ok: true, merged: true});
    }
  }
  sh.appendRow([key, rec.code, rec.name, rec.original, rec.discount, rec.price, rec.end, rec.store, 1, now, now, rec.src]);
  return json_({ok: true});
}

/** 公開：目前有效的回報（網站產生頁面時讀取）。不含任何個人資料。 */
function reportsJson_() {
  var today = todayTw_(), rows = reportsSheet_().getDataRange().getValues(), out = [];
  for (var i = 1; i < rows.length; i++) {
    var end = rows[i][6] instanceof Date ? Utilities.formatDate(rows[i][6], 'Asia/Taipei', 'yyyy-MM-dd') : String(rows[i][6]);
    if (end < today) continue;
    out.push({c: String(rows[i][1]), n: String(rows[i][2] || ''), o: rows[i][3] === '' ? null : Number(rows[i][3]),
              a: rows[i][4] === '' ? null : Number(rows[i][4]), p: Number(rows[i][5]), e: end,
              s: String(rows[i][7] || '').split(',').filter(String), k: Number(rows[i][8] || 1),
              t: String(rows[i][10]).slice(0, 10), cam: rows[i][11] === 'camera'});
  }
  return out;
}

function hideSheet_() { return sheet_(SHEET_HIDE, ['商品編號', '價格（空白＝這件全部）', '到期日（空白＝這個價格全部）', '原因', '加入日期']); }
function flagsSheet_() { return sheet_(SHEET_FLAGS, ['key', '商品編號', '價格', '到期日', '回報次數', '原因', '第一次', '最近一次', '已自動隱藏']); }

function ymd_(v) { return v instanceof Date ? Utilities.formatDate(v, 'Asia/Taipei', 'yyyy-MM-dd') : String(v || '').trim(); }

/** 收一筆「回報錯誤」。同一筆登錄只記一列，累計次數與原因。 */
function addFlag_(b) {
  var v = validateFlag(b);
  if (!v.ok) return json_(v);
  var rec = v.rec, today = todayTw_(), props = PropertiesService.getScriptProperties();
  var dayKey = 'flag:' + today, n = Number(props.getProperty(dayKey) || 0);
  if (n >= FLAGS_PER_DAY) return json_({ok: false, error: 'busy'});
  props.setProperty(dayKey, String(n + 1));
  var sh = flagsSheet_(), rows = sh.getDataRange().getValues(), key = reportKey(rec), now = new Date().toISOString();
  for (var i = 1; i < rows.length; i++) {
    if (rows[i][0] === key) {
      var reasons = String(rows[i][5] || '');
      if (reasons.indexOf(rec.reason) < 0) reasons = reasons ? reasons + '、' + rec.reason : rec.reason;
      sh.getRange(i + 1, 5, 1, 4).setValues([[Number(rows[i][4] || 0) + 1, reasons, rows[i][6], now]]);
      return json_({ok: true});
    }
  }
  sh.appendRow([key, rec.code, rec.price, rec.end, 1, rec.reason, now, now, '']);
  return json_({ok: true});
}

function feedbackSheet_() { return sheet_(SHEET_FEEDBACK, ['時間', '類型', '內容', 'email（選填）', '頁面', 'reCAPTCHA 分數', '處理狀態']); }

/** reCAPTCHA v3：後台有設定 RECAPTCHA_SECRET 才驗證；沒設定就只靠隱藏欄位與每日上限。 */
function verifyRecaptcha_(token, action) {
  var secret = PropertiesService.getScriptProperties().getProperty('RECAPTCHA_SECRET');
  if (!secret) return {ok: true, score: ''};
  if (!token) return {ok: false};
  try {
    var r = JSON.parse(UrlFetchApp.fetch('https://www.google.com/recaptcha/api/siteverify', {
      method: 'post', payload: {secret: secret, response: String(token)}, muteHttpExceptions: true}).getContentText());
    return {ok: recaptchaPassed(r, action), score: r.score};
  } catch (err) { return {ok: false}; }
}

/** 收一則意見回饋。 */
function addFeedback_(b) {
  var v = validateFeedback(b);
  if (!v.ok) return json_(v.error === 'spam' ? {ok: true} : v);   // 機器人：假裝成功，不存
  var cap = verifyRecaptcha_(b.token, 'feedback');
  if (!cap.ok) return json_({ok: false, error: 'captcha'});
  var props = PropertiesService.getScriptProperties(), dayKey = 'fb:' + todayTw_();
  var n = Number(props.getProperty(dayKey) || 0);
  if (n >= FEEDBACK_PER_DAY) return json_({ok: false, error: 'busy'});
  props.setProperty(dayKey, String(n + 1));
  var r = v.rec;
  // 開頭是 = + - @ 的內容加上單引號，避免在試算表被當成公式
  var safe = function (t) { return /^[=+\-@]/.test(t) ? "'" + t : t; };
  feedbackSheet_().appendRow([new Date().toISOString(), r.type, safe(r.message), r.email, r.page, cap.score, '未處理']);
  return json_({ok: true});
}

/** 每天：有新的意見回饋就寄一封整理信給管理者；超過保存期限的刪除。 */
function feedbackDigest_() {
  var sh = feedbackSheet_(), rows = sh.getDataRange().getValues(), p = PropertiesService.getScriptProperties();
  var last = p.getProperty('FEEDBACK_LAST') || '', cut = addDays_(todayTw_(), -FEEDBACK_KEEP_DAYS);
  for (var i = rows.length - 1; i >= 1; i--) { if (String(rows[i][0]).slice(0, 10) < cut) sh.deleteRow(i + 1); }
  rows = sh.getDataRange().getValues();
  var fresh = rows.filter(function (r, i) { return i > 0 && String(r[0]) > last; });
  if (!fresh.length) return 0;
  var c = cfg_();
  MailApp.sendEmail({
    to: c.adminEmail, name: c.senderName + ' 後台',
    subject: '【' + c.senderName + '】新的意見回饋 ' + fresh.length + ' 則',
    body: fresh.map(function (r) {
      return '・［' + r[1] + '］' + String(r[2]).slice(0, 300) + (r[3] ? '\n  回覆信箱：' + r[3] : '') + (r[4] ? '\n  頁面：' + r[4] : '');
    }).join('\n\n') + '\n\n全部回饋：' + book_().getUrl(),
  });
  p.setProperty('FEEDBACK_LAST', String(fresh[fresh.length - 1][0]));
  return fresh.length;
}

/** 公開：要隱藏的網友登錄 [[編號, 價格或 null, 到期日或 null], ...]（管理者手動＋錯誤回報自動）。 */
function hiddenJson_() {
  var out = [], counts = {};
  reportsSheet_().getDataRange().getValues().forEach(function (r, i) { if (i > 0) counts[r[0]] = Number(r[8] || 1); });
  hideSheet_().getDataRange().getValues().forEach(function (r, i) {
    var code = String(r[0] || '').trim();
    if (i === 0 || !validCode(code)) return;
    var price = toInt_(r[1]);
    out.push([code, price > 0 ? price : null, ymd_(r[2]) || null]);
  });
  var fs = flagsSheet_(), rows = fs.getDataRange().getValues();
  for (var i = 1; i < rows.length; i++) {
    var end = ymd_(rows[i][3]), key = rows[i][1] + '|' + rows[i][2] + '|' + end;
    if (shouldAutoHide(Number(rows[i][4] || 0), counts[key])) {
      out.push([String(rows[i][1]), Number(rows[i][2]), end]);
      if (rows[i][8] !== '是') fs.getRange(i + 1, 9).setValue('是');
    }
  }
  return out;
}

/** 刪掉過期一天以上的回報。 */
function pruneReports_() {
  var sh = reportsSheet_(), rows = sh.getDataRange().getValues(), cut = addDays_(todayTw_(), -1), n = 0;
  for (var i = rows.length - 1; i >= 1; i--) {
    var end = rows[i][6] instanceof Date ? Utilities.formatDate(rows[i][6], 'Asia/Taipei', 'yyyy-MM-dd') : String(rows[i][6]);
    if (end < cut) { sh.deleteRow(i + 1); n++; }
  }
  return n;
}

function subsSheet_() { return sheet_(SHEET_SUBS, ['email', 'code', 'name', 'status', 'created', 'lastKey']); }
function emailsSheet_() { return sheet_(SHEET_EMAILS, ['email', 'token', 'confirmed', 'created', 'lastConfirmSent']); }
function today_() { return Utilities.formatDate(new Date(), 'Asia/Taipei', 'yyyy-MM-dd'); }

/** 第一次部署時執行一次：建立分頁、每日排程。 */
function setup() {
  subsSheet_(); emailsSheet_(); sheet_(SHEET_STATUS);
  var ss = book_();
  ['工作表1', 'Sheet1'].forEach(function (n) { var s = ss.getSheetByName(n); if (s && ss.getSheets().length > 3) ss.deleteSheet(s); });
  ScriptApp.getProjectTriggers().forEach(function (t) { if (t.getHandlerFunction() === 'daily') ScriptApp.deleteTrigger(t); });
  // 網站每天台灣時間約 04:17 開始更新、05:00 前完成；06 點檢查並寄信
  ScriptApp.newTrigger('daily').timeBased().everyDays(1).atHour(6).create();
  protectSheets();
  checkNow();
}

/**
 * 三個分頁加上「修改前先警告」：手動修改時會先跳確認視窗，避免誤改。
 * 只是警告，不影響程式寫入，也不影響篩選、排序與篩選器檢視畫面。重複執行不會疊加。
 */
function protectSheets() {
  hideSheet_(); flagsSheet_(); feedbackSheet_();
  [SHEET_SUBS, SHEET_EMAILS, SHEET_STATUS, SHEET_REPORTS, SHEET_FLAGS].forEach(function (name) {
    var sh = book_().getSheetByName(name);
    if (!sh) return;
    sh.getProtections(SpreadsheetApp.ProtectionType.SHEET).forEach(function (p) { p.remove(); });
    sh.protect().setDescription('通知後台資料：程式自動維護，請勿手動修改').setWarningOnly(true);
  });
}

/** 試算表選單 */
function onOpen() {
  SpreadsheetApp.getUi().createMenu('通知後台')
    .addItem('寄測試信（可指定訂閱者或商品）', 'sendTestEmail')
    .addItem('立即檢查網站狀態', 'checkNow')
    .addToUi();
}

function json_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}

function fetchJson_(url) {
  var res = UrlFetchApp.fetch(url, {muteHttpExceptions: true});
  if (res.getResponseCode() !== 200) throw new Error('讀不到 ' + url + '（HTTP ' + res.getResponseCode() + '）');
  return JSON.parse(res.getContentText());
}

/** 特價資料（快取 30 分鐘）。讀不到時當作沒有特價。 */
function dealsCached_() {
  var cache = CacheService.getScriptCache(), hit = cache.get('deals');
  if (hit) return JSON.parse(hit);
  try {
    var res = UrlFetchApp.fetch(cfg_().dealsUrl, {muteHttpExceptions: true});
    if (res.getResponseCode() !== 200) return {};
    var txt = res.getContentText();
    if (txt.length < 95000) cache.put('deals', txt, 1800);
    return JSON.parse(txt);
  } catch (err) {
    return {};
  }
}

function findEmail_(sh, email) {
  var v = sh.getDataRange().getValues();
  for (var i = 1; i < v.length; i++) if (v[i][0] === email) return {row: i + 1, token: v[i][1], confirmed: v[i][2] === true, lastSent: v[i][4]};
  return null;
}

/** 由下往上刪列，避免列號位移。 */
function deleteRows_(sh, rowNumbers) {
  rowNumbers.sort(function (a, b) { return b - a; }).forEach(function (r) { sh.deleteRow(r); });
}

/** 網站表單送出：{email, code, name}（Content-Type: text/plain，避免 CORS 預檢）。 */
function doPost(e) {
  var lock = LockService.getScriptLock();
  lock.waitLock(20000);
  try {
    var body = {};
    try { body = JSON.parse(e.postData.contents); } catch (err) { return json_({ok: false, error: 'bad_request'}); }
    if (body.a === 'report') return addReport_(body);
    if (body.a === 'flag') return addFlag_(body);
    if (body.a === 'feedback') return addFeedback_(body);
    var email = normalizeEmail(body.email), code = String(body.code || '');
    var name = String(body.name || '').slice(0, 120);
    if (!email) return json_({ok: false, error: 'bad_email'});
    if (body.a === 'manage') return requestManage_(email);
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
      mine++;
      if (String(rows[i][1]) === code) found = i + 1;
    }
    if (!found && mine >= MAX_SUBS_PER_EMAIL) return json_({ok: false, error: 'too_many'});
    var status = rec.confirmed ? 'active' : 'pending';
    if (!found) {
      var key = currentKey(dealsCached_(), code);  // 現在的特價不寄，只通知之後的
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

/**
 * 「管理我的追蹤」：把管理連結寄到這個信箱。
 * 不論信箱有沒有訂閱都回一樣的結果，避免被拿來查別人有沒有訂閱；10 分鐘內只寄一次。
 */
function requestManage_(email) {
  var es = emailsSheet_(), rec = findEmail_(es, email), now = new Date();
  if (rec && canResendConfirm(rec.lastSent ? String(rec.lastSent) : '', now.getTime())) {
    var rows = subsSheet_().getDataRange().getValues().filter(function (r, i) { return i > 0 && r[0] === email; });
    if (rec.confirmed) sendManage_(email, rec.token, rows);
    else sendConfirm_(email, rec.token, rows.length ? String(rows[0][2] || rows[0][1]) : '');
    es.getRange(rec.row, 5).setValue(now.toISOString());
  }
  return json_({ok: true});
}

function sendManage_(email, token, rows) {
  var c = cfg_();
  var link = c.appUrl + '?a=manage&t=' + encodeURIComponent(token);
  var names = rows.map(function (r) { return String(r[2] || r[1]); });
  var list = names.length ? names.map(function (n) { return '・' + n; }).join('\n') : '（目前沒有追蹤任何商品）';
  MailApp.sendEmail({
    to: email, name: c.senderName,
    subject: '你的特價追蹤清單（' + c.senderName + '）',
    body: '你在「' + c.senderName + '」追蹤的商品：\n' + list + '\n\n查看或取消追蹤：' + link +
      '\n\n如果不是你本人要求的，請忽略這封信，你的追蹤不會有任何改變。',
    htmlBody: '<div style="font-family:-apple-system,BlinkMacSystemFont,\'PingFang TC\',\'Noto Sans TC\',sans-serif;max-width:520px;color:#1d1d1f">' +
      '<p>你在「' + escapeHtml(c.senderName) + '」追蹤的商品：</p>' +
      (names.length ? '<ul style="padding-left:1.2em">' + names.map(function (n) { return '<li>' + escapeHtml(n) + '</li>'; }).join('') + '</ul>'
                    : '<p>目前沒有追蹤任何商品。</p>') +
      '<p><a href="' + escapeHtml(link) + '" style="display:inline-block;background:#0071e3;color:#fff;padding:10px 22px;border-radius:980px;text-decoration:none">查看或取消追蹤</a></p>' +
      '<p style="font-size:13px;color:#6e6e73">如果不是你本人要求的，請忽略這封信，你的追蹤不會有任何改變。' +
      '<a href="' + escapeHtml(c.siteBase + '/privacy.html') + '" style="color:#0066cc">隱私權說明</a></p></div>',
  });
}

function sendConfirm_(email, token, name) {
  var c = cfg_();
  var link = c.appUrl + '?a=confirm&t=' + encodeURIComponent(token);
  var manage = c.appUrl + '?a=manage&t=' + encodeURIComponent(token);
  MailApp.sendEmail({
    to: email, name: c.senderName,
    subject: '請確認特價通知（' + (name || '好市多商品') + '）',
    body: '有人用這個信箱在「' + c.senderName + '」訂閱了好市多商品的特價通知：' + name +
      '\n\n確認訂閱請開啟：' + link + '\n\n之後要查看或取消追蹤：' + manage +
      '\n\n如果不是你本人，請忽略這封信；7 天內沒有確認，這筆資料會自動刪除。',
    htmlBody: '<div style="font-family:-apple-system,BlinkMacSystemFont,\'PingFang TC\',\'Noto Sans TC\',sans-serif;max-width:520px;color:#1d1d1f">' +
      '<p>有人用這個信箱在「' + escapeHtml(c.senderName) + '」訂閱了好市多商品的特價通知：</p>' +
      '<p style="font-weight:600">' + escapeHtml(name) + '</p>' +
      '<p><a href="' + escapeHtml(link) + '" style="display:inline-block;background:#0071e3;color:#fff;padding:10px 22px;border-radius:980px;text-decoration:none">確認訂閱</a></p>' +
      '<p style="font-size:14px">之後要查看或取消追蹤：<a href="' + escapeHtml(manage) + '" style="color:#0066cc">管理我的追蹤</a>（請保留這封信）</p>' +
      '<p style="font-size:13px;color:#6e6e73">如果不是你本人，請忽略這封信；7 天內沒有確認，這筆資料會自動刪除。' +
      '<a href="' + escapeHtml(c.siteBase + '/privacy.html') + '" style="color:#0066cc">隱私權說明</a></p></div>',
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

/** 信裡的連結：確認、取消單件、取消全部（刪除 email）、管理清單。 */
function doGet(e) {
  var a = (e.parameter.a || ''), token = (e.parameter.t || '');
  if (a === 'reports') return json_({ok: true, items: reportsJson_()});
  if (a === 'hidden') return json_({ok: true, items: hiddenJson_()});
  if (!token) return page_('連結不完整', '<p>請從通知信中的連結開啟。</p>');
  var lock = LockService.getScriptLock();
  lock.waitLock(20000);
  try {
    var es = emailsSheet_(), v = es.getDataRange().getValues(), rec = null;
    for (var i = 1; i < v.length; i++) if (v[i][1] === token) { rec = {row: i + 1, email: v[i][0]}; break; }
    if (!rec) return page_('找不到這個訂閱', '<p>這個連結可能已失效，或資料已經刪除。</p>');
    var ss = subsSheet_(), rows = ss.getDataRange().getValues(), del = [];

    if (a === 'confirm') {
      es.getRange(rec.row, 3).setValue(true);
      for (var j = 1; j < rows.length; j++) if (rows[j][0] === rec.email && rows[j][3] === 'pending') { ss.getRange(j + 1, 4).setValue('active'); rows[j][3] = 'active'; }
      return page_('訂閱完成', '<p>之後追蹤的商品有新特價或再降價時，會寄信到 ' + escapeHtml(rec.email) + '。</p>' +
        manageHtml_(rec, token, rows) +
        '<p style="font-size:13px;color:#6e6e73">之後要查看或取消，可以用確認信裡的「管理我的追蹤」，或任何一封通知信下方的連結。</p>');
    }
    if (a === 'unsub') {
      var code = String(e.parameter.c || '');
      for (var k = 1; k < rows.length; k++) if (rows[k][0] === rec.email && String(rows[k][1]) === code) del.push(k + 1);
      deleteRows_(ss, del);
      return page_('已取消追蹤', '<p>這件商品不會再寄通知給你，相關資料已刪除。</p>');
    }
    if (a === 'unsuball') {
      for (var m = 1; m < rows.length; m++) if (rows[m][0] === rec.email) del.push(m + 1);
      deleteRows_(ss, del);
      es.deleteRow(rec.row);
      return page_('已取消全部通知', '<p>不會再寄任何特價通知，你的 email 與追蹤清單已全部刪除。</p>');
    }
    return page_('你的追蹤清單', manageHtml_(rec, token, rows));
  } finally {
    lock.releaseLock();
  }
}

/** 追蹤清單（每件可取消）＋取消全部。 */
function manageHtml_(rec, token, rows) {
    var c = cfg_(), list = rows.filter(function (r, idx) { return idx > 0 && r[0] === rec.email; });
    var items = list.map(function (r) {
      return '<li style="margin:10px 0"><a href="' + escapeHtml(c.siteBase + '/p/' + r[1] + '.html') + '" target="_top" style="color:#1d1d1f">' + escapeHtml(r[2] || r[1]) + '</a>' +
        (r[3] === 'pending' ? '（尚未確認）' : '') +
        '　<a href="' + escapeHtml(c.appUrl + '?a=unsub&t=' + encodeURIComponent(token) + '&c=' + encodeURIComponent(r[1])) + '" target="_top" style="color:#0066cc">取消</a></li>';
    }).join('');
    return '<h2 style="font-size:17px;margin:24px 0 4px">目前追蹤的商品</h2>' +
      (items ? '<ul style="padding-left:1.2em">' + items + '</ul>' : '<p>目前沒有追蹤任何商品。</p>') +
      '<p><a href="' + escapeHtml(c.appUrl + '?a=unsuball&t=' + encodeURIComponent(token)) + '" target="_top" style="color:#d70015">取消全部並刪除我的資料</a></p>';
}

/** 刪除未確認超過 7 天的訂閱與信箱（資料最小化）。 */
function pruneStale_() {
  var now = Date.now(), ss = subsSheet_(), rows = ss.getDataRange().getValues(), del = [];
  for (var i = 1; i < rows.length; i++) if (isStalePending(rows[i][3], String(rows[i][4]), now)) del.push(i + 1);
  deleteRows_(ss, del);
  var es = emailsSheet_(), ev = es.getDataRange().getValues(), delE = [];
  for (var j = 1; j < ev.length; j++) if (ev[j][2] !== true && isStalePending('pending', String(ev[j][3]), now)) delE.push(j + 1);
  deleteRows_(es, delE);
  return del.length + delE.length;
}

/** 每天執行：寄通知 → 清理 → 檢查網站 → 更新狀態 → 有問題才寄信給管理者。 */
function daily() {
  var issues = [], sent = 0, pruned = 0;
  try { sent = sendNotifications_(); } catch (err) { issues.push('寄送特價通知時發生錯誤：' + err.message); }
  try { pruned = pruneStale_(); } catch (err) { issues.push('清理未確認訂閱時發生錯誤：' + err.message); }
  try { pruneReports_(); } catch (err) { issues.push('清理過期回報時發生錯誤：' + err.message); }
  try { feedbackDigest_(); } catch (err) { issues.push('整理意見回饋時發生錯誤：' + err.message); }
  var st = checkSite_(issues);
  writeStatus_(st, issues, sent, pruned);
  alertIfNeeded_(issues);
}

var NOTIFY_MAX = 70;     // 一次最多寄幾封通知（免費 Gmail 每天約 100 位收件人）
var MAIL_RESERVE = 30;   // 保留給確認信與警示信的額度

function sendNotifications_() {
  var c = cfg_();
  var dealsByCode = fetchJson_(c.dealsUrl);
  var ss = subsSheet_(), rows = ss.getDataRange().getValues(), subs = [];
  for (var i = 1; i < rows.length; i++) subs.push({row: i + 1, email: rows[i][0], code: String(rows[i][1]), status: rows[i][3], lastKey: rows[i][5]});
  var picked = pickNotifications(subs, dealsByCode);
  var es = emailsSheet_(), ev = es.getDataRange().getValues(), tokens = {};
  for (var j = 1; j < ev.length; j++) tokens[ev[j][0]] = ev[j][1];

  var sentRows = {}, count = 0;
  Object.keys(picked.byEmail).forEach(function (email) {
    // 每天最多寄 NOTIFY_MAX 封通知，並保留 MAIL_RESERVE 封給當天的確認信與警示信；沒寄的明天補寄
    if (count >= NOTIFY_MAX || MailApp.getRemainingDailyQuota() <= MAIL_RESERVE) return;
    var items = picked.byEmail[email];
    var mail = renderEmail(items, {siteBase: c.siteBase, token: tokens[email], appUrl: c.appUrl, senderName: c.senderName,
      related: pickRelated(dealsByCode, items, 3)});
    MailApp.sendEmail({to: email, name: c.senderName, subject: mail.subject, body: mail.text, htmlBody: mail.html});
    items.forEach(function (it) { sentRows[email + '|' + it.code] = true; });
    count++;
  });
  picked.updates.forEach(function (u) {
    var r = rows[u.row - 1];
    if (sentRows[r[0] + '|' + String(r[1])]) ss.getRange(u.row, 6).setValue(u.key);
  });
  return count;
}

/** 檢查網站今天有沒有正常更新。回傳 status.json 內容（讀不到則為 null）。 */
function checkSite_(issues) {
  var c = cfg_(), st = null, today = today_();
  try { st = fetchJson_(c.statusUrl); } catch (err) { issues.push('讀不到網站狀態：' + err.message); return null; }
  if (st.date_tw !== today) issues.push('網站今天沒有更新（最後資料日期 ' + st.date_tw + '）。可能是好市多官網改版或每日更新流程失敗。');
  if (st.products_checked < 5000) issues.push('抓到的線上商品只有 ' + st.products_checked + ' 件，比平常少很多。');
  if (st.online_deals === 0) issues.push('今天沒有任何線上特價，可能是資料格式改變。');
  if (!st.store_items_parsed) issues.push('會員護照沒有解析到任何商品（賣場特價會是空的）。');
  else if (st.store_latest_end && st.store_latest_end < today) issues.push('會員護照的特價都已過期（最後到 ' + st.store_latest_end + '），新一期可能沒有抓到。');
  if (MailApp.getRemainingDailyQuota() < 10) issues.push('今天的寄信額度快用完（剩 ' + MailApp.getRemainingDailyQuota() + '）。');
  return st;
}

function writeStatus_(st, issues, sent, pruned) {
  var es = emailsSheet_().getDataRange().getValues(), ss = subsSheet_().getDataRange().getValues();
  var confirmed = es.filter(function (r, i) { return i > 0 && r[2] === true; }).length;
  var active = ss.filter(function (r, i) { return i > 0 && r[3] === 'active'; }).length;
  var rows = [
    ['項目', '值'],
    ['最後檢查時間', Utilities.formatDate(new Date(), 'Asia/Taipei', 'yyyy-MM-dd HH:mm')],
    ['狀態', issues.length ? '需要注意（' + issues.length + ' 項）' : '正常'],
    ['網站資料日期', st ? st.date_tw : '讀不到'],
    ['檢查的線上商品', st ? st.products_checked : ''],
    ['線上特價', st ? st.online_deals : ''],
    ['賣場特價（進行中／即將開始）', st ? st.store_now + '／' + st.store_next : ''],
    ['會員護照最後到期日', st ? st.store_latest_end : ''],
    ['已確認的訂閱信箱', confirmed],
    ['追蹤中的商品筆數', active],
    ['今天寄出通知', sent === undefined ? '（手動檢查不寄信）' : sent],
    ['今天清除未確認資料', pruned === undefined ? '' : pruned],
    ['剩餘寄信額度', MailApp.getRemainingDailyQuota()],
    ['問題', issues.join('\n') || '無'],
  ];
  var sh = sheet_(SHEET_STATUS);
  sh.clear();
  sh.getRange(1, 1, rows.length, 2).setValues(rows);
  sh.getRange(1, 1, 1, 2).setFontWeight('bold');
  sh.setColumnWidth(1, 220); sh.setColumnWidth(2, 520);
  sh.getRange(rows.length, 2).setWrap(true);
}

/** 有問題才寄信；同一天同樣的問題只寄一次。 */
function alertIfNeeded_(issues) {
  if (!issues.length) return;
  var c = cfg_(), p = PropertiesService.getScriptProperties();
  var key = today_() + '|' + issues.join('|');
  if (p.getProperty('LAST_ALERT') === key) return;
  MailApp.sendEmail({
    to: c.adminEmail, name: c.senderName + ' 後台',
    subject: '【' + c.senderName + '】需要注意：' + issues[0].slice(0, 40),
    body: '今天的自動檢查發現以下問題：\n\n- ' + issues.join('\n- ') +
      '\n\n網站：' + c.siteBase + '\n狀態總覽：' + book_().getUrl() + '\n\n沒有出錯的日子不會收到這封信。',
  });
  p.setProperty('LAST_ALERT', key);
}

/** 選單：立即檢查網站狀態（不寄通知）。 */
function checkNow() {
  var issues = [];
  var st = checkSite_(issues);
  writeStatus_(st, issues);
  try {
    SpreadsheetApp.getUi().alert(issues.length ? '需要注意：\n\n' + issues.join('\n') : '一切正常。網站資料日期：' + (st && st.date_tw));
  } catch (err) { /* 排程執行時沒有畫面 */ }
}

/** 選單：用今天的真實特價，寄一封測試通知信給管理者。 */
/**
 * 寄測試信（一律寄給管理者，不會寄給訂閱者）。
 * 從選單執行時會詢問：訂閱者 email（可只打一部分）或商品編號；留白＝今天的特價。
 */
function sendTestEmail(query) {
  var c = cfg_(), ui = null;
  try { ui = SpreadsheetApp.getUi(); } catch (err) { /* 排程或測試時沒有畫面 */ }
  if (ui && typeof query !== 'string') {
    var r = ui.prompt('寄測試信', '輸入訂閱者 email（可只打一部分）或商品編號，看他會收到的信。\n留白＝用今天的特價。\n測試信只會寄給你（' + c.adminEmail + '），不會寄給訂閱者。', ui.ButtonSet.OK_CANCEL);
    if (r.getSelectedButton() !== ui.Button.OK) return;
    query = r.getResponseText();
  }
  var dealsByCode = fetchJson_(c.dealsUrl);
  var rows = subsSheet_().getDataRange().getValues(), subs = [];
  for (var i = 1; i < rows.length; i++) subs.push({email: String(rows[i][0]), code: String(rows[i][1])});
  var pick = pickTestItems(query || '', subs, dealsByCode);
  if (pick.error) { if (ui) ui.alert(pick.error); return pick; }
  var mail = renderEmail(pick.items, {siteBase: c.siteBase, token: 'TEST', appUrl: c.appUrl, senderName: c.senderName,
    related: pickRelated(dealsByCode, pick.items, 3), test: true});
  MailApp.sendEmail({to: c.adminEmail, name: c.senderName, subject: mail.subject, body: mail.text, htmlBody: mail.html});
  if (ui) ui.alert('已寄出測試信到 ' + c.adminEmail + '\n\n' + pick.note);
  return pick;
}
