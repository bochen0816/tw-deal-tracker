// 價格牌解析：用自己編的辨識結果（模擬辨識常見錯誤），不含任何他站內容
const test = require('node:test');
const assert = require('node:assert');
const P = require('../src/scan_parse.js');
const known = c => ['111222', '333444'].includes(c);

test('三個數字互相驗證：原價 − 折扣 = 特價', () => {
  const texts = ['111222 A\nACME AIR FRYER 5L\n活動 至 2026/12/06\n4,599\n- 1,000\n$ 3,599', 'garbage 2026 12'];
  const r = P.parseTag(texts, known);
  assert.deepStrictEqual([r.code, r.inList, r.original, r.discount, r.price, r.end, r.confidence],
    ['111222', true, 4599, 1000, 3599, '2026-12-06', 'high']);
  assert.strictEqual(r.name, 'ACME AIR FRYER 5L');
  assert.ok(P.isComplete(r));
});

test('辨識錯誤：逗號掉了、折扣沒認出（用原價與特價推算）、年份不當價格', () => {
  const r = P.parseTag(['111222\n2026/12/06\n4 599\n$ 3,599', 'x\n4599\n$3599'], known);
  assert.deepStrictEqual([r.original, r.discount, r.price], [4599, 1000, 3599]);
});

test('編號投票：多數決，且優先採用商品清單裡有的', () => {
  const r = P.parseTag(['999999 junk', '333444 OK', '333444 OK', '999999'], known);
  assert.strictEqual(r.code, '333444');
  const r2 = P.parseTag(['555666\nZETA LAMP\n$ 799', '555666'], known);
  assert.deepStrictEqual([r2.code, r2.inList, r2.name], ['555666', false, 'ZETA LAMP']);
});

test('只有售價、沒有折扣：信心低，請使用者確認', () => {
  const r = P.parseTag(['111222\n$ 1,299'], known);
  assert.deepStrictEqual([r.price, r.confidence, r.original], [1299, 'low', null]);
  assert.ok(!P.isComplete(r));
  const none = P.parseTag(['nothing here'], known);
  assert.deepStrictEqual([none.code, none.price, none.confidence], [null, null, 'none']);
});

test('不合理的日期不採用', () => {
  assert.strictEqual(P.parseTag(['111222 2026/13/40 $ 99'], known).end, null);
});
