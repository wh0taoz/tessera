from pathlib import Path
import pytest
from tessera.lexer import Lexer

EXAMPLES = sorted((Path(__file__).parent.parent / "examples").rglob("*.tsr"))

@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.name)
def test_example_lexes(path):
    Lexer(path.read_text(encoding="utf-8")).tokenize()