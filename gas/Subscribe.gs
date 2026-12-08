// Subscribe.gs：特價通知訂閱：信箱與追蹤清單、確認信、管理連結、清理未確認。
// 所有 .gs 檔在 Apps Script 共用同一個全域範圍，檔案間可以直接互相呼叫。

function subsSheet_() { return sheet_(SHEET_SUBS, ['email', 'code', 'name', 'status', 'created', 'lastKey']); }

function emailsSheet_() { return sheet_(SHEET_EMAILS, ['email', 'token', 'confirmed', 'created', 'lastConfirmSent']); }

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
  var mail = renderManageEmail(rows.map(function (r) { return String(r[2] || r[1]); }),
    {siteBase: c.siteBase, senderName: c.senderName, myUrl: c.myUrl, token: token});
  MailApp.sendEmail({to: email, name: c.senderName, subject: mail.subject, body: mail.text, htmlBody: mail.html});
}

function sendConfirm_(email, token, name) {
  var c = cfg_();
  var mail = renderConfirmEmail(name, {siteBase: c.siteBase, senderName: c.senderName, myUrl: c.myUrl, token: token});
  MailApp.sendEmail({to: email, name: c.senderName, subject: mail.subject, body: mail.text, htmlBody: mail.html});
}

/** 追蹤清單（每件可取消）＋取消全部。 */
function manageHtml_(rec, token, rows) {
    var c = cfg_(), list = rows.filter(function (r, idx) { return idx > 0 && r[0] === rec.email; });
    var items = list.map(function (r) {
      return '<li style="margin:10px 0"><a href="' + escapeHtml(c.siteBase + '/p/' + r[1] + '.html') + '" target="_top" style="color:#1d1d1f">' + escapeHtml(r[2] || r[1]) + '</a>' +
        (r[3] === 'pending' ? '（尚未確認）' : '') +
        '　<a href="' + escapeHtml(c.appUrl + '?a=unsub&t=' + encodeURIComponent(token) + '&code=' + encodeURIComponent(r[1])) + '" target="_top" style="color:#0066cc">取消</a></li>';
    }).join('');
    return '<h2 style="font-size:17px;margin:24px 0 4px">目前追蹤的商品</h2>' +
      (items ? '<ul style="padding-left:1.2em">' + items + '</ul>' : '<p>目前沒有追蹤任何商品。</p>') +
      '<p><a href="' + escapeHtml(c.appUrl + '?a=unsuball&t=' + encodeURIComponent(token)) + '" target="_top" style="color:#d70015">取消訂閱並刪除我的 email</a></p>';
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
