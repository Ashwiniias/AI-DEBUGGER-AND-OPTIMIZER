"""
analyzer.py
Orchestrates syntax checking, logical-error checking, optimization
suggestions, quality scoring, and (optional) automatic formatting-based
fixes. This module never executes user-submitted code.
"""

from typing import List, Tuple

from models import Issue, Optimization
from syntax_checker import check_syntax
from logic_checker import LogicChecker
from optimizer import Optimizer

try:
    import black
    _HAS_BLACK = True
except ImportError:  # pragma: no cover
    _HAS_BLACK = False

try:
    import autopep8
    _HAS_AUTOPEP8 = True
except ImportError:  # pragma: no cover
    _HAS_AUTOPEP8 = False


SEVERITY_WEIGHTS = {
    "Critical": 25,
    "High": 15,
    "Medium": 8,
    "Low": 3,
    "Info": 1,
}


def analyze_code(source: str) -> Tuple[List[Issue], List[Issue], List[Optimization], int]:
    """
    Run the full analysis pipeline.

    Returns:
        (errors, warnings, optimizations, quality_score)

        `errors`   -> Critical/High severity issues (syntax + logic)
        `warnings` -> Medium/Low/Info severity issues
        `optimizations` -> optimization suggestions
        `quality_score` -> 0-100 integer score
    """
    source_lines = source.splitlines()

    tree, syntax_issues = check_syntax(source)

    if tree is None:
        # Cannot proceed to AST-based checks without a valid parse tree.
        errors = [i for i in syntax_issues if i.severity in ("Critical", "High")]
        warnings = [i for i in syntax_issues if i.severity not in ("Critical", "High")]
        score = _calculate_quality_score(errors + warnings)
        return errors, warnings, [], score

    logic_issues = LogicChecker(source_lines).run(tree)
    optimizations = Optimizer(source_lines).run(tree)

    all_issues = syntax_issues + logic_issues
    errors = [i for i in all_issues if i.severity in ("Critical", "High")]
    warnings = [i for i in all_issues if i.severity not in ("Critical", "High")]

    score = _calculate_quality_score(all_issues)

    return errors, warnings, optimizations, score


def _calculate_quality_score(issues: List[Issue]) -> int:
    score = 100
    for issue in issues:
        score -= SEVERITY_WEIGHTS.get(issue.severity, 2)
    return max(0, min(100, score))


def auto_fix_code(source: str) -> Tuple[str, bool, List[str]]:
    """
    Attempt to automatically fix formatting / simple style issues using
    Black and autopep8. This does NOT attempt to fix genuine syntax errors
    (that would require guessing developer intent) — if the code does not
    parse, it is returned unchanged.

    Returns:
        (fixed_code, was_changed, applied_fixes_description_list)
    """
    tree, syntax_issues = check_syntax(source)
    applied: List[str] = []

    if tree is None:
        # Cannot safely auto-format code that doesn't even parse.
        return source, False, []

    fixed = source

    if _HAS_AUTOPEP8:
        try:
            new_fixed = autopep8.fix_code(
                fixed,
                options={"aggressive": 1},
            )
            if new_fixed != fixed:
                applied.append(
                    "Applied PEP 8 style fixes (spacing, blank lines, line "
                    "length) using autopep8."
                )
                fixed = new_fixed
        except Exception:
            pass

    if _HAS_BLACK:
        try:
            new_fixed = black.format_str(fixed, mode=black.Mode())
            if new_fixed != fixed:
                applied.append(
                    "Reformatted code for consistent style using Black."
                )
                fixed = new_fixed
        except Exception:
            pass

    return fixed, fixed != source, applied
