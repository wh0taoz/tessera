"""Lekser: brojevi i znakovi koje jezik ne poznaje."""
import pytest

from tessera.lexer import LexError, Lexer
from tessera.tokens import TokenType


def tokens(source):
    return [(token.kind, token.text) for token in Lexer(source).tokenize()[:-1]]


def test_numbers():
    assert tokens("0 42 3.14") == [
        (TokenType.INT_LIT, "0"),
        (TokenType.INT_LIT, "42"),
        (TokenType.FLOAT_LIT, "3.14"),
    ]


@pytest.mark.parametrize("source, char", [("²", "²"), ("1²", "²"), ("٣", "٣"), ("1.²", ".")])
def test_only_ordinary_digits_make_a_number(source, char):
    with pytest.raises(LexError, match=f"unknown char '[{char}]' at line 1"):
        Lexer(source).tokenize()


def test_letters_outside_of_ascii_are_allowed_in_names():
    assert tokens("č1") == [(TokenType.IDENT, "č1")]
