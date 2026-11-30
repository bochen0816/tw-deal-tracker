# 特價 Email 通知（Google Apps Script）

不用會員系統、完全免費：Apps Script 收訂閱、Google 試算表存清單、Gmail 寄信。

## 檔案
- `Logic.gs`：純邏輯（誰該收信、信的內容），在 node 上測試：`node --test tests/gas_logic.test.js`
- `Code.gs`：試算表、寄信、網頁回應（doPost 訂閱、doGet 確認／取消／管理、daily 每日寄信）
- `appsscript.json`：時區 Asia/Taipei、權限、網頁應用程式設定

## 部署（用網站專用 Gmail，只需做一次）
1. script.google.com → 新專案，命名「特價通知」
2. 專案設定 → 勾選「在編輯器中顯示 appsscript.json」，貼上本資料夾的 appsscript.json
3. 新增 Logic.gs、Code.gs，貼上內容
4. 專案設定 → 指令碼屬性：`SITE_BASE`（網站網址）、`SENDER_NAME`（寄件人名稱）
5. 編輯器選 `setup` → 執行 → **帳號本人按「允許」授權**（會建立試算表與每天 06:00 的排程）
6. 部署 → 新增部署作業 → 類型「網頁應用程式」，執行身分「我」，存取權「任何人」→ 複製網址
7. 把網址填進網站的 `config.json` 的 `subscribe_url`，重新發布網站

## 限制
- 一般 Gmail 透過 Apps Script 每天約可寄 100 位收件人；額度不足時，沒寄出的會隔天補寄（不會標記為已通知）。
- 修改 Code.gs 後要「管理部署作業 → 編輯 → 新版本」才會生效。

## 隱私
- 只存 email、商品編號、狀態、時間。未確認的信箱不會收到特價信；確認信 10 分鐘內不重寄。
