# RC1 冒烟测试脚本
# 默认 Mock 模式：自动启动独立后端（端口8100，进程级强制 USE_MOCK_LLM=true），不产生真实模型费用。
# Configured 模式：使用 backend/.env 的真实配置，最多 3 次真实业务调用（audit-clean / polish-light / adapt-app）。
# 用法：
#   powershell -ExecutionPolicy Bypass -File scripts/smoke-test.ps1 -Mode Mock
#   powershell -ExecutionPolicy Bypass -File scripts/smoke-test.ps1 -Mode Configured -Force
param(
    [ValidateSet("Mock", "Configured")][string]$Mode = "Mock",
    [switch]$Force,
    [int]$Port = 8100
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root "backend"
$venvPy = Join-Path $backend ".venv\Scripts\python.exe"
$base = "http://127.0.0.1:$Port"

if (-not (Test-Path $venvPy)) {
    Write-Output "未找到 backend/.venv，请先安装后端依赖。"
    exit 1
}

if ($Mode -eq "Configured") {
    Write-Output "该操作将调用真实外部模型并可能产生费用。"
    if (-not $Force) {
        Write-Output "如确认执行，请追加 -Force 参数（一次性确认，无交互等待）。"
        exit 2
    }
}

# ---------- 辅助函数 ----------
$script:passed = 0
$script:failed = 0

function Check([string]$name, [bool]$ok) {
    if ($ok) { $script:passed++; Write-Output "[PASS] $name" }
    else { $script:failed++; Write-Output "[FAIL] $name" }
}

function Invoke-Api([string]$path, [string]$json) {
    try {
        $response = Invoke-WebRequest -Uri "$base$path" -Method Post `
            -ContentType "application/json; charset=utf-8" `
            -Body ([System.Text.Encoding]::UTF8.GetBytes($json)) -UseBasicParsing
        # PowerShell 5.1 默认解码不可靠，强制按 UTF-8 解码响应体
        $body = [System.Text.Encoding]::UTF8.GetString($response.RawContentStream.ToArray())
        return @{ Status = [int]$response.StatusCode; Body = $body }
    } catch {
        $status = 0
        $body = ""
        if ($_.Exception.Response) {
            $status = [int]$_.Exception.Response.StatusCode
        }
        if ($_.ErrorDetails -and $_.ErrorDetails.Message) {
            $body = $_.ErrorDetails.Message
        } elseif ($_.Exception.Response) {
            try {
                $reader = New-Object System.IO.StreamReader(
                    $_.Exception.Response.GetResponseStream(), [System.Text.Encoding]::UTF8)
                $body = $reader.ReadToEnd()
            } catch { }
        }
        return @{ Status = $status; Body = $body }
    }
}

# ---------- 启动后端 ----------
$savedMock = $env:USE_MOCK_LLM
if ($Mode -eq "Mock") { $env:USE_MOCK_LLM = "true" }  # 仅进程级覆盖，不修改 .env
$proc = Start-Process -FilePath $venvPy `
    -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "$Port" `
    -WorkingDirectory $backend -PassThru -WindowStyle Hidden

try {
    $healthy = $false
    for ($i = 0; $i -lt 40; $i++) {
        Start-Sleep -Milliseconds 500
        try {
            $null = Invoke-RestMethod -Uri "$base/api/health" -TimeoutSec 3
            $healthy = $true
            break
        } catch { }
    }
    if (-not $healthy) {
        Write-Output "[FAIL] 后端未能在 20 秒内启动"
        exit 1
    }

    # ---------- 基础检查 ----------
    $health = Invoke-RestMethod -Uri "$base/api/health"
    Check "health 返回 status/version/provider" ($health.status -eq "ok" -and $health.version -and $health.provider)
    if ($Mode -eq "Mock") { Check "health.mock=true（Mock模式）" ($health.mock -eq $true) }
    else { Check "health.mock=false（真实模型）" ($health.mock -eq $false) }

    $hdr = Invoke-WebRequest -Uri "$base/api/health" -Headers @{ "X-Request-ID" = "smoke-req-1" } -UseBasicParsing
    Check "X-Request-ID 响应头沿用合法客户端值" ($hdr.Headers["X-Request-ID"] -eq "smoke-req-1")

    # ---------- 输入校验 ----------
    $empty = Invoke-Api "/api/ai/audit" '{"content":"   ","contentType":"article","attachments":[]}'
    Check "空稿件返回400" ($empty.Status -eq 400)
    Check "错误响应包含requestId" ($empty.Body -match '"requestId"')

    $longText = "字" * 20001
    $longBody = @{ content = $longText; contentType = "article"; attachments = @() } | ConvertTo-Json
    $long = Invoke-Api "/api/ai/audit" $longBody
    Check "超长稿件返回400" ($long.Status -eq 400)

    $badLevel = Invoke-Api "/api/ai/polish" '{"content":"内容","level":"super"}'
    Check "非法level返回422" ($badLevel.Status -eq 422)

    $badPlatform = Invoke-Api "/api/ai/adapt" '{"content":"内容","platform":"weibo"}'
    Check "非法platform返回422" ($badPlatform.Status -eq 422)

    # ---------- 功能检查（使用 cases.json 中的案例） ----------
    $cases = Get-Content (Join-Path $backend "evals\cases.json") -Raw -Encoding UTF8 | ConvertFrom-Json
    $caseAudit = $cases | Where-Object { $_.id -eq "audit-clean" } | Select-Object -First 1
    $casePolish = $cases | Where-Object { $_.id -eq "polish-light" } | Select-Object -First 1
    $caseAdapt = $cases | Where-Object { $_.id -eq "adapt-app" } | Select-Object -First 1

    $realCalls = 0
    $latencies = @()

    $auditBody = @{ content = $caseAudit.content; contentType = "article"; attachments = @() } | ConvertTo-Json
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    $audit = Invoke-Api "/api/ai/audit" $auditBody
    $sw.Stop(); $latencies += $sw.ElapsedMilliseconds; $realCalls++
    Check "audit 返回200且含 summary/issues" ($audit.Status -eq 200 -and $audit.Body -match '"summary"' -and $audit.Body -match '"issues"')
    $auditJson = $audit.Body | ConvertFrom-Json
    Check "audit-clean 问题列表为空（不编造问题）" ($auditJson.issues.Count -eq 0)

    $polishBody = @{ content = $casePolish.content; level = "light" } | ConvertTo-Json
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    $polish = Invoke-Api "/api/ai/polish" $polishBody
    $sw.Stop(); $latencies += $sw.ElapsedMilliseconds; $realCalls++
    Check "polish 返回200且含 revisedText" ($polish.Status -eq 200 -and $polish.Body -match '"revisedText"')
    $polishJson = $polish.Body | ConvertFrom-Json
    $polishFactsOk = $true
    foreach ($fact in $casePolish.expected.protectedFacts) {
        if ($polishJson.revisedText.IndexOf($fact) -lt 0) { $polishFactsOk = $false }
    }
    Check "polish-light 受保护事实全部保留" $polishFactsOk

    $adaptBody = @{ content = $caseAdapt.content; platform = "app"; requirements = "" } | ConvertTo-Json
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    $adapt = Invoke-Api "/api/ai/adapt" $adaptBody
    $sw.Stop(); $latencies += $sw.ElapsedMilliseconds; $realCalls++
    Check "adapt 返回200" ($adapt.Status -eq 200)
    $adaptJson = $adapt.Body | ConvertFrom-Json
    Check "adapt-app platform字段正确" ($adaptJson.platform -eq "app")
    $adaptFactsOk = $true
    foreach ($fact in $caseAdapt.expected.protectedFacts) {
        if ($adaptJson.revisedText.IndexOf($fact) -lt 0) { $adaptFactsOk = $false }
    }
    Check "adapt-app 受保护事实全部保留" $adaptFactsOk

    # ---------- 泄露检查 ----------
    $promptLine = (Get-Content (Join-Path $backend "app\prompts\base_system.md") -Encoding UTF8 |
        Where-Object { $_.Trim().Length -ge 10 } | Select-Object -First 1).Trim()
    $leakFree = $true
    foreach ($body in @($audit.Body, $polish.Body, $adapt.Body, $empty.Body)) {
        if ($body -and ($body.Contains($promptLine) -or $body.Contains("LLM_API_KEY") -or
            $body.Contains("Bearer ") -or $body.Contains("示例敏感词A"))) { $leakFree = $false }
    }
    Check "响应不含系统提示词/Key/内部规则" $leakFree

    # ---------- 汇总 ----------
    Write-Output ""
    Write-Output ("冒烟完成：通过 {0} 项，失败 {1} 项，业务调用 {2} 次，延迟 {3} ms" -f `
        $script:passed, $script:failed, $realCalls, ($latencies -join "/"))
    if ($Mode -eq "Configured") {
        Write-Output "Configured 模式：以上 3 次业务调用为真实模型调用（并发1，未自动重跑）。"
    }
    if ($script:failed -gt 0) { exit 1 } else { exit 0 }
} finally {
    Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
    $env:USE_MOCK_LLM = $savedMock
}
