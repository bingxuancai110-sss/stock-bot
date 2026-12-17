# 台股 BOT 本機安裝：建立 .venv、安裝套件、產生 .env.local。可重複執行。
# 在專案根目錄執行：
#   powershell -ExecutionPolicy Bypass -File scripts\setup_local.ps1
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

function Find-Python {
    $candidates = @()
    if (Get-Command py -ErrorAction SilentlyContinue) {
        $candidates += 'py -3.13', 'py -3.12', 'py -3.11', 'py -3.10'
    }
    $candidates += 'python', 'python3'
    foreach ($candidate in $candidates) {
        $parts = $candidate.Split(' ')
        $exe = $parts[0]
        $pyArgs = @($parts | Select-Object -Skip 1)
        if (-not (Get-Command $exe -ErrorAction SilentlyContinue)) { continue }
        try {
            $out = & $exe @pyArgs -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
        } catch {
            continue
        }
        # Windows 內建的 python.exe 可能只是開啟 Microsoft Store 的捷徑，沒有輸出。
        if ($LASTEXITCODE -eq 0 -and "$out".Trim() -match '^3\.(\d+)$' -and [int]$Matches[1] -ge 10) {
            return @{ Exe = $exe; Args = $pyArgs; Version = "$out".Trim(); Minor = [int]$Matches[1] }
        }
    }
    return $null
}

function Get-VenvPython {
    $win = Join-Path $Root '.venv\Scripts\python.exe'
    if (Test-Path $win) { return $win }
    return (Join-Path $Root '.venv/bin/python')
}

Write-Host '== 1/3 檢查 Python ==' -ForegroundColor Cyan
$venvPy = Get-VenvPython
if (Test-Path $venvPy) {
    Write-Host "沿用既有的 .venv"
} else {
    $python = Find-Python
    if (-not $python) {
        Write-Host '找不到 Python 3.10 以上版本。請先安裝 Python 3.12，再重新執行本腳本：' -ForegroundColor Red
        Write-Host '  winget install Python.Python.3.12'
        Write-Host '  （或到 https://www.python.org/downloads/ 下載，安裝時勾選 Add python.exe to PATH）'
        exit 1
    }
    Write-Host "使用 Python $($python.Version)"
    if ($python.Minor -gt 13) {
        Write-Host '提醒：這個版本比專案測過的 3.13 新，若安裝套件失敗，請改裝 Python 3.12。' -ForegroundColor Yellow
    }
    & $python.Exe @($python.Args) -m venv .venv
    if ($LASTEXITCODE -ne 0) { Write-Host '建立 .venv 失敗。' -ForegroundColor Red; exit 1 }
    $venvPy = Get-VenvPython
}

Write-Host '== 2/3 安裝套件（第一次約需 1～3 分鐘）==' -ForegroundColor Cyan
& $venvPy -m pip install --upgrade pip --disable-pip-version-check -q
if ($LASTEXITCODE -ne 0) { Write-Host '更新 pip 失敗，請檢查網路。' -ForegroundColor Red; exit 1 }
& $venvPy -m pip install -r requirements.txt --disable-pip-version-check
if ($LASTEXITCODE -ne 0) { Write-Host '安裝套件失敗，請把上面的錯誤訊息貼給 Claude。' -ForegroundColor Red; exit 1 }

Write-Host '== 3/3 設定檔 ==' -ForegroundColor Cyan
$envFile = Join-Path $Root '.env.local'
if (Test-Path $envFile) {
    Write-Host '.env.local 已存在，不覆蓋。'
} else {
    $secret = -join ((1..32) | ForEach-Object { '{0:x}' -f (Get-Random -Maximum 16) })
    $content = (Get-Content -LiteralPath (Join-Path $Root '.env.example') -Encoding UTF8) -replace '^CRON_SECRET=.*$', "CRON_SECRET=$secret"
    [System.IO.File]::WriteAllLines($envFile, [string[]]$content, (New-Object System.Text.UTF8Encoding($false)))
    Write-Host '已建立 .env.local。'
}

Write-Host ''
Write-Host '安裝完成。接下來：' -ForegroundColor Green
Write-Host '  1. 打開 .env.local，在 DATABASE_URL= 後面貼上「開發用」Supabase 的 Session pooler 連線字串'
Write-Host '       notepad .env.local'
Write-Host '  2. 啟動本機版（會自動開瀏覽器並登入）：'
Write-Host '       powershell -ExecutionPolicy Bypass -File scripts\run_local.ps1'
