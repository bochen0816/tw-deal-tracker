// Core.gs：後台共用：設定、試算表工具、日期、網頁入口（doPost／doGet 依動作分派）、建置與選單。
// 所有 .gs 檔在 Apps Script 共用同一個全域範圍，檔案間可以直接互相呼叫。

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
    myUrl: site + '/my.html',   // 信件裡的連結都指向自己網站，不放 script.google.com（較不會被當成垃圾信）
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

function todayTw_() { return Utilities.formatDate(new Date(), 'Asia/Taipei', 'yyyy-MM-dd'); }

function ymd_(v) { return v instanceof Date ? Utilities.formatDate(v, 'Asia/Taipei', 'yyyy-MM-dd') : String(v || '').trim(); }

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

/** 由下往上刪列，避免列號位移。 */
function deleteRows_(sh, rowNumbers) {
  // Google 試算表不能刪掉「所有未凍結的列」：刪到只剩標題列時改成清空內容
  rowNumbers.sort(function (a, b) { return b - a; }).forEach(function (r) {
    try { sh.deleteRow(r); } catch (err) { sh.getRange(r, 1, 1, Math.max(1, sh.getLastColumn())).clearContent(); }
  });
}

/** 網站表單送出：{email, code, name}（Content-Type: text/plain，避免 CORS 預檢）。 */
function doPost(e) {
  var lock = LockService.getScriptLock();
  if (!lock.tryLock(20000)) return json_({ok: false, error: 'busy'});
  try {
    return handlePost_(e);
  } catch (err) {
    console.error('doPost 失敗：' + (err && err.stack || err));
    return json_({ok: false, error: 'server'});   // 回傳 JSON，網頁才看得到原因（不然只會顯示連不上）
  } finally {
    lock.releaseLock();
  }
}

/** 寄確認信或管理連結前先檢查全站每天的上限（防止有人用大量信箱把寄信額度用完）。 */
function mailBudget_() {
  var props = PropertiesService.getScriptProperties(), key = 'confirm:' + today_();
  var n = Number(props.getProperty(key) || 0);
  if (n >= CONFIRM_PER_DAY || MailApp.getRemainingDailyQuota() <= 5) return false;   // 最後 5 封留給警示信
  props.setProperty(key, String(n + 1));
  return true;
}

function handlePost_(e) {
  {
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
      // 第一次出現的信箱會寄確認信：先過 reCAPTCHA（有設定時）與每日上限
      if (!verifyRecaptcha_(body.token, 'subscribe').ok) return json_({ok: false, error: 'captcha'});
      if (!mailBudget_()) return json_({ok: false, error: 'mail_limit'});
      var tok = Utilities.getUuid();
      es.appendRow([safeCell(email), tok, false, now.toISOString(), '']);
      sendConfirm_(email, tok, name);
      es.getRange(es.getLastRow(), 5).setValue(now.toISOString());
      rec = {row: es.getLastRow(), token: tok, confirmed: false, lastSent: now.toISOString(), fresh: true};   // 剛新增的就在最後一列
    }
    var subs = subsOf_(ss, email), mine = subs.length, found = 0;
    subs.forEach(function (x) { if (String(x.r[1]) === code) found = x.row; });
    if (!found && mine >= MAX_SUBS_PER_EMAIL) return json_({ok: false, error: 'too_many'});
    var status = rec.confirmed ? 'active' : 'pending';
    if (!found) {
      var key = currentKey(dealsCached_(), code);  // 現在的特價不寄，只通知之後的
      ss.appendRow([safeCell(email), code, safeCell(name), status, now.toISOString(), key]);
    }
    var mailed = !!rec.fresh;
    // 已確認過的信箱不再寄確認信，新商品直接生效；同一件重複送出只保留一筆
    if (!rec.confirmed && !rec.fresh && canResendConfirm(rec.lastSent ? String(rec.lastSent) : '', now.getTime()) && mailBudget_()) {
      sendConfirm_(email, rec.token, name);
      es.getRange(rec.row, 5).setValue(now.toISOString());
      mailed = true;
    }
    return json_({ok: true, status: found ? (rec.confirmed ? 'active' : 'pending') : status, added: !found, mailed: mailed});
  }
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
  var a = (e.parameter.a || ''), token = (e.parameter.t || ''), asJson = e.parameter.fmt === 'json';
  if (a === 'ping') return json_({ok: true});   // 網站在使用者開始輸入 email 時先叫醒後台，送出時比較快
  if (a === 'reports') return json_({ok: true, items: reportsJson_()});
  if (a === 'hidden') return json_({ok: true, items: hiddenJson_()});
  // 網站的 my.html 用 fmt=json 呼叫；舊信件裡直接連到這裡的連結仍回傳網頁
  var reply = function (title, html, data) { return asJson ? json_(data) : page_(title, html); };
  if (!token) return reply('連結不完整', '<p>請從通知信中的連結開啟。</p>', {ok: false, error: 'no_token'});
  // 只看清單不用排隊等鎖；會改資料的（確認、停止追蹤、取消訂閱）才上鎖
  var lock = a === 'manage' || !a ? null : LockService.getScriptLock();
  if (lock && !lock.tryLock(20000)) return reply('系統忙碌中', '<p>請稍後再試一次。</p>', {ok: false, error: 'busy'});
  try {
    return manageAction_(e, a, token, reply);
  } catch (err) {
    console.error('doGet ' + a + ' 失敗：' + (err && err.stack || err));
    return reply('沒辦法完成', '<p>系統發生錯誤，請稍後再試。</p>', {ok: false, error: 'server', detail: String(err && err.message || err)});
  } finally {
    if (lock) lock.releaseLock();
  }
}

