// Community.gs：網友實價登錄：收登錄、回報錯誤、隱藏清單、公開資料、清理過期。
// 所有 .gs 檔在 Apps Script 共用同一個全域範圍，檔案間可以直接互相呼叫。

function reportsSheet_() { return sheet_(SHEET_REPORTS, ['key', 'code', 'name', 'original', 'discount', 'price', 'end', 'stores', 'count', 'first', 'last', 'src']); }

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
  sh.appendRow([key, rec.code, safeCell(rec.name), rec.original, rec.discount, rec.price, rec.end, rec.store, 1, now, now, rec.src]);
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
    if (end < cut) { deleteRows_(sh, [i + 1]); n++; }
  }
  return n;
}
