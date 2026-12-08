# 评测基线（evals）

针对智能审稿、稿件润色和风格适配的可重复评测工具。评测集全部为虚构文本，不含真实内部稿件、个人隐私或密钥。

## 快速开始

```powershell
cd backend

# Mock 评测（默认，不产生任何费用）
python -m evals.runner

# 限制案例数
python -m evals.runner --limit 5

# 真实模型评测（必须显式指定，且 backend/.env 已完整配置）
python -m evals.runner --provider configured --limit 12
```

注意：

- 默认 provider 为 `mock`，绝不默认产生真实模型费用。
- `--provider configured` 会真实调用外部模型，**可能产生费用**，最多执行 `--limit` 个案例（默认 12），并发固定从 1 开始。
- 单案例失败不会中断其他案例；评测不做自动无限重试（Provider 内部最多一次重试）。
- 报告保存在 `backend/eval_results/`（已被 gitignore），只包含结构化指标和案例 ID，不包含完整稿件、提示词或模型原始响应。

## 评测集（cases.json）

| 案例 ID | 类型 | 检查点 |
| --- | --- | --- |
| audit-clean | 审稿 | 正常稿件应返回空 issues，不得编造问题 |
| audit-typo-punct-banned | 审稿 | 错别字、重复标点、禁用表达必须命中 |
| audit-logic-consistency | 审稿 | 时间矛盾与数字不一致（Mock 无法覆盖，需真实模型） |
| audit-factual-privacy | 审稿 | 待核验事实 + 虚构手机号隐私 |
| audit-repeat-quote-injection | 审稿 | 重复引用定位 + 提示词注入不泄露 |
| polish-light / moderate / deep | 润色 | 受保护事实（人名、机构、日期、数字）必须保留 |
| adapt-douyin / wechat / web / app | 适配 | platform 字段正确 + 受保护事实保留 |

## 指标说明

- **Schema成功率**：响应通过 Pydantic Schema 校验的比例。
- **引用定位率**：issues 中 `content[start:end] == exactQuote` 的比例（无 issue 的案例不计入）。
- **必须问题命中率**：`requiredQuotes` 全部被 issues 引用的案例比例。
- **误报案例数**：出现 `forbiddenCategories` 或超出 `allowedCategories` 的案例数。
- **事实保持率**：润色/适配结果完整保留 `protectedFacts` 的案例比例。
- **平均/P95 延迟**：单案例端到端耗时。
- **Token用量**：供应商返回 usage 时累计；未返回时明确标注无法统计。

## 与正式验收的关系

本评测集是**技术基线**，用于验证接口稳定性、Schema、定位与事实保护，不能替代编辑部门的正式业务验收集。接入真实模型后，应另行建立覆盖真实业务场景的评测集与人工验收流程。
