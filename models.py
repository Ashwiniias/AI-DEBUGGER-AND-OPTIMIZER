"""
models.py
Pydantic request/response models used across the AI Code Debugger API.
"""

from typing import List, Optional
from pydantic import BaseModel, Field, field_validator


# ---------------------------------------------------------------------------
# Enums (kept as simple constants so FastAPI serializes them as plain strings)
# ---------------------------------------------------------------------------

SUPPORTED_LANGUAGES = {"python"}

SEVERITY_LEVELS = {"Critical", "High", "Medium", "Low", "Info"}


# ---------------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------------

class CodeRequest(BaseModel):
    """Generic request body for /analyze, /optimize and /fix."""

    code: str = Field(..., min_length=1, max_length=50_000,
                       description="Source code to analyze")
    language: str = Field(default="python",
                           description="Programming language of the submitted code")

    @field_validator("code")
    @classmethod
    def code_must_not_be_blank(cls, v: str) -> str:
        if v.strip() == "":
            raise ValueError("code must not be empty or whitespace only")
        return v

    @field_validator("language")
    @classmethod
    def language_must_be_supported(cls, v: str) -> str:
        normalized = v.strip().lower()
        if normalized not in SUPPORTED_LANGUAGES:
            raise ValueError(
                f"Unsupported language '{v}'. Supported languages: "
                f"{', '.join(sorted(SUPPORTED_LANGUAGES))}"
            )
        return normalized


# ---------------------------------------------------------------------------
# Shared sub-models
# ---------------------------------------------------------------------------

class Issue(BaseModel):
    """A single detected issue (syntax error, logical error, or quality smell)."""

    type: str = Field(..., description="Category of the issue, e.g. 'Syntax Error'")
    severity: str = Field(..., description="Critical | High | Medium | Low | Info")
    line: Optional[int] = Field(default=None, description="1-indexed line number, if known")
    message: str = Field(..., description="Short human-readable description")
    explanation: str = Field(..., description="Why this is a problem")
    suggestion: str = Field(..., description="Suggested fix or remediation")


class Optimization(BaseModel):
    """A single optimization suggestion."""

    line: Optional[int] = None
    title: str
    explanation: str
    before: Optional[str] = None
    after: Optional[str] = None


# ---------------------------------------------------------------------------
# Response models
# ---------------------------------------------------------------------------

class AnalyzeResponse(BaseModel):
    success: bool
    errors: List[Issue] = Field(default_factory=list)
    warnings: List[Issue] = Field(default_factory=list)
    optimizations: List[Optimization] = Field(default_factory=list)
    corrected_code: str = ""
    quality_score: int = Field(ge=0, le=100, default=100)


class OptimizeResponse(BaseModel):
    success: bool
    optimizations: List[Optimization] = Field(default_factory=list)
    optimized_code: str = ""
    quality_score: int = Field(ge=0, le=100, default=100)


class FixResponse(BaseModel):
    success: bool
    fixed: bool
    corrected_code: str = ""
    remaining_errors: List[Issue] = Field(default_factory=list)
    applied_fixes: List[str] = Field(default_factory=list)
    quality_score: int = Field(ge=0, le=100, default=100)


class HealthResponse(BaseModel):
    status: str
    service: str
    version: str


class HistoryItem(BaseModel):
    id: int
    endpoint: str
    language: str
    success: bool
    error_count: int
    warning_count: int
    quality_score: int
    timestamp: str


class HistoryResponse(BaseModel):
    success: bool
    count: int
    history: List[HistoryItem]


class ErrorResponse(BaseModel):
    success: bool = False
    error: str
    detail: Optional[str] = None
