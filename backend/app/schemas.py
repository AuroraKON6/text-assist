"""Pydantic schemas shared by the API and services."""
from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class IssueCategory(str, Enum):
    sensitive_term = "sensitive_term"
    spelling = "spelling"
    grammar = "grammar"
    logic = "logic"
    factual_uncertainty = "factual_uncertainty"
    compliance = "compliance"
    privacy = "privacy"
    style = "style"


class IssueSeverity(str, Enum):
    critical = "critical"
    warning = "warning"
    info = "info"


class RiskLevel(str, Enum):
    low = "low"
    medium = "medium"
    high = "high"


class Attachment(BaseModel):
    """Placeholder for future image/video uploads (next phase)."""

    mediaType: str | None = None
    name: str | None = None
    url: str | None = None


class AuditRequest(BaseModel):
    content: str = Field(..., description="稿件正文")
    contentType: str = Field(default="article")
    mediaType: str | None = Field(default=None)
    attachments: list[Attachment] = Field(default_factory=list)


class PolishLevel(str, Enum):
    light = "light"
    moderate = "moderate"
    deep = "deep"


class PolishRequest(BaseModel):
    content: str
    level: PolishLevel = PolishLevel.moderate


class Platform(str, Enum):
    douyin = "douyin"
    wechat = "wechat"
    web = "web"
    app = "app"


class AdaptRequest(BaseModel):
    content: str
    platform: Platform
    requirements: str = ""


class AuditIssue(BaseModel):
    id: str
    category: IssueCategory
    severity: IssueSeverity
    exactQuote: str
    occurrence: int = 1
    start: int | None = None
    end: int | None = None
    reason: str
    suggestion: str
    # 可直接写回稿件的替换文本；null=需人工处理；""=删除 exactQuote。
    # 模型未返回时按 null 处理（向后兼容）。
    replacement: str | None = None
    confidence: float = Field(default=0.8, ge=0.0, le=1.0)
    source: str = "model"


class AuditSummary(BaseModel):
    riskLevel: RiskLevel
    issueCount: int
    overview: str


class AuditResponse(BaseModel):
    summary: AuditSummary
    issues: list[AuditIssue]


class PolishChange(BaseModel):
    exactQuote: str = ""
    replacement: str = ""
    type: str = ""
    reason: str = ""


class PolishResponse(BaseModel):
    revisedText: str
    summary: str = ""
    changes: list[PolishChange] = Field(default_factory=list)


class AdaptChange(BaseModel):
    type: str = ""
    reason: str = ""


class AdaptResponse(BaseModel):
    platform: Platform
    title: str = ""
    revisedText: str
    styleSummary: str = ""
    changes: list[AdaptChange] = Field(default_factory=list)


class HealthResponse(BaseModel):
    status: str
    version: str
    provider: str
    model: str = ""
    mock: bool
