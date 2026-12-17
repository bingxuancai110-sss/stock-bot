# 本機版（Windows）

在自己電腦跑 `main.py`，改完程式可以馬上在瀏覽器看結果，不用等 Render 部署。

## 事前準備

1. **Python 3.12**：`winget install Python.Python.3.12`，或從 python.org 安裝並勾選「Add python.exe to PATH」。3.10～3.13 都可以。
2. **開發用資料庫**：到 Supabase 另開一個免費專案，不要用正式站的資料庫。
   本機版啟動後會自動跑每日快照、ETF 同步等背景工作，會寫入它連的資料庫。
   空資料庫就可以，`main.py` 第一次啟動會自動建表。

## 安裝（只需一次）

在專案根目錄開 PowerShell：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup_local.ps1
```

會建立 `.venv`、安裝 `requirements.txt`，並從 `.env.example` 產生 `.env.local`。
接著打開 `.env.local`，填入 `DATABASE_URL`：

- Supabase → Project Settings → Database → Connection string → **Session pooler**。
- 不要用 `db.xxx.supabase.co` 直連網址：它只有 IPv6，`main.py` 啟動時會解析失敗。

## 啟動

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run_local.ps1
```

伺服器起來後，腳本會在資料庫建立一組 30 天有效的登入權杖，並自動用瀏覽器開啟 `/web/login?t=...`，
不需要設定 LINE Login 或 Google OAuth。按 Ctrl+C 停止。

- `-NoBrowser`：只印出登入連結，不開瀏覽器。
- 登入身分是 `.env.local` 的 `LOCAL_DEV_USER_ID`（預設 `local-dev`）。

## 安全設計

- `LINE_CHANNEL_ACCESS_TOKEN` 預設是假值 `local-dev-placeholder`。`main.py` 需要它有值才能啟動，
  假值則讓所有推播失敗，本機不會發訊息給真實使用者。填了真的 token 時，`run_local.ps1` 要加 `-AllowLinePush` 才會啟動。
- `scripts/local_login.py` 只接受從 `run_local.ps1` 呼叫，避免誤對其他資料庫建立登入權杖。
- `.env.local` 與 `.venv/` 已列入 `.gitignore`。

## 限制

- `main.py` 固定以 SSL 連資料庫，一般沒開 SSL 的本機 PostgreSQL 連不上，所以用 Supabase。
- Render 用的 gunicorn 不支援 Windows，本機改用 Flask 內建伺服器（`python main.py`），只適合開發。
