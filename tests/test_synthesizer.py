"""Synthesizer: koji se izrazi prave za rupu, kojim redom i koji se preskacu."""
from dataclasses import fields, is_dataclass
from itertools import islice
from pathlib import Path

import pytest

from tessera.ast_nodes import Hole
from tessera.ast_printer import AstPrinter
from tessera.parser import parse
from tessera.synthesizer import splits, synthesize
from tessera.type_checker import analyze

HOLE_EXAMPLES = sorted((Path(__file__).parent.parent / "examples" / "holes").glob("*.tsr"))


# pomocne funkcije

def find_holes(node):
    """Sve rupe, svaka kao (rupa, funkcija koja na njeno mesto upisuje izraz)."""
    if isinstance(node, list):
        places = [(item, lambda new, i=i: node.__setitem__(i, new)) for i, item in enumerate(node)]
    elif is_dataclass(node):
        places = [
            (getattr(node, f.name), lambda new, name=f.name: setattr(node, name, new))
            for f in fields(node)
            if f.name not in ("symbol", "visible")
        ]
    else:
        return []
    found = []
    for child, replace in places:
        found += [(child, replace)] if isinstance(child, Hole) else find_holes(child)
    return found


def analyzed(source):
    program = parse(source)
    assert [str(error) for error in analyze(program)] == []
    return program


def show(expr):
    return AstPrinter().to_string(expr)


def guesses(source, max_size):
    """Izrazi za jedinu rupu u programu, kao tekst."""
    ((hole, _),) = find_holes(analyzed(source))
    return [show(expr) for expr in synthesize(hole, max_size)]


def size_of(expr):
    if isinstance(expr, list):
        return sum(size_of(item) for item in expr)
    if not is_dataclass(expr):
        return 0
    return 1 + sum(size_of(getattr(expr, f.name)) for f in fields(expr) if f.name != "symbol")


def in_f(params, return_type="int", before=""):
    return (
        f"{before} def f({params}) -> {return_type} {{ return ?; }} "
        "def main() -> int { return 0; }"
    )


# velicina 1

@pytest.mark.parametrize(
    "return_type, expected",
    [
        ("int", ["n", "m", "0", "1"]),
        ("float", ["x", "0.0", "1.0"]),
        ("bool", ["b", "True", "False"]),
    ],
)
def test_size_one_has_names_of_the_right_type_and_literals(return_type, expected):
    source = in_f("int n, float x, int m, bool b", return_type)
    assert guesses(source, 1) == expected


def test_global_constants_are_used():
    assert guesses(in_f("float r", "float", "const float PI = 3.14;"), 1) == [
        "r", "PI", "0.0", "1.0",
    ]


def test_shadowed_name_is_used_only_with_the_inner_type():
    source = (
        "def main() -> int { int x = 1; "
        "if (True) { float x = 1.0; return ?; } return x; }"
    )
    assert guesses(source, 1) == ["0", "1"]


# vece velicine

def test_all_int_expressions_up_to_size_three():
    names = guesses("def main() -> int { int n = 5; int m = 7; return ?; }", 3)
    assert names == [
        "n", "m", "0", "1",
        "(- n)", "(- m)", "(- 1)",
        "(+ n n)", "(* n n)",
        "(+ n m)", "(- n m)", "(* n m)", "(/ n m)", "(% n m)",
        "(+ n 1)", "(- n 1)",
        "(- m n)", "(/ m n)", "(% m n)",
        "(+ m m)", "(* m m)",
        "(+ m 1)", "(- m 1)",
        "(- 1 n)", "(/ 1 n)", "(% 1 n)",
        "(- 1 m)", "(/ 1 m)", "(% 1 m)",
    ]


def test_conversions_go_both_ways():
    assert "(convert float n)" in guesses(in_f("int n", "float"), 2)
    assert "(convert int x)" in guesses(in_f("float x", "int"), 2)


def test_bool_expressions_use_comparisons_and_logic():
    found = guesses(in_f("int i, int n, bool a, bool b", "bool"), 3)
    for expected in ("(< i n)", "(> i 0)", "(!= i n)", "(not a)", "(and a b)", "(== a b)"):
        assert expected in found


