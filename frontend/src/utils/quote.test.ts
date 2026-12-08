import { describe, expect, it } from "vitest";
import type { AuditIssue } from "../types";
import {
  applyReplacement,
  locateQuote,
  shiftAfterEdit,
  validateSpan
} from "./quote";

describe("locateQuote", () => {
  it("locates a simple quote", () => {
    const content = "今天天气很好，我们出去走走。";
    const span = locateQuote(content, "出去走走");
    expect(span).not.toBeNull();
    expect(content.slice(span!.start, span!.end)).toBe("出去走走");
  });

  it("returns null when quote missing", () => {
    expect(locateQuote("任意内容", "不存在")).toBeNull();
  });

  it("locates the second occurrence", () => {
    const content = "数据很重要。数据也需要核验。";
    const first = locateQuote(content, "数据", 1)!;
    const second = locateQuote(content, "数据", 2)!;
    expect(first.start).toBe(0);
    expect(second.start).toBe(content.indexOf("数据", 1));
    expect(second.start).toBeGreaterThan(first.start);
  });

  it("returns null when occurrence exceeds count", () => {
    expect(locateQuote("只出现一次", "一次", 2)).toBeNull();
  });
});

describe("applyReplacement", () => {
  it("replaces only the located span", () => {
    const content = "天气非常地好。";
    const span = locateQuote(content, "非常地好")!;
    expect(applyReplacement(content, span, "非常好")).toBe("天气非常好。");
  });
});

function mkIssue(
  id: string,
  quote: string,
  start: number,
  end: number
): AuditIssue {
  return {
    id,
    category: "grammar",
    severity: "warning",
    exactQuote: quote,
    occurrence: 1,
    start,
    end,
    reason: "r",
    suggestion: "s",
    replacement: "X",
    confidence: 0.9,
    source: "rule"
  };
}

describe("validateSpan", () => {
  it("accepts when the span still equals the quote", () => {
    const content = "该产品是史上最强的保温产品。";
    const span = locateQuote(content, "史上最强")!;
    expect(validateSpan(content, span.start, span.end, "史上最强")).toBe(true);
  });

  it("rejects after the source text changed", () => {
    const content = "该产品是史上最强的保温产品。";
    const span = locateQuote(content, "史上最强")!;
    const changed = "该产品是具有竞争力的保温产品。";
    expect(validateSpan(changed, span.start, span.end, "史上最强")).toBe(false);
  });

  it("rejects null spans", () => {
    expect(validateSpan("任意", null, null, "任意")).toBe(false);
  });
});

describe("shiftAfterEdit", () => {
  it("shifts issues after the edited region and invalidates overlaps", () => {
    // 原文: "甲乙丙丁戊"  编辑 [1,3)("乙丙"->"Y")，delta = 1-2 = -1
    const issues = [
      mkIssue("before", "甲", 0, 1),
      mkIssue("overlap", "丙丁", 2, 4),
      mkIssue("after", "戊", 4, 5)
    ];
    const { issues: next, invalidatedIds } = shiftAfterEdit(issues, 1, 3, -1, "applied");
    expect(invalidatedIds).toEqual(["overlap"]);
    const before = next.find((i) => i.id === "before")!;
    const after = next.find((i) => i.id === "after")!;
    const overlap = next.find((i) => i.id === "overlap")!;
    expect(before.start).toBe(0); // 修改位置之前不变
    expect(after.start).toBe(3); // 4 + (-1)
    expect(after.end).toBe(4);
    expect(overlap.start).toBeNull(); // 重叠失效
    expect(overlap.end).toBeNull();
  });

  it("applies two identical quotes sequentially with correct positions", () => {
    let content = "数据甲。数据乙。";
    const q = "数据";
    const first = locateQuote(content, q, 1)!;
    const second = locateQuote(content, q, 2)!;
    let issues = [mkIssue("a", q, first.start, first.end), mkIssue("b", q, second.start, second.end)];

    // 应用第一个（替换为"资料"，长度相同 delta=0）
    content = applyReplacement(content, first, "资料");
    const r1 = shiftAfterEdit(issues, first.start, first.end, 0, "a");
    issues = r1.issues;
    expect(r1.invalidatedIds).toEqual([]);

    // 第二个问题位置仍应指向剩余的"数据"
    const secondAfter = issues.find((i) => i.id === "b")!;
    expect(validateSpan(content, secondAfter.start, secondAfter.end, q)).toBe(true);
    expect(content.slice(secondAfter.start!, secondAfter.end!)).toBe("数据");
  });
});

