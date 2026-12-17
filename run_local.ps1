<#
  Stock Bot 本機啟動腳本（Windows PowerShell 5.1 / PowerShell 7 皆可）

  用法（在專案資料夾內）：
    .\run_local.ps1               第一次：建立 .venv、安裝套件、建立 .env；之後：直接啟動
    .\run_local.ps1 -NoBrowser    啟動但不自動開瀏覽器
    .\run_local.ps1 -Reinstall    強制重新安裝 requirements.txt
    .\run_local.ps1 -Port 8000    改用其他埠號

  也可以直接雙擊 run_local.cmd。
#>
param(
    [int]$Port = 0,
    [switch]$NoBrowser,
    [switch]$Reinstall
)

$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch {}

function Say([string]$msg, [string]$color = 'Cyan') { Write-Host "==> $msg" -ForegroundColor $color }
function Fail([string]$msg) {
    Write-Host ""
    Write-Host "✖ $msg" -ForegroundColor Red
    Write-Host ""
    exit 1
}

# ---------- 1. 找 Python（需要 3.10 以上，建議 3.12） ----------
function Split-Cmd([string]$text) {
    $parts = $text.Split(' ')
    $rest = @(); if ($parts.Count -gt 1) { $rest = $parts[1..($parts.Count - 1)] }
    return , @($parts[0], $rest)
}

function Get-PythonVersion([string]$text) {
    try {
        $exe, $rest = Split-Cmd $text
        $out = & $exe @rest -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
        if ($LASTEXITCODE -eq 0 -and $out -match '^\d+\.\d+$') { return [version]$out }
    } catch {}
    return $null
}

$venvPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path $venvPython)) {
    Say '找 Python…'
    $candidates = @('py -3.12', 'py -3.13', 'py -3.11', 'py -3', 'python')
    $basePython = $null
    foreach ($c in $candidates) {
        $v = Get-PythonVersion $c
        if ($v -and $v -ge [version]'3.10') { $basePython = $c; Say "使用 Python $v（$c）" 'Green'; break }
    }
    if (-not $basePython) {
        Fail ("找不到 Python 3.10 以上。請先安裝 Python 3.12：`n" +
              "    winget install -e --id Python.Python.3.12`n" +
              "或到 https://www.python.org/downloads/ 下載，安裝時勾選「Add python.exe to PATH」。`n" +
              "裝好後關掉這個視窗，重新開一個 PowerShell 再執行。")
    }
    Say '建立虛擬環境 .venv…'
    $exe, $rest = Split-Cmd $basePython
    & $exe @rest -m venv .venv
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path $venvPython)) { Fail '建立 .venv 失敗。' }
    $Reinstall = $true
}

# ---------- 2. 安裝套件（requirements.txt 有變才重裝） ----------
$reqFile = Join-Path $PSScriptRoot 'requirements.txt'
$stampFile = Join-Path $PSScriptRoot '.venv\.requirements.sha256'
$reqHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $reqFile).Hash
$oldHash = if (Test-Path $stampFile) { (Get-Content -LiteralPath $stampFile -Raw).Trim() } else { '' }
if ($Reinstall -or $reqHash -ne $oldHash) {
    Say '安裝 / 更新套件（第一次約 1~3 分鐘）…'
    & $venvPython -m pip install --upgrade pip --disable-pip-version-check -q
    & $venvPython -m pip install -r $reqFile --disable-pip-version-check
    if ($LASTEXITCODE -ne 0) { Fail 'pip 安裝失敗，請看上方錯誤訊息。' }
    Set-Content -LiteralPath $stampFile -Value $reqHash -Encoding ASCII
    Say '套件安裝完成' 'Green'
} else {
    Say '套件已是最新，略過安裝' 'DarkGray'
}

