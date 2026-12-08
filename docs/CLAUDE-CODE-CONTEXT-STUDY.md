# Claude Code 上下文压缩机制研究（只读源码分析）

源码路径：`E:\claude-code-rev-main\claude-code-rev-main\src`（只读，未修改）。
核心目录：`src/services/compact/`、`src/query/tokenBudget.ts`、`src/services/tokenEstimation.ts`。

说明：以下区分【观察】（源码直接可见）、【推断】（由结构合理推断）、【本项目设计】（独立实现）。

## 1. 何时触发压缩
【观察】`autoCompact.ts`：`shouldAutoCompact()` 用 `tokenCountWithEstimation(messages)` 与 `getAutoCompactThreshold(model)` 比较；超过阈值才压缩。另有 `reactiveCompact.ts` 作为 API 返回 prompt-too-long 后的被动兜底。

## 2. 判断依据：Token 数（非字符数）
【观察】以 token 计数（`tokenCountWithEstimation` / `estimateMessageTokens`），不是字符数。阈值为「有效窗口 - 缓冲」，即基于剩余窗口比例而非模型极限。

## 3. 是否预留安全空间
【观察】是。`getEffectiveContextWindowSize = contextWindow - min(maxOutput, 20000)`（为摘要输出预留）；`getAutoCompactThreshold = effectiveWindow - 13000`（AUTOCOMPACT_BUFFER）；warning/error 再减 20000；blocking limit = effectiveWindow - 3000。即在达到模型极限前多层预留。

## 4. 被压缩的历史内容
【观察】`compact.ts` 将全部历史消息交给模型生成 9 节结构化摘要（Primary Request、Key Concepts、Files & Code、Errors & Fixes、Problem Solving、All User Messages、Pending Tasks、Current Work、Next Step）。`microCompact.ts` 则直接把旧 `tool_result` 内容替换为 `[Old tool result content cleared]`（不清算摘要，只清 bulky 瞬态内容）。

## 5. 保留的近期原始上下文
【观察】`sessionMemoryCompact.ts` 保留近期消息（minTokens 10k / maxTokens 40k 硬上限）；`compact.ts` 用 `messagesToKeep`（suffix-preserving）保留尾部原始消息；`POST_COMPACT_MAX_FILES_TO_RESTORE=5`、每文件 5k token，压缩后重新注入最近读取的文件。

## 6. 压缩结果形态
【观察】是「结构化文本摘要」（9 节），但 `<analysis>` 草稿块在 `formatCompactSummary()` 中被剥离，只有 `<summary>` 进入上下文。另有 session memory / 文件附件等结构化状态随附。

## 7. 如何保存关键状态
【观察】9 节中明确保存：当前目标(1)、已完成工作(3/5)、关键决策(3)、修改过的文件(3)、待办(7)、错误与阻塞(4)、用户最新要求(6/9)。Next Step 要求 verbatim 引用最近对话以防漂移。

## 8. 多层/递归压缩
【观察】存在多层：microCompact（清瞬态）→ sessionMemoryCompact（保留近期）→ compactConversation（全量摘要）→ reactiveCompact（被动兜底）。re-compaction 时把上一轮摘要作为普通消息再次总结（有漂移风险，用 verbatim Next Step 与文件重注入缓解）。

## 9. 压缩后如何恢复连续性
【观察】摘要 + messagesToKeep + 重注入文件附件 + `runPostCompactCleanup` 重置状态；boundary marker 记录 relink 元数据，使保留消息的 parentUuid 链可重建。

## 10. 是否保留指向原始内容的引用
【观察】是。Files 节列出文件名；boundary 用 anchorUuid 指向保留段；session memory 记录 lastSummarizedMessageId。

## 11. 如何防止摘要叠加漂移
【观察/推断】verbatim Next Step 引用、重注入原始文件、保留近期原始消息，都是为了对抗多轮摘要漂移。【推断】没有「从台账重建」机制，仍依赖上一摘要，是其局限。

## 12. 压缩失败如何降级
【观察】circuit breaker：连续 3 次失败后本会话不再尝试；compact 请求自身 prompt-too-long 时截断最旧消息重试；最终失败返回 wasCompacted=false 不阻塞主流程。

## 13. 适合迁移到稿件编辑的机制
【本项目设计】Token 预算多层预留、软/硬阈值提前压缩、保留近期原始上下文、bulky 瞬态内容可清理但硬事实不清理、boundary/ID 回溯、失败 circuit breaker、不可变快照。

## 14. 只适合编程代理、不适合新闻稿的机制
【推断】以「文件+代码片段」为核心的 Files 节、tool_result 清理、plan 文件恢复等面向代码会话；新闻稿需要的是实体/事实/引语台账与风格胶囊，不能直接套用代码摘要模板。重新摘要式递归压缩对事实漂移敏感，新闻稿应改为「从台账重建」。

## 15. 对应源码与调用关系
- `autoCompact.ts`：`getEffectiveContextWindowSize`/`getAutoCompactThreshold`/`shouldAutoCompact`/`autoCompactIfNeeded`（阈值+断路器）。
- `compact.ts`：`compactConversation`（全量摘要+保留+重注入）。
- `prompt.ts`：`getCompactPrompt`（9 节模板+analysis 剥离）。
- `microCompact.ts`：`estimateMessageTokens`+清 tool_result。
- `sessionMemoryCompact.ts`：`trySessionMemoryCompaction`（保留近期 min10k/max40k）。
- `reactiveCompact.ts`：prompt-too-long 被动兜底。
- 调用链：query loop → autoCompactIfNeeded → (trySessionMemoryCompaction | compactConversation) → runPostCompactCleanup。
