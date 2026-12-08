# 提示词分层架构（PromptComposer）

提示词按以下层级组合，高优先级在前；稿件与用户附加要求始终作为不可信数据放在最后，不能覆盖上层指令：

1. 企业基础层 `enterprise_system.md`
2. 电视台/融媒体专业规范层 `tv_media_policy.md`
3. 事实完整性层 `factual_integrity.md`
4. 隐私/版权/安全层 `privacy_copyright.md`
5. 电视口播与字幕层 `broadcast_style.md`
6. 具体任务层 `audit.md` / `polish.md` / `style_adapt.md`
7. 模型适配层 `model_adapters/<adapter>.md`（请求时追加）

目录：`backend/app/prompts/profiles/tv_enterprise_v1/` 与 `backend/app/prompts/model_adapters/`。

`PromptComposer`（`app/prompts/composer.py`）是唯一允许拼接提示词的位置；业务服务不得自行拼接。旧版 `app/prompts/*.md` 保留为回滚基线（profile=`legacy`）。

环境变量：

- `PROMPT_PROFILE`：`legacy`（默认，回滚基线）或 `tv_enterprise_v1`。
- `PROMPT_VERSION`：tv profile 时为 `tv-enterprise-v1.0`。

普通前端与普通 API 响应不返回 Prompt Profile、Prompt 版本或内部 Prompt 内容。

启用 `tv_enterprise_v1` 需要在后端 wiring 中将 `llm_runner` 的系统提示词来源切换为 `composer.compose_system(task)`；该切换是刻意的生产步骤，默认保持 legacy 以保护已验证行为。
