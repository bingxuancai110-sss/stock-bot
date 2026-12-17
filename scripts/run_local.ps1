# 啟動台股 BOT 本機版：讀取 .env.local、啟動 main.py、產生登入連結並開啟瀏覽器。
# 按 Ctrl+C 停止。在專案根目錄執行：
#   powershell -ExecutionPolicy Bypass -File scripts\run_local.ps1
#   加 -NoBrowser 只印出登入連結；.env.local 填了真的 LINE token 時需加 -AllowLinePush。
param(
    [switch]$NoBrowser,
    [switch]$AllowLinePush
)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$venvPy = Join-Path $Root '.venv\Scripts\python.exe'
if (-not (Test-Path $venvPy)) { $venvPy = Join-Path $Root '.venv/bin/python' }
if (-not (Test-Path $venvPy)) {
    Write-Host '還沒安裝，請先執行：powershell -ExecutionPolicy Bypass -File scripts\setup_local.ps1' -ForegroundColor Red
    exit 1
}
$envFile = Join-Path $Root '.env.local'
if (-not (Test-Path $envFile)) {
    Write-Host '找不到 .env.local，請先執行 scripts\setup_local.ps1。' -ForegroundColor Red
    exit 1
}

foreach ($line in Get-Content -LiteralPath $envFile -Encoding UTF8) {
    $text = $line.Trim()
    if ($text -eq '' -or $text.StartsWith('#')) { continue }
    $eq = $text.IndexOf('=')
    if ($eq -lt 1) { continue }
    $key = $text.Substring(0, $eq).Trim()
    $value = $text.Substring($eq + 1).Trim()
    if ($value.Length -ge 2 -and ($value[0] -eq '"' -or $value[0] -eq "'") -and $value[-1] -eq $value[0]) {
        $value = $value.Substring(1, $value.Length - 2)
    }
    Set-Item -Path "Env:$key" -Value $value
}

if (-not $env:DATABASE_URL) {
    Write-Host '.env.local 的 DATABASE_URL 還是空的。請填入開發用 Supabase 的 Session pooler 連線字串。' -ForegroundColor Red
    exit 1
}
if (-not $env:LINE_CHANNEL_ACCESS_TOKEN) { $env:LINE_CHANNEL_ACCESS_TOKEN = 'local-dev-placeholder' }
if (-not $env:LINE_CHANNEL_SECRET) { $env:LINE_CHANNEL_SECRET = 'local-dev-placeholder' }
if (-not $env:LINE_CHANNEL_ACCESS_TOKEN.StartsWith('local-dev') -and -not $AllowLinePush) {
    Write-Host '.env.local 填的是真的 LINE token，本機版可能會推播給真實使用者。' -ForegroundColor Red
    Write-Host '確定要這樣做，請加上 -AllowLinePush；否則請改回 LINE_CHANNEL_ACCESS_TOKEN=local-dev-placeholder。'
    exit 1
}
if (-not $env:PORT) { $env:PORT = '10000' }
if (-not $env:WEB_BASE_URL) { $env:WEB_BASE_URL = "http://localhost:$($env:PORT)" }
$env:PYTHONUTF8 = '1'
$env:PYTHONIOENCODING = 'utf-8'
$env:STOCKBOT_LOCAL = '1'

$portInUse = $false
try {
    Invoke-WebRequest -Uri "http://127.0.0.1:$($env:PORT)/" -UseBasicParsing -TimeoutSec 2 -MaximumRedirection 0 | Out-Null
    $portInUse = $true
} catch {
    if ($_.Exception.Response) { $portInUse = $true }
}
if ($portInUse) {
    Write-Host "連接埠 $($env:PORT) 已經有程式在用（可能是上一次的本機版還開著）。請先關掉它，或在 .env.local 改 PORT。" -ForegroundColor Red
    exit 1
}

Write-Host "啟動中：$($env:WEB_BASE_URL)（按 Ctrl+C 停止）" -ForegroundColor Cyan
$server = Start-Process -FilePath $venvPy -ArgumentList 'main.py' -WorkingDirectory $Root -NoNewWindow -PassThru
try {
    $ready = $false
    for ($i = 0; $i -lt 120 -and -not $server.HasExited; $i++) {
        try {
            $resp = Invoke-WebRequest -Uri "http://127.0.0.1:$($env:PORT)/ui-version" -UseBasicParsing -TimeoutSec 2
            if ($resp.StatusCode -eq 200) { $ready = $true; break }
        } catch { }
        Start-Sleep -Seconds 1
    }
    if (-not $ready) {
        Write-Host ''
        Write-Host '伺服器沒有啟動成功，請看上面的錯誤訊息。常見原因：' -ForegroundColor Red
        Write-Host '  - DATABASE_URL 打錯，或用了 db.xxx.supabase.co 直連網址（請改用 Session pooler）'
        Write-Host "  - 連接埠 $($env:PORT) 被占用（在 .env.local 改 PORT）"
        exit 1
    }

    $link = & $venvPy (Join-Path $Root 'scripts/local_login.py')
    if ($LASTEXITCODE -eq 0 -and $link) {
        Write-Host ''
        Write-Host "已啟動。登入連結（30 天有效）：" -ForegroundColor Green
        Write-Host "  $link"
        if (-not $NoBrowser) { Start-Process $link }
    } else {
        Write-Host '伺服器已啟動，但產生登入連結失敗（見上方訊息）。' -ForegroundColor Yellow
    }
    $server.WaitForExit()
} finally {
    if (-not $server.HasExited) { Stop-Process -Id $server.Id -Force }
}
