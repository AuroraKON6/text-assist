import { forwardRef, useRef } from "react";

interface Props {
  content: string;
  onChange: (value: string) => void;
  disabled?: boolean;
  maxChars: number;
  importing?: boolean;
  onFile?: (file: File) => void;
}

export const EditorPane = forwardRef<HTMLTextAreaElement, Props>(
  function EditorPane(
    { content, onChange, disabled, maxChars, importing, onFile },
    ref
  ) {
    const fileRef = useRef<HTMLInputElement>(null);
    const overLimit = content.length > maxChars;
    const nearLimit = !overLimit && content.length > maxChars * 0.9;
    return (
      <section className="panel">
        <h2>稿件编辑区</h2>
        <textarea
          ref={ref}
          className="editor-area"
          placeholder="请输入或粘贴稿件正文，或导入本地文档……"
          value={content}
          disabled={disabled}
          onChange={(event) => onChange(event.target.value)}
        />
        <div className="toolbar">
          <span className={overLimit ? "limit-error" : nearLimit ? "limit-warn" : "muted"}>
            字数：{content.length} / {maxChars}
            {overLimit ? "（已超过上限，禁止提交）" : nearLimit ? "（接近上限）" : ""}
          </span>
          <input
            ref={fileRef}
            type="file"
            accept=".docx,.txt,.md"
            style={{ display: "none" }}
            onChange={(event) => {
              const file = event.target.files?.[0];
              if (file && onFile) onFile(file);
              event.target.value = "";
            }}
          />
          <button
            type="button"
            className="button small"
            disabled={disabled || importing}
            onClick={() => fileRef.current?.click()}
          >
            {importing ? "解析中…" : "导入本地文档"}
          </button>
          <button
            type="button"
            className="button small"
            onClick={() => onChange("")}
            disabled={!content || disabled}
          >
            清空
          </button>
        </div>
        <span className="muted">图片/视频审核将在后续支持。</span>
      </section>
    );
  }
);
