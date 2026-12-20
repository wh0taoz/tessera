from pathlib import Path

import pytest

from tessera.ast_nodes import Assign, ConstDecl, FunctionDef, If, Program
from tessera.ast_printer import AstPrinter
from tessera.lexer import Lexer
from tessera.parser import ParseError, Parser, parse

EXAMPLES = Path(__file__).parent.parent / "examples"


# pomocne funkcije 

def parser_for(source):
    return Parser(Lexer(source).tokenize())


def expr(source):
    """Parsira samo izraz i vraca njegov ispis."""
    return AstPrinter().to_string(parser_for(source).parse_expression())


def stmt(source):
    """Parsira samo jednu naredbu i vraca njen ispis."""
    return AstPrinter().to_string(parser_for(source).parse_statement())


# svi primeri se parsiraju

EXAMPLE_FILES = sorted(
    list((EXAMPLES / "ok").glob("*Ok.tsr")) + list((EXAMPLES / "holes").glob("*.tsr"))
)


@pytest.mark.parametrize("path", EXAMPLE_FILES, ids=lambda p: f"{p.parent.name}/{p.name}")
def test_example_parses(path):
    tree = parse(path.read_text(encoding="utf-8"))
    assert isinstance(tree, Program)
    assert len(tree.declarations) >= 1


def test_circle_example_has_expected_top_level_structure():
    tree = parse((EXAMPLES / "ok" / "circleOk.tsr").read_text(encoding="utf-8"))
    kinds = [type(d) for d in tree.declarations]
    assert kinds == [ConstDecl, ConstDecl, FunctionDef, FunctionDef, FunctionDef]


# izrazi: prioritet i asocijativnost 

@pytest.mark.parametrize(
    "source, expected",
    [
        ("-1 + 2 * 3", "(+ (- 1) (* 2 3))"),
        ("10 - 3 - 2", "(- (- 10 3) 2)"),            # levo asocijativno
        ("a or b and c", "(or a (and b c))"),         # and vezuje jače od or
        ("not a == b", "(not (== a b))"),             # not vezuje slabije od poređenja
        ("-x * y", "(* (- x) y)"),                    # unarni minus je jači od *
        ("(1 + 2) * 3", "(* (group (+ 1 2)) 3)"),
        ("f(1, x + 2)", "(call f 1 (+ x 2))"),
        ("f()", "(call f)"),
        ("float(?n)", "(convert float ?n)"),
        ("True and not False", "(and True (not False))"),
        ("a < b", "(< a b)"),
        ("2.5 * x", "(* 2.5 x)"),
    ],
)
def test_expression_shapes(source, expected):
    assert expr(source) == expected


# naredbe

def test_assignment_and_call_statement_both_start_with_identifier():
    assert stmt("x = 5;") == "(assign x 5)"
    assert stmt("f(x);") == "(expr (call f x))"


def test_declaration_and_conversion_statement_both_start_with_a_type():
    assert stmt("int y = 1;") == "(var int y 1)"
    assert stmt("int(z);") == "(expr (convert int z))"


def test_local_const():
    assert stmt("const float R = 2.0;") == "(const float R 2.0)"


def test_elif_chain_is_nested_if_in_else():
    source = "if (a) { return 1; } elif (b) { return 2; } else { return 3; }"
    assert stmt(source) == (
        "(if a\n"
        "  (block\n"
        "    (return 1))\n"
        "  (if b\n"
        "    (block\n"
        "      (return 2))\n"
        "    (block\n"
        "      (return 3))))"
    )
    node = parser_for(source).parse_statement()
    assert isinstance(node, If) and isinstance(node.else_branch, If)


def test_for_loop():
    assert stmt("for (int i = 0; i < n; i = i + 1) { break; }") == (
        "(for\n"
        "  (var int i 0)\n"
        "  (< i n)\n"
        "  (assign i (+ i 1))\n"
        "  (block\n"
        "    (break)))"
    )


def test_for_loop_may_start_with_assignment():
    node = parser_for("for (i = 0; i < 3; i = i + 1) { }").parse_statement()
    assert isinstance(node.init, Assign)


def test_return_without_value():
    assert stmt("return;") == "(return)"


# pozicije

def test_nodes_remember_position_of_first_token():
    tree = parse("def main() -> int {\n    return 1 + 2;\n}\n")
    ret = tree.declarations[0].body.statements[0]
    assert (ret.line, ret.column) == (2, 5)
    assert (ret.value.line, ret.value.column) == (2, 12)   # Binary pocinje na prvom operandu


# sintaksne greske: poruka i tacna pozicija 

@pytest.mark.parametrize(
    "source, line, column, message",
    [
        ("def main() -> int { return 1 }", 1, 30, "expected ';' after return value, found '}'"),
        ("def f() int { }", 1, 9, "expected '->' before the return type, found 'int'"),
        ("def main() -> int { int x; }", 1, 26, "expected '=' after variable name, found ';'"),
        ("x = 5;", 1, 1, "expected 'def' or 'const' at the top level, found 'x'"),
        ("def main() -> int { return 1;", 1, 30, "expected '}' at the end of the block, found end of file"),
        ("def m() -> int { return a < b < c; }", 1, 31, "cannot be chained"),
        ("def m() -> int { return +; }", 1, 25, "expected an expression, found '+'"),
        ("def m() -> int { if a { } }", 1, 21, "expected '(' after 'if', found 'a'"),
        ("def m() -> int { f(1, ; }", 1, 23, "expected an expression, found ';'"),
        ("def m( -> int { }", 1, 8, "expected a type"),
    ],
)
def test_syntax_error(source, line, column, message):
    with pytest.raises(ParseError) as info:
        parse(source)
    assert (info.value.line, info.value.column) == (line, column)
    assert message in str(info.value)


def test_error_on_second_line_reports_correct_line():
    with pytest.raises(ParseError) as info:
        parse("def main() -> int {\n    return 1\n}\n")
    assert (info.value.line, info.value.column) == (3, 1)