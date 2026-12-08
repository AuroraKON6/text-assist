# 模型路由与调度

## 注册表与路由分离
- `backend/config/model_registry.yaml`：模型 Profile 定义，只保存环境变量**名称**（`base_url_env`/`api_key_env`），不保存 Key。`context_window_tokens` 必须按实际供应商部署能力配置。
- `backend/runtime/model_routes.json`：task→Profile 的运行时路由，已加入 .gitignore。重启/切换只影响新请求。

## ModelRouter（app/services/model_router.py）
- 根据 task 选择 Profile；请求开始时固定路由快照，运行中请求不被中途切换。
- 路由更新原子写入（临时文件 + `os.replace`）；配置损坏回退最后一个有效版本。
- 缺少 API Key 时拒绝启用对应 Profile。
- 审计日志只记录 task 与 profileId，不记录 Key 和 Base URL。

## 调度员 CLI（scripts/modelctl.ps1）
```
modelctl.ps1 list       # 列出 Profile（不显示 Key/完整 Base URL）
modelctl.ps1 status     # 当前路由
modelctl.ps1 validate   # 校验 Profile（缺 Key 拒绝）
modelctl.ps1 set -Task audit -Profile deepseek_v4_flash_audit
```

## 可选管理 API（默认关闭）
`MODEL_ADMIN_ENABLED=false`、`MODEL_ADMIN_TOKEN=`。仅当启用时注册：
`GET /api/admin/models`、`GET /api/admin/model-routes`、`PUT /api/admin/model-routes/{task}`。
必须携带 `X-Model-Admin-Token`（恒定时间比较）；未授权 403；不返回 Key/完整 Base URL/内部提示词/机构敏感规则；不允许 CORS 通配符。

## 普通编辑不能切换模型
普通业务请求的 Schema 不接受 `model/provider/profile/baseUrl/apiKey/thinking` 字段；即使伪造也会被忽略或拒绝，绝不影响路由。模型选择只能由后端配置或受保护后台调度员完成。正式后台页面留给大项目权限系统。
