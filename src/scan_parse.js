/*
 * 好市多價格牌解析（拍價格牌查價用）。純函式，瀏覽器與 node 測試共用。
 * 輸入：同一張價格牌經不同前處理、多次文字辨識的結果陣列。
 * 規則：
 *   - 商品編號：每次辨識取第一個 6～7 位數投票；優先採用商品清單裡有的
 *   - 價格：找出「原價 − 折扣 = 特價」三個互相吻合的數字（最可靠）；
 *     找不到時退而用「$」後面的數字當售價（信心低，請使用者確認）
 *   - 期限：「至 2026/12/06」這類日期
 *   - 英文品名：編號後第一行大寫英文（官網沒有這件時顯示用）
 */
(function (root) {
  var NUM = '\\d{1,3}(?:[,. ]\\d{3})+|\\d{2,6}';  // 辨識常把逗號認成點或空白

  function toInt(s) { return parseInt(String(s).replace(/[,. ]/g, ''), 10); }

  function numbers(text) {
    var re = new RegExp('(-|\\$|S)?\\s*(' + NUM + ')', 'g'), out = [], m;
    while ((m = re.exec(text))) out.push({sign: m[1] || '', v: toInt(m[2])});
    return out;
  }

  function parseTag(texts, known) {
    var votes = {}, order = [];
    texts.forEach(function (t) {
      var m = /(^|\D)(\d{6,7})(?!\d)/.exec(t);
      if (m) { if (!votes[m[2]]) { votes[m[2]] = 0; order.push(m[2]); } votes[m[2]]++; }
    });
    var ranked = order.slice().sort(function (a, b) { return votes[b] - votes[a]; });
    var inList = ranked.filter(function (c) { return known && known(c); });
    var code = inList[0] || ranked[0] || null;

    var end = null;
    for (var i = 0; i < texts.length && !end; i++) {
      var d = /(20\d{2})\s*[\/.\-]\s*(\d{1,2})\s*[\/.\-]\s*(\d{1,2})/.exec(texts[i]);
      if (d && +d[2] >= 1 && +d[2] <= 12 && +d[3] >= 1 && +d[3] <= 31)
        end = d[1] + '-' + ('0' + d[2]).slice(-2) + '-' + ('0' + d[3]).slice(-2);
    }

    var name = null;
    for (var j = 0; j < texts.length && !name; j++) {
      var lines = texts[j].split('\n').map(function (l) { return l.trim(); }).filter(Boolean);
      for (var k = 0; k < lines.length && !name; k++) {
        if (code && lines[k].indexOf(code) >= 0) {
          for (var n = k + 1; n < Math.min(k + 3, lines.length) && !name; n++) {
            var nm = /([A-Z][A-Z0-9 &'.\-]{3,})/.exec(lines[n]);
            if (nm) name = nm[1].trim();
          }
        }
      }
    }

    var all = numbers(texts.join('\n')).filter(function (x) {
      return String(x.v) !== code && x.v >= 10 && x.v <= 500000 && !(x.sign === '' && x.v >= 2000 && x.v <= 2099);
    });
    var vals = [], minus = {}, dollar = {};
    all.forEach(function (x) {
      if (vals.indexOf(x.v) < 0) vals.push(x.v);
      if (x.sign === '-') minus[x.v] = 1;
      if (x.sign === '$' || x.sign === 'S') dollar[x.v] = 1;
    });
    vals.sort(function (a, b) { return b - a; });
    var best = null;
    vals.forEach(function (a) {
      vals.forEach(function (c) {
        if (c >= a) return;
        var b = a - c;
        if (vals.indexOf(b) >= 0 || minus[b]) {
          var score = (minus[b] ? 1 : 0) + (dollar[c] ? 1 : 0);
          if (!best || score > best.score) best = {score: score, a: a, b: b, c: c};
        }
      });
    });
    var res = {code: code, inList: inList.length > 0, name: name, end: end,
               original: null, discount: null, price: null, confidence: 'none'};
    if (best) {
      res.original = best.a; res.discount = best.b; res.price = best.c; res.confidence = 'high';
    } else {
      var ds = Object.keys(dollar).map(Number);
      if (ds.length) {
        res.price = Math.max.apply(null, ds); res.confidence = 'low';
        // 折扣沒認出來：取比售價高、但不離譜的最小數字當原價，請使用者確認
        var orig = vals.filter(function (v) { return v > res.price && res.price >= v * 0.3; }).sort(function (a, b) { return a - b; })[0];
        if (orig) { res.original = orig; res.discount = orig - res.price; }
      }
    }
    return res;
  }

  /** 資料夠了嗎？夠了就不必再跑其他前處理（手機上省時間）。 */
  function isComplete(r) { return !!(r.code && r.inList && r.confidence === 'high'); }

  var api = {parseTag: parseTag, isComplete: isComplete};
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.ScanParse = api;
})(this);
