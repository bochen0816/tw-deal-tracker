// 特價 Email 通知核心邏輯測試：node --test tests/
const test = require('node:test');
const assert = require('node:assert');
const L = require('../gas/Logic.gs');

const deal = (o = {}) => ({c: '162416', n: '飛利浦 咖啡機', p: 3139, b: 3999, ch: 's', st: 'now', sd: '2026-11-30', end: '2026-12-20', ...o});

test('email 驗證與正規化', () => {
  assert.strictEqual(L.normalizeEmail('  Foo@Gmail.COM '), 'foo@gmail.com');
  for (const bad of ['', 'a@b', 'no-at.com', 'a b@c.com', '<x>@y.com', 'a@b.c', null, 123]) assert.strictEqual(L.normalizeEmail(bad), null, String(bad));
});

test('商品編號只接受數字', () => {
  assert.ok(L.validCode('162416'));
  for (const bad of ['12', 'abc', '1624161234', '162416;', 162416]) assert.ok(!L.validCode(bad), String(bad));
});

test('確認信 10 分鐘內不重寄（防止拿來轟炸別人信箱）', () => {
  const now = Date.parse('2026-11-30T05:00:00Z');
  assert.ok(L.canResendConfirm('', now));
  assert.ok(!L.canResendConfirm('2026-11-30T04:55:00Z', now));
  assert.ok(L.canResendConfirm('2026-11-30T04:49:00Z', now));
});

test('只通知 active 的訂閱，同一個特價只通知一次，一人合併成一封', () => {
  const dealsByCode = {'162416': [deal()], '999': [deal({c: '999', n: '衛生紙', p: 499, b: 599, ch: 'o', end: '2026-12-06'})]};
  const subs = [
    {row: 2, email: 'a@x.com', code: '162416', status: 'active', lastKey: ''},
    {row: 3, email: 'a@x.com', code: '999', status: 'active', lastKey: ''},
    {row: 4, email: 'b@x.com', code: '162416', status: 'pending', lastKey: ''},   // 未確認：不寄
    {row: 5, email: 'c@x.com', code: '162416', status: 'removed', lastKey: ''},   // 已取消：不寄
    {row: 6, email: 'd@x.com', code: '555', status: 'active', lastKey: ''},       // 沒特價：不寄
  ];
  const r = L.pickNotifications(subs, dealsByCode);
  assert.deepStrictEqual(Object.keys(r.byEmail), ['a@x.com']);
  assert.strictEqual(r.byEmail['a@x.com'].length, 2);
  assert.deepStrictEqual(r.updates.map(u => u.row), [2, 3]);
  // 已通知過同一個特價：不再寄
  const again = L.pickNotifications(subs.map(s => ({...s, lastKey: s.row === 2 ? r.updates[0].key : s.lastKey})), dealsByCode);
  assert.strictEqual(again.byEmail['a@x.com'].length, 1);
  // 價格又變了：要再通知
  const cheaper = L.pickNotifications([{...subs[0], lastKey: r.updates[0].key}], {'162416': [deal({p: 2999})]});
  assert.strictEqual(cheaper.updates.length, 1);
});

test('通知信內容：價格、連結、取消連結、防 HTML 注入', () => {
  const evil = deal({n: '<script>alert(1)</script>咖啡機', wk: true});
  const m = L.renderEmail([{code: '162416', deals: [evil, deal({ch: 'o', p: 3239, b: 4099, end: '2026-12-20'})]}],
    {siteBase: 'https://site', token: 'tok-1', appUrl: 'https://app', senderName: '降價雷達'});
  assert.ok(m.subject.startsWith('特價通知：'));
  assert.ok(!m.html.includes('<script>'));
  assert.ok(m.html.includes('賣場 $3,139（原價 $3,999，省 $860），到 12/20，平日限定'));
  assert.ok(m.html.includes('線上 $3,239'));
  assert.ok(m.html.includes('https://site/p/162416.html'));
  assert.ok(m.html.includes('https://app?a=unsub&amp;t=tok-1&amp;c=162416'));
  assert.ok(m.html.includes('a=unsuball') && m.text.includes('a=unsuball'));
  assert.ok(m.html.includes('非好市多官方'));
});

test('即將開始的賣場特價寫出開始日', () => {
  assert.ok(L.dealLine(deal({st: 'next', sd: '2026-12-21', end: '2027-01-10'})).includes('12/21 開始'));
});

test('訂閱當下已在特價：記下目前的特價，不會馬上寄；之後再降價才寄', () => {
  const now = {'162416': [deal()]};
  const key = L.currentKey(now, '162416');
  assert.ok(key);
  assert.strictEqual(L.currentKey(now, '999'), '');
  const sub = {row: 2, email: 'a@x.com', code: '162416', status: 'active', lastKey: key};
  assert.strictEqual(L.pickNotifications([sub], now).updates.length, 0);
  assert.strictEqual(L.pickNotifications([sub], {'162416': [deal({p: 2999})]}).updates.length, 1);
});
