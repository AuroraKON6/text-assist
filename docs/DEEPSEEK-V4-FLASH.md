# DeepSeek V4 Flash 适配

## 协议差异（不得同时发送两种思考参数）
| 供应商 | 思考开启 | 思考关闭 |
| --- | --- | --- |
| DeepSeek 官方 OpenAI | `{"thinking":{"type":"enabled"},"reasoning_effort":"high"}` | `{"thinking":{"type":"disabled"}}` |
| 阿里云百炼 DeepSeek 兼容 | `{"enable_thinking":true}` | `{"enable_thinking":false}` |
| 通用 OpenAI-compatible | 不发送非标准参数 | 不发送非标准参数 |

实现见 `app/llm/adapters.py`（`build_request_extras`），保证两种参数互斥。

## 思考模式采样参数
DeepSeek 思考模式下**不发送** temperature/top_p/presence_penalty/frequency_penalty；非思考模式可按 Profile 配置 temperature，默认低随机性。

## 响应解析
- 只读取 `message.content` 作为业务结果。
- `reasoning_content` 不进入日志、响应或 JSON 修复输入。
- `content` 为空 → 明确模型输出错误；`finish_reason=length` → 截断错误，不得当成功。
- `usage` 可记录 Token；日志不记录 reasoning_content。

## 任务思考默认
audit 开启（reasoning_effort=high）；polish/adapt/repair 关闭。不在提示词中要求模型展示思考过程。

## 上下文窗口
`context_window_tokens` 以实际供应商部署为准，不能仅凭模型名称假定；即使支持大上下文也不塞满，超过单次安全预算自动转分段审稿。
