import re
from pathlib import Path

import pytest

from tessera.interpreter import InterpreterError, int_div, int_mod, interpret
from tessera.parser import parse
from tessera.type_checker import analyze

EXAMPLES = Path(__file__).parent.parent / "examples"


# pomocne funkcije

def run(source):
    return interpret(parse(source))


def main_returns(body, helpers=""):
    """Vrednost koju vrati main sa datim telom (helpers: dodatne funkcije/konstante)."""
    return run(helpers + " def main() -> int { " + body + " }")


# primeri 
# Svaki kompletan primer u examples/ok/ treba da ima komentar "# expect: N" sa
# vrednoscu koju main treba da vrati. Primeri bez tog komentara se preskacu.

EXPECT = re.compile(r"#\s*expect:\s*(-?\d+)")
OK_FILES = sorted((EXAMPLES / "ok").glob("*Ok.tsr"))
HOLE_FILES = sorted((EXAMPLES / "holes").glob("*.tsr"))


@pytest.mark.parametrize("path", OK_FILES, ids=lambda p: p.name)
def test_ok_example_returns_expected_value(path):
    source = path.read_text(encoding="utf-8")
    match = EXPECT.search(source)
    if match is None:
        pytest.skip("add a line '# expect: N' to this example")
    program = parse(source)
    assert analyze(program) == []
    assert interpret(program) == int(match.group(1))


@pytest.mark.parametrize("path", HOLE_FILES, ids=lambda p: p.name)
def test_example_with_holes_cannot_be_run(path):
    with pytest.raises(InterpreterError, match="hole"):
        interpret(parse(path.read_text(encoding="utf-8")))


# aritmetika

@pytest.mark.parametrize(
    "expression, expected",
    [
        ("1 + 2 * 3", 7),
        ("-1 + 2 * 3", 5),
        ("(1 + 2) * 3", 9),
        ("10 - 3 - 2", 5),                 # levo asocijativno
        ("7 / 2", 3),
        ("-7 / 2", -3),                    # odseca ka nuli, Python // bi dao -4
        ("7 / -2", -3),
        ("-7 / -2", 3),
        ("7 % 3", 1),
        ("-7 % 3", -1),                    # znak ostatka prati deljenik
        ("7 % -3", 1),
        ("int(3.99)", 3),
        ("int(-3.99)", -3),
        ("int(float(7) / 2.0 * 10.0)", 35),
        ("int(2.5 * 2.0 - 1.0)", 4),
    ],
)
def test_arithmetic(expression, expected):
    assert main_returns(f"return {expression};") == expected


@pytest.mark.parametrize("a, b", [(7, 2), (-7, 2), (7, -2), (-7, -2), (6, 3), (0, 5)])
def test_int_division_identity(a, b):
    assert int_div(a, b) * b + int_mod(a, b) == a


@pytest.mark.parametrize("expression", ["1 / 0", "1 % 0", "int(1.0 / 0.0)", "int(1.0 / (1.0 - 1.0))"])
def test_division_by_zero(expression):
    with pytest.raises(InterpreterError, match="division by zero"):
        main_returns(f"return {expression};")


def test_division_by_zero_reports_position():
    with pytest.raises(InterpreterError) as info:
        run("def main() -> int {\n    return 1 / 0;\n}")
    assert (info.value.line, info.value.column) == (2, 12)


# logika 

BOOM = "def boom() -> bool { return 1 / 0 == 0; }"


def test_and_or_short_circuit():
    assert main_returns("if (False and boom()) { return 1; } return 2;", BOOM) == 2
    assert main_returns("if (True or boom()) { return 1; } return 2;", BOOM) == 1


def test_and_or_evaluate_right_side_when_needed():
    with pytest.raises(InterpreterError):
        main_returns("if (True and boom()) { return 1; } return 2;", BOOM)
    with pytest.raises(InterpreterError):
        main_returns("if (False or boom()) { return 1; } return 2;", BOOM)


@pytest.mark.parametrize(
    "condition, expected",
    [
        ("not False", 1),
        ("1 < 2 and 2 < 3", 1),
        ("1 == 2 or 2 == 2", 1),
        ("1.5 >= 1.5", 1),
        ("True != False", 1),
        ("not (1 <= 0)", 1),
        ("1 > 2", 0),
    ],
)
def test_conditions(condition, expected):
    assert main_returns(f"if ({condition}) {{ return 1; }} return 0;") == expected


