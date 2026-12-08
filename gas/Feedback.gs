// Feedback.gs：意見回饋：收件、reCAPTCHA 驗證、每日整理信與到期刪除。
// 所有 .gs 檔在 Apps Script 共用同一個全域範圍，檔案間可以直接互相呼叫。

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
  for (var i = rows.length - 1; i >= 1; i--) { if (String(rows[i][0]).slice(0, 10) < cut) deleteRows_(sh, [i + 1]); }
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
