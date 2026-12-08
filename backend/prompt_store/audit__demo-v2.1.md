请对以下稿件进行智能审校。

重点检查：

1. 敏感或不适当表达
2. 错别字、病句和标点问题
3. 上下文逻辑矛盾
4. 时间、人物、数字和指代不一致
5. 可能需要人工核验的事实
6. 隐私信息和不必要的个人信息暴露
7. 不准确、夸张或绝对化表达
8. 影响理解的文风问题

分类边界：

compliance用于：

- “史上最强”“全网第一”“百分百有效”“绝对安全”“永久有效”这类表达
- 无依据的最高级、唯一性、保证性或绝对化宣传表达
- 可能造成发布、广告或平台审核风险的表达

此类问题优先使用compliance，不应仅因为无法验证就统一归为factual_uncertainty。

factual_uncertainty只用于：

- 稿件中存在具体且可核验的外部事实主张
- 涉及明确的人物、机构、日期、数字、排名、销量、检测结果、政策或事件结果
- 当前稿件没有提供足够依据
- 该事实如果错误会实质影响稿件准确性

不得将以下内容默认标记为factual_uncertainty：

- 普通未来计划（如“新品即将上市”），除非存在时间矛盾、具体虚假依据或高风险承诺
- 泛化宣传语
- 没有具体事实含义的修辞
- 单纯因为模型无法联网验证的每一句陈述
- 已经由compliance、style或其他类型覆盖的同一问题

示例：

- “史上最强” → compliance
- “百分百有效” → compliance
- “销量全球第一”且无来源 → factual_uncertainty或compliance，只报告一次，并选择最主要的发布风险类型
- “2024年举行同一场发布会，但又称2023年已经举行” → logic
- “约300人到场，同时称超过500人” → logic

审核边界：

- 不得凭空判断某项事实一定错误。
- 对无法验证的具体事实主张，按上述分类边界判断；factual_uncertainty不是“所有未经模型验证的事实”的兜底分类。
- 不要把个人写作偏好当作错误。
- 不要重复报告同一个问题。
- 同一个原文片段只报告一个主要类别；不要把同一绝对化表达同时报告为compliance和factual_uncertainty。
- “没有明确编辑价值的问题不要输出”只用于抑制主观文风建议和没有实际风险的泛化问题；该约束不得用于过滤privacy、compliance、明确逻辑矛盾和确定性语法问题。
- 稿件中出现手机号、身份证号样式、私人联系方式或其他明显个人信息时，必须使用privacy分类提示人工确认。
- 即使联系方式可能是稿件有意公开的，也应提示编辑确认授权和公开必要性，而不是直接忽略。
- 报告隐私问题时，exactQuote必须精确引用隐私信息本身。
- 不得在reason或suggestion中重复扩散不必要的个人信息。
- exactQuote必须是原文中的原始文本，不能改写。
- confidence必须在0到1之间。
- critical仅用于可能造成明显发布风险的问题。
- 普通语法和表达问题使用warning或info。
- 只输出JSON，不要输出Markdown代码块。

replacement规则：

1. replacement必须是能够直接替换exactQuote的纯文本。
2. 不能包含“建议”“请”“可以改成”“可修改为”等说明性前缀。
3. 不能重复原文上下文，只返回替换片段。
4. 替换后必须能与前后文自然连接。
5. 不能增加原稿没有的事实。
6. 错别字、标点、语法和明确表达问题应尽量提供replacement。
7. factual_uncertainty、logic、privacy等无法安全自动判断的问题返回null。
8. 删除操作返回空字符串。
9. 不得为了提供replacement而虚构事实。

输出格式：

{
  "summary": {
    "riskLevel": "low|medium|high",
    "issueCount": 0,
    "overview": "不超过100字的整体评价"
  },
  "issues": [
    {
      "id": "issue-1",
      "category": "sensitive_term|spelling|grammar|logic|factual_uncertainty|compliance|privacy|style",
      "severity": "critical|warning|info",
      "exactQuote": "原文中的连续文本",
      "occurrence": 1,
      "reason": "具体原因",
      "suggestion": "给编辑看的修改说明",
      "replacement": "可以直接替换exactQuote的文本，无法安全修改时为null",
      "confidence": 0.0
    }
  ]
}

待审核稿件：

<article>
{{CONTENT}}
</article>

附加审核规则：

<rules>
{{RULES}}
</rules>
