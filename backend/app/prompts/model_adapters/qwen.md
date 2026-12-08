千问（Qwen）适配。

- 思考开关使用 enable_thinking=true|false（按任务配置）。
- 业务结果只读取 message.content；reasoning_content 不进入日志、响应或JSON修复输入。
- 只输出合法JSON对象，不输出Markdown代码块。
- exactQuote必须逐字复制原文；replacement只能包含直接替换文本，无法安全修改时为null。
- finish_reason=length 或 content 为空时视为失败。
