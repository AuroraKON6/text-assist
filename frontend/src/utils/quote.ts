import type { AuditIssue } from "../types";

export interface QuoteSpan {
  start: number;
  end: number;
}

/**
 * Re-locate the nth (1-based) occurrence of `quote` in `content`.
 * Mirrors the backend locator so the UI can verify the original text still
 * matches before applying a suggestion.
 */
export function locateQuote(
  content: string,
  quote: string,
  occurrence = 1
): QuoteSpan | null {
  if (!quote) return null;
  const times = Math.max(1, occurrence);
  let start = content.indexOf(quote);
  let count = 1;
  while (start !== -1) {
    if (count === times) return { start, end: start + quote.length };
    count += 1;
    start = content.indexOf(quote, start + 1);
  }
  return null;
}

export function applyReplacement(
  content: string,
  span: QuoteSpan,
  replacement: string
): string {
  return content.slice(0, span.start) + replacement + content.slice(span.end);
}

/** 应用修改前校验：当前位置的文本必须仍等于 exactQuote */
export function validateSpan(
  content: string,
  start: number | null,
  end: number | null,
  quote: string
): boolean {
  if (start === null || end === null) return false;
  return content.slice(start, end) === quote;
}

/**
 * 应用一个修改后，同步更新其他问题的位置：
 * - 与修改区间重叠的问题标记为失效（start/end 置 null）
 * - 位于修改区间之后的问题按长度差平移
 */
export function shiftAfterEdit(
  issues: AuditIssue[],
  editedStart: number,
  editedEnd: number,
  delta: number,
  appliedId: string
): { issues: AuditIssue[]; invalidatedIds: string[] } {
  const invalidatedIds: string[] = [];
  const next = issues.map((issue) => {
    if (issue.id === appliedId || issue.start === null || issue.end === null) {
      return issue;
    }
    if (issue.start < editedEnd && issue.end > editedStart) {
      invalidatedIds.push(issue.id);
      return { ...issue, start: null, end: null };
    }
    if (issue.start >= editedEnd) {
      return { ...issue, start: issue.start + delta, end: issue.end + delta };
    }
    return issue;
  });
  return { issues: next, invalidatedIds };
}
