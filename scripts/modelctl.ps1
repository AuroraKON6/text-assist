# Model dispatcher CLI. Delegates to backend/modelctl.py.
# Never prints API keys or full base URLs.
param([Parameter(ValueFromRemainingArguments=$true)][string[]]$Passthru)

$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root "backend"
$py = Join-Path $backend ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) {
    Write-Output "未找到 backend/.venv，请先安装后端依赖。"
    exit 1
}
Set-Location $backend
& $py modelctl.py @Passthru
exit $LASTEXITCODE
