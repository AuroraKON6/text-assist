# API 文档（0.1.0-rc.1）

Base URL（开发）：`http://127.0.0.1:8000`。所有模型调用仅发生在后端；API Key、系统提示词、内部规则不下发到浏览器。

## 通用约定

- 请求体：`application/json; charset=utf-8`。
- 每个请求都会分配 `requestId`。客户端可通过请求头 `X-Request-ID` 传入合法值（仅允许字母、数字、`-`、`_`，长度 ≤64）；非法值会被忽略并重新生成。响应头返回 `X-Request-ID`。
- 错误响应统一包含 `requestId`：

```json
{ "detail": "安全的用户提示", "requestId": "..." }
```

- 错误响应不包含堆栈、Key、URL、稿件或模型原始响应。
- `attachments` 与 `mediaType` 为图片/视频预留字段，当前不接收真实文件上传。

## GET /api/health

返回服务状态。不包含 Key、Base URL、提示词、Prompt 版本或内部规则。

```json
{ "status": "ok", "version": "0.1.0-rc.1", "provider": "openai_compatible", "mock": false }
```

## POST /api/ai/audit

智能审稿。先执行本地确定性规则，再调用模型，最后合并去重并计算原文位置。

请求：

```json
{ "content": "稿件正文", "contentType": "article", "mediaType": null, "attachments": [] }
```

响应：

```json
{
  "summary": { "riskLevel": "low|medium|high", "issueCount": 0, "overview": "整体评价" },
  "issues": [
    {
      "id": "issue-1",
      "category": "sensitive_term|spelling|grammar|logic|factual_uncertainty|compliance|privacy|style",
      "severity": "critical|warning|info",
      "exactQuote": "原文连续文本",
      "occurrence": 1,
      "start": 0, "end": 4,
      "reason": "原因", "suggestion": "给编辑看的说明",
      "replacement": "可直接写回稿件的替换文本；null=需人工处理；空字符串=删除",
      "confidence": 0.9, "source": "rule|model"
    }
  ]
}
```

位置由后端根据 `exactQuote` 与 `occurrence` 计算；无法定位时 `start`/`end` 为 `null`，不伪造。

## POST /api/ai/polish

请求：`{ "content": "稿件正文", "level": "light|moderate|deep" }`
响应：`{ "revisedText": "完整润色结果", "summary": "说明", "changes": [ { "exactQuote", "replacement", "type", "reason" } ] }`

## POST /api/ai/adapt

请求：`{ "content": "稿件正文", "platform": "douyin|wechat|web|app", "requirements": "" }`
响应：`{ "platform", "title", "revisedText", "styleSummary", "changes": [ { "type", "reason" } ] }`

## 状态码

| 状态码 | 含义 |
| --- | --- |
| 200 | 成功 |
| 400 | 稿件为空或超长（超过 `MAX_CONTENT_CHARS`） |
| 422 | 请求参数校验失败（非法 level / platform 等） |
| 502 | 模型输出格式异常或模型服务不可用 |
| 503 | 服务繁忙：模型并发排队超时，返回“当前使用人数较多，请稍后重试。” |
| 500 | 服务器内部错误（安全的用户提示，不含堆栈） |
