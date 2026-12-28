"""Rupe: ocekivani tip, imena koja se vide i greske iz pravila 19."""
from dataclasses import fields, is_dataclass
from pathlib import Path

import pytest

from tessera.parser import parse
from tessera.type_checker import analyze

EXAMPLES = Path(__file__).parent.parent / "examples"

HELPERS = (
    "def add(int a, int b) -> int { return a + b; } "
    "def half(float x) -> float { return x / 2.0; } "
)
VARIABLES = "int i = 1; float f = 1.0; bool b = True; "


# pomocne funkcije

def find_holes(node):
    """Sve rupe u stablu, redom kojim su napisane."""
    if isinstance(node, list):
        return [hole for item in node for hole in find_holes(item)]
    if not is_dataclass(node):
        return []
    if type(node).__name__ == "Hole":
        return [node]
    return [
        hole
        for field in fields(node)
        if field.name != "symbol"
        for hole in find_holes(getattr(node, field.name))
    ]


def in_main(body):
    return HELPERS + "def main() -> int { " + VARIABLES + body + " return 0; }"


def analyzed(source):
    """Rupe iz programa koji mora biti bez gresaka."""
    program = parse(source)
    assert [str(error) for error in analyze(program)] == []
    return find_holes(program)


def types_in_main(body):
    return [hole.resolved_type for hole in analyzed(in_main(body))]


def messages_in_main(body):
    return [error.message for error in analyze(parse(in_main(body)))]


def visible_names(source):
    """Imena koja vidi jedina rupa u programu."""
    (hole,) = analyzed(source)
    return [symbol.name for symbol in hole.visible]


# ocekivani tip

@pytest.mark.parametrize(
    "body, expected",
    [
        # naredbe
        ("int x = ?;", ["int"]),
        ("const float X = ?;", ["float"]),
        ("b = ?;", ["bool"]),
        ("return ?;", ["int"]),
        ("if (?) { } elif (?) { }", ["bool", "bool"]),
        ("while (?) { }", ["bool"]),
        ("for (int k = ?; ?; k = ?) { }", ["int", "bool", "int"]),
        # pozivi i konverzije
        ("add(?, ?);", ["int", "int"]),
        ("half(?);", ["float"]),
        ("f = float(?);", ["int"]),
        ("i = int(?);", ["float"]),
        # tip odredjuje drugi operand, sa bilo koje strane
        ("f = ? * f;", ["float"]),
        ("i + ?;", ["int"]),
        ("b = ? < f;", ["float"]),
        ("b = b == ?;", ["bool"]),
        # tip odredjuje sam operator
        ("? % ?;", ["int", "int"]),
        ("b = ? and ?;", ["bool", "bool"]),
        ("not ?;", ["bool"]),
        # tip dolazi spolja, kroz vise nivoa
        ("f = ? + ?;", ["float", "float"]),
        ("i = -(? - (? * -?));", ["int", "int", "int"]),
        ("? + ? + f;", ["float", "float"]),
        ("b = ? + ? < i;", ["int", "int"]),
        ("b = f > ? / ?;", ["float", "float"]),
        ("b = (?) or i == ?;", ["bool", "int"]),
    ],
)
def test_expected_type(body, expected):
    assert types_in_main(body) == expected


def test_type_is_also_stored_in_the_expressions_around_the_hole():
    program = parse("def main() -> int { return -(?a + ?b); }")
    assert analyze(program) == []
    minus = program.declarations[0].body.statements[0].value
    group = minus.operand
    assert [e.resolved_type for e in (minus, group, group.inner)] == ["int"] * 3


def test_analyzing_twice_gives_the_same_result():
    program = parse(in_main("f = ?a + ?b;"))
    assert analyze(program) == analyze(program) == []
    assert [hole.resolved_type for hole in find_holes(program)] == ["float", "float"]


