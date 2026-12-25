from pathlib import Path

import pytest

from tessera.parser import parse
from tessera.type_checker import analyze

EXAMPLES = Path(__file__).parent.parent / "examples"

# Funkcije koje testovi ispod pozivaju, i promenljive svakog tipa.
HELPERS = (
    "def add(int a, int b) -> int { return a + b; } "
    "def half(float x) -> float { return x / 2.0; } "
    "def log(int x) -> void { return; } "
)
VARIABLES = "int i = 1; float f = 1.0; bool b = True; "


# pomocne funkcije

def errors_in(source):
    """Lista (linija, kolona, poruka) za ceo program."""
    return [(e.line, e.column, e.message) for e in analyze(parse(source))]


def messages(source):
    return [message for _, _, message in errors_in(source)]


def messages_in_main(body):
    return messages(HELPERS + "def main() -> int { " + VARIABLES + body + " return 0; }")


def messages_in_function(return_type, body):
    """Poruke za funkciju g sa datim povratnim tipom, uz ispravan main."""
    function = f"def g(bool c) -> {return_type} {{ {body} }} "
    return messages(function + "def main() -> int { return 0; }")


def load(name):
    return (EXAMPLES / name).read_text(encoding="utf-8")


# primeri

VALID = sorted((EXAMPLES / "ok").glob("*.tsr")) + sorted((EXAMPLES / "holes").glob("*.tsr"))


@pytest.mark.parametrize("path", VALID, ids=lambda p: f"{p.parent.name}/{p.name}")
def test_valid_example_has_no_errors(path):
    assert errors_in(path.read_text(encoding="utf-8")) == []


@pytest.mark.parametrize(
    "name, expected",
    [
        ("mixedType", (7, 13, "value of 'n' must be int, found float")),
        ("noReturn", (1, 1, "not every path through 'add' returns a value")),
        ("nonDecl", (8, 19, "'n' is not declared")),
        ("changingConst", (17, 5, "cannot assign to constant 'SIDES'")),
    ],
)
def test_bad_example(name, expected):
    assert errors_in(load(f"bad/{name}.tsr")) == [expected]


# tipovi izraza (8, 9, 10, 13)

@pytest.mark.parametrize(
    "type_name, value",
    [
        ("int", "i + 2 * 3 - 4 / 2 % 3"),
        ("float", "f + 2.0 * 3.0 - 4.0 / f"),
        ("int", "-i"),
        ("float", "-(f)"),
        ("float", "float(i) + f"),
        ("int", "int(f) + i"),
        ("bool", "i < 2 and f >= 1.0 or not b"),
        ("bool", "i == 1"),
        ("bool", "f != 1.0"),
        ("bool", "b == (i < 2)"),
        ("int", "add(i, add(1, 2))"),
        ("float", "half(float(i))"),
    ],
)
def test_expression_type(type_name, value):
    source = HELPERS + f"def main() -> int {{ {VARIABLES} {type_name} r = {value}; return 0; }}"
    tree = parse(source)
    assert analyze(tree) == []
    assert tree.declarations[-1].body.statements[3].value.resolved_type == type_name


@pytest.mark.parametrize(
    "expression, message",
    [
        ("1 + 2.0", "operands of '+' must both be int or both float, found int and float"),
        ("b * b", "operands of '*' must both be int or both float, found bool and bool"),
        ("f % 2.0", "operands of '%' must be int, found float and float"),
        ("i and b", "operands of 'and' must be bool, found int and bool"),
        ("b or f", "operands of 'or' must be bool, found bool and float"),
        ("b < b", "operands of '<' must both be int or both float, found bool and bool"),
        ("i >= f", "operands of '>=' must both be int or both float, found int and float"),
        ("i == b", "operands of '==' must have the same type, found int and bool"),
        ("log(1) == log(1)", "operands of '==' must have the same type, found void and void"),
        ("log(1) + 1", "operands of '+' must both be int or both float, found void and int"),
        ("not i", "operand of 'not' must be bool, found int"),
        ("-b", "operand of '-' must be int or float, found bool"),
        ("add(1)", "'add' expects 2 argument(s), found 1"),
        ("add(1, 2, 3)", "'add' expects 2 argument(s), found 3"),
        ("add(1, 2.0)", "argument 2 of 'add' must be int, found float"),
        ("half(1)", "argument 1 of 'half' must be float, found int"),
        ("float(f)", "operand of 'float(...)' must be int, found float"),
        ("int(i)", "operand of 'int(...)' must be float, found int"),
        ("int(b)", "operand of 'int(...)' must be float, found bool"),
        ("bool(i)", "cannot convert to bool, only to int or float"),
        ("void(i)", "cannot convert to void, only to int or float"),
    ],
)
def test_expression_error(expression, message):
    assert messages_in_main(expression + ";") == [message]


# naredbe (11, 12, 14)

