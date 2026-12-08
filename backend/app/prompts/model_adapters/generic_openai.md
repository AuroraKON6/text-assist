通用 OpenAI-compatible 适配。

- 不发送任何供应商专用思考参数（除非能力配置明确声明）。
- 业务结果只读取 message.content。
- 只输出合法JSON对象，不输出Markdown代码块与JSON前后说明。
- exactQuote必须逐字复制原文；replacement只能包含直接替换文本，无法安全修改时为null。
- finish_reason=length 或 content 为空时视为失败，不得当作成功结果。
