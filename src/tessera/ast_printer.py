"""AstPrinter: ispisuje stablo kao ugnjezdene zagrade

Primer: -1 + 2 * 3 se ispisuje kao  (+ (- 1) (* 2 3))

Izrazi i proste naredbe idu u jednu liniju. Program, funkcija, blok, if,
while i for idu u vise linija, a svako dete u svoj uvucen red.
"""
from textwrap import indent

from tessera.ast_nodes import Visitor


class AstPrinter(Visitor):
    def to_string(self, node):
        return node.accept(self)

    # pomocna metoda
    # Pravi:  (glava
    #           dete1
    #           dete2)
    def _multiline(self, head, children):
        lines = [f"({head}"]
        for child in children:
            lines.append(indent(child.accept(self), "  "))
        return "\n".join(lines) + ")"

    # nivo programa
    def visit_program(self, node):
        return self._multiline("program", node.declarations)

    def visit_function_def(self, node):
        params = " ".join(p.accept(self) for p in node.params)
        return self._multiline(
            f"def {node.name} ({params}) {node.return_type}", [node.body]
        )

    def visit_param(self, node):
        return f"({node.type} {node.name})"

    # naredbe
    def visit_block(self, node):
        return self._multiline("block", node.statements)

    def visit_var_decl(self, node):
        return f"(var {node.type} {node.name} {node.value.accept(self)})"

    def visit_const_decl(self, node):
        return f"(const {node.type} {node.name} {node.value.accept(self)})"

    def visit_assign(self, node):
        return f"(assign {node.name} {node.value.accept(self)})"

    def visit_if(self, node):
        children = [node.then_block]
        if node.else_branch is not None:
            children.append(node.else_branch)
        return self._multiline(f"if {node.condition.accept(self)}", children)

    def visit_while(self, node):
        return self._multiline(f"while {node.condition.accept(self)}", [node.body])

    def visit_for(self, node):
        return self._multiline(
            "for", [node.init, node.condition, node.step, node.body]
        )

    def visit_return(self, node):
        if node.value is None:
            return "(return)"
        return f"(return {node.value.accept(self)})"

    def visit_break(self, node):
        return "(break)"

    def visit_continue(self, node):
        return "(continue)"

    def visit_expr_stmt(self, node):
        return f"(expr {node.expr.accept(self)})"

    # izrazi
    def visit_literal(self, node):
        return str(node.value)

    def visit_variable(self, node):
        return node.name

    def visit_unary(self, node):
        return f"({node.op} {node.operand.accept(self)})"

    def visit_binary(self, node):
        return f"({node.op} {node.left.accept(self)} {node.right.accept(self)})"

    def visit_call(self, node):
        parts = ["call", node.name] + [a.accept(self) for a in node.args]
        return "(" + " ".join(parts) + ")"

    def visit_conversion(self, node):
        return f"(convert {node.target_type} {node.operand.accept(self)})"

    def visit_grouping(self, node):
        return f"(group {node.inner.accept(self)})"

    def visit_hole(self, node):
        return node.name