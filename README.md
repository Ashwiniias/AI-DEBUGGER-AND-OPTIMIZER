# CodeSentry — AI-Based Code Debugger & Optimizer

A full-stack application that performs **real, static analysis** of Python
source code — syntax errors, logical risks, code-quality issues, and
optimization suggestions — using Python's `ast` module, served through a
FastAPI REST API and rendered in a Monaco-powered web dashboard.

> **No AI/LLM calls are faked, and no user code is ever executed on the
> server.** All detection is done through AST parsing and static analysis
> (see [Section 10](#10-optional-ai-integration)).

---

## 1. Final Project Architecture

```
Browser (Monaco Editor + vanilla JS)
        │  fetch("/api/analyze" | "/api/optimize" | "/api/fix", { code, language })
        ▼
FastAPI REST API  (api/index.py)
        │  validates request with Pydantic (models.py)
        ▼
analyzer.py  (orchestrator)
        ├── syntax_checker.py   → ast.parse() / compile()  → Syntax Error issues
        ├── logic_checker.py    → ast.NodeVisitor           → Logical Error / Code Quality issues
        ├── optimizer.py        → ast.NodeVisitor           → Optimization suggestions
        └── (black / autopep8)  → auto_fix_code()           → formatting-level auto-fix
        ▼
Pydantic response models (AnalyzeResponse / OptimizeResponse / FixResponse)
        ▼
JSON response → rendered into Errors / Logical / Optimize / Corrected panels
```

### How data flows: Frontend → REST API → FastAPI → Analyzer → Response

1. The user writes or uploads Python code into the Monaco editor.
2. Clicking **Analyze / Optimize / Fix Code** triggers a `fetch()` call to a
   **relative** path (`/api/analyze`, etc.) — never a hardcoded `localhost`
   URL, so the same frontend code works locally and on Vercel.
3. FastAPI validates the JSON body against `CodeRequest` (Pydantic). Empty
   code, non-string values, or unsupported languages are rejected with
   `422 Unprocessable Entity` before any analysis runs.
4. `analyzer.py` first calls `syntax_checker.py`, which uses `ast.parse()`
   and `compile()` **only to parse/compile, never to execute** the code. If
   parsing fails, a `SyntaxError` is translated into a structured `Issue`.
5. If parsing succeeds, `logic_checker.py` walks the AST with a
   `NodeVisitor` to detect logical risks (infinite loops, division by zero,
   bare excepts, unused variables, missing returns, etc.) and code-quality
   issues (long functions, deep nesting, poor naming).
6. `optimizer.py` walks the same AST to find **actual pattern matches**
   (e.g. a real `for i in range(len(x))` loop that indexes `x[i]`) before
   ever suggesting `enumerate()` — nothing is suggested generically.
7. A quality score (0–100) is computed by subtracting severity-weighted
   penalties for every issue found.
8. The result is serialized into a Pydantic response model and returned as
   JSON with the correct HTTP status code.
9. The frontend renders issues into clickable cards; clicking one scrolls
   the Monaco editor to the offending line.

---

## 2. Complete Folder Structure

```
AI-Code-Debugger/
│
├── api/
│   └── index.py          # FastAPI app (REST endpoints, CORS, error handlers)
│
├── frontend/
│   ├── index.html         # Dashboard markup
│   ├── style.css          # Dark/light developer-tool theme, responsive
│   └── script.js          # Monaco setup + fetch()-based API calls
│
├── analyzer.py             # Orchestrates syntax + logic + optimizer + scoring
├── syntax_checker.py       # AST/compile-based syntax error detection
├── logic_checker.py        # AST NodeVisitor: logical errors & code quality
├── optimizer.py            # AST NodeVisitor: optimization suggestions
├── models.py                # Pydantic request/response models
├── requirements.txt
├── vercel.json
└── README.md
```

---

## 3. Requirements.txt

```txt
fastapi==0.115.0
uvicorn[standard]==0.30.6
pydantic==2.9.2
black==24.8.0
autopep8==2.3.1
pylint==3.2.7
flake8==7.1.1
python-multipart==0.0.9
```

`pylint` and `flake8` are included so the analyzer can be extended to shell
out to them for additional lint coverage; the core detection currently
implemented (syntax/logic/quality/optimizations) is done directly via
`ast` for full control over the structured `Issue` output and to avoid
subprocess overhead on serverless cold starts.

---

## 4. REST API Reference

| Method | Endpoint         | Purpose                                          |
|--------|------------------|---------------------------------------------------|
| POST   | `/api/analyze`   | Full analysis: errors, warnings, optimizations, score |
| POST   | `/api/optimize`  | Optimization suggestions only                     |
| POST   | `/api/fix`       | Formatting-based automatic fix (Black/autopep8)   |
| GET    | `/api/health`    | Liveness/health check                             |
| GET    | `/api/history`   | Recent analysis history (in-memory, per instance) |

**Request body** (`/api/analyze`, `/api/optimize`, `/api/fix`):

```json
{
  "code": "print('Hello')",
  "language": "python"
}
```

**Example `/api/analyze` response:**

```json
{
  "success": true,
  "errors": [],
  "warnings": [],
  "optimizations": [],
  "corrected_code": "print('Hello')\n",
  "quality_score": 100
}
```

**HTTP status codes:**

| Code | Meaning                                             |
|------|------------------------------------------------------|
| 200  | Successful analysis/optimization/fix                 |
| 400  | Malformed request (e.g. request body too large)      |
| 422  | Validation error (empty code, unsupported language)  |
| 500  | Internal server error (unexpected failure)            |

Each detected issue follows this structure:

```json
{
  "type": "Logical Error",
  "severity": "High",
  "line": 5,
  "message": "Possible infinite loop",
  "explanation": "The loop condition depends on x, but x is never modified inside the loop.",
  "suggestion": "Update x inside the loop or change the loop condition."
}
```

Severity levels: `Critical`, `High`, `Medium`, `Low`, `Info`.

---

## 5. Local Installation

```bash
# 1. Clone / unzip the project, then from the project root:
python3 -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate

pip install -r requirements.txt
```

---

## 6. Local Testing / Running

```bash
# Start the API (also serves the frontend at http://localhost:8000 for convenience)
uvicorn api.index:app --reload --port 8000
```

Then open **http://localhost:8000** in a browser — the dashboard talks to
the API via relative `/api/*` paths automatically.

Interactive API docs (Swagger UI) are available at:
**http://localhost:8000/docs**

### Quick command-line smoke test

```bash
curl http://localhost:8000/api/health

curl -X POST http://localhost:8000/api/analyze \
  -H "Content-Type: application/json" \
  -d '{"code": "def add(a, b):\n    return a + b\n", "language": "python"}'
```

---

## 7. Test Cases

The following inputs were used to validate the analyzer (all verified
against the running API during development):

| # | Case                          | Sample                                                        | Expected result |
|---|--------------------------------|----------------------------------------------------------------|------------------|
| 1 | Correct Python code            | `def add(a,b): return a+b`                                    | `success: true`, 0 errors |
| 2 | Syntax error                   | `def add(a,b)\n    return a+b`  (missing colon)                | Critical "Syntax Error", line reported |
| 3 | Logical error                  | `x==x` comparison, bare `except:`                              | Medium "Logical Error" |
| 4 | Infinite loop                  | `while x < 10: print(x)` (x never modified, no break)          | High "Possible infinite loop" |
| 5 | Division by zero               | `return a / 0`                                                  | Critical "Division by zero" |
| 6 | Unused variable                | `x = 5` never referenced again                                  | Low "Unused variable" |
| 7 | Inefficient code               | `for i in range(len(arr)): print(arr[i])`                       | Optimization: use `enumerate()` |
| 8 | Empty input                    | `{"code": ""}`                                                   | `422 Unprocessable Entity` |
| 9 | Invalid request                | Malformed JSON body                                             | `422 Unprocessable Entity` |
| 10| Multiple errors in one program | Unused import + too many params + bare except + div/0           | All issues reported together, quality score reduced accordingly |

---

## 8. Postman API Testing Examples

**1. Health check**
```
GET http://localhost:8000/api/health
```

**2. Analyze — correct code**
```
POST http://localhost:8000/api/analyze
Content-Type: application/json

{
  "code": "def add(a, b):\n    return a + b\n\nprint(add(2, 3))\n",
  "language": "python"
}
```

**3. Analyze — infinite loop**
```
POST http://localhost:8000/api/analyze
Content-Type: application/json

{
  "code": "x = 0\nwhile x < 10:\n    print(x)\n",
  "language": "python"
}
```

**4. Optimize — range(len()) pattern**
```
POST http://localhost:8000/api/optimize
Content-Type: application/json

{
  "code": "arr = [1, 2, 3]\nfor i in range(len(arr)):\n    print(arr[i])\n",
  "language": "python"
}
```

**5. Fix — formatting cleanup**
```
POST http://localhost:8000/api/fix
Content-Type: application/json

{
  "code": "x=1\ny =2\nprint(x+y)",
  "language": "python"
}
```

**6. History**
```
GET http://localhost:8000/api/history?limit=10
```

---

## 9. Vercel Deployment Steps

1. Push this project to a GitHub repository.
2. Go to [vercel.com/new](https://vercel.com/new) and import the repository.
3. Vercel will detect `vercel.json`, which routes:
   - `/api/*` → the FastAPI app in `api/index.py` (via `@vercel/python`)
   - everything else → the static files in `frontend/` (via `@vercel/static`)
4. No environment variables are required for the core analyzer. If you
   later wire in an external AI service (see below), add its API key as an
   **encrypted environment variable** in the Vercel project settings —
   never in frontend code.
5. Deploy. Vercel will build and expose the app at `https://<project>.vercel.app`,
   with the frontend calling `/api/analyze` etc. on the **same domain** —
   no CORS configuration is needed in production.

```bash
# Or, via the Vercel CLI:
npm i -g vercel
vercel login
vercel        # first deploy (creates the project)
vercel --prod # promote to production
```

---

## 10. (Optional) AI Integration

The architecture leaves room to plug in an external AI model (e.g. for
natural-language explanations) without changing the core analyzer:

- Create a separate `ai_service.py` module that reads its API key from an
  environment variable (e.g. `os.environ["AI_API_KEY"]`) — **never** hardcode
  or expose it in `frontend/script.js`.
- Call it from `api/index.py` as an *additional*, optional enrichment step;
  if the call fails or no key is configured, the endpoint must still return
  the AST-based analysis (which is what this project ships with today).
- Do not claim AI-generated results when the service isn't configured —
  the current implementation is 100% rule-based static analysis and does
  not call any external AI model.

---

## 11. Security Notes

- User-submitted code is **only parsed and compiled for syntax-checking**
  (`ast.parse`, `compile(..., mode="exec")`) — it is **never executed**
  (`exec()`/`eval()` are not used anywhere in this codebase).
- Request bodies are capped (`MAX_CODE_SIZE_BYTES`, enforced both by
  Pydantic's `max_length` and a request-size middleware).
- CORS is restricted to `GET`/`POST` methods; tighten `allow_origins` to
  your specific domain(s) before a production launch.
- All responses are structured JSON; the frontend escapes any user-derived
  text before inserting it into the DOM (see `escapeHtml()` in `script.js`)
  to avoid XSS via reflected error messages.
