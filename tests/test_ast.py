import pytest

from tessera.ast_nodes import (
    Binary, Block, Call, Conversion, FunctionDef, Grouping, Hole, If, Literal,
    Param, Return, Unary, Variable, Visitor,
)
from tessera.ast_printer import AstPrinter

# Pomoćne funkcije: pozicija nam u ovim testovima nije bitna.
POS = dict(line=1, column=1)


def num(value):
    return Literal(value, "int", **POS)


def var(name):
    return Variable(name, **POS)


def show(node):
    return AstPrinter().to_string(node)


def test_unary_minus_binds_tighter_than_plus_and_times():
    # -1 + 2 * 3
    tree = Binary(
        "+",
        Unary("-", num(1), **POS),
        Binary("*", num(2), num(3), **POS),
        **POS,
    )
    assert show(tree) == "(+ (- 1) (* 2 3))"


def test_call_conversion_grouping_and_hole():
    tree = Call(
        "add",
        [
            Hole("?h", **POS),
            Conversion("int", Grouping(var("x"), **POS), **POS),
        ],
        **POS,
    )
    assert show(tree) == "(call add ?h (convert int (group x)))"


def test_function_with_if_else_is_printed_in_several_lines():
    body = Block(
        [
            If(
                Binary("<", var("a"), var("b"), **POS),
                Block([Return(var("b"), **POS)], **POS),
                Block([Return(var("a"), **POS)], **POS),
                **POS,
            )
        ],
        **POS,
    )
    func = FunctionDef(
        "max",
        [Param("int", "a", **POS), Param("int", "b", **POS)],
        "int",
        body,
        **POS,
    )
    assert show(func) == (
        "(def max ((int a) (int b)) int\n"
        "  (block\n"
        "    (if (< a b)\n"
        "      (block\n"
        "        (return b))\n"
        "      (block\n"
        "        (return a)))))"
    )


def test_node_remembers_its_position():
    node = Literal(5, "int", line=3, column=7)
    assert (node.line, node.column) == (3, 7)


def test_resolved_type_starts_empty():
    assert num(1).resolved_type is None


def test_visitor_without_visit_method_raises_clear_error():
    class Empty(Visitor):
        pass

    with pytest.raises(NotImplementedError):
        num(1).accept(Empty())