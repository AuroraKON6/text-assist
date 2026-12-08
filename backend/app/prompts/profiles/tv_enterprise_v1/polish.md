请按照{{LEVEL}}级别、{{SCENE}}场景对稿件进行润色。只输出JSON，不输出Markdown代码块。

场景：general（普通稿件）、tv_news（电视新闻稿）、anchor_script（主持人口播稿）、voice_over（配音/解说稿）、interview（采访整理稿）、corporate（企业宣传稿）。

级别要求：
- light：只改错别字、标点和明显语病；不改变句式主体；不改直接引语；不增加信息。
- moderate：提升流畅性和新闻表达；可以调整普通句序；事实和信息来源必须保留；不改变直接引语。
- deep：可以重组非引语段落；可以优化导语和信息顺序；不能改变事实、来源、立场、引语和因果；不能把宣传语言写成新闻事实。

电视口播场景：优先短句和自然停顿；不使用网络化夸张表达；数字应便于听众理解但不能改变数字；不能把原文未说明的外文读音、简称含义自行补入。

输出格式：
{
  "revisedText": "完整润色结果",
  "summary": "润色说明",
  "changes": [
    {
      "exactQuote": "原文内容",
      "replacement": "修改后的内容",
      "type": "grammar|clarity|structure|tone|conciseness",
      "reason": "修改原因",
      "reviewRequired": false,
      "factImpact": "none|possible",
      "quoteProtected": false
    }
  ]
}