/**
 * 在某一欄找完全相同的值，回傳列號（找不到回傳 0／空陣列）。
 * 用 Google 試算表內建的「尋找」，不用把整張表讀進來；訂閱的人多了也不會變慢。
 */
function findRows_(sh, col, value) {
  var last = sh.getLastRow();
  if (last < 2 || !value) return [];
  return sh.getRange(2, col, last - 1, 1).createTextFinder(String(value)).matchEntireCell(true).matchCase(true)
    .findAll().map(function (r) { return r.getRow(); });
}

/** 某個信箱的所有追蹤：[{row, r: [email, code, name, status, created, lastKey]}]，只讀這些列所在的範圍。 */
function subsOf_(ss, email) {
  var rowsNo = findRows_(ss, 1, email);
  if (!rowsNo.length) return [];
  var lo = Math.min.apply(null, rowsNo), hi = Math.max.apply(null, rowsNo);
  var block = ss.getRange(lo, 1, hi - lo + 1, 6).getValues();
  return rowsNo.map(function (n) { return {row: n, r: block[n - lo]}; })
    .filter(function (x) { return x.r[0] === email; });
}

/** 確認訂閱／查看清單／停止追蹤／取消訂閱（寫入時 doGet 已取得鎖）。 */
function manageAction_(e, a, token, reply) {
  var es = emailsSheet_(), hit = findRows_(es, 2, token)[0], rec = null;
  if (hit) {
    var er = es.getRange(hit, 1, 1, 2).getValues()[0];
    if (er[1] === token) rec = {row: hit, email: er[0]};
  }
  if (!rec) return reply('找不到這個訂閱', '<p>這個連結可能已失效，或資料已經刪除。</p>', {ok: false, error: 'not_found'});
  var ss = subsSheet_(), mine = subsOf_(ss, rec.email);
  var list = function () {
    return mine.map(function (x) { return {code: String(x.r[1]), name: String(x.r[2] || x.r[1]), pending: x.r[3] === 'pending'}; });
  };
  var asRows = function () { return [[]].concat(mine.map(function (x) { return x.r; })); };   // manageHtml_ 用（第一列當標題略過）
  if (a === 'confirm') {
    es.getRange(rec.row, 3).setValue(true);
    mine.forEach(function (x) { if (x.r[3] === 'pending') { ss.getRange(x.row, 4).setValue('active'); x.r[3] = 'active'; } });
    return reply('訂閱完成', '<p>之後追蹤的商品有新特價或再降價時，會寄信到 ' + escapeHtml(rec.email) + '。</p>' +
      manageHtml_(rec, token, asRows()) +
      '<p style="font-size:13px;color:#6e6e73">之後要查看或停止追蹤，可以用確認信裡的「管理我的追蹤」，或任何一封通知信下方的連結。</p>',
      {ok: true, done: 'confirm', email: rec.email, items: list()});
  }
  if (a === 'unsub' || a === 'unsubmany') {
    // 注意：Apps Script 網頁應用程式不接受名為「c」的參數（請求會直接失敗、程式不會執行），商品編號一律用 code
    var codes = String(e.parameter.code || e.parameter.c || '').split(',').filter(function (x) { return validCode(x); });
    var gone = mine.filter(function (x) { return codes.indexOf(String(x.r[1])) >= 0; });
    deleteRows_(ss, gone.map(function (x) { return x.row; }));
    mine = mine.filter(function (x) { return gone.indexOf(x) < 0; });   // 剩下的直接算，不再重讀
    return reply('已停止追蹤', '<p>這件商品不會再寄通知給你。</p>',
      {ok: true, done: 'unsub', removed: gone.length, email: rec.email, items: list()});
  }
  if (a === 'unsuball') {
    deleteRows_(ss, mine.map(function (x) { return x.row; }));
    deleteRows_(es, [rec.row]);
    return reply('已取消訂閱', '<p>你的 email 與追蹤清單已全部刪除，不會再收到任何信。</p>', {ok: true, done: 'unsuball'});
  }
  return reply('你的追蹤清單', manageHtml_(rec, token, asRows()), {ok: true, done: 'manage', email: rec.email, items: list()});
}
