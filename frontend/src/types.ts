export type Severity = "critical" | "warning" | "info";
export type RiskLevel = "low" | "medium" | "high";
export type IssueCategory =
  | "sensitive_term"
  | "spelling"
  | "grammar"
  | "logic"
  | "factual_uncertainty"
  | "compliance"
  | "privacy"
  | "style";

export interface AuditIssue {
  id: string;
  category: IssueCategory;
  severity: Severity;
  exactQuote: string;
  occurrence: number;
  start: number | null;
  end: number | null;
  reason: string;
  suggestion: string;
  /** 可直接写回稿件的替换文本；null=需人工处理；""=删除 exactQuote */
  replacement: string | null;
  confidence: number;
  source: "rule" | "model";
}

export interface AuditSummary {
  riskLevel: RiskLevel;
  issueCount: number;
  overview: string;
}

export interface AuditResult {
  summary: AuditSummary;
  issues: AuditIssue[];
}

export type PolishLevel = "light" | "moderate" | "deep";

export interface PolishChange {
  exactQuote: string;
  replacement: string;
  type: string;
  reason: string;
}

export interface PolishResult {
  revisedText: string;
  summary: string;
  changes: PolishChange[];
}

export type Platform = "douyin" | "wechat" | "web" | "app";

export interface AdaptChange {
  type: string;
  reason: string;
}

export interface AdaptResult {
  platform: Platform;
  title: string;
  revisedText: string;
  styleSummary: string;
  changes: AdaptChange[];
}

export const CATEGORY_LABELS: Record<IssueCategory, string> = {
  sensitive_term: "敏感词",
  spelling: "错别字",
  grammar: "语法标点",
  logic: "逻辑问题",
  factual_uncertainty: "事实待核验",
  compliance: "合规风险",
  privacy: "隐私信息",
  style: "文风表达"
};

export const SEVERITY_LABELS: Record<Severity, string> = {
  critical: "高风险",
  warning: "需注意",
  info: "优化建议"
};

export const RISK_LABELS: Record<RiskLevel, string> = {
  low: "低风险",
  medium: "中风险",
  high: "高风险"
};

export const PLATFORM_LABELS: Record<Platform, string> = {
  douyin: "抖音",
  wechat: "微信",
  web: "网页",
  app: "APP"
};

export const LEVEL_LABELS: Record<PolishLevel, string> = {
  light: "轻度润色",
  moderate: "标准润色",
  deep: "深度润色"
};

export interface ExtractResult {
  filename: string;
  content: string;
  charCount: number;
  estimatedTokens: number;
  warnings: string[];
}

export interface AuditJob {
  jobId: string;
  status:
    | "queued"
    | "running"
    | "completed"
    | "partial_failed"
    | "failed"
    | "cancelled";
  totalChunks: number;
  completedChunks: number;
  failedChunks: number;
  progress: number;
  result: AuditResult | null;
}
