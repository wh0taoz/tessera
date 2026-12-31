"""Ranker: koji izraz ide ispred kog, i zasto."""
from pathlib import Path

import pytest

from tessera.ast_nodes import Hole
from tessera.ast_printer import AstPrinter
from tessera.parser import parse
from tessera.ranker import find_place, rank, walk
from tessera.synthesizer import synthesize
from tessera.type_checker import analyze

EXAMPLES = Path(__file__).parent.parent / "examples" / "holes"
MAIN = " def main() -> int { return 0; }"


# pomocne funkcije

def analyzed(source):
    """Program bez gresaka i sve rupe u njemu, redom."""
    program = parse(source)
    assert [str(error) for error in analyze(program)] == []
    return program, [node for node in walk(program) if isinstance(node, Hole)]


def show(expr):
    return AstPrinter().to_string(expr)


def ranked(source, max_size=3):
    """Predlozi za jedinu rupu u programu, kao tekst."""
    program, (hole,) = analyzed(source)
    return [show(expr) for expr in rank(program, hole, max_size)]


def assert_order(found, *expected):
    """Navedeni predlozi postoje i idu bas tim redom (izmedju sme da bude drugih)."""
    positions = [found.index(text) for text in expected]
    assert positions == sorted(positions), found[:15]


# obicna cena

def test_smaller_expressions_come_first():
    found = ranked("def f(int n) -> int { int k = n; return k + n + ?; }" + MAIN)
    assert_order(found, "n", "(- n)", "(+ n k)")


def test_names_come_before_literals():
    found = ranked("def f(int n, int m) -> int { return n + m + ?; }" + MAIN, 1)
    assert found == ["n", "m", "0", "1"]


def test_unused_name_comes_first():
    found = ranked("def f(int n, int m) -> int { return n + ?; }" + MAIN, 1)
    assert found == ["m", "n", "0", "1"]


def test_assigning_to_a_name_does_not_count_as_using_it():
    found = ranked("def f(int n, int m) -> int { m = n; return ?; }" + MAIN, 1)
    assert found[:2] == ["m", "n"]


def test_same_name_in_another_function_does_not_count_as_used():
    source = "def g(int m) -> int { return m; } def f(int n, int m) -> int { return n + ?; }"
    assert ranked(source + MAIN, 1)[0] == "m"


def test_local_names_come_before_global_constants_and_those_before_literals():
    source = "const int G = 7; def f(int n) -> int { return n + ?; }" + MAIN
    assert ranked(source, 1) == ["n", "G", "0", "1"]


def test_inner_scope_comes_before_outer():
    source = "def f(int n) -> int { if (n > 0) { int k = n; return k + ?; } return 0; }" + MAIN
    assert ranked(source, 1)[:2] == ["k", "n"]


def test_operator_comes_before_a_call_of_the_same_size():
    source = "def g(int a) -> int { return a; } def f(int n) -> int { return n + ?; }" + MAIN
    assert_order(ranked(source, 2), "(- n)", "(call g n)")


# izrazi koji na tom mestu nemaju smisla idu na kraj

def test_recursive_call_with_the_same_arguments_is_last():
    found = ranked("def f(int n, int m) -> int { return ?; }" + MAIN)
    assert found[-1] == "(call f n m)"
    assert found.index("(call f m n)") < found.index("(call f n m)") - 1


def test_same_recursive_call_inside_a_larger_expression_is_also_penalized():
    found = ranked("def f(int n) -> int { return ?; }" + MAIN)
    assert_order(found, "(call f (- n))", "(- (call f n))")


def test_recursive_call_with_a_changed_argument_is_not_penalized():
    found = ranked("def f(int n) -> int { return n * ?; }" + MAIN, 4)
    assert_order(found, "(call f (- n 1))", "(call f n)")


def test_shadowed_parameter_is_not_the_same_argument():
    source = "def f(int n) -> int { if (n > 0) { int n = 1; return ?; } return 0; }" + MAIN
    assert ranked(source, 2)[-1] != "(call f n)"


@pytest.mark.parametrize("hole", ["?", "(?)"])
def test_assigning_a_variable_to_itself_is_last(hole):
    found = ranked(f"def f(int n) -> int {{ int k = 1; k = {hole}; return n; }}" + MAIN, 1)
    assert found == ["n", "0", "1", "k"]


def test_variable_may_be_part_of_its_own_new_value():
    found = ranked("def f(int n) -> int { n = ?; return n; }" + MAIN)
    assert_order(found, "(+ n 1)", "n")
    source = "def f(int n) -> int { n = n + ?; return n; }" + MAIN
    assert ranked(source)[0] == "n"


@pytest.mark.parametrize(
    "statement",
    ["if (?) { }", "if (n > 0) { } elif (?) { }", "while (?) { }", "for (n = 0; ?; n = n + 1) { }"],
)
def test_condition_without_a_local_name_is_last(statement):
    source = f"const int G = 1; def f(int n) -> int {{ {statement} return n; }}" + MAIN
    found = ranked(source)
    first_constant = min(found.index(text) for text in ("True", "False", "(> G 0)"))
    assert all("n" in text.split("(")[-1] for text in found[:first_constant])
    assert not any(" n" in text for text in found[first_constant:])


def test_literal_outside_of_a_condition_is_not_penalized():
    found = ranked("def f(int n) -> bool { return ?; }" + MAIN)
    assert found[:2] == ["True", "False"]


# ceo rezultat

