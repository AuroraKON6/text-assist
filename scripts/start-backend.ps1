# 启动后端（FastAPI + uvicorn）。不打印 .env 内容。
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root "backend"
$venvPy = Join-Path $backend ".venv\Scripts\python.exe"

if (-not (Test-Path $venvPy)) {
    Write-Output "未找到 backend/.venv 虚拟环境。"
    Write-Output "请先执行："
    Write-Output "  cd backend"
    Write-Output "  python -m venv .venv"
    Write-Output "  .venv\Scripts\python -m pip install -r requirements.txt"
    exit 1
}

if (-not (Test-Path (Join-Path $backend ".env"))) {
    Write-Output "提示：未找到 backend/.env。Mock 模式可复制 .env.example 后直接使用；"
    Write-Output "      真实模型需在其中填写 LLM_BASE_URL / LLM_API_KEY / LLM_MODEL 并设 USE_MOCK_LLM=false。"
}

Set-Location $backend
Write-Output "启动后端：http://127.0.0.1:8000 （交互式文档 /docs）"
& $venvPy -m uvicorn app.main:app --host 127.0.0.1 --port 8000
