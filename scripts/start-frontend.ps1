# 启动前端（Vite 开发服务器）。缺少依赖时提示，不自动全局安装。
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$frontend = Join-Path $root "frontend"

if (-not (Test-Path (Join-Path $frontend "node_modules"))) {
    Write-Output "未找到 frontend/node_modules。"
    Write-Output "请先执行："
    Write-Output "  cd frontend"
    Write-Output "  npm install"
    exit 1
}

Set-Location $frontend
Write-Output "启动前端：http://localhost:5173"
& npm run dev