# tok izvrsavanja 

def test_elif_chain():
    helpers = (
        "def pick(int n) -> int { if (n < 0) { return 1; } elif (n == 0) { return 2; } "
        "elif (n < 10) { return 3; } else { return 4; } }"
    )
    results = [main_returns(f"return pick({n});", helpers) for n in (-5, 0, 5, 50)]
    assert results == [1, 2, 3, 4]


def test_while_with_break_and_continue():
    body = (
        "int i = 0; int total = 0; "
        "while (True) { i = i + 1; if (i > 10) { break; } "
        "if (i % 2 == 0) { continue; } total = total + i; } return total;"
    )
    assert main_returns(body) == 25          # 1 + 3 + 5 + 7 + 9


def test_continue_in_for_still_runs_the_step():
    body = (
        "int total = 0; "
        "for (int i = 0; i < 5; i = i + 1) { if (i == 2) { continue; } total = total + i; } "
        "return total;"
    )
    assert main_returns(body) == 8           # 0 + 1 + 3 + 4


def test_break_leaves_only_the_inner_loop():
    body = (
        "int count = 0; "
        "for (int i = 0; i < 3; i = i + 1) { "
        "  for (int j = 0; j < 10; j = j + 1) { if (j == 2) { break; } count = count + 1; } "
        "} return count;"
    )
    assert main_returns(body) == 6


def test_return_from_inside_nested_loops():
    helpers = (
        "def find() -> int { for (int i = 0; i < 10; i = i + 1) { "
        "while (True) { if (i == 3) { return i; } break; } } return -1; }"
    )
    assert main_returns("return find();", helpers) == 3


def test_void_function_returns_nothing():
    helpers = "def noop(int x) -> void { if (x > 0) { return; } }"
    assert main_returns("noop(1); noop(0); return 7;", helpers) == 7


# opsezi i funkcije

def test_inner_block_shadows_and_outer_value_survives():
    assert main_returns("int x = 1; if (True) { int x = 2; x = 3; } return x;") == 1


def test_inner_block_assigns_outer_variable():
    assert main_returns("int x = 1; if (True) { x = 5; } return x;") == 5


def test_for_variable_is_scoped_to_the_loop():
    body = (
        "int i = 100; "
        "for (int i = 0; i < 3; i = i + 1) { } "
        "return i;"
    )
    assert main_returns(body) == 100


def test_each_call_gets_its_own_variables():
    helpers = "def f(int n) -> int { int local = n * 10; if (n > 0) { f(n - 1); } return local; }"
    assert main_returns("return f(3);", helpers) == 30


def test_function_sees_globals_but_not_callers_locals():
    helpers = "const int K = 3; def f() -> int { return K; }"
    assert main_returns("int K2 = 5; return f() + K2;", helpers) == 8


def test_local_const():
    assert main_returns("const int Y = 4; return Y * 2;") == 8


def test_arguments_are_evaluated_left_to_right_in_callers_environment():
    helpers = "def sub(int a, int b) -> int { return a - b; }"
    assert main_returns("int a = 10; int b = 3; return sub(b, a);", helpers) == -7


def test_recursion():
    helpers = "def fib(int n) -> int { if (n < 2) { return n; } return fib(n - 1) + fib(n - 2); }"
    assert main_returns("return fib(10);", helpers) == 55


def test_functions_can_be_called_before_they_are_defined():
    source = "def main() -> int { return later(); } def later() -> int { return 9; }"
    assert run(source) == 9


# greske u toku izvrsavanja 

def test_hole_is_a_runtime_error_with_its_name_and_position():
    with pytest.raises(InterpreterError, match=r"line 1, column 32: hole \?h"):
        run("def main() -> int { return 1 + ?h; }")


def test_hole_in_code_that_never_runs_is_not_an_error():
    assert main_returns("if (False) { return ?h; } return 1;") == 1


def test_infinite_recursion_gives_a_clear_error():
    helpers = "def f(int n) -> int { return f(n + 1); }"
    with pytest.raises(InterpreterError, match="maximum call depth"):
        main_returns("return f(0);", helpers)


def test_deep_but_finite_recursion_works():
    helpers = "def down(int n) -> int { if (n == 0) { return 0; } return 1 + down(n - 1); }"
    assert main_returns("return down(300);", helpers) == 300


def test_missing_main():
    with pytest.raises(InterpreterError, match="no function 'main'"):
        run("def f() -> int { return 1; }")