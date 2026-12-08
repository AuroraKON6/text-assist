import { useCallback, useRef, useState } from "react";
import { api } from "./api";
import { AdaptPanel } from "./components/AdaptPanel";
import { AuditPanel } from "./components/AuditPanel";
import { EditorPane } from "./components/EditorPane";
import { FeatureCards } from "./components/FeatureCards";
import { PolishPanel } from "./components/PolishPanel";
import type {
  AdaptResult,
  AuditIssue,
  AuditJob,
  AuditResult,
  Platform,
  PolishLevel,
  PolishResult
} from "./types";
import {
  applyReplacement,
  shiftAfterEdit,
  validateSpan
} from "./utils/quote";

export type Tab = "audit" | "polish" | "adapt";

const SAMPLE = `本公司今日发布新款智能水杯，该产品是史上最强的保温产品。
发布会现场气氛热烈！！与会嘉宾纷纷表示期待。
据相关负责人介绍，该产品保温时长可达12小时，售价199元，将于下月正式开售。`;

// 与后端 MAX_CONTENT_CHARS 默认值一致；前端限制不替代后端校验
export const MAX_CONTENT_CHARS = 20000;
// 与后端 AUDIT_SINGLE_REQUEST_MAX_TOKENS 一致的保守单次预算（Token）
const SINGLE_BUDGET_TOKENS = 100000;

function estimateTokens(text: string): number {
  return Math.ceil(text.length * 1.5);
}

