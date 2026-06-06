import ast
import operator


class ConditionError(ValueError):
    pass


class SafeConditionEvaluator:
    _binary_ops = {
        ast.Add: operator.add,
        ast.Sub: operator.sub,
        ast.Mult: operator.mul,
        ast.Div: operator.truediv,
        ast.FloorDiv: operator.floordiv,
        ast.Mod: operator.mod,
        ast.BitAnd: operator.and_,
        ast.BitOr: operator.or_,
        ast.BitXor: operator.xor,
        ast.LShift: operator.lshift,
        ast.RShift: operator.rshift,
    }
    _unary_ops = {
        ast.UAdd: operator.pos,
        ast.USub: operator.neg,
        ast.Not: operator.not_,
        ast.Invert: operator.invert,
    }
    _compare_ops = {
        ast.Eq: operator.eq,
        ast.NotEq: operator.ne,
        ast.Lt: operator.lt,
        ast.LtE: operator.le,
        ast.Gt: operator.gt,
        ast.GtE: operator.ge,
    }

    def evaluate(self, expression, names):
        if not expression or not expression.strip():
            return True
        scoped_names = {"true": True, "false": False, "True": True, "False": False}
        scoped_names.update(names)
        try:
            tree = ast.parse(expression, mode="eval")
        except SyntaxError as exc:
            raise ConditionError(f"Invalid condition syntax: {exc.msg}") from exc
        return bool(self._eval_node(tree.body, scoped_names))

    def _eval_node(self, node, names):
        if isinstance(node, ast.Constant):
            if isinstance(node.value, (bool, int, float)):
                return node.value
            raise ConditionError("Only boolean and numeric literals are supported.")

        if isinstance(node, ast.Name):
            if node.id in names:
                return names[node.id]
            raise ConditionError(f"Unknown name '{node.id}'")

        if isinstance(node, ast.BoolOp):
            if isinstance(node.op, ast.And):
                for value in node.values:
                    if not bool(self._eval_node(value, names)):
                        return False
                return True
            if isinstance(node.op, ast.Or):
                for value in node.values:
                    if bool(self._eval_node(value, names)):
                        return True
                return False
            raise ConditionError("Unsupported boolean operator.")

        if isinstance(node, ast.BinOp):
            op_type = type(node.op)
            if op_type not in self._binary_ops:
                raise ConditionError("Unsupported arithmetic operator.")
            left = self._eval_node(node.left, names)
            right = self._eval_node(node.right, names)
            return self._binary_ops[op_type](left, right)

        if isinstance(node, ast.UnaryOp):
            op_type = type(node.op)
            if op_type not in self._unary_ops:
                raise ConditionError("Unsupported unary operator.")
            return self._unary_ops[op_type](self._eval_node(node.operand, names))

        if isinstance(node, ast.Compare):
            left = self._eval_node(node.left, names)
            for op, comparator in zip(node.ops, node.comparators):
                op_type = type(op)
                if op_type not in self._compare_ops:
                    raise ConditionError("Unsupported comparison operator.")
                right = self._eval_node(comparator, names)
                if not self._compare_ops[op_type](left, right):
                    return False
                left = right
            return True

        raise ConditionError("Unsupported expression element.")
