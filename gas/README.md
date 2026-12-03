# 特價 Email 通知＋管理後台（Google Apps Script）

不用會員系統、完全免費：Apps Script 收訂閱、Google 試算表存清單與狀態、Gmail 寄信。

## 檔案
- `Logic.gs`：純邏輯（誰該收信、信的內容、同類特價、資料清理規則）
- `Code.gs`：試算表、寄信、網頁回應、每日排程、後台選單
- `appsscript.json`：時區 Asia/Taipei、權限、網頁應用程式設定

## 測試（在專案根目錄）
- `node --test tests/gas_logic.test.js tests/gas_flow.test.js`
- `gas_flow` 用模擬的試算表／Gmail 跑完整流程：訂閱、確認、通知、不重複寄、取消、刪除、清理、警示、測試信

## 目前部署（2026-12-03 完成）
- 帳號：waitbuy.tw@gmail.com
- 試算表：「先別買 通知後台」（分頁 subs／emails／狀態），Apps Script 專案「先別買 通知後台」綁定在這份試算表
- 程式：Logic.gs 與 Code.gs 合併貼在同一個檔案「程式碼.gs」（先 Logic 後 Code）；appsscript.json 已顯示並貼上
- 網頁應用程式網址：已填入網站 config.json 的 subscribe_url
- 指令碼屬性：未設定，全部用程式預設值（網站網址、寄件人「先別買」、警示信寄到 waitbuy.tw@gmail.com）
- 每天 06:00 排程：已由 setup 建立
- 三個分頁有「修改前警告」保護（protectSheets）；看資料請用「篩選器檢視畫面」（已建好「訂閱清單」「信箱清單」）
- **不要做**：改分頁名稱、插入／刪除／調換欄位、改第 1 列標題、手動改 token／status／lastKey；備註請寫在第 7 欄以後
- **注意**：Chrome 同時登入多個 Google 帳號時，Apps Script 編輯器會「找不到網頁」。改程式前請只登入 waitbuy.tw@gmail.com
- 更新程式：貼上新程式 → 儲存 → 部署 → 管理部署作業 → 編輯 → 版本選「新版本」→ 部署（網址不變）

## 部署（用網站專用 Gmail，只需做一次）
1. 用網站專用 Gmail 建立一份 Google 試算表，命名「通知後台」
2. 試算表 → 擴充功能 → Apps Script（這樣程式會綁定在這份試算表上，才有「通知後台」選單）
3. 專案設定 → 勾選「在編輯器中顯示 appsscript.json」，貼上本資料夾的 appsscript.json
4. 新增 Logic.gs、Code.gs，貼上內容
5. 專案設定 → 指令碼屬性：
   - `SITE_BASE`：網站網址（例：https://bochen0816.github.io/tw-deal-tracker）
   - `SENDER_NAME`：寄件人名稱（= 網站名稱）
   - `ADMIN_EMAIL`：警示信與測試信寄到哪裡（不填則寄給這個 Gmail 本身）
6. 編輯器選 `setup` → 執行 → **帳號本人按「允許」授權**（建立分頁與每天 06:00 排程）
7. 部署 → 新增部署作業 → 類型「網頁應用程式」，執行身分「我」，存取權「任何人」→ 複製網址
8. 網址填進網站 `config.json` 的 `subscribe_url`，重新發布網站
9. 回到試算表重新整理 → 上方選單「通知後台」→「寄測試信（可指定訂閱者或商品）」
   - 輸入訂閱者 email（可只打一部分）或商品編號，看他會收到的信；留白＝今天的特價
   - 測試信一律寄給管理者（ADMIN_EMAIL），不會寄給訂閱者

## 每天自動做的事（06:00）
1. 比對特價，寄通知（一人一天最多一封，同一特價只寄一次）
2. 刪除未確認超過 7 天的訂閱
3. 讀網站的 status.json 檢查：今天有沒有更新、商品數、線上特價、會員護照是否過期、寄信額度
4. 更新「狀態」分頁；**有問題才寄警示信**（同一天同樣問題只寄一次）

## 限制
- 一般 Gmail 透過 Apps Script 每天約可寄 100 位收件人；額度不足時沒寄出的隔天補寄。
- 修改 Code.gs／Logic.gs 後要「管理部署作業 → 編輯 → 新版本」才會生效。

## 隱私（對應網站隱私權頁）
- 只存 email、商品編號與名稱、狀態、時間。
- 取消單件：刪除該筆；取消全部：刪除 email 與所有追蹤。未確認 7 天自動刪除。
