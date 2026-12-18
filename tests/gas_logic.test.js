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

test('通知信：主旨寫價格、照片、比價、看價格紀錄按鈕、同類特價、取消連結、防注入', () => {
  const store = deal({n: '<script>alert(1)</script>飛利浦 咖啡機', im: 'h1/a.webp', k: 'Televisions-Appliances'});
  const online = deal({n: store.n, ch: 'o', p: 3239, b: 4099, end: '2026-12-20', im: 'h1/a.webp', k: 'Televisions-Appliances'});
  const related = [{c: '1', n: 'BRITA 濾水壺', p: 899, b: 1099, im: 'h2/b.webp', pct: 18}];
  const m = L.renderEmail([{code: '162416', deals: [store, online]}],
    {siteBase: 'https://site', token: 'tok-1', appUrl: 'https://app', senderName: '先別買', related});
  assert.ok(m.subject.includes('降到 $3,139（省 $860）'), m.subject);
  assert.ok(!m.html.includes('<script>') && m.html.includes('&lt;script&gt;'));
  assert.ok(m.html.includes('https://www.costco.com.tw/medias/sys_master/images/h1/a.webp'));
  assert.ok(m.html.includes('賣場特價，省 $860（22%），到 12/20'));
  assert.ok(m.html.includes('線上 $3,239，賣場便宜 $100'));
  assert.ok(m.html.includes('看價格紀錄和比價') && m.html.includes('https://site/p/162416.html?ref=mail'));
  assert.ok(m.html.includes('同類也在特價') && m.html.includes('BRITA 濾水壺') && m.html.includes('看今天全部特價'));
  assert.ok(m.html.includes('https://site/my.html?a=unsub&amp;t=tok-1&amp;c=162416') && !m.html.includes('https://app') && m.html.includes('a=unsuball'));
  assert.ok(m.html.includes('非官方網站') && m.html.includes('/privacy.html') && m.html.includes('#86965b'));
  assert.ok(m.text.includes('看價格紀錄和比價：https://site/p/162416.html?ref=mail'));
  const multi = L.renderEmail([{code: '1', deals: [store]}, {code: '2', deals: [online]}], {siteBase: 's', token: 't', appUrl: 'a', senderName: 'x', test: true});
  assert.ok(multi.subject.startsWith('[測試] ') && multi.subject.includes('等 2 件特價'));
});

test('比價句：賣場便宜、線上便宜、同價、只有一邊', () => {
  assert.strictEqual(L.compareLine([deal({p: 100}), deal({ch: 'o', p: 120})]), '線上 $120，賣場便宜 $20');
  assert.strictEqual(L.compareLine([deal({p: 130}), deal({ch: 'o', p: 120})]), '賣場 $130，線上便宜 $10');
  assert.strictEqual(L.compareLine([deal({p: 120}), deal({ch: 'o', p: 120})]), '賣場與線上同價');
  assert.strictEqual(L.compareLine([deal()]), '');
});

test('同類特價：同分類、不含自己追蹤的、折扣大的優先；同類不足就用全部', () => {
  const D = (c, k, p, b) => [{c, n: 'n' + c, p, b, k, ch: 'o'}];
  const deals = {'a': D('a', 'X', 50, 100), 'b': D('b', 'X', 90, 100), 'c': D('c', 'X', 70, 100), 'd': D('d', 'Y', 10, 100), 'me': D('me', 'X', 1, 100)};
  const items = [{code: 'me', deals: deals.me}];
  assert.deepStrictEqual(L.pickRelated(deals, items, 2).map(d => d.c), ['a', 'c']);
  assert.deepStrictEqual(L.pickRelated(deals, items, 4).map(d => d.c), ['d', 'a', 'c', 'b']);  // 同類只有 3 件，改用全部
});

