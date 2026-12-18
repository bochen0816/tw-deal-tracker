// Daily.gs：每日排程與管理工具：寄特價通知、檢查網站、狀態分頁、警示信、測試信。
// 所有 .gs 檔在 Apps Script 共用同一個全域範圍，檔案間可以直接互相呼叫。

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
  var picked = pickNotifications(subs, dealsByCode, today_());
  var es = emailsSheet_(), ev = es.getDataRange().getValues(), tokens = {};
  for (var j = 1; j < ev.length; j++) tokens[ev[j][0]] = ev[j][1];

  var sentRows = {}, count = 0;
  Object.keys(picked.byEmail).forEach(function (email) {
    // 每天最多寄 NOTIFY_MAX 封通知，並保留 MAIL_RESERVE 封給當天的確認信與警示信；沒寄的明天補寄
    if (count >= NOTIFY_MAX || MailApp.getRemainingDailyQuota() <= MAIL_RESERVE) return;
    var items = picked.byEmail[email];
    var mail = renderEmail(items, {siteBase: c.siteBase, token: tokens[email], appUrl: c.appUrl, myUrl: c.myUrl, senderName: c.senderName,
      related: pickRelated(dealsByCode, items, 3)});
    MailApp.sendEmail({to: email, name: c.senderName, subject: mail.subject, body: mail.text, htmlBody: mail.html});
    items.forEach(function (it) { sentRows[email + '|' + it.code] = true; });
    count++;
  });
  // 寄信途中可能有人停止追蹤（刪列）而讓列號移動：寫回前重新讀一次，用「信箱＋商品」找現在的列
  var now = ss.getDataRange().getValues(), rowOf = {};
  for (var k = 1; k < now.length; k++) rowOf[now[k][0] + '|' + String(now[k][1])] = k + 1;
  picked.updates.forEach(function (u) {
    var r = rows[u.row - 1], id = r[0] + '|' + String(r[1]);
    // 有寄信的：寄出後才記錄；不用寄的（特價結束一邊、變貴、延長）：直接更新紀錄
    if ((u.send ? sentRows[id] : true) && rowOf[id]) ss.getRange(rowOf[id], 6).setValue(u.key);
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
  var mail = renderEmail(pick.items, {siteBase: c.siteBase, token: 'TEST', appUrl: c.appUrl, myUrl: c.myUrl, senderName: c.senderName,
    related: pickRelated(dealsByCode, pick.items, 3), test: true});
  MailApp.sendEmail({to: c.adminEmail, name: c.senderName, subject: mail.subject, body: mail.text, htmlBody: mail.html});
  if (ui) ui.alert('已寄出測試信到 ' + c.adminEmail + '\n\n' + pick.note);
  return pick;
}
