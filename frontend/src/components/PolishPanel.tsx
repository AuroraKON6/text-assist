import type { PolishLevel, PolishResult } from "../types";
import { LEVEL_LABELS } from "../types";

interface Props {
  result: PolishResult | null;
  loading: boolean;
  error: string;
  level: PolishLevel;
  hasContent: boolean;
  overLimit: boolean;
  original: string;
  onLevelChange: (level: PolishLevel) => void;
  onRun: () => void;
  onCopy: (text: string) => void;
  onReplace: (text: string) => void;
}

export function PolishPanel({
  result,
  loading,
  error,
  level,
  hasContent,
  overLimit,
  original,
  onLevelChange,
  onRun,
  onCopy,
  onReplace
}: Props) {
  return (
    <section className="panel">
      <div className="tabs">
        <span className="tab active">稿件润色</span>
        <span className="hint">保留事实与数据，仅优化表达</span>
      </div>

      <div className="field">
        <label>润色级别</label>
        <select
          className="select"
          value={level}
          onChange={(event) => onLevelChange(event.target.value as PolishLevel)}
        >
          {(Object.keys(LEVEL_LABELS) as PolishLevel[]).map((key) => (
            <option key={key} value={key}>
              {LEVEL_LABELS[key]}
            </option>
          ))}
        </select>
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
              正在润色…
            </>
          ) : (
            "开始润色"
          )}
        </button>
        {!hasContent && <span className="muted">请先在左侧输入稿件</span>}
        {overLimit && <span className="limit-error">稿件超过字数上限，禁止提交</span>}
      </div>

      {error && <div className="banner error">{error}</div>}

      {loading && <div className="banner notice">正在调用模型润色，请稍候…</div>}

      {!result && !loading && !error && (
        <div className="empty">暂无润色结果。输入稿件后点击“开始润色”。</div>
      )}

      {result && (
        <div className="result-scroll">
          {result.summary && (
            <div className="banner notice">{result.summary}</div>
          )}
          <div className="compare">
            <div className="col">
              <h4>原文</h4>
              {original}
            </div>
            <div className="col">
              <h4>润色结果</h4>
              {result.revisedText}
            </div>
          </div>

          {result.changes.length > 0 && (
            <>
              <h4 className="muted">主要修改（{result.changes.length}）</h4>
              {result.changes.map((change, index) => (
                <div key={index} className="issue info">
                  <div className="quote">
                    “{change.exactQuote}” → “{change.replacement}”
                  </div>
                  <div className="reason">{change.reason}</div>
                </div>
              ))}
            </>
          )}

          <div className="actions" style={{ display: "flex", gap: 8 }}>
            <button
              type="button"
              className="button"
              onClick={() => onCopy(result.revisedText)}
            >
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
