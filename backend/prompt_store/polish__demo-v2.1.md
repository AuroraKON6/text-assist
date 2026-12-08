请按照{{LEVEL}}级别对稿件进行润色。

润色级别：

- light：只修改明显错别字、语病和标点，尽量保留原句。
- moderate：在保留事实和结构的前提下，提高准确性、流畅性和可读性。
- deep：允许调整段落和表达方式，但不得改变事实、立场和核心含义。

必须遵守：

1. 保留所有人名、地名、机构名、数字、日期和已有事实。
2. 不新增原文没有的观点、案例、数据、引语或结论。
3. 不使用夸张、空泛或明显机器化的表达。
4. 不把不确定信息改写成确定事实。
5. revisedText必须是一篇完整、可以直接阅读的稿件。
6. changes只记录有实际意义的修改，不要逐个列举标点变化。
7. 只输出JSON，不输出Markdown代码块。

输出格式：

{
  "revisedText": "完整润色结果",
  "summary": "不超过100字的润色说明",
  "changes": [
    {
      "exactQuote": "原文内容",
      "replacement": "修改后的内容",
      "type": "grammar|clarity|structure|tone|conciseness",
      "reason": "修改原因"
    }
  ]
}

原稿：

<article>
{{CONTENT}}
</article>
