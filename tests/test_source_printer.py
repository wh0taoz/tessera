"""SourcePrinter: zagrade samo gde trebaju, i tekst koji parser cita nazad."""
from dataclasses import fields, is_dataclass

import pytest

from tessera.ast_nodes import Break, Grouping, Hole
from tessera.ast_printer import AstPrinter
from tessera.parser import parse
from tessera.ranker import walk
from tessera.source_printer import hole_level, to_source
from tessera.synthesizer import synthesize
from tessera.type_checker import analyze


# pomocne funkcije

def expression(text):
    program = parse(f"def main() -> int {{ return {text}; }}")
    return program.declarations[0].body.statements[0].value


def without_groupings(node):
    """Isto stablo bez Grouping cvorova, kao da ga je napravio synthesizer."""
    if isinstance(node, list):
        return [without_groupings(item) for item in node]
    if isinstance(node, Grouping):
        return without_groupings(node.inner)
    if is_dataclass(node):
        for field in fields(node):
            if field.name not in ("symbol", "visible"):
                setattr(node, field.name, without_groupings(getattr(node, field.name)))
    return node


def shape(node):
    return AstPrinter().to_string(without_groupings(node))


# zagrade

@pytest.mark.parametrize(
    "text",
    [
        "a", "1", "2.5", "True", "?h", "f()", "f(a, b + 1)", "float(a + b)",
        "a + b * c", "(a + b) * c", "a - b - c", "a - (b - c)", "a / (b * c)", "a * b % c",
        "-a", "-(a + b)", "-a * b", "--a", "a - -b", "-f(a)",
        "a < b + 1", "(a < b) == c", "a == (b != c)", "not a < b", "(not a) == b",
        "not (a and b)", "not not a", "a or b and c", "(a or b) and c", "a or (b or c)",
        "not a and b", "a and not b",
    ],
)
def test_only_the_needed_parentheses_are_written(text):
    assert to_source(without_groupings(expression(text))) == text


def test_existing_grouping_is_kept():
    assert to_source(expression("(a) + (b * c)")) == "(a) + (b * c)"


def test_large_and_small_floats_have_no_exponent():
    for text in ("10000000000000000000000.0", "0.0000001"):
        printed = to_source(expression(text))
        assert "e" not in printed
        assert expression(printed).value == float(text)


def test_statements_are_not_supported():
    with pytest.raises(NotImplementedError):
        to_source(Break(line=1, column=1))


# tekst upisan umesto rupe

@pytest.mark.parametrize(
    "context, return_type",
    [
        ("?", "int"), ("n - ?", "int"), ("? - n", "int"), ("n * ? * n", "int"), ("-?", "int"),
        ("n / ?", "int"), ("g(?)", "int"), ("(?) % n", "int"),
        ("n < ?", "bool"), ("? == n", "bool"), ("? == b", "bool"), ("b == ?", "bool"),
        ("not ?", "bool"), ("b and ?", "bool"), ("? or b", "bool"),
    ],
)
def test_guess_pasted_over_the_hole_gives_the_expected_tree(context, return_type):
    source = (
        "def g(int a) -> int { return a; } "
        f"def f(int n, bool b) -> {return_type} {{ return {context}; }} "
        "def main() -> int { return 0; }"
    )
    program = parse(source)
    assert analyze(program) == []
    parent, name, hole = next(
        (node, field.name, getattr(node, field.name))
        for node in walk(program)
        for field in fields(node)
        if isinstance(getattr(node, field.name), Hole)
        or (field.name == "args" and isinstance(node.args[0], Hole))
    )
    if name == "args":
        hole = hole[0]
    level = hole_level(parent, hole)   # pre petlje, dok je rupa jos u stablu
    for expr in synthesize(hole, 4):
        setattr(parent, name, [expr] if name == "args" else expr)
        text = to_source(expr, level)
        pasted = parse(source.replace("?", text))
        assert analyze(pasted) == [], text
        assert shape(pasted.declarations[1]) == printed_without_group(program), text


def printed_without_group(program):
    """shape bez menjanja programa (synthesizer deli podizraze izmedju predloga)."""

    class Plain(AstPrinter):
        def visit_grouping(self, node):
            return node.inner.accept(self)

    return Plain().to_string(program.declarations[1])
