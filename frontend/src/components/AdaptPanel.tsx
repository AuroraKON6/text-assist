import type { AdaptResult, Platform } from "../types";
import { PLATFORM_LABELS } from "../types";

interface Props {
  result: AdaptResult | null;
  loading: boolean;
  error: string;
  platform: Platform;
  requirements: string;
  hasContent: boolean;
  overLimit: boolean;
  onPlatformChange: (platform: Platform) => void;
  onRequirementsChange: (value: string) => void;
  onRun: () => void;
  onCopy: (text: string) => void;
  onReplace: (text: string) => void;
}

export function AdaptPanel({
  result,
  loading,
  error,
  platform,
  requirements,
  hasContent,
  overLimit,
  onPlatformChange,
  onRequirementsChange,
  onRun,
  onCopy,
  onReplace
}: Props) {
  const copyAll = () => {
    if (!result) return;
    onCopy(`${result.title}\n\n${result.revisedText}`);
  };

  return (
    <section className="panel">
      <div className="tabs">
        <span className="tab active">风格适配</span>
        <span className="hint">按发布平台一键改写</span>
      </div>

      <div className="field">
        <label>目标平台</label>
        <div className="platform-grid">
          {(Object.keys(PLATFORM_LABELS) as Platform[]).map((key) => (
            <div
              key={key}
              className={`chip${platform === key ? " active" : ""}`}
              onClick={() => onPlatformChange(key)}
            >
              {PLATFORM_LABELS[key]}
            </div>
          ))}
        </div>
      </div>

      <div className="field">
        <label>附加要求（可选）</label>
        <input
          className="input"
          placeholder="例如：语气更活泼、突出活动时间"
          value={requirements}
          onChange={(event) => onRequirementsChange(event.target.value)}
        />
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
              正在生成…
            </>
          ) : (
            "生成适配结果"
          )}
        </button>
        {!hasContent && <span className="muted">请先在左侧输入稿件</span>}
        {overLimit && <span className="limit-error">稿件超过字数上限，禁止提交</span>}
      </div>

      {error && <div className="banner error">{error}</div>}

      {loading && <div className="banner notice">正在调用模型生成适配结果，请稍候…</div>}

      {!result && !loading && !error && (
        <div className="empty">暂无适配结果。选择平台后点击“生成适配结果”。</div>
      )}

      {result && (
        <div className="result-scroll">
          {result.styleSummary && (
            <div className="banner notice">{result.styleSummary}</div>
          )}
          <div className="adapt-title">{result.title}</div>
          <div className="pre">{result.revisedText}</div>

          {result.changes.length > 0 && (
            <>
              <h4 className="muted" style={{ marginTop: 12 }}>
                调整说明（{result.changes.length}）
              </h4>
              {result.changes.map((change, index) => (
                <div key={index} className="issue info">
                  <div className="meta">
                    <span className="badge neutral">{change.type}</span>
                  </div>
                  <div className="reason">{change.reason}</div>
                </div>
              ))}
            </>
          )}

          <div className="actions" style={{ display: "flex", gap: 8 }}>
            <button type="button" className="button" onClick={copyAll}>
              复制结果
            </button>
            <button
              type="button"
              className="button primary"
              onClick={() => onReplace(result.revisedText)}
            >
              替换原文
            </button>
            <button type="button" className="button" onClick={onRun}>
              重新生成
            </button>
          </div>
        </div>
      )}
    </section>
  );
}
