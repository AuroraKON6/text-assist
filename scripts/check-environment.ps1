# 环境检查脚本：只读检查，不删除或覆盖任何文件，不显示密钥值。
$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root "backend"
$frontend = Join-Path $root "frontend"

function Section($title) { Write-Output ""; Write-Output "== $title ==" }

Section "运行时"
try { $py = & python --version 2>&1; Write-Output "Python: $py" } catch { Write-Output "Python: 未找到" }
try { $node = & node --version 2>&1; Write-Output "Node: $node" } catch { Write-Output "Node: 未找到" }
try { $npm = & npm --version 2>&1; Write-Output "npm: $npm" } catch { Write-Output "npm: 未找到" }

Section "依赖目录"
$venvPy = Join-Path $backend ".venv\Scripts\python.exe"
if (Test-Path $venvPy) { Write-Output "backend/.venv: 存在" }
else { Write-Output "backend/.venv: 缺失（请在 backend 执行 python -m venv .venv 并安装 requirements.txt）" }
if (Test-Path (Join-Path $frontend "node_modules")) { Write-Output "frontend/node_modules: 存在" }
else { Write-Output "frontend/node_modules: 缺失（请在 frontend 执行 npm install）" }

Section "后端配置（仅报告是否存在，不显示值）"
$envFile = Join-Path $backend ".env"
if (-not (Test-Path $envFile)) {
    Write-Output "backend/.env: 缺失（可复制 .env.example 创建；Mock 模式无需真实 Key）"
} else {
    Write-Output "backend/.env: 存在"
    $keys = @("USE_MOCK_LLM","LLM_PROVIDER","LLM_BASE_URL","LLM_API_KEY","LLM_MODEL","LLM_JSON_MODE","LLM_PROTOCOL","APP_ENV")
    $present = @{}
    Get-Content $envFile | Where-Object { $_ -match '^[A-Za-z_]+=' } | ForEach-Object {
        $name = ($_ -split '=')[0]
        $value = ($_ -split '=', 2)[1]
        $present[$name] = ($null -ne $value -and $value.Trim().Length -gt 0)
    }
    foreach ($k in $keys) {
        if ($present.ContainsKey($k)) {
            if ($k -eq "USE_MOCK_LLM" -or $k -eq "APP_ENV" -or $k -eq "LLM_PROVIDER" -or $k -eq "LLM_JSON_MODE" -or $k -eq "LLM_PROTOCOL") {
                $val = (Get-Content $envFile | Where-Object { $_ -match "^$k=" } | ForEach-Object { ($_ -split '=',2)[1] })
                Write-Output ("  {0}: {1}" -f $k, $val)
            } else {
                Write-Output ("  {0}: {1}" -f $k, $(if ($present[$k]) { "已配置" } else { "未配置" }))
            }
        } else {
            Write-Output ("  {0}: 未配置" -f $k)
        }
    }
}

Section "端口占用"
foreach ($port in @(8000, 5173)) {
    $conn = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    if ($conn) { Write-Output ("端口 {0}: 已被占用 (PID {1})" -f $port, ($conn.OwningProcess -join ',')) }
    else { Write-Output ("端口 {0}: 空闲" -f $port) }
}

Write-Output ""
Write-Output "检查完成。"
