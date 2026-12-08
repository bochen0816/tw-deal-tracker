# 特價 Email 通知＋管理後台（Google Apps Script）

不用會員系統、完全免費：Apps Script 收訂閱、Google 試算表存清單與狀態、Gmail 寄信。

## 檔案
- `Logic.gs`：純邏輯，可在本機測試（誰該收信、信的內容、網友登錄與意見回饋的檢查規則）
- `Core.gs`：共用設定、試算表工具、網頁入口 doPost／doGet（依動作分派）、setup、選單
- `Subscribe.gs`：特價通知訂閱（確認信、管理連結、清理未確認）
- `Community.gs`：網友實價登錄、回報錯誤、隱藏清單
- `Feedback.gs`：意見回饋與 reCAPTCHA
- `Daily.gs`：每日排程、寄通知、檢查網站、狀態分頁、警示信、測試信
- 12/08 起拆成上述檔案（原本是 Code.gs 一個檔）。Apps Script 所有 .gs 共用同一個全域範圍，編輯器裡要有同名的 6 個檔
- `appsscript.json`：時區 Asia/Taipei、權限、網頁應用程式設定

## 測試（在專案根目錄）
- `node --test tests/gas_logic.test.js tests/gas_flow.test.js`（gas_flow 依序載入全部 .gs）
- `gas_flow` 用模擬的試算表／Gmail 跑完整流程：訂閱、確認、通知、不重複寄、取消、刪除、清理、警示、測試信

## 目前部署（2026-12-03 完成）
- 帳號：waitbuy.tw@gmail.com
- 試算表：「先別買 通知後台」（分頁 subs／emails／狀態），Apps Script 專案「先別買 通知後台」綁定在這份試算表
- 程式：編輯器裡有 Logic、Core、Subscribe、Community、Feedback、Daily 六個檔，各貼對應內容；appsscript.json 已顯示並貼上
- 網頁應用程式網址：已填入網站 config.json 的 subscribe_url
- 指令碼屬性：未設定，全部用程式預設值（網站網址、寄件人「先別買」、警示信寄到 waitbuy.tw@gmail.com）
- 每天 06:00 排程：已由 setup 建立
- 三個分頁有「修改前警告」保護（protectSheets）；看資料請用「篩選器檢視畫面」（已建好「訂閱清單」「信箱清單」）
- **不要做**：改分頁名稱、插入／刪除／調換欄位、改第 1 列標題、手動改 token／status／lastKey；備註請寫在第 7 欄以後
- **注意**：Chrome 同時登入多個 Google 帳號時，Apps Script 編輯器會「找不到網頁」。改程式前請只登入 waitbuy.tw@gmail.com
- 更新程式：貼上新程式 → 儲存 → 部署 → 管理部署作業 → 編輯 → 版本選「新版本」→ 部署（網址不變）

## 自動部署（推到 main 就自動更新後台）
- `.github/workflows/gas-deploy.yml`：gas/ 有改動並推到 main → 跑後台測試 → clasp 上傳全部 .gs 與 appsscript.json → 更新現有部署（網址不變）
- **clasp push 會用 gas/ 的檔案整個取代編輯器裡的程式**：之後不要直接在編輯器改程式，改了也會被下次部署蓋掉
- **12/08 已完成設定並驗證**（第一次自動部署成功，後台第 8 版）。以下是重做時的步驟：
- 一次性設定（waitbuy.tw@gmail.com 本人操作，憑證不要貼到任何對話）：
  1. 開 https://script.google.com/home/usersettings ，把「Google Apps Script API」切到開啟
  2. 在 GitHub 專案頁 → 綠色「Code」→「Codespaces」→「Create codespace on main」（瀏覽器裡的終端機，不用安裝任何東西）
  3. 在終端機執行 `npx -y @google/clasp@3.4.1 login --no-localhost`，打開它給的網址，用 waitbuy 帳號登入並允許；最後會跳到一個打不開的 localhost 網址，把網址列整串複製貼回終端機
  4. Codespace 內建權限不能寫入 Secrets：用 `code ~/.clasprc.json` 打開檔案、全選複製，貼到 GitHub「Settings → Secrets and variables → Actions → New repository secret」，名稱 `CLASPRC_JSON`
  5. 執行 `rm ~/.clasprc.json`，然後關掉並刪除這個 Codespace
  6. 到 GitHub「Actions」→「gas-deploy」→「Run workflow」跑一次，確認成功
- 憑證失效（例如改密碼、撤銷授權）時，部署會失敗並寄信通知，重做第 3～4 步即可

## 部署（用網站專用 Gmail，只需做一次）
1. 用網站專用 Gmail 建立一份 Google 試算表，命名「通知後台」
2. 試算表 → 擴充功能 → Apps Script（這樣程式會綁定在這份試算表上，才有「通知後台」選單）
3. 專案設定 → 勾選「在編輯器中顯示 appsscript.json」，貼上本資料夾的 appsscript.json
4. 新增 Logic、Core、Subscribe、Community、Feedback、Daily 六個 .gs 檔，貼上對應內容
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
- 修改任何 .gs 後要「管理部署作業 → 編輯 → 新版本」才會生效。

## 隱私（對應網站隱私權頁）
- 只存 email、商品編號與名稱、狀態、時間。
- 取消單件：刪除該筆；取消全部：刪除 email 與所有追蹤。未確認 7 天自動刪除。
