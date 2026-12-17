# 在自己的 Windows 電腦跑 Stock Bot

目標：在本機執行 `python main.py`，用瀏覽器開 <http://localhost:10000/web> 看網頁版，改程式後馬上看到效果，不必每次推到 Render。

## 一次性準備

1. **安裝 Python 3.12**（已經有 3.10 以上可略過）
   打開 PowerShell 執行：
   ```powershell
   winget install -e --id Python.Python.3.12
   ```
   或到 <https://www.python.org/downloads/> 下載，安裝時勾選「Add python.exe to PATH」。裝完請**關掉並重開** PowerShell。

2. **取得程式碼**（已經 clone 過就略過）
   ```powershell
   git clone https://github.com/bingxuancai110-sss/stock-bot.git
   cd stock-bot
   ```

3. **第一次執行腳本**
   在 `stock-bot` 資料夾裡**雙擊 `run_local.cmd`**，或在 PowerShell 執行：
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\run_local.ps1
   ```
   腳本會：建立 `.venv` 虛擬環境 → 安裝 `requirements.txt` → 從 `.env.example` 複製出 `.env` 並用記事本打開，然後先停下來。

4. **填 `.env`**（記事本裡）
   - `DATABASE_URL`：**必填**。到 Render 後台 → 你的 Web Service → **Environment**，複製同名的值貼上。
   - `LOCAL_LOGIN_USER_ID`：建議填你自己的 LINE user id（`U` 開頭那串），腳本就能自動登入。不知道的話可以先留空，見下方「登入」。
   - LINE、Google 相關欄位：只看網頁可以先留空；要測「用 LINE / Google 登入」按鈕再填（同樣從 Render 複製）。
   - 存檔後關掉記事本。`.env` 已列入 `.gitignore`，不會被推上 GitHub。

## 每天使用

雙擊 `run_local.cmd`（或執行 `.\run_local.ps1`）。看到 `Running on http://127.0.0.1:10000` 就表示啟動成功，瀏覽器會自動打開。

- 改了 `.py` 檔：在視窗按 **Ctrl+C** 停止，再雙擊一次啟動。
- 只改 `static/` 下的 CSS/JS：瀏覽器按 **Ctrl+F5** 重新整理即可。
- `requirements.txt` 有變動時，腳本會自動重新安裝套件；想強制重裝用 `.\run_local.ps1 -Reinstall`。
- 其他參數：`-NoBrowser`（不自動開瀏覽器）、`-Port 10001`（換埠號）。

第一次啟動時 Windows 防火牆可能跳出「允許 Python 存取網路」，只在自己電腦看的話按「取消」也沒關係。

## 登入

網頁版需要登入權杖，三種方式擇一：

1. **自動（建議）**：`.env` 填 `LOCAL_LOGIN_USER_ID`（或 `ADMIN_USER_ID`），腳本啟動後會產生一個 1 天有效的權杖並直接打開已登入的頁面。
2. **沿用 LINE Bot 給的連結**：在 LINE 對 Bot 傳「網頁」，拿到的網址是 `https://stock-bot-6xct.onrender.com/web...?t=一串字`，把前面的網域換成 `http://localhost:10000` 再開即可（本機連同一個資料庫時才有效）。
3. **LINE / Google 登入按鈕**：預設會跳回正式站。要在本機用，需在 LINE Developers / Google Cloud Console 把 `http://localhost:10000/auth/line/callback`、`http://localhost:10000/auth/google/callback` 加進允許的回呼網址，並在 `.env` 取消註解 `LINE_LOGIN_REDIRECT_URI`、`GOOGLE_REDIRECT_URI`。

## 一定要知道的事

- **本機連的是正式資料庫**（如果 `DATABASE_URL` 用 Render 上那一串）。在本機新增／刪除持股、改設定，正式站也會跟著變。只想看畫面的話放心，但測試寫入功能時請小心。
- `.env` 預設 `STOCKBOT_LOCAL_NO_BACKGROUND=1`：本機**不會**啟動收盤補建、市場監控等背景排程，避免和 Render 重複寫資料或重複推播 LINE。正式站沒設這個變數，行為不變。
- `.env` 預設把連線池縮到 `DB_POOL_MIN=1`、`DB_POOL_MAX=4`，避免本機加上正式站一起撞到 Supabase 的連線上限。
- 本機收不到 LINE 訊息（LINE webhook 只會打到 Render）。

## 常見問題

| 狀況 | 處理 |
|---|---|
| `找不到 Python 3.10 以上` | 照「一次性準備」第 1 步安裝，然後重開 PowerShell |
| `DATABASE_URL 還是空的` | 打開 `.env` 填入，從 Render Environment 複製 |
| 卡在連線、出現 `could not translate host name` 或逾時 | Supabase 請用 **Session pooler** 的連線字串（主機名稱含 `pooler.supabase.com`），直接連線那串只有 IPv6，家用網路常連不上 |
| `埠號 10000 已被占用` | 上一次的視窗還開著，先關掉；或用 `-Port 10001` |
| 瀏覽器顯示「需要登入」 | 看上面「登入」一節 |
| 想從頭重來 | 刪掉 `.venv` 資料夾再執行腳本（`.env` 會保留） |
