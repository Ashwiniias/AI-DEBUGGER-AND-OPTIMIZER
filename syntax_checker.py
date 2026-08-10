"""
syntax_checker.py
Detects Python syntax errors using the built-in `ast` and `compile` machinery.

No user code is ever executed. We only parse/compile it to bytecode-check
level (compile(..., mode="exec") does NOT run the code, it only compiles it).
"""

import ast
from typing import List, Optional

from models import Issue


def check_syntax(source: str) -> (Optional[ast.AST], List[Issue]):
    """
    Attempt to parse `source` into an AST.

    Returns:
        (tree, issues) where `tree` is None if parsing failed.
    """
    issues: List[Issue] = []

    # --- Step 1: try ast.parse (catches most SyntaxError / IndentationError) ---
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        issues.append(_syntax_error_to_issue(exc))
        return None, issues
    except (ValueError, TypeError) as exc:
        # e.g. source contains null bytes
        issues.append(Issue(
            type="Syntax Error",
            severity="Critical",
            line=None,
            message="Source could not be parsed",
            explanation=str(exc),
            suggestion="Check the file for invalid or non-text characters.",
        ))
        return None, issues

    # --- Step 2: try compiling, which can surface additional issues ---
    try:
        compile(source, "<submitted_code>", "exec")
    except SyntaxError as exc:
        issues.append(_syntax_error_to_issue(exc))
        return None, issues

    return tree, issues


def _syntax_error_to_issue(exc: SyntaxError) -> Issue:
    line = exc.lineno
    msg = exc.msg or "Invalid syntax"
    text = (exc.text or "").strip()

    explanation, suggestion = _explain_syntax_error(msg, text)

    return Issue(
        type="Syntax Error",
        severity="Critical",
        line=line,
        message=msg.capitalize(),
        explanation=explanation,
        suggestion=suggestion,
    )


def _explain_syntax_error(msg: str, text: str):
    """Provide a friendlier explanation/suggestion for common syntax errors."""
    lower = msg.lower()

    if "expected ':'" in lower or "expected ':'" in lower:
        return (
            "A statement that requires a colon (if/for/while/def/class/try/with) "
            "is missing one at the end of the line.",
            "Add a ':' at the end of the statement, e.g. 'if x > 0:'.",
        )
    if "unexpected eof" in lower or "was never closed" in lower:
        return (
            "A bracket, parenthesis, quote, or block was opened but never closed "
            "before the file ended.",
            "Check for a missing closing ')', ']', '}', quote, or an unfinished block.",
        )
    if "invalid syntax" in lower:
        return (
            "Python could not understand this line's structure. This is commonly "
            "caused by a missing colon, mismatched parentheses, or an invalid "
            "expression.",
            "Re-check the line for missing punctuation (':', ')', ',') or invalid "
            "keywords.",
        )
    if "unindent" in lower or "indent" in lower:
        return (
            "The indentation of this line does not match any enclosing block. "
            "Python uses indentation to define code blocks.",
            "Use consistent indentation (4 spaces recommended) and align this "
            "line with the correct block.",
        )
    if "positional argument follows keyword argument" in lower:
        return (
            "In a function call, a positional argument appears after a keyword "
            "argument, which is not allowed.",
            "Move all positional arguments before keyword arguments in the call.",
        )
    if "'return' outside function" in lower:
        return (
            "A 'return' statement was found outside of any function definition.",
            "Move the 'return' statement inside a function, or remove it.",
        )
    if "import" in lower:
        return (
            "The import statement is malformed.",
            "Use the form 'import module' or 'from module import name'.",
        )

    return (
        f"Python's parser reported: {msg}. Line content: '{text}'" if text else
        f"Python's parser reported: {msg}.",
        "Review the reported line and the line immediately before it for "
        "missing punctuation or invalid syntax.",
    )