def test_int_and_float_are_never_mixed():
    found = guesses(in_f("int n, float x", "bool"), 3)
    assert "(< n x)" not in found
    assert "(< x n)" not in found


# pozivi funkcija

def test_calls_combine_arguments_of_the_right_types():
    source = in_f("float x, int n", "int", "def g(int a, float b) -> int { return a; }")
    found = guesses(source, 3)
    assert "(call g n x)" in found
    assert "(call g 0 x)" in found
    assert "(call g x n)" not in found


def test_call_without_arguments_has_size_one():
    assert "(call g)" in guesses(in_f("", "int", "def g() -> int { return 7; }"), 1)


def test_recursive_call_is_allowed():
    assert "(call f n)" in guesses(in_f("int n"), 2)


def test_main_and_void_functions_are_never_called():
    found = guesses(in_f("int n", "int", "def v() -> void { return; }"), 3)
    assert not any("call main" in text or "call v" in text for text in found)


# beskorisni izrazi

@pytest.mark.parametrize(
    "return_type, useless",
    [
        ("int", ["(+ n 0)", "(+ 1 n)", "(* n 1)", "(* n 0)", "(- n n)", "(/ n 0)", "(% n 0)"]),
        ("int", ["(% n 1)", "(- 0 n)", "(+ 0 1)", "(- 0)", "(- (- n))", "(+ (- n) n)"]),
        ("int", ["(convert int 1.0)", "(convert int (convert float n))"]),
        ("float", ["(/ x 0.0)", "(/ x 1.0)", "(convert float 1)", "(+ 1.0 x)"]),
        ("bool", ["(< n n)", "(< 0 n)", "(< 0 1)", "(not True)", "(== b True)", "(and b b)"]),
        ("bool", ["(not (not b))", "(not (< n 0))"]),
    ],
)
def test_useless_expressions_are_skipped(return_type, useless):
    found = guesses(in_f("int n, float x, bool b", return_type), 4)
    assert [text for text in useless if text in found] == []


def test_float_of_int_of_float_is_kept_because_it_truncates():
    assert "(convert float (convert int x))" in guesses(in_f("float x", "float"), 3)


# svojstva koja vaze za sve izraze

@pytest.mark.parametrize("path", HOLE_EXAMPLES, ids=lambda p: p.name)
def test_every_expression_fits_in_the_hole(path):
    source = path.read_text(encoding="utf-8")
    for number in range(len(find_holes(parse(source)))):
        program = analyzed(source)
        hole, replace = find_holes(program)[number]
        for expr in synthesize(hole, 3):
            replace(expr)
            assert analyze(program) == [], show(expr)
            assert expr.resolved_type == hole.resolved_type


@pytest.mark.parametrize("return_type", ["int", "float", "bool"])
def test_expressions_are_unique_and_ordered_by_size(return_type):
    source = in_f("int n, float x, bool b", return_type)
    ((hole, _),) = find_holes(analyzed(source))
    found = list(synthesize(hole, 4))
    sizes = [size_of(expr) for expr in found]
    assert sizes == sorted(sizes)
    assert set(sizes) == {1, 2, 3, 4}
    texts = [show(expr) for expr in found]
    assert len(texts) == len(set(texts))


def test_new_nodes_get_the_position_of_the_hole():
    ((hole, _),) = find_holes(analyzed("def main() -> int {\n    return ?;\n}"))
    assert {(e.line, e.column) for e in synthesize(hole, 3)} == {(2, 12)}


# granice

def test_larger_sizes_are_not_built_until_needed():
    ((hole, _),) = find_holes(analyzed(in_f("int n, int m")))
    first = list(islice(synthesize(hole, max_size=1000), 3))
    assert [show(expr) for expr in first] == ["n", "m", "0"]


def test_max_size_zero_gives_nothing():
    assert guesses(in_f("int n"), 0) == []


def test_hole_without_a_type_is_rejected():
    hole = Hole("?h", line=1, column=1)
    with pytest.raises(ValueError, match="has no type"):
        list(synthesize(hole))


@pytest.mark.parametrize(
    "total, parts, expected",
    [(0, 0, [()]), (1, 0, []), (3, 1, [(3,)]), (3, 2, [(1, 2), (2, 1)]), (1, 2, [])],
)
def test_splits(total, parts, expected):
    assert splits(total, parts) == expected