test('未確認超過 7 天的訂閱要刪除', () => {
  const now = Date.parse('2026-12-10T00:00:00Z');
  assert.ok(L.isStalePending('pending', '2026-12-01T00:00:00Z', now));
  assert.ok(!L.isStalePending('pending', '2026-12-05T00:00:00Z', now));
  assert.ok(!L.isStalePending('active', '2026-11-01T00:00:00Z', now));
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

test('寄測試信：依 email（可部分）、商品編號或留白挑商品', () => {
  const deals = {'111': [{c: '111', n: 'A', p: 80, b: 100, ch: 's', k: 'x'}], '222': [{c: '222', n: 'B', p: 50, b: 100, ch: 'o', k: 'x'}]};
  const subs = [{email: 'amy@x.com', code: '111'}, {email: 'amy@x.com', code: '999'},
                {email: 'bob@y.com', code: '999'}, {email: 'bobby@y.com', code: '222'}];
  assert.strictEqual(L.pickTestItems('', subs, deals).items.length, 2);
  assert.deepStrictEqual(L.pickTestItems('111', subs, deals).items.map(i => i.code), ['111']);
  assert.ok(L.pickTestItems('333', subs, deals).error.includes('沒有特價'));
  const amy = L.pickTestItems('AMY', subs, deals);
  assert.deepStrictEqual(amy.items.map(i => i.code), ['111']);
  assert.ok(amy.note.includes('追蹤 2 件，其中 1 件'));
  assert.ok(L.pickTestItems('bob', subs, deals).error.includes('2 位'));      // 部分符合多位：請打完整
  assert.strictEqual(L.pickTestItems('bob@y.com', subs, deals).email, 'bob@y.com'); // 完全相同優先
  assert.ok(L.pickTestItems('bob@y.com', subs, deals).note.includes('改用今天的特價'));
  assert.ok(L.pickTestItems('nobody', subs, deals).error.includes('找不到'));
});

test('網友回報：檢查規則', () => {
  const T = '2026-12-04';
  const ok = L.validateReport({code: '143848', original: '8,899', discount: 2200, price: 6699, end: '2026-12-06', store: '內湖店', src: 'camera'}, T);
  assert.ok(ok.ok);
  assert.deepStrictEqual(ok.rec, {code: '143848', name: '', original: 8899, discount: 2200, price: 6699, end: '2026-12-06', store: '內湖店', src: 'camera'});
  assert.strictEqual(L.validateReport({code: '143848', original: 8899, discount: 2000, price: 6699}, T).error, 'price_mismatch');
  assert.strictEqual(L.validateReport({code: '143848', price: 6699, end: '2016-12-06'}, T).error, 'expired');   // 十年前的照片
  assert.strictEqual(L.validateReport({code: '143848', price: 6699, end: '2027-12-06'}, T).error, 'bad_date');
  assert.strictEqual(L.validateReport({code: 'abc', price: 6699}, T).error, 'bad_code');
  assert.strictEqual(L.validateReport({code: '143848', price: 0}, T).error, 'bad_price');
  const noEnd = L.validateReport({code: '143848', original: 8899, price: 6699, store: '<b>店', src: 'x'}, T).rec;
  assert.strictEqual(noEnd.end, '2026-12-11');       // 沒有期限：保留 7 天
  assert.strictEqual(noEnd.discount, 2200);          // 有原價沒折扣：自動算
  assert.strictEqual(noEnd.store, 'b店');            // 去掉 HTML 字元
  assert.strictEqual(noEnd.src, 'photo');
});

test('validateFlag：只收編號、價格、日期、原因', () => {
  assert.deepEqual(L.validateFlag({code: '143848', price: '6,699', end: '2026-12-20', reason: '價格不對'}),
    {ok: true, rec: {code: '143848', price: 6699, end: '2026-12-20', reason: '價格不對'}});
  assert.equal(L.validateFlag({code: '143848', price: 6699, end: '2026-12-20', reason: '<b>'}).rec.reason, '其他');
  assert.equal(L.validateFlag({code: '5', price: 1, end: '2026-12-20'}).ok, false);
  assert.equal(L.validateFlag({code: '143848', price: 0, end: '2026-12-20'}).ok, false);
  assert.equal(L.validateFlag({code: '143848', price: 9, end: '12/20'}).ok, false);
});

test('shouldAutoHide：至少 3 次且多於登錄人數', () => {
  assert.equal(L.shouldAutoHide(2, 1), false);
  assert.equal(L.shouldAutoHide(3, 1), true);
  assert.equal(L.shouldAutoHide(3, 3), false);
  assert.equal(L.shouldAutoHide(4, 3), true);
  assert.equal(L.shouldAutoHide(3, undefined), true);
});

test('validateFeedback：必填內容、選填 email、隱藏欄位擋機器人', () => {
  const ok = L.validateFeedback({type: '功能建議', message: '  希望可以加收藏  ', email: ' A@Gmail.com', page: '/p/123.html?x=1<script>'});
  assert.deepEqual(ok, {ok: true, rec: {type: '功能建議', message: '希望可以加收藏', email: 'a@gmail.com', page: '/p/123.html?x=1script'}});
  assert.equal(L.validateFeedback({type: 'x', message: 'abc'}).rec.type, '其他');
  assert.equal(L.validateFeedback({message: 'ab'}).error, 'too_short');
  assert.equal(L.validateFeedback({message: 'a'.repeat(2001)}).error, 'too_long');
  assert.equal(L.validateFeedback({message: 'hello', email: 'bad'}).error, 'bad_email');
  assert.equal(L.validateFeedback({message: 'hello', hp: 'x'}).error, 'spam');
});

test('recaptchaPassed：成功、動作相符、分數夠高才算通過', () => {
  assert.ok(L.recaptchaPassed({success: true, action: 'feedback', score: 0.9}, 'feedback'));
  assert.ok(!L.recaptchaPassed({success: true, action: 'feedback', score: 0.3}, 'feedback'));
  assert.ok(!L.recaptchaPassed({success: true, action: 'login', score: 0.9}, 'feedback'));
  assert.ok(!L.recaptchaPassed({success: false}, 'feedback'));
  assert.ok(!L.recaptchaPassed(null, 'feedback'));
});

test('確認信與追蹤清單信：網站風格版型、連結指向 my.html、品名防注入', () => {
  const opts = {siteBase: 'https://site', senderName: '先別買', myUrl: 'https://site/my.html', token: 'tok 1'};
  const c = L.renderConfirmEmail('咖啡機<b>', opts);
  assert.strictEqual(c.subject, '請確認特價通知（咖啡機<b>）');
  assert.ok(c.html.includes('#86965b') && c.html.includes('waitbuy') && c.html.includes('確認訂閱'));
  assert.ok(c.html.includes('https://site/my.html?a=confirm&amp;t=tok%201') && c.html.includes('咖啡機&lt;b&gt;'));
  assert.ok(!c.html.includes('script.google') && c.text.includes('https://site/my.html?a=confirm&t=tok%201'));
  const m = L.renderManageEmail(['炒鍋', '咖啡機'], opts);
  assert.ok(m.html.includes('炒鍋') && m.html.includes('查看或取消追蹤') && m.html.includes('my.html?a=manage'));
  assert.ok(L.renderManageEmail([], opts).html.includes('目前沒有追蹤任何商品'));
});

test('只有特價變好才寄：新通路、再降價、過期後新一期、延長；一邊結束、變貴不寄', () => {
  const k = list => L.dealKey(list);
  const s = (p, end = '2026-12-20') => ({ch: 's', p, end}), o = (p, end = '2026-12-20') => ({ch: 'o', p, end});
  const T = '2026-12-18';
  assert.strictEqual(L.isBetterDeal([s(3139)], '', T), true);                       // 原本沒特價
  assert.strictEqual(L.isBetterDeal([s(3139), o(3239)], k([s(3139)]), T), true);    // 線上也特價了
  assert.strictEqual(L.isBetterDeal([s(2999)], k([s(3139)]), T), true);             // 再降價
  assert.strictEqual(L.isBetterDeal([s(3139)], k([s(3139), o(3239)]), T), false);   // 線上那邊結束
  assert.strictEqual(L.isBetterDeal([o(3399)], k([o(3239)]), T), false);            // 變貴
  assert.strictEqual(L.isBetterDeal([s(3139, '2027-01-10')], k([s(3139)]), T), true);   // 延長也通知
  assert.strictEqual(L.isBetterDeal([s(3139, '2027-01-20')], k([s(3139, '2026-12-10')]), T), true);  // 過期後新一期
  // pickNotifications：不寄的也要回傳更新（send:false），寄的才放進 byEmail
  const r = L.pickNotifications([{row: 2, email: 'a@x.com', code: '1', status: 'active', lastKey: k([s(3139), o(3239)])}],
                                {'1': [s(3139)]}, T);
  assert.deepStrictEqual([Object.keys(r.byEmail).length, r.updates[0].send], [0, false]);
});

test('通知信標示變化：再降價寫出便宜多少、延長寫出新舊截止日', () => {
  const s = (p, end = '2026-12-20') => ({ch: 's', p, end, n: '飛利浦 咖啡機', b: 3999, im: ''});
  const lower = L.dealChanges([s(2999)], L.dealKey([s(3139)]), '2026-12-18');
  assert.deepStrictEqual([lower[0].kind, lower[0].text], ['lower', '賣場（會員護照）再降價：比上次通知便宜 $140（$3,139 → $2,999）']);
  const ext = L.dealChanges([s(3139, '2027-01-10')], L.dealKey([s(3139)]), '2026-12-18');
  assert.deepStrictEqual([ext[0].kind, ext[0].text], ['extend', '賣場（會員護照）特價延長：截止日從 12/20 延到 01/10，價格不變 $3,139']);
  const mail = L.renderEmail([{code: '1', deals: [s(2999)], why: lower}], {siteBase: 'https://x', token: 't'});
  assert.ok(mail.subject.startsWith('【再降價】飛利浦 咖啡機 再降到 $2,999'));
  assert.ok(mail.html.includes('比上次通知便宜 $140') && mail.text.includes('【再降價】'));
  const mail2 = L.renderEmail([{code: '1', deals: [s(3139, '2027-01-10')], why: ext}], {siteBase: 'https://x', token: 't'});
  assert.ok(mail2.subject.startsWith('【特價延長】飛利浦 咖啡機 特價延長到 01/10'), mail2.subject);
});
