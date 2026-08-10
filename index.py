"""
api/index.py
FastAPI application exposing the AI Code Debugger REST API.

Endpoints:
    POST /api/analyze  -> full static analysis (errors, warnings, optimizations, score)
    POST /api/optimize -> optimization suggestions only
    POST /api/fix       -> attempts an automatic formatting-based fix
    GET  /api/health    -> service health check
    GET  /api/history   -> recent analysis history (in-memory, per server instance)

Run locally with:
    uvicorn api.index:app --reload --port 8000
"""

import os
import sys
from datetime import datetime, timezone
from typing import List

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

# All sibling modules (models.py, analyzer.py, ...) live in this same
# `api/` directory. Explicitly add it to sys.path so plain imports resolve
# whether this file is loaded as a top-level script (Vercel's Python
# runtime), or as the submodule `api.index` (local `uvicorn api.index:app`),
# in which case Python would NOT otherwise put `api/` itself on the path.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from models import (  # noqa: E402
    CodeRequest,
    AnalyzeResponse,
    OptimizeResponse,
    FixResponse,
    HealthResponse,
    HistoryResponse,
    HistoryItem,
    ErrorResponse,
)
from analyzer import analyze_code, auto_fix_code  # noqa: E402
from optimizer import Optimizer  # noqa: E402
from syntax_checker import check_syntax  # noqa: E402

APP_VERSION = "1.0.0"
MAX_CODE_SIZE_BYTES = 50_000

app = FastAPI(
    title="AI Code Debugger & Optimizer API",
    description="Static analysis, optimization suggestions, and auto-fix "
                 "for Python source code using AST-based analysis.",
    version=APP_VERSION,
)

# ---------------------------------------------------------------------------
# CORS - the frontend is served from the same Vercel domain, but CORS is
# enabled to make local development (frontend on a different port) easy.
# ---------------------------------------------------------------------------
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------------------
# In-memory history store (per running instance; resets on redeploy/restart).
# A real production deployment would replace this with a database.
# ---------------------------------------------------------------------------
_HISTORY: List[HistoryItem] = []
_HISTORY_LIMIT = 50
_history_counter = 0


def _record_history(endpoint: str, language: str, success: bool,
                     error_count: int, warning_count: int, quality_score: int):
    global _history_counter
    _history_counter += 1
    item = HistoryItem(
        id=_history_counter,
        endpoint=endpoint,
        language=language,
        success=success,
        error_count=error_count,
        warning_count=warning_count,
        quality_score=quality_score,
        timestamp=datetime.now(timezone.utc).isoformat(),
    )
    _HISTORY.append(item)
    if len(_HISTORY) > _HISTORY_LIMIT:
        _HISTORY.pop(0)


# ---------------------------------------------------------------------------
# Global error handlers -> consistent JSON error responses
# ---------------------------------------------------------------------------
@app.exception_handler(ValidationError)
async def validation_exception_handler(request: Request, exc: ValidationError):
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content=ErrorResponse(
            error="Validation error",
            detail=str(exc),
        ).model_dump(),
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content=ErrorResponse(
            error="Internal server error",
            detail="An unexpected error occurred while processing the request.",
        ).model_dump(),
    )


# ---------------------------------------------------------------------------
# Request size guard (basic protection against oversized payloads)
# ---------------------------------------------------------------------------
@app.middleware("http")
async def limit_request_size(request: Request, call_next):
    if request.method == "POST":
        content_length = request.headers.get("content-length")
        if content_length and int(content_length) > MAX_CODE_SIZE_BYTES * 2:
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content=ErrorResponse(
                    error="Request too large",
                    detail=f"Request body must be under "
                           f"{MAX_CODE_SIZE_BYTES * 2} bytes.",
                ).model_dump(),
            )
    response = await call_next(request)
    return response


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------
@app.get("/api/health", response_model=HealthResponse, status_code=status.HTTP_200_OK)
async def health_check():
    """Simple liveness/health check endpoint."""
    return HealthResponse(
        status="ok",
        service="ai-code-debugger-api",
        version=APP_VERSION,
    )


@app.post("/api/analyze", response_model=AnalyzeResponse, status_code=status.HTTP_200_OK)
async def analyze(payload: CodeRequest):
    """
    Run full static analysis on the submitted code: syntax errors, logical
    errors/risks, code-quality issues, and optimization suggestions.
    """
    errors, warnings, optimizations, score = analyze_code(payload.code)

    corrected_code, _, _ = auto_fix_code(payload.code) if not errors else (payload.code, False, [])

    _record_history(
        endpoint="/api/analyze",
        language=payload.language,
        success=len(errors) == 0,
        error_count=len(errors),
        warning_count=len(warnings),
        quality_score=score,
    )

    return AnalyzeResponse(
        success=len(errors) == 0,
        errors=errors,
        warnings=warnings,
        optimizations=optimizations,
        corrected_code=corrected_code if len(errors) == 0 else "",
        quality_score=score,
    )


@app.post("/api/optimize", response_model=OptimizeResponse, status_code=status.HTTP_200_OK)
async def optimize(payload: CodeRequest):
    """Return only optimization suggestions for the submitted code."""
    tree, syntax_issues = check_syntax(payload.code)

    if tree is None:
        _record_history("/api/optimize", payload.language, False, len(syntax_issues), 0, 0)
        return OptimizeResponse(
            success=False,
            optimizations=[],
            optimized_code="",
            quality_score=0,
        )

    optimizations = Optimizer(payload.code.splitlines()).run(tree)
    _, _, _, score = analyze_code(payload.code)
    optimized_code, changed, _ = auto_fix_code(payload.code)

    _record_history("/api/optimize", payload.language, True, 0, len(optimizations), score)

    return OptimizeResponse(
        success=True,
        optimizations=optimizations,
        optimized_code=optimized_code if changed else payload.code,
        quality_score=score,
    )


@app.post("/api/fix", response_model=FixResponse, status_code=status.HTTP_200_OK)
async def fix(payload: CodeRequest):
    """
    Attempt to automatically fix the submitted code.

    Only formatting/style-level fixes (via Black/autopep8) are applied
    automatically, since genuine syntax or logic errors require developer
    intent that cannot be safely guessed. Remaining errors are reported.
    """
    fixed_code, changed, applied_fixes = auto_fix_code(payload.code)
    errors, warnings, _, score = analyze_code(fixed_code)

    _record_history(
        "/api/fix", payload.language, len(errors) == 0, len(errors), len(warnings), score
    )

    return FixResponse(
        success=True,
        fixed=changed,
        corrected_code=fixed_code,
        remaining_errors=errors,
        applied_fixes=applied_fixes,
        quality_score=score,
    )


@app.get("/api/history", response_model=HistoryResponse, status_code=status.HTTP_200_OK)
async def history(limit: int = 20):
    """Return the most recent analysis history for this server instance."""
    limit = max(1, min(limit, _HISTORY_LIMIT))
    recent = list(reversed(_HISTORY))[:limit]
    return HistoryResponse(success=True, count=len(recent), history=recent)


# ---------------------------------------------------------------------------
# Serve the static frontend (useful for local development: `uvicorn
# api.index:app` will also serve the UI at "/"). On Vercel, static files
# under /frontend are served directly by the Vercel static file handler as
# configured in vercel.json, so this mount is mainly for local convenience.
# ---------------------------------------------------------------------------
_frontend_dir = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "frontend"
)
if os.path.isdir(_frontend_dir):
    app.mount("/", StaticFiles(directory=_frontend_dir, html=True), name="frontend")