# ---------- 3. 準備 .env ----------
$envFile = Join-Path $PSScriptRoot '.env'
if (-not (Test-Path $envFile)) {
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot '.env.example') -Destination $envFile
    Say '已建立 .env，請填入 DATABASE_URL 等設定後存檔，再執行一次本腳本。' 'Yellow'
    Start-Process notepad.exe -ArgumentList "`"$envFile`""
    exit 0
}

# ---------- 4. 讀取 .env 到目前這個行程的環境變數 ----------
$loaded = 0
foreach ($raw in [System.IO.File]::ReadAllLines($envFile, [System.Text.Encoding]::UTF8)) {
    $line = $raw.Trim()
    if (-not $line -or $line.StartsWith('#')) { continue }
    if ($line.StartsWith('export ')) { $line = $line.Substring(7).Trim() }
    $idx = $line.IndexOf('=')
    if ($idx -lt 1) { continue }
    $key = $line.Substring(0, $idx).Trim()
    $val = $line.Substring($idx + 1).Trim()
    if ($val.Length -ge 2 -and (($val[0] -eq '"' -and $val[-1] -eq '"') -or ($val[0] -eq "'" -and $val[-1] -eq "'"))) {
        $val = $val.Substring(1, $val.Length - 2)
    }
    if ($val -eq '') { continue }   # 空值視同未設定，讓程式用預設值
    [Environment]::SetEnvironmentVariable($key, $val, 'Process')
    $loaded++
}
Say "已從 .env 載入 $loaded 個設定" 'DarkGray'

if (-not $env:DATABASE_URL) { Fail '.env 裡的 DATABASE_URL 還是空的。請填入 Postgres 連線字串（可從 Render 後台 Environment 複製）。' }
if ($env:DATABASE_URL -notmatch '^postgres(ql)?://') { Fail 'DATABASE_URL 格式看起來不對，應該是 postgresql://使用者:密碼@主機:埠號/資料庫 開頭。' }

if ($Port -gt 0) { $env:PORT = "$Port" }
if (-not $env:PORT) { $env:PORT = '10000' }
# Windows 主控台預設 cp950，程式大量印 emoji 會 UnicodeEncodeError；強制 UTF-8
$env:PYTHONUTF8 = '1'
$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONUNBUFFERED = '1'

# ---------- 5. 檢查埠號沒被占用 ----------
$listener = $null
try {
    $listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Any, [int]$env:PORT)
    $listener.Start()
} catch {
    Fail "埠號 $($env:PORT) 已被占用（可能上一次的 Stock Bot 還開著）。先關掉那個視窗，或用 .\run_local.ps1 -Port 10001。"
} finally {
    if ($listener) { $listener.Stop() }
}

# ---------- 6. 等伺服器起來後，產生登入連結並自動開瀏覽器 ----------
$url = "http://localhost:$($env:PORT)/web"
if (-not $NoBrowser) {
    Start-Job -ArgumentList $env:PORT, $url, $venvPython, $PSScriptRoot -ScriptBlock {
        param($p, $u, $py, $root)
        for ($i = 0; $i -lt 120; $i++) {
            Start-Sleep -Seconds 1
            try {
                $r = Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 "http://127.0.0.1:$p/health"
                if ($r.StatusCode -eq 200) {
                    # 有設定 LOCAL_LOGIN_USER_ID（或 ADMIN_USER_ID）就直接帶登入權杖打開
                    $login = & $py (Join-Path $root 'scripts\local_login.py') 2>$null
                    if ($LASTEXITCODE -eq 0 -and "$login" -match '^http://localhost') { $u = "$login".Trim() }
                    Start-Process $u
                    return
                }
            } catch {}
        }
    } | Out-Null
}

Write-Host ""
Say "啟動 Stock Bot → $url" 'Green'
Write-Host "    瀏覽器會在伺服器就緒後自動打開；登入方式見 docs/local-setup.md" -ForegroundColor DarkGray
Write-Host "    按 Ctrl+C 停止" -ForegroundColor DarkGray
Write-Host ""

& $venvPython main.py
$code = $LASTEXITCODE
Get-Job | Remove-Job -Force -ErrorAction SilentlyContinue
exit $code