@pytest.mark.parametrize(
    "body, message",
    [
        ("int x = 1.0;", "value of 'x' must be int, found float"),
        ("float x = 1;", "value of 'x' must be float, found int"),
        ("const bool X = 1;", "value of 'X' must be bool, found int"),
        ("int x = log(1);", "value of 'x' must be int, found void"),
        ("i = f;", "value of 'i' must be int, found float"),
        ("if (i) { }", "condition must be bool, found int"),
        ("if (b) { } elif (f) { }", "condition must be bool, found float"),
        ("while (1) { }", "condition must be bool, found int"),
        ("for (int k = 0; k; k = k + 1) { }", "condition must be bool, found int"),
        ("for (int k = 0; k < 3; k = 1.0) { }", "value of 'k' must be int, found float"),
        ("void x = 1;", "'x' cannot have type void"),
        ("void x = 1; int y = x + 1; x = 2;", "'x' cannot have type void"),
    ],
)
def test_statement_error(body, message):
    assert messages_in_main(body) == [message]


def test_void_parameter():
    assert messages("def g(void x) -> void { } def main() -> int { g(1); return 0; }") == [
        "'x' cannot have type void"
    ]


def test_global_constant_type():
    assert messages("const int X = -1.5; def main() -> int { return X; }") == [
        "value of 'X' must be int, found float"
    ]


# return (15, 16)

@pytest.mark.parametrize(
    "return_type, body",
    [
        ("void", ""),
        ("void", "if (c) { return; }"),
        ("int", "if (c) { return 1; } return 2;"),
        ("int", "if (c) { return 1; } elif (not c) { return 2; } else { return 3; }"),
        ("int", "while (c) { return 1; } return 2;"),
    ],
)
def test_valid_return(return_type, body):
    assert messages_in_function(return_type, body) == []


MISSING = "not every path through 'g' returns a value"


@pytest.mark.parametrize(
    "return_type, body, message",
    [
        ("int", "return 1.0;", "return value of 'g' must be int, found float"),
        ("int", "return;", "'g' must return a value of type int"),
        ("void", "return 1;", "void function 'g' cannot return a value"),
        ("int", "", MISSING),
        ("int", "if (c) { return 1; }", MISSING),
        ("int", "if (c) { return 1; } elif (not c) { return 2; }", MISSING),
        ("int", "if (c) { } else { return 1; }", MISSING),
        ("int", "while (True) { return 1; }", MISSING),
        ("int", "for (int i = 0; i < 3; i = i + 1) { return 1; }", MISSING),
    ],
)
def test_return_error(return_type, body, message):
    assert messages_in_function(return_type, body) == [message]


# break i continue (17)

@pytest.mark.parametrize("keyword", ["break", "continue"])
def test_break_and_continue_need_a_loop(keyword):
    outside = [f"'{keyword}' outside of a loop"]
    assert messages_in_main(f"{keyword};") == outside
    assert messages_in_main(f"if (b) {{ {keyword}; }}") == outside
    assert messages_in_main(f"while (b) {{ }} {keyword};") == outside
    assert messages_in_main(f"while (b) {{ if (b) {{ {keyword}; }} }}") == []
    assert messages_in_main(f"for (i = 0; b; i = 1) {{ while (b) {{ }} {keyword}; }}") == []


# main (18)

@pytest.mark.parametrize(
    "source, message",
    [
        ("", "program must have a function 'main'"),
        ("def f() -> int { return 1; }", "program must have a function 'main'"),
        ("const int main = 1;", "program must have a function 'main'"),
        ("def main(int x) -> int { return x; }", "'main' must have no parameters and return int"),
        ("def main() -> void { }", "'main' must have no parameters and return int"),
    ],
)
def test_main_error(source, message):
    assert messages(source) == [message]


# vise gresaka

@pytest.mark.parametrize(
    "body",
    [
        "int x = (1 + 2.0) * 3;",
        "float x = (1 + 2.0) * 3;",
        "bool x = not (1 + b) and b;",
        "int x = -(not i);",
    ],
)
def test_one_mistake_gives_one_error(body):
    assert len(messages_in_main(body)) == 1


def test_independent_errors_are_all_reported_in_source_order():
    assert messages_in_main("int x = 1.0; x = True; if (x) { }") == [
        "value of 'x' must be int, found float",
        "value of 'x' must be int, found bool",
        "condition must be bool, found int",
    ]


def test_types_are_not_checked_while_names_are_wrong():
    assert messages_in_main("int x = 1.0; y = 2;") == ["'y' is not declared"]


# rupe se za sada propustaju, ali poznati deo izraza se i dalje proverava

@pytest.mark.parametrize(
    "body", ["int x = ?;", "f = ?a * f;", "if (?a < ?b) { }", "add(?, 1);", "b = not ?;"]
)
def test_holes_are_accepted(body):
    assert messages_in_main(body) == []


def test_known_operand_next_to_a_hole_is_checked():
    assert messages_in_main("b + ?;") == [
        "operands of '+' must both be int or both float, found bool"
    ]
