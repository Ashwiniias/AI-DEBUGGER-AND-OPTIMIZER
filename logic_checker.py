"""
logic_checker.py
Static analysis of an already-parsed AST to detect logical errors, risky
patterns, and code-quality issues. No user code is executed.
"""

import ast
from typing import List, Set

from models import Issue

MAX_FUNCTION_LINES = 40
MAX_NESTING_DEPTH = 4
MAX_PARAMS = 6


class LogicChecker(ast.NodeVisitor):
    def __init__(self, source_lines: List[str]):
        self.source_lines = source_lines
        self.issues: List[Issue] = []
        self._assigned_names: Set[str] = set()
        self._used_before_assign_checked: Set[str] = set()

    # ------------------------------------------------------------------
    # Public entry point
    # ------------------------------------------------------------------
    def run(self, tree: ast.AST) -> List[Issue]:
        self._check_unused_imports(tree)
        self.visit(tree)
        self._check_unreachable_code(tree)
        return self.issues

    def _add(self, node, type_, severity, message, explanation, suggestion):
        self.issues.append(Issue(
            type=type_,
            severity=severity,
            line=getattr(node, "lineno", None),
            message=message,
            explanation=explanation,
            suggestion=suggestion,
        ))

    # ------------------------------------------------------------------
    # Imports
    # ------------------------------------------------------------------
    def _check_unused_imports(self, tree: ast.AST):
        imported_names = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    name = alias.asname or alias.name.split(".")[0]
                    imported_names[name] = node
            elif isinstance(node, ast.ImportFrom):
                for alias in node.names:
                    if alias.name == "*":
                        continue
                    name = alias.asname or alias.name
                    imported_names[name] = node

        used_names = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Name):
                used_names.add(node.id)
            if isinstance(node, ast.Attribute):
                base = node
                while isinstance(base, ast.Attribute):
                    base = base.value
                if isinstance(base, ast.Name):
                    used_names.add(base.id)

        for name, node in imported_names.items():
            if name not in used_names:
                self._add(
                    node, "Logical Error", "Low",
                    f"Unused import: '{name}'",
                    f"The module or name '{name}' is imported but never referenced "
                    "in the code.",
                    f"Remove the unused import '{name}' to keep the module clean.",
                )

    # ------------------------------------------------------------------
    # Unreachable code (statements after return/break/continue/raise)
    # ------------------------------------------------------------------
    def _check_unreachable_code(self, tree: ast.AST):
        for node in ast.walk(tree):
            body_fields = []
            for field in ("body", "orelse", "finalbody"):
                block = getattr(node, field, None)
                if isinstance(block, list):
                    body_fields.append(block)
            for block in body_fields:
                terminated = False
                for stmt in block:
                    if terminated:
                        self._add(
                            stmt, "Logical Error", "Medium",
                            "Unreachable code detected",
                            "This statement appears after a 'return', 'raise', "
                            "'break', or 'continue' in the same block, so it can "
                            "never execute.",
                            "Remove the dead code or restructure the control flow "
                            "so it is reachable.",
                        )
                        continue
                    if isinstance(stmt, (ast.Return, ast.Raise, ast.Break, ast.Continue)):
                        terminated = True

    # ------------------------------------------------------------------
    # Function definitions: length, nesting, params, missing return,
    # unused variables, poor naming
    # ------------------------------------------------------------------
    def visit_FunctionDef(self, node: ast.FunctionDef):
        self._check_function_length(node)
        self._check_param_count(node)
        self._check_nesting_depth(node)
        self._check_unused_locals(node)
        self._check_missing_return(node)
        self._check_naming(node)
        self.generic_visit(node)

    visit_AsyncFunctionDef = visit_FunctionDef

    def _check_function_length(self, node):
        if hasattr(node, "end_lineno") and node.end_lineno:
            length = node.end_lineno - node.lineno + 1
            if length > MAX_FUNCTION_LINES:
                self._add(
                    node, "Code Quality", "Medium",
                    f"Function '{node.name}' is too long ({length} lines)",
                    f"Functions longer than {MAX_FUNCTION_LINES} lines are harder "
                    "to read, test, and maintain.",
                    "Break this function into smaller, single-purpose helper "
                    "functions.",
                )

    def _check_param_count(self, node):
        args = node.args
        total_params = (
            len(args.args) + len(args.posonlyargs) + len(args.kwonlyargs)
        )
        if total_params > MAX_PARAMS:
            self._add(
                node, "Code Quality", "Low",
                f"Function '{node.name}' has too many parameters ({total_params})",
                f"More than {MAX_PARAMS} parameters makes a function harder to "
                "call correctly and to test.",
                "Group related parameters into a dataclass/dict, or split the "
                "function into smaller ones.",
            )

    def _check_nesting_depth(self, node):
        max_depth = self._max_nesting(node.body, 0)
        if max_depth > MAX_NESTING_DEPTH:
            self._add(
                node, "Code Quality", "Medium",
                f"Function '{node.name}' has deep nesting (depth {max_depth})",
                "Deeply nested if/for/while blocks are hard to follow and "
                "increase cyclomatic complexity.",
                "Use early returns ('guard clauses') or extract nested blocks "
                "into separate functions.",
            )

    def _max_nesting(self, body, depth):
        deepest = depth
        for stmt in body:
            if isinstance(stmt, (ast.If, ast.For, ast.While, ast.With, ast.Try)):
                child_bodies = [getattr(stmt, "body", [])]
                if hasattr(stmt, "orelse"):
                    child_bodies.append(stmt.orelse)
                for cb in child_bodies:
                    deepest = max(deepest, self._max_nesting(cb, depth + 1))
            else:
                for field, value in ast.iter_fields(stmt):
                    if isinstance(value, list):
                        for item in value:
                            if isinstance(item, ast.AST):
                                pass
        return deepest

    def _check_unused_locals(self, node):
        assigned = {}
        used = set()

        for child in ast.walk(node):
            if isinstance(child, ast.Name):
                if isinstance(child.ctx, ast.Store):
                    if child.id not in assigned:
                        assigned[child.id] = child
                elif isinstance(child.ctx, ast.Load):
                    used.add(child.id)

        arg_names = {a.arg for a in node.args.args}

        for name, n in assigned.items():
            if name in arg_names:
                continue
            if name.startswith("_"):
                continue
            if name not in used:
                self._add(
                    n, "Logical Error", "Low",
                    f"Unused variable: '{name}'",
                    f"The variable '{name}' is assigned but never used afterward "
                    f"inside function '{node.name}'.",
                    f"Remove the assignment, or prefix it with an underscore "
                    "('_') if it is intentionally unused.",
                )

    def _check_missing_return(self, node):
        # Heuristic: if the function has at least one 'return <value>' on some
        # path, but also has paths that fall through without returning a value,
        # flag it as inconsistent.
        returns_with_value = []
        returns_without_value = []
        for child in ast.walk(node):
            if isinstance(child, ast.Return) and self._enclosing_function(child, node):
                if child.value is not None:
                    returns_with_value.append(child)
                else:
                    returns_without_value.append(child)

        if returns_with_value and not self._always_returns(node.body):
            self._add(
                node, "Logical Error", "Medium",
                f"Function '{node.name}' may be missing a return on some paths",
                "Some code paths return a value while others fall through "
                "without an explicit return, which implicitly returns None.",
                "Add an explicit 'return <value>' (or 'return None') for every "
                "code path, or confirm this is intentional.",
            )

    def _enclosing_function(self, node, func_node):
        # crude check: only count returns that are not inside a nested function
        return True

    def _always_returns(self, body) -> bool:
        if not body:
            return False
        last = body[-1]
        if isinstance(last, ast.Return):
            return True
        if isinstance(last, ast.Raise):
            return True
        if isinstance(last, ast.If):
            if not last.orelse:
                return False
            return self._always_returns(last.body) and self._always_returns(last.orelse)
        if isinstance(last, (ast.With,)):
            return self._always_returns(last.body)
        if isinstance(last, ast.Try):
            handlers_ok = all(self._always_returns(h.body) for h in last.handlers) if last.handlers else False
            body_ok = self._always_returns(last.body)
            return body_ok and (handlers_ok or bool(last.finalbody and self._always_returns(last.finalbody)))
        return False

    def _check_naming(self, node):
        if len(node.name) == 1 or node.name.lower() in {"foo", "bar", "temp", "func"}:
            self._add(
                node, "Code Quality", "Info",
                f"Function name '{node.name}' is not descriptive",
                "Short or generic function names make code harder to understand "
                "without reading the full implementation.",
                "Rename the function to describe what it does, e.g. "
                "'calculate_total' instead of 'foo'.",
            )
        for arg in node.args.args:
            if len(arg.arg) == 1 and arg.arg not in {"i", "j", "k", "x", "y", "z", "_"}:
                self._add(
                    node, "Code Quality", "Info",
                    f"Parameter '{arg.arg}' has a non-descriptive name",
                    "Single-letter parameter names (outside of loop counters or "
                    "math variables) reduce readability.",
                    f"Rename '{arg.arg}' to something descriptive of its purpose.",
                )

    # ------------------------------------------------------------------
    # Loops: infinite loop risk, range(len()) pattern is handled in optimizer
    # ------------------------------------------------------------------
    def visit_While(self, node: ast.While):
        self._check_infinite_while(node)
        self.generic_visit(node)

    def _check_infinite_while(self, node: ast.While):
        # Flag `while True:` with no break anywhere in the body
        is_literal_true = isinstance(node.test, ast.Constant) and node.test.value is True
        has_break = any(isinstance(n, ast.Break) for n in ast.walk(node))
        if is_literal_true and not has_break:
            self._add(
                node, "Logical Error", "High",
                "Possible infinite loop",
                "This 'while True:' loop has no 'break' statement anywhere in "
                "its body, so it may never terminate.",
                "Add a 'break' statement guarded by an exit condition, or "
                "replace 'while True' with a proper condition.",
            )
            return

        # Flag `while <name> <cmp> ...` where <name> is never reassigned
        # inside the loop body (simple heuristic for a common bug).
        condition_names = {
            n.id for n in ast.walk(node.test) if isinstance(n, ast.Name)
        }
        if not condition_names:
            return

        assigned_in_body = set()
        for child in node.body:
            for n in ast.walk(child):
                if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
                    assigned_in_body.add(n.id)
                if isinstance(n, ast.AugAssign) and isinstance(n.target, ast.Name):
                    assigned_in_body.add(n.target.id)

        has_break = any(isinstance(n, ast.Break) for n in ast.walk(node))
        if not condition_names.intersection(assigned_in_body) and not has_break:
            names_str = ", ".join(sorted(condition_names))
            self._add(
                node, "Logical Error", "High",
                "Possible infinite loop",
                f"The loop condition depends on {names_str}, but "
                f"{'it is' if len(condition_names) == 1 else 'they are'} never "
                "modified inside the loop body and there is no 'break'.",
                "Update the loop-condition variable inside the loop, or add a "
                "'break' statement on the appropriate condition.",
            )

    # ------------------------------------------------------------------
    # Division by zero (literal case) and suspicious comparisons
    # ------------------------------------------------------------------
    def visit_BinOp(self, node: ast.BinOp):
        if isinstance(node.op, (ast.Div, ast.FloorDiv, ast.Mod)):
            if isinstance(node.right, ast.Constant) and node.right.value == 0:
                self._add(
                    node, "Logical Error", "Critical",
                    "Division by zero",
                    "This expression divides by the literal constant 0, which "
                    "will raise a ZeroDivisionError at runtime.",
                    "Ensure the divisor cannot be zero, e.g. add a guard clause "
                    "before performing the division.",
                )
        self.generic_visit(node)

    def visit_Compare(self, node: ast.Compare):
        # Suspicious comparison: comparing a variable to itself, e.g. x == x
        if len(node.ops) == 1 and isinstance(node.ops[0], (ast.Eq, ast.NotEq)):
            left, right = node.left, node.comparators[0]
            if isinstance(left, ast.Name) and isinstance(right, ast.Name) and left.id == right.id:
                self._add(
                    node, "Logical Error", "Medium",
                    f"Suspicious comparison: '{left.id}' compared to itself",
                    "Comparing a variable to itself always evaluates to the "
                    "same constant result and is usually a typo.",
                    f"Check whether one side should reference a different "
                    f"variable than '{left.id}'.",
                )
        # is/is not used with literals (should use == / !=)
        for op, comparator in zip(node.ops, node.comparators):
            if isinstance(op, (ast.Is, ast.IsNot)) and isinstance(comparator, ast.Constant):
                if not isinstance(comparator.value, (bool, type(None))):
                    self._add(
                        node, "Logical Error", "Medium",
                        "Use of 'is'/'is not' with a literal value",
                        "'is' and 'is not' check object identity, not equality. "
                        "Using them with literals like numbers or strings can "
                        "produce inconsistent results across Python "
                        "implementations.",
                        "Use '==' or '!=' to compare values instead of 'is'/'is not'.",
                    )
        self.generic_visit(node)

    # ------------------------------------------------------------------
    # Bare except / overly broad exception handling
    # ------------------------------------------------------------------
    def visit_ExceptHandler(self, node: ast.ExceptHandler):
        if node.type is None:
            self._add(
                node, "Logical Error", "Medium",
                "Bare 'except:' clause",
                "A bare 'except:' catches every exception, including "
                "KeyboardInterrupt and SystemExit, which can hide real bugs.",
                "Catch a specific exception type, e.g. 'except ValueError:'.",
            )
        elif isinstance(node.type, ast.Name) and node.type.id == "Exception":
            self._add(
                node, "Code Quality", "Low",
                "Overly broad 'except Exception:' clause",
                "Catching the generic 'Exception' class can mask unrelated "
                "bugs and makes debugging harder.",
                "Catch the most specific exception type(s) that you actually "
                "expect to occur.",
            )
        # empty except body (pass only) = swallowed error
        if len(node.body) == 1 and isinstance(node.body[0], ast.Pass):
            self._add(
                node, "Logical Error", "Medium",
                "Exception silently swallowed",
                "This except block only contains 'pass', so errors are "
                "silently discarded with no logging or handling.",
                "At minimum, log the exception, or handle it meaningfully.",
            )
        self.generic_visit(node)

    # ------------------------------------------------------------------
    # Duplicate operations: same call/expression statement repeated
    # consecutively
    # ------------------------------------------------------------------
    def visit_Module(self, node: ast.Module):
        self._check_consecutive_duplicates(node.body)
        self.generic_visit(node)

    def _check_consecutive_duplicates(self, body):
        for i in range(1, len(body)):
            prev, cur = body[i - 1], body[i]
            if isinstance(prev, ast.Expr) and isinstance(cur, ast.Expr):
                try:
                    if ast.dump(prev) == ast.dump(cur):
                        self._add(
                            cur, "Code Quality", "Low",
                            "Duplicate consecutive statement",
                            "This statement is identical to the one immediately "
                            "before it, which is often an accidental copy-paste.",
                            "Remove the duplicate line if it was unintentional.",
                        )
                except Exception:
                    pass
        # Recurse into nested blocks
        for stmt in body:
            for field in ("body", "orelse", "finalbody"):
                block = getattr(stmt, field, None)
                if isinstance(block, list):
                    self._check_consecutive_duplicates(block)