@pytest.mark.parametrize(
    "name, expected",
    [
        ("add", [("?h", "int")]),
        ("circle", [("?r_expr", "float"), ("?n", "int")]),
        ("count", [("?cond", "bool"), ("?step", "int"), ("?", "int")]),
        ("max", [("?then_branch", "int"), ("?else_branch", "int")]),
    ],
)
def test_examples(name, expected):
    holes = analyzed((EXAMPLES / "holes" / f"{name}.tsr").read_text(encoding="utf-8"))
    assert [(hole.name, hole.resolved_type) for hole in holes] == expected


# kontekst ne odredjuje tip

@pytest.mark.parametrize(
    "body, holes",
    [
        ("?;", "?"),
        ("(?a);", "?a"),
        ("-?a;", "?a"),
        ("?a + ?b;", "?a and ?b"),
        ("b = ?a == ?b;", "?a and ?b"),
        ("if (?a < ?b) { }", "?a and ?b"),
        ("b = ?a + ?b != ?c;", "?a and ?b and ?c"),
    ],
)
def test_undetermined_type_is_an_error(body, holes):
    assert messages_in_main(body) == [f"cannot determine the type of {holes}"]


def test_undetermined_error_points_to_the_first_hole():
    (error,) = analyze(parse("def main() -> int {\n    bool c = ?a == ?b;\n    return 0;\n}"))
    assert (error.line, error.column) == (2, 14)


# rupa u izrazu koji nikako ne moze da ima trazeni tip

@pytest.mark.parametrize(
    "body, message",
    [
        ("b = ? + ?;", "value of 'b' must be bool, found int or float"),
        ("if (-?) { }", "condition must be bool, found int or float"),
        ("not (? + ?);", "operand of 'not' must be bool, found int or float"),
        ("b and -?;", "operands of 'and' must be bool, found int or float"),
        ("b == -?;", "operands of '==' must have the same type, found int or float"),
        ("b + ?;", "operands of '+' must both be int or both float, found bool"),
    ],
)
def test_impossible_type_is_an_error(body, message):
    assert messages_in_main(body) == [message]


@pytest.mark.parametrize("body", ["(1 + 2.0) + ?;", "b = (1 + 2.0) == ?;", "add(?);"])
def test_hole_next_to_an_error_does_not_add_another(body):
    assert len(messages_in_main(body)) == 1


# imena koja se vide

def test_visible_names_go_from_inner_to_outer_scope():
    source = (
        "const int G = 1; "
        "def main() -> int { int x = 1; if (True) { int y = 2; return ?; } return x; }"
    )
    assert visible_names(source) == ["y", "x", "main", "G"]


def test_parameters_and_later_functions_are_visible():
    source = "def f(int p) -> int { return ?; } def main() -> int { return f(1); }"
    assert visible_names(source) == ["p", "f", "main"]


def test_later_declarations_are_not_visible():
    source = "def main() -> int { int x = ?; int y = 1; return x; } const int G = 1;"
    assert visible_names(source) == ["main"]


def test_names_from_closed_scopes_and_other_functions_are_not_visible():
    source = (
        "def f(int p) -> int { return p; } "
        "def main() -> int { if (True) { int x = 1; } "
        "for (int i = 0; i < 1; i = i + 1) { } return ?; }"
    )
    assert visible_names(source) == ["f", "main"]


def test_for_variable_is_visible_in_the_loop():
    source = "def main() -> int { for (int i = 0; i < 1; i = ?) { int x = 1; } return 0; }"
    assert visible_names(source) == ["i", "main"]


def test_shadowed_name_appears_once_with_the_inner_type():
    source = "def main() -> int { int x = 1; if (True) { float x = 1.0; return ?; } return x; }"
    (hole,) = analyzed(source)
    assert [(s.name, s.type) for s in hole.visible] == [("x", "float"), ("main", "int")]


def test_visible_symbols_keep_kind_and_parameter_types():
    source = (
        "const float G = 1.0; def f(int p, bool q) -> float { return G; } "
        "def main() -> int { return ?; }"
    )
    (hole,) = analyzed(source)
    symbols = {s.name: (s.kind, s.type, s.param_types) for s in hole.visible}
    assert symbols == {
        "f": ("function", "float", ("int", "bool")),
        "main": ("function", "int", ()),
        "G": ("constant", "float", ()),
    }
