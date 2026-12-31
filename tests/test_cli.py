"""Komandna linija: ispis, opcije i izlazni kodovi."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tessera.cli import main
from tessera.parser import parse
from tessera.type_checker import analyze

ROOT = Path(__file__).parent.parent
EXAMPLES = ROOT / "examples"


@pytest.fixture
def run(tmp_path, capsys):
    """Pokreni komandu nad tekstom programa: (izlazni kod, stdout, stderr)."""

    def run_source(source, *options):
        path = tmp_path / "program.tsr"
        path.write_text(source, encoding="utf-8")
        code = main([str(path), *options])
        captured = capsys.readouterr()
        return code, captured.out, captured.err

    return run_source


def in_f(body):
    return f"def f(int a, int b) -> int {{ {body} }} def main() -> int {{ return 0; }}"


def guesses(output):
    """Samo predlozi iz ispisa, bez rednih brojeva."""
    return [line.split(". ", 1)[1] for line in output.splitlines() if line.startswith("  ")]


# ispis

def test_whole_output(capsys):
    assert main([str(EXAMPLES / "holes" / "max.tsr"), "--top", "2"]) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    assert captured.out == (
        "?then_branch : int  (line 5, column 16)\n"
        "  1. a\n"
        "  2. b\n"
        "\n"
        "?else_branch : int  (line 7, column 16)\n"
        "  1. a\n"
        "  2. b\n"
    )


def test_guesses_are_written_as_source(run):
    _, out, _ = run(in_f("while (a < b) { a = ?; } return a;"), "--top", "1")
    assert guesses(out) == ["a + 1"]


def test_guess_has_parentheses_when_the_place_needs_them(run):
    _, out, _ = run(in_f("return 2 * ?;"), "--top", "100")
    assert "(a + b)" in guesses(out)
    assert "a + b" not in guesses(out)


def test_anonymous_holes_are_numbered_and_skip_taken_names(run):
    _, out, _ = run(in_f("a = ?; b = ?2; a = ?x; return ?;"), "--top", "1")
    labels = [line.split(" : ")[0] for line in out.splitlines() if line.startswith("?")]
    assert labels == ["?1", "?2", "?x", "?3"]


def test_program_without_holes(run):
    assert run(in_f("return a;")) == (0, "no holes found\n", "")


# opcije

def test_top_limits_the_number_of_guesses(run):
    source = in_f("return ?;")
    assert len(guesses(run(source)[1])) == 5
    assert len(guesses(run(source, "--top", "2")[1])) == 2


def test_max_size_limits_the_size_of_guesses(run):
    source = in_f("return ?;")
    assert guesses(run(source, "--max-size", "1", "--top", "100")[1]) == ["a", "b", "0", "1"]
    assert "a + b" in guesses(run(source, "--max-size", "3", "--top", "100")[1])


@pytest.mark.parametrize(
    "options", [["--top", "0"], ["--max-size", "-1"], ["--top", "x"], ["--unknown"]]
)
def test_wrong_options_are_rejected(options, capsys):
    with pytest.raises(SystemExit) as info:
        main([str(EXAMPLES / "holes" / "max.tsr"), *options])
    assert info.value.code == 2
    assert "usage: tessera" in capsys.readouterr().err


# greske

@pytest.mark.parametrize(
    "body, message",
    [
        ("return a", "expected ';' after return value, found '}'"),
        ("return a $ b;", "unknown char '$'"),
        ("return c;", "'c' is not declared"),
        ("return ? + True;", "operands of '+' must both be int or both float"),
        ("?; return a;", "cannot determine the type of ?"),
    ],
)
def test_program_errors_go_to_stderr(run, body, message):
    code, out, err = run(in_f(body))
    assert (code, out) == (1, "")
    assert message in err


def test_all_semantic_errors_are_shown(run):
    _, _, err = run(in_f("a = x; b = y; return a;"))
    assert len(err.splitlines()) == 2


def test_missing_file(tmp_path, capsys):
    assert main([str(tmp_path / "nothing.tsr")]) == 2
    assert "cannot read" in capsys.readouterr().err


def test_file_that_is_not_text(tmp_path, capsys):
    path = tmp_path / "binary.tsr"
    path.write_bytes(b"\xff\xfe\x00\x81")
    assert main([str(path)]) == 2
    assert "cannot read" in capsys.readouterr().err


def test_file_with_a_byte_order_mark(run):
    assert run("\ufeff" + in_f("return ?;"))[0] == 0


# prava komanda, u posebnom procesu

def run_process(path, encoding="utf-8"):
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src"), "PYTHONIOENCODING": encoding}
    command = [sys.executable, "-m", "tessera", str(path), "--top", "1"]
    return subprocess.run(command, env=env, capture_output=True, timeout=60)


def test_python_m_tessera_and_its_exit_code():
    good = run_process(EXAMPLES / "holes" / "add.tsr")
    assert good.returncode == 0
    assert good.stdout.decode().split() == "?h : int (line 10, column 16) 1. m".split()
    assert run_process(EXAMPLES / "bad" / "nonDecl.tsr").returncode == 1


def test_letters_the_console_cannot_show_do_not_crash(tmp_path):
    path = tmp_path / "program.tsr"
    path.write_text("def main() -> int { int č = 1; return ?; }", encoding="utf-8")
    result = run_process(path, encoding="ascii")
    assert result.returncode == 0
    assert b"1. \\u010d" in result.stdout


# predlog upisan u program

@pytest.mark.parametrize("path", sorted((EXAMPLES / "holes").glob("*.tsr")), ids=lambda p: p.name)
def test_first_guesses_make_a_correct_program(path, capsys):
    main([str(path), "--top", "1"])
    lines = path.read_text(encoding="utf-8").splitlines()
    out = capsys.readouterr().out.splitlines()
    # Od poslednje rupe ka prvoj, da se kolone ranijih rupa ne pomere.
    for header, guess in reversed([(h, g) for h, g in zip(out, out[1:]) if h.startswith("?")]):
        row, column = (int(part.rstrip(")").split()[-1]) for part in header.split(", "))
        line = lines[row - 1]
        end = column
        while line[end].isalnum() or line[end] == "_":
            end += 1
        lines[row - 1] = line[:column - 1] + guess.split(". ", 1)[1] + line[end:]
    assert analyze(parse("\n".join(lines))) == []
    assert not any("?" in line.split("#")[0] for line in lines)


# preduboko ugnjezdeni programi

@pytest.mark.parametrize(
    "value",
    [
        "(" * 3000 + "1" + ")" * 3000,
        "-" * 3000 + "1",
        "f(" * 3000 + "1" + ")" * 3000,
        "1" + " + 1" * 3000,
    ],
    ids=["parentheses", "minus", "calls", "long sum"],
)
def test_too_deep_program_is_an_error_and_not_a_crash(run, value):
    function = "def f(int a) -> int { return a; } "
    code, out, err = run(f"{function}def main() -> int {{ return {value}; }}")
    assert (code, out) == (1, "")
    assert "program is nested too deeply" in err


def test_reasonable_nesting_still_works(run):
    value = "(" * 40 + "?" + ")" * 40 + " + 1" * 100
    assert run(f"def main() -> int {{ return {value}; }}")[0] == 0


def test_deepest_accepted_programs_can_be_ranked(run):
    # Sto prodje analizu, mora da prodje i ostatak: nijedna duzina ne sme da pukne.
    for length in range(100, 1000, 25):
        code, _, err = run(f"def main() -> int {{ return ?{' + 1' * length}; }}")
        assert code == 0 or "nested too deeply" in err