export default function App() {
  const [tab, setTab] = useState<Tab>("audit");
  const [content, setContent] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [auditResult, setAuditResult] = useState<AuditResult | null>(null);
  const [polishResult, setPolishResult] = useState<PolishResult | null>(null);
  const [adaptResult, setAdaptResult] = useState<AdaptResult | null>(null);
  const [ignored, setIgnored] = useState<Set<string>>(new Set());
  const [invalidated, setInvalidated] = useState<Set<string>>(new Set());
  const [selectedId, setSelectedId] = useState("");
  const [level, setLevel] = useState<PolishLevel>("moderate");
  const [platform, setPlatform] = useState<Platform>("wechat");
  const [requirements, setRequirements] = useState("");
  const [importing, setImporting] = useState(false);
  const [pendingImport, setPendingImport] = useState<string | null>(null);
  const [job, setJob] = useState<AuditJob | null>(null);
  const overLimit = content.length > MAX_CONTENT_CHARS;

  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const noticeTimer = useRef<number | undefined>(undefined);
  const busyRef = useRef(false);
  const pollTimer = useRef<number | undefined>(undefined);

  const flash = useCallback((message: string, isError = false) => {
    if (isError) {
      setError(message);
      setNotice("");
    } else {
      setNotice(message);
      setError("");
    }
    window.clearTimeout(noticeTimer.current);
    noticeTimer.current = window.setTimeout(() => {
      setError("");
      setNotice("");
    }, 4000);
  }, []);

  const selectTab = (next: Tab) => {
    setTab(next);
    setError("");
    setNotice("");
  };

  const runWith = async (task: () => Promise<void>) => {
    if (busyRef.current) return; // 防止重复点击导致重复请求
    if (content.length > MAX_CONTENT_CHARS) {
      flash("稿件已超过字数上限，请精简后再提交。", true);
      return;
    }
    busyRef.current = true;
    setLoading(true);
    setError("");
    setNotice("");
    try {
      await task();
    } catch (err) {
      flash(err instanceof Error ? err.message : "请求失败，请稍后重试", true);
    } finally {
      busyRef.current = false;
      setLoading(false);
    }
  };

  const stopPolling = useCallback(() => {
    window.clearTimeout(pollTimer.current);
  }, []);

  const pollJob = useCallback(
    (jobId: string) => {
      stopPolling();
      const tick = async () => {
        try {
          const view = await api.getAuditJob(jobId);
          setJob(view);
          if (
            view.status === "completed" ||
            view.status === "partial_failed"
          ) {
            if (view.result) {
              setAuditResult(view.result);
              setIgnored(new Set());
              setInvalidated(new Set());
              setSelectedId("");
            }
            setLoading(false);
            return;
          }
          if (view.status === "failed" || view.status === "cancelled") {
            setLoading(false);
            flash(
              view.status === "failed" ? "审稿任务失败，请稍后重试。" : "任务已取消。",
              view.status === "failed"
            );
            return;
          }
          pollTimer.current = window.setTimeout(tick, 800);
        } catch (err) {
          setLoading(false);
          flash(err instanceof Error ? err.message : "查询任务失败", true);
        }
      };
      pollTimer.current = window.setTimeout(tick, 300);
    },
    [flash, stopPolling]
  );

  const runAudit = () =>
    runWith(async () => {
      setJob(null);
      if (estimateTokens(content) > SINGLE_BUDGET_TOKENS) {
        const created = await api.createAuditJob(content);
        setJob(created);
        flash(`长文审稿已创建任务，分段处理中（0/${created.totalChunks}）。`);
        pollJob(created.jobId);
        return;
      }
      const result = await api.audit(content);
      setAuditResult(result);
      setIgnored(new Set());
      setInvalidated(new Set());
      setSelectedId("");
    });

  const runPolish = () =>
    runWith(async () => {
      if (estimateTokens(content) > SINGLE_BUDGET_TOKENS) {
        flash("当前稿件过长，请选择部分内容进行润色或风格适配。", true);
        return;
      }
      const result = await api.polish(content, level);
      setPolishResult(result);
    });

  const runAdapt = () =>
    runWith(async () => {
      if (estimateTokens(content) > SINGLE_BUDGET_TOKENS) {
        flash("当前稿件过长，请选择部分内容进行润色或风格适配。", true);
        return;
      }
      const result = await api.adapt(content, platform, requirements);
      setAdaptResult(result);
    });

  const handleImportFile = async (file: File) => {
    setImporting(true);
    try {
      const extracted = await api.extractFile(file);
      if (content.trim().length > 0) {
        setPendingImport(extracted.content);
      } else {
        setContent(extracted.content);
        flash(
          `已导入 ${extracted.filename}：${extracted.charCount} 字，约 ${extracted.estimatedTokens} Token（估算）。`
        );
      }
    } catch (err) {
      flash(err instanceof Error ? err.message : "文件解析失败", true);
    } finally {
      setImporting(false);
    }
  };

  const applyImport = (mode: "replace" | "append") => {
    if (pendingImport === null) return;
    setContent(mode === "replace" ? pendingImport : content + "\n" + pendingImport);
    setPendingImport(null);
    flash(mode === "replace" ? "已替换当前稿件。" : "已追加到当前稿件。");
  };

  const revealIssue = (issue: AuditIssue) => {
    if (issue.start === null || issue.end === null) return;
    setSelectedId(issue.id);
    const textarea = textareaRef.current;
    if (!textarea) return;
    textarea.focus();
    textarea.setSelectionRange(issue.start, issue.end);
    const lineHeight = 25;
    const line = content.slice(0, issue.start).split("\n").length - 1;
    textarea.scrollTop = Math.max(0, line * lineHeight - textarea.clientHeight / 2);
  };

  const applyFix = (issue: AuditIssue) => {
    // suggestion 只是说明，绝不能写入稿件；只有 replacement !== null 才能应用
    if (issue.replacement === null) return;
    if (!validateSpan(content, issue.start, issue.end, issue.exactQuote)) {
      flash("稿件已变化，请重新审稿。", true);
      return;
    }
    const start = issue.start as number;
    const end = issue.end as number;
    const delta = issue.replacement.length - (end - start);
    setContent(applyReplacement(content, { start, end }, issue.replacement));

    if (auditResult) {
      const { issues, invalidatedIds } = shiftAfterEdit(
        auditResult.issues,
        start,
        end,
        delta,
        issue.id
      );
      setAuditResult({ ...auditResult, issues });
      if (invalidatedIds.length > 0) {
        setInvalidated((prev) => {
          const next = new Set(prev);
          invalidatedIds.forEach((id) => next.add(id));
          return next;
        });
      }
    }
    setIgnored((prev) => new Set(prev).add(issue.id));
    flash("已应用修改。");
  };

  const ignoreIssue = (issue: AuditIssue) => {
    setIgnored((prev) => new Set(prev).add(issue.id));
  };

  const copyText = async (text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      flash("已复制到剪贴板。");
    } catch {
      flash("复制失败，请手动选择文本复制。", true);
    }
  };

  const replaceContent = (text: string) => {
    if (!window.confirm("确定要用生成结果替换编辑区原文吗？原稿将被覆盖。")) {
      return;
    }
    setContent(text);
    setAuditResult(null);
    flash("已替换编辑区内容。");
  };

  const panel =
    tab === "audit" ? (
      <AuditPanel
        result={auditResult}
        loading={loading}
        error={error}
        ignored={ignored}
        invalidated={invalidated}
        selectedId={selectedId}
        hasContent={content.trim().length > 0}
        overLimit={overLimit}
        onRun={runAudit}
        onLocate={revealIssue}
        onApply={applyFix}
        onIgnore={ignoreIssue}
      />
    ) : tab === "polish" ? (
      <PolishPanel
        result={polishResult}
        loading={loading}
        error={error}
        level={level}
        hasContent={content.trim().length > 0}
        overLimit={overLimit}
        original={content}
        onLevelChange={setLevel}
        onRun={runPolish}
        onCopy={copyText}
        onReplace={replaceContent}
      />
    ) : (
      <AdaptPanel
        result={adaptResult}
        loading={loading}
        error={error}
        platform={platform}
        requirements={requirements}
        hasContent={content.trim().length > 0}
        overLimit={overLimit}
        onPlatformChange={setPlatform}
        onRequirementsChange={setRequirements}
        onRun={runAdapt}
        onCopy={copyText}
        onReplace={replaceContent}
      />
    );

  return (
    <div className="app">
      <header className="hero">
        <h1>文本</h1>
        <p>智能文本处理与纠错工具</p>
      </header>

      <FeatureCards active={tab} onSelect={selectTab} />

      {notice && <div className="banner notice">{notice}</div>}

      {pendingImport !== null && (
        <div className="banner notice">
          导入的文档已解析。当前编辑区已有内容，请选择：
          <button type="button" className="button small" onClick={() => applyImport("replace")}>
            替换当前稿件
          </button>{" "}
          <button type="button" className="button small" onClick={() => applyImport("append")}>
            追加到当前稿件
          </button>{" "}
          <button type="button" className="button small" onClick={() => setPendingImport(null)}>
            取消
          </button>
        </div>
      )}

      {job && (job.status === "queued" || job.status === "running") && (
        <div className="banner notice">
          长文审稿进行中：已完成 {job.completedChunks}/{job.totalChunks} 个分段
          （进度 {Math.round(job.progress * 100)}%）。
          <button
            type="button"
            className="button small"
            onClick={() => {
              stopPolling();
              api.cancelAuditJob(job.jobId);
              setJob(null);
              setLoading(false);
              flash("已取消审稿任务。");
            }}
          >
            取消
          </button>
        </div>
      )}

      <div className="workspace">
        <EditorPane
          ref={textareaRef}
          content={content}
          onChange={setContent}
          maxChars={MAX_CONTENT_CHARS}
          importing={importing}
          onFile={handleImportFile}
        />
        {panel}
      </div>

      <div className="toolbar" style={{ marginTop: 12 }}>
        <button
          type="button"
          className="button small"
          onClick={() => setContent(SAMPLE)}
        >
          载入示例稿件
        </button>
        <span className="muted">
          模型输出仅作为编辑建议，发布前请进行人工复核。
        </span>
      </div>
    </div>
  );
}
