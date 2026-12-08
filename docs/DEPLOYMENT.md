# 部署说明（0.1.0-rc.1）

## 开发环境启动

方式一：脚本（推荐）

```powershell
powershell -ExecutionPolicy Bypass -File scripts/check-environment.ps1   # 环境检查
powershell -ExecutionPolicy Bypass -File scripts/start-backend.ps1       # 后端 :8000
powershell -ExecutionPolicy Bypass -File scripts/start-frontend.ps1      # 前端 :5173
```

方式二：手动

```powershell
# 后端
cd backend
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
Copy-Item .env.example .env
.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# 前端
cd frontend
npm install
npm run dev
```

前端默认通过 Vite 代理把 `/api` 转发到 `http://127.0.0.1:8000`。若前后端分离部署，设置 `frontend/.env` 的 `VITE_API_BASE_URL`。

## Mock 模式

`backend/.env` 保持 `USE_MOCK_LLM=true`（默认）。无需任何外部服务与 Key，即可完整体验三个功能、交互与评测流程。Mock 结果仅用于演示，不代表真实模型效果。

## 真实模型模式

1. `USE_MOCK_LLM=false`。
2. 填写 `LLM_BASE_URL`、`LLM_API_KEY`、`LLM_MODEL`。
3. 按需设置 `LLM_JSON_MODE`、`LLM_PROTOCOL`、分任务 `LLM_*_THINKING`。
4. 重启后端，`GET /api/health` 确认 `mock=false`。

## 关键环境变量

| 变量 | 说明 |
| --- | --- |
| `APP_VERSION` | 应用版本（当前 0.1.0-rc.1） |
| `APP_ENV` | development / production |
| `CORS_ALLOWED_ORIGINS` | 允许的跨域来源（逗号分隔） |
| `LLM_PROVIDER` / `LLM_BASE_URL` / `LLM_API_KEY` / `LLM_MODEL` | 模型接入 |
| `LLM_JSON_MODE` / `LLM_PROTOCOL` | JSON 输出策略 / 传输协议 |
| `LLM_AUDIT_THINKING` 等 | 分任务思考模式 |
| `LLM_MAX_CONCURRENCY` / `LLM_QUEUE_TIMEOUT_SECONDS` | 模型并发保护 |
| `MAX_CONTENT_CHARS` | 单篇稿件最大字数 |

## CORS

- `APP_ENV=development`：允许 `CORS_ALLOWED_ORIGINS` 中的本地地址；未配置时回退到本地默认。
- `APP_ENV=production`：必须显式配置真实前端域名；禁止通配符 `*`；未配置时启动直接报安全错误。正式集成时请填写大项目真实前端域名。

## 并发限制

`LLM_MAX_CONCURRENCY` 是**单进程**限制。多 worker 部署时，总并发 ≈ worker 数 × 单进程配置。排队超过 `LLM_QUEUE_TIMEOUT_SECONDS` 返回 503，不调用模型。

## 反向代理建议

生产环境建议置于网关/反向代理之后：TLS 终止、限流、统一鉴权、超时与重试策略由网关控制；后端保持内网访问。

## 日志安全

日志只记录 provider、model、promptVersion、taskType、thinking、耗时、状态与可用 Token 用量；不记录 API Key、完整稿件、系统提示词或完整模型响应。

## 安全红线

- `.env` 已被 gitignore，绝不提交到 Git。
- 不把 Key 粘贴到聊天、日志或前端变量（所有 `VITE_` 变量都会进入浏览器产物）。
- 当前版本**不支持公网裸露部署**；正式部署必须接入大项目鉴权或网关。