@pytest.mark.parametrize(
    "name, expected",
    [("add", ["m"]), ("circle", ["r", "SIDES"]), ("max", ["a", "a"])],
)
def test_first_guess_in_examples(name, expected):
    program, holes = analyzed((EXAMPLES / f"{name}.tsr").read_text(encoding="utf-8"))
    assert [show(rank(program, hole)[0]) for hole in holes] == expected


def test_ranking_only_changes_the_order():
    program, holes = analyzed((EXAMPLES / "count.tsr").read_text(encoding="utf-8"))
    for hole in holes:
        found = [show(expr) for expr in rank(program, hole)]
        assert sorted(found) == sorted(show(expr) for expr in synthesize(hole))


def test_each_hole_is_ranked_for_its_own_place():
    # Obe rupe se isto zovu, a k = k je besmisleno samo u drugoj.
    source = "def f(int n) -> int { int k = 1; n = ?; k = ?; return k + n; }" + MAIN
    program, (first, second) = analyzed(source)
    assert show(rank(program, first, 1)[0]) == "k"
    assert show(rank(program, second, 1)[0]) == "n"


def test_hole_from_another_program_is_rejected():
    source = "def main() -> int { return ?; }"
    program, _ = analyzed(source)
    _, (other,) = analyzed(source)
    with pytest.raises(ValueError, match="is not in this program"):
        rank(program, other)


# petlje: nova vrednost promenljive

def loop_in_f(loop):
    """Petlja u funkciji sa brojacem i, zbirom total i granicom limit."""
    return (
        f"def f(int limit) -> int {{ int i = 0; int total = 0; {loop} return total + limit; }}"
        + MAIN
    )


@pytest.mark.parametrize(
    "loop, first",
    [
        ("while (i < limit) { i = ?; }", "(+ i 1)"),
        ("while (limit >= i) { i = (?); }", "(+ i 1)"),
        ("while (i > 0) { i = ?; }", "(- i 1)"),
        ("while (0 < i) { i = ?; }", "(- i 1)"),
        ("while (i != limit) { i = ?; }", "(+ i 1)"),
        ("for (i = 0; i < limit; i = ?) { }", "(+ i 1)"),
        ("for (int k = limit; k > 0; k = ?) { }", "(- k 1)"),
        # odlucuje najbliza petlja
        ("while (i > 0) { while (i < limit) { i = ?; } }", "(+ i 1)"),
        ("while (i < limit) { if (total > 5) { i = ?; } }", "(+ i 1)"),
    ],
)
def test_counter_moves_by_one_towards_the_end_of_the_loop(loop, first):
    assert ranked(loop_in_f(loop))[0] == first


def test_sum_is_updated_with_a_name_and_not_with_one():
    found = ranked(loop_in_f("while (i < limit) { total = ?; i = i + 1; }"))
    assert_order(found, "(+ limit total)", "(+ i total)", "limit", "(+ total 1)")


def test_float_counter_uses_a_float_step():
    source = "def f(float x) -> float { while (x > 0.0) { x = ?; } return x; }" + MAIN
    assert ranked(source)[0] == "(- x 1.0)"


@pytest.mark.parametrize(
    "statement",
    [
        "i = ?;",
        "for (i = ?; i < limit; i = i + 1) { }",
        "while (total < limit) { for (i = ?; i < limit; i = i + 1) { } total = total + 1; }",
    ],
)
def test_assignment_that_is_not_repeated_has_no_loop_discount(statement):
    assert_order(ranked(loop_in_f(statement)), "limit", "0", "(+ i 1)")


# petlje: uslov

@pytest.mark.parametrize(
    "loop, first",
    [
        ("while (?) { total = total + i; i = i + 1; }", "(> limit i)"),
        ("while (?) { total = total + i; i = ?; }", "(> limit i)"),
        ("while (?) { total = total + i; i = i - 1; }", "(< limit i)"),
        ("for (int k = 0; ?; k = k + 1) { total = total + i; }", "(< k limit)"),
        ("for (int k = 9; ?; k = k / 2) { total = total + i; }", "(> k limit)"),
    ],
)
def test_loop_condition_compares_the_counter_with_a_limit(loop, first):
    program, holes = analyzed(loop_in_f(loop))
    assert show(rank(program, holes[0])[0]) == first


def test_condition_that_the_loop_cannot_change_is_last():
    found = ranked(loop_in_f("while (?) { i = i + 1; }"))
    unchanged = [text for text in found if " i" not in text]
    assert found[-len(unchanged):] == unchanged
    assert "(> limit total)" in unchanged


def test_changing_flag_is_a_better_condition_than_a_comparison():
    source = (
        "def f(int n) -> int { bool go = True; int i = 0; "
        "while (?) { i = i + 1; go = i < n; } return i; }"
    )
    assert ranked(source + MAIN)[0] == "go"


def test_if_condition_has_no_loop_rules():
    program, (hole,) = analyzed(loop_in_f("while (i < limit) { if (?) { } i = i + 1; }"))
    place = find_place(program, hole)
    assert place.is_condition
    assert (place.changing, place.counters, place.is_update) == (frozenset(), {}, False)


def test_holes_in_the_loop_example():
    program, (condition, step, _) = analyzed((EXAMPLES / "count.tsr").read_text(encoding="utf-8"))
    assert show(rank(program, condition)[0]) == "(> limit i)"
    assert show(rank(program, step)[0]) == "(+ i 1)"
