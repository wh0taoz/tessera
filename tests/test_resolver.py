from pathlib import Path

import pytest

from tessera.parser import parse
from tessera.resolver import resolve

EXAMPLES = Path(__file__).parent.parent / "examples"


# pomocne funkcije

def errors_in(source):
    """Lista (linija, kolona, poruka) za ceo program."""
    return [(e.line, e.column, e.message) for e in resolve(parse(source))]


def messages_in_main(body):
    """Samo poruke, za naredbe unutar main."""
    return [message for _, _, message in errors_in("def main() -> int { " + body + " }")]


def load(name):
    return (EXAMPLES / name).read_text(encoding="utf-8")


# primeri

VALID = sorted((EXAMPLES / "ok").glob("*.tsr")) + sorted((EXAMPLES / "holes").glob("*.tsr"))


@pytest.mark.parametrize("path", VALID, ids=lambda p: f"{p.parent.name}/{p.name}")
def test_valid_example_has_no_errors(path):
    assert errors_in(path.read_text(encoding="utf-8")) == []


def test_undeclared_example():
    assert errors_in(load("bad/nonDecl.tsr")) == [(8, 19, "'n' is not declared")]


def test_changing_const_example():
    assert errors_in(load("bad/changingConst.tsr")) == [
        (17, 5, "cannot assign to constant 'SIDES'")
    ]


@pytest.mark.parametrize("name", ["mixedType", "noReturn"])
def test_type_errors_are_left_to_the_type_checker(name):
    assert errors_in(load(f"bad/{name}.tsr")) == []


# ispravni programi

@pytest.mark.parametrize(
    "body",
    [
        "int x = 1; if (True) { int x = 2; x = 3; }",                # zaklanjanje (2)
        "int x = 1; while (x < 2) { x = 2; }",                       # spoljasnje ime (1)
        "if (True) { int x = 1; } else { int x = 2; }",              # odvojeni blokovi
        "for (int i = 0; i < 3; i = i + 1) { } "
        "for (int i = 0; i < 3; i = i + 1) { }",                      # svaka petlja svoj opseg (4)
        "int main = 1; main = 2;",                                   # lokalno ime zaklanja funkciju
    ],
)
def test_valid_scoping(body):
    assert messages_in_main(body) == []


def test_functions_can_be_called_before_definition_and_recursively():
    source = "def main() -> int { return f(1); } def f(int n) -> int { return f(n); }"
    assert errors_in(source) == []


@pytest.mark.parametrize("value", ["1", "-1", "-2.5", "True"])
def test_global_constant_literals(value):
    assert errors_in(f"const int X = {value};") == []


def test_local_constant_may_use_any_expression():
    assert messages_in_main("int x = 1; const int Y = x + 1;") == []


# greske

@pytest.mark.parametrize(
    "body, message",
    [
        ("int x = 1; int x = 2;", "'x' is already declared on line 1"),
        ("int x = 1; const int x = 2;", "'x' is already declared on line 1"),
        ("int x = x;", "'x' is not declared"),
        ("x = 1;", "'x' is not declared"),
        ("if (True) { int x = 1; } x = 2;", "'x' is not declared"),
        ("for (int i = 0; i < 3; i = i + 1) { } return i;", "'i' is not declared"),
        ("const int X = 1; X = 2;", "cannot assign to constant 'X'"),
        ("main = 1;", "cannot assign to function 'main'"),
        ("return main;", "'main' is a function and must be called"),
        ("return g();", "'g' is not declared"),
        ("int x = 1; return x();", "'x' is a variable, not a function"),
        ("return -(float(y) * 2.0);", "'y' is not declared"),
        ("return main(z);", "'z' is not declared"),
    ],
)
def test_error_in_body(body, message):
    assert messages_in_main(body) == [message]


@pytest.mark.parametrize(
    "source, line, column, message",
    [
        ("def f() -> int { }\ndef f() -> int { }", 2, 1, "'f' is already declared on line 1"),
        ("def f() -> int { }\nconst int f = 1;", 2, 1, "'f' is already declared on line 1"),
        ("def f(int a, int a) -> int { }", 1, 14, "'a' is already declared on line 1"),
        ("def f(int a) -> int { int a = 1; }", 1, 23, "'a' is already declared on line 1"),
        ("def f() -> int { return X; }\nconst int X = 1;", 1, 25, "'X' is not declared"),
    ],
)
def test_error_position(source, line, column, message):
    assert errors_in(source) == [(line, column, message)]


@pytest.mark.parametrize("value", ["1 + 2", "f()", "?h", "(1)", "-True", "Y"])
def test_global_constant_must_be_a_literal(value):
    [(_, _, message)] = errors_in(f"const int X = {value};")
    assert message == "global constant 'X' must be initialized with a literal"


def test_all_errors_are_reported_in_source_order():
    assert messages_in_main("a = 1; int x = b; x = c;") == [
        "'a' is not declared", "'b' is not declared", "'c' is not declared",
    ]


# veza upotrebe i deklaracije

def test_uses_point_to_the_nearest_declaration():
    tree = parse(
        "def f(int x) -> int {\n"
        "    if (True) { float x = 1.0; x = 2.0; }\n"
        "    return f(x);\n"
        "}"
    )
    assert resolve(tree) == []
    if_stmt, return_stmt = tree.declarations[0].body.statements

    inner = if_stmt.then_block.statements[1].symbol
    assert (inner.kind, inner.type, inner.line) == ("variable", "float", 2)

    call = return_stmt.value
    assert (call.symbol.kind, call.symbol.type) == ("function", "int")
    assert call.symbol.param_types == ("int",)
    assert (call.args[0].symbol.kind, call.args[0].symbol.type) == ("parameter", "int")
