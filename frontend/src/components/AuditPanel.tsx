import type { AuditIssue, AuditResult } from "../types";
import { CATEGORY_LABELS, RISK_LABELS, SEVERITY_LABELS } from "../types";

interface Props {
  result: AuditResult | null;
  loading: boolean;
  error: string;
  ignored: Set<string>;
  invalidated: Set<string>;
  selectedId: string;
  hasContent: boolean;
  overLimit: boolean;
  onRun: () => void;
  onLocate: (issue: AuditIssue) => void;
  onApply: (issue: AuditIssue) => void;
  onIgnore: (issue: AuditIssue) => void;
}

export function AuditPanel({
  result,
  loading,
  error,
  ignored,
  invalidated,
  selectedId,
  hasContent,
  overLimit,
  onRun,
  onLocate,
  onApply,
  onIgnore
}: Props) {
  return (
    <section className="panel">
      <div className="tabs">
        <span className="tab active">智能审稿</span>
        <span className="hint">先执行本地规则，再调用模型审校</span>
      </div>
      <div className="toolbar" style={{ marginTop: 0, marginBottom: 12 }}>
        <button
          type="button"
          className="button primary"
          onClick={onRun}
          disabled={loading || !hasContent || overLimit}
        >
          {loading ? (
            <>
              <span className="spinner" />
              正在审稿…
            </>
          ) : (
            "开始审稿"
          )}
        </button>
        {!hasContent && <span className="muted">请先在左侧输入稿件</span>}
        {overLimit && <span className="limit-error">稿件超过字数上限，禁止提交</span>}
      </div>

      {error && <div className="banner error">{error}</div>}

      {loading && <div className="banner notice">正在调用模型审校，请稍候…</div>}

      {!result && !loading && !error && (
        <div className="empty">暂无审稿结果。输入稿件后点击“开始审稿”。</div>
      )}

      {result && (
        <div className="result-scroll">
          <div className="summary">
            <span
              className={`badge ${result.summary.riskLevel === "high" ? "critical" : result.summary.riskLevel === "medium" ? "warning" : "info"}`}
            >
              {RISK_LABELS[result.summary.riskLevel]}
            </span>
            <span className="count">{result.summary.issueCount}</span>
            <span className="muted">个问题</span>
            <span className="overview">{result.summary.overview}</span>
          </div>

          {result.issues.length === 0 && (
            <div className="empty">未发现问题。</div>
          )}

          {result.issues.map((issue) => {
            const isIgnored = ignored.has(issue.id);
            const isInvalidated = invalidated.has(issue.id);
            const located = issue.start !== null && issue.end !== null;
            const canApply =
              issue.replacement !== null && located && !isIgnored && !isInvalidated;
            return (
              <div
                key={issue.id}
                className={`issue ${issue.severity}${selectedId === issue.id ? " selected" : ""}`}
                style={isIgnored ? { opacity: 0.45 } : undefined}
                onClick={() => located && onLocate(issue)}
              >
                <div className="meta">
                  <span className={`badge ${issue.severity}`}>
                    {SEVERITY_LABELS[issue.severity]}
                  </span>
                  <span className="badge neutral">
                    {CATEGORY_LABELS[issue.category]}
                  </span>
                  <span className="badge neutral">
                    {issue.source === "rule" ? "本地规则" : "模型"}
                  </span>
                  {located ? (
                    <span className="muted">
                      位置 {issue.start}–{issue.end}
                    </span>
                  ) : (
                    <span className="muted">
                      {isInvalidated ? "已失效，请重新审稿" : "无法在原文中定位"}
                    </span>
                  )}
                  {isIgnored && <span className="muted">已忽略</span>}
                </div>
                <div className="quote">“{issue.exactQuote}”</div>
                <div className="reason">
                  <span className="label">原因：</span>
                  {issue.reason}
                </div>
                <div className="suggestion">
                  <span className="label">建议：</span>
                  {issue.suggestion}
                </div>
                <div className="suggestion">
                  <span className="label">处理：</span>
                  {issue.replacement === null
                    ? "该问题需要人工核查"
                    : issue.replacement === ""
                      ? "删除该片段"
                      : `替换为：${issue.replacement}`}
                </div>
                <div className="actions">
                  <button
                    type="button"
                    className="button small"
                    disabled={!located || isIgnored || isInvalidated}
                    onClick={(event) => {
                      event.stopPropagation();
                      onLocate(issue);
                    }}
                  >
                    定位原文
                  </button>
                  {issue.replacement !== null ? (
                    <button
                      type="button"
                      className="button small primary"
                      disabled={!canApply}
                      onClick={(event) => {
                        event.stopPropagation();
                        onApply(issue);
                      }}
                    >
                      应用修改
                    </button>
                  ) : (
                    <span className="muted">需人工处理</span>
                  )}
                  <button
                    type="button"
                    className="button small"
                    disabled={isIgnored}
                    onClick={(event) => {
                      event.stopPropagation();
                      onIgnore(issue);
                    }}
                  >
                    忽略
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}
