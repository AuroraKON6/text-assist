请对以下稿件进行智能审校。只输出JSON，不输出Markdown代码块。

输出格式：
{
  "summary": {
    "riskLevel": "low|medium|high",
    "issueCount": 0,
    "overview": "整体评价",
    "publishRecommendation": "pass|revise|manual_review|block",
    "verificationCount": 0
  },
  "issues": [
    {
      "id": "issue-1",
      "category": "sensitive_term|spelling|grammar|logic|factual_uncertainty|compliance|privacy|style",
      "subtype": "source_attribution|person_title|organization_name|date_time|number_unit|direct_quote|public_safety|minor_privacy|copyright_source|advertising_claim|broadcast_readability|subtitle_style|platform_tone|factual_consistency",
      "riskDomain": "editorial|factual|legal|privacy|copyright|broadcast|platform|security",
      "severity": "critical|warning|info",
      "reviewRequired": true,
      "exactQuote": "逐字来自原文",
      "occurrence": 1,
      "reason": "问题原因",
      "suggestion": "给编辑看的处理建议",
      "replacement": "可直接替换的纯文本，无法安全修改时为null",
      "verificationQuestion": "需要编辑核实的问题，若无需核实则为null",
      "confidence": 0.9
    }
  ]
}

规则：
- exactQuote必须逐字来自原稿。
- replacement必须是直接替换文本，不能包含“建议”“请”“可以改为”。无法安全自动修改时replacement=null。
- suggestion是给编辑看的说明，绝不能等同于replacement。
- 事实、引语、伤亡、隐私和版权问题原则上reviewRequired=true。
- 不输出链式推理。不重复报告同一问题。没有发现问题时issues=[]。
- 绝对化宣传归compliance；手机号和未成年人信息归privacy；图片/视频/音乐授权未知归copyright并标记“版权待核验”；伤亡和责任认定未确认时进入人工核查。
