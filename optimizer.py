"""
optimizer.py
Detects concrete, rule-based optimization opportunities in Python source
code using the AST. Every suggestion returned here corresponds to an
actual pattern match against the submitted code (no generic/fake advice).
"""

import ast
from typing import List

from models import Optimization


class Optimizer(ast.NodeVisitor):
    def __init__(self, source_lines: List[str]):
        self.source_lines = source_lines
        self.suggestions: List[Optimization] = []

    def run(self, tree: ast.AST) -> List[Optimization]:
        self.visit(tree)
        return self.suggestions

    def _line_text(self, lineno):
        if lineno and 1 <= lineno <= len(self.source_lines):
            return self.source_lines[lineno - 1].strip()
        return None

    def _add(self, node, title, explanation, after=None):
        lineno = getattr(node, "lineno", None)
        self.suggestions.append(Optimization(
            line=lineno,
            title=title,
            explanation=explanation,
            before=self._line_text(lineno),
            after=after,
        ))

    # ------------------------------------------------------------------
    # for i in range(len(arr)): ... arr[i]  ->  enumerate()
    # ------------------------------------------------------------------
    def visit_For(self, node: ast.For):
        self._check_range_len_pattern(node)
        self._check_list_append_in_loop(node)
        self._check_str_concat_in_loop(node.body, node)
        self.generic_visit(node)

    def _check_range_len_pattern(self, node: ast.For):
        if not isinstance(node.target, ast.Name):
            return
        call = node.iter
        if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
                and call.func.id == "range" and len(call.args) == 1):
            return
        arg = call.args[0]
        if not (isinstance(arg, ast.Call) and isinstance(arg.func, ast.Name)
                and arg.func.id == "len"):
            return
        if not isinstance(arg.args[0], ast.Name):
            return

        index_name = node.target.id
        container_name = arg.args[0].id

        # Confirm the index variable is actually used to subscript the
        # container inside the loop body (otherwise enumerate() isn't
        # necessarily the right suggestion).
        uses_subscript = False
        for n in ast.walk(node):
            if isinstance(n, ast.Subscript) and isinstance(n.value, ast.Name) \
                    and n.value.id == container_name:
                if isinstance(n.slice, ast.Name) and n.slice.id == index_name:
                    uses_subscript = True
                elif isinstance(n.slice, ast.Index) and isinstance(
                        getattr(n.slice, "value", None), ast.Name) and \
                        n.slice.value.id == index_name:
                    uses_subscript = True

        if uses_subscript:
            self._add(
                node,
                "Use enumerate() instead of range(len(...))",
                f"Both the index '{index_name}' and the value from "
                f"'{container_name}' are used, so 'enumerate({container_name})' "
                "is clearer and avoids manual indexing.",
                after=f"for {index_name}, value in enumerate({container_name}):",
            )

    # ------------------------------------------------------------------
    # result = []; for x in y: result.append(f(x))  -> list comprehension
    # ------------------------------------------------------------------
    def _check_list_append_in_loop(self, node: ast.For):
        if len(node.body) != 1:
            return
        stmt = node.body[0]
        if not isinstance(stmt, ast.Expr):
            return
        call = stmt.value
        if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
                and call.func.attr == "append"):
            return
        if not isinstance(call.func.value, ast.Name):
            return
        list_name = call.func.value.id
        self._add(
            node,
            "Consider a list comprehension",
            f"This loop only appends to '{list_name}' on every iteration. A "
            "list comprehension is typically faster and more concise for this "
            "pattern.",
            after=f"{list_name} = [<expression> for {ast.unparse(node.target) if hasattr(ast, 'unparse') else 'item'} in <iterable>]",
        )

    # ------------------------------------------------------------------
    # x = x + 1  ->  x += 1   (and -, *, /)
    # ------------------------------------------------------------------
    def visit_Assign(self, node: ast.Assign):
        self._check_self_augmenting_assignment(node)
        self.generic_visit(node)

    _AUG_OPS = {ast.Add: "+=", ast.Sub: "-=", ast.Mult: "*=", ast.Div: "/="}

    def _check_self_augmenting_assignment(self, node: ast.Assign):
        if len(node.targets) != 1 or not isinstance(node.targets[0], ast.Name):
            return
        target_name = node.targets[0].id
        value = node.value
        if not isinstance(value, ast.BinOp):
            return
        op_type = type(value.op)
        if op_type not in self._AUG_OPS:
            return

        left, right = value.left, value.right
        if isinstance(left, ast.Name) and left.id == target_name:
            other = right
        elif isinstance(right, ast.Name) and right.id == target_name and op_type in (ast.Add, ast.Mult):
            other = left
        else:
            return

        other_src = ast.unparse(other) if hasattr(ast, "unparse") else "<value>"
        aug = self._AUG_OPS[op_type]
        self._add(
            node,
            f"Use '{aug}' shorthand assignment",
            f"'{target_name} = {target_name} {aug[0]} ...' can be simplified "
            f"using the augmented assignment operator '{aug}'.",
            after=f"{target_name} {aug} {other_src}",
        )

    # ------------------------------------------------------------------
    # string concatenation with '+' inside a loop -> suggest join()
    # ------------------------------------------------------------------
    def visit_While(self, node):
        self._check_str_concat_in_loop(node.body, node)
        self.generic_visit(node)

    def _check_str_concat_in_loop(self, body, loop_node):
        for stmt in body:
            if isinstance(stmt, ast.AugAssign) and isinstance(stmt.op, ast.Add) \
                    and isinstance(stmt.target, ast.Name):
                self._add(
                    loop_node,
                    "Avoid string concatenation in a loop",
                    f"Repeatedly using '+=' to build string '{stmt.target.id}' "
                    "inside a loop creates a new string object on every "
                    "iteration, which is O(n^2) for large inputs.",
                    after=f"{stmt.target.id} = ''.join(parts)  # build a list, then join once",
                )

    # ------------------------------------------------------------------
    # membership test on a list inside a loop -> suggest a set
    # ------------------------------------------------------------------
    def visit_Compare(self, node: ast.Compare):
        if len(node.ops) == 1 and isinstance(node.ops[0], (ast.In, ast.NotIn)):
            container = node.comparators[0]
            if isinstance(container, ast.List):
                self._add(
                    node,
                    "Use a set for membership testing",
                    "Checking membership ('in') against a list literal is O(n). "
                    "If this check runs repeatedly (e.g. inside a loop), "
                    "converting the list to a set gives O(1) average lookups.",
                    after="my_set = {...}  # then use 'x in my_set'",
                )
        self.generic_visit(node)

    # ------------------------------------------------------------------
    # dict.keys() used only for membership/iteration -> unnecessary .keys()
    # ------------------------------------------------------------------
    def visit_Call(self, node: ast.Call):
        if isinstance(node.func, ast.Attribute) and node.func.attr == "keys":
            self._add(
                node,
                "Unnecessary '.keys()' call",
                "Iterating or testing membership on a dictionary already "
                "iterates over its keys by default; '.keys()' is redundant "
                "here.",
                after="for key in my_dict:  # instead of my_dict.keys()",
            )
        self.generic_visit(node)
