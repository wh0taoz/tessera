"""Komandna linija: tessera program.tsr

Spaja sve faze: procita program, proveri ga, i za svaku rupu ispise najbolje
predloge. Predlozi idu na stdout, a greske na stderr.

Izlazni kod: 0 ako je sve u redu, 1 ako program ima greske, 2 ako je komanda
pogresno pozvana ili fajl ne moze da se procita.
"""
import argparse
import sys
from dataclasses import fields
from itertools import count
from pathlib import Path

from tessera.ast_nodes import Hole
from tessera.lexer import LexError
from tessera.parser import ParseError, parse
from tessera.ranker import rank, walk
from tessera.source_printer import hole_level, to_source
from tessera.synthesizer import DEFAULT_MAX_SIZE
from tessera.type_checker import analyze

DEFAULT_TOP = 5


def positive_int(text):
    number = int(text)   # ValueError ovde argparse sam pretvara u poruku
    if number < 1:
        raise argparse.ArgumentTypeError(f"must be at least 1, found {number}")
    return number


def make_argument_parser():
    parser = argparse.ArgumentParser(
        prog="tessera", description="Guess what belongs in the holes of a Tessera program."
    )
    parser.add_argument("file", type=Path, help="program with holes, e.g. program.tsr")
    parser.add_argument(
        "--top", type=positive_int, default=DEFAULT_TOP, metavar="N",
        help="how many guesses to show for each hole (default: %(default)s)",
    )
    parser.add_argument(
        "--max-size", type=positive_int, default=DEFAULT_MAX_SIZE, metavar="N",
        help="size of the largest guess, n + m has size 3 (default: %(default)s); "
        "the time grows very quickly with it",
    )
    return parser


def find_holes(program):
    """Parovi (cvor u kom je rupa, rupa), redom kojim su rupe napisane."""
    found = []
    for node in walk(program):
        for field in fields(node):
            value = getattr(node, field.name)
            for child in value if isinstance(value, list) else [value]:
                if isinstance(child, Hole):
                    found.append((node, child))
    return sorted(found, key=lambda pair: (pair[1].line, pair[1].column))


def hole_labels(holes):
    """Imena za ispis. Anonimne rupe dobijaju redni broj: ?1, ?2, ..."""
    taken = {hole.name for hole in holes}
    free = (f"?{number}" for number in count(1) if f"?{number}" not in taken)
    return [next(free) if hole.name == "?" else hole.name for hole in holes]


def guess(program, top, max_size):
    """Tekst sa predlozima za sve rupe u analiziranom programu."""
    pairs = find_holes(program)
    if not pairs:
        return "no holes found"
    sections = []
    labels = hole_labels([hole for _, hole in pairs])
    for (parent, hole), label in zip(pairs, labels, strict=True):
        lines = [f"{label} : {hole.resolved_type}  (line {hole.line}, column {hole.column})"]
        for number, expr in enumerate(rank(program, hole, max_size)[:top], 1):
            lines.append(f"  {number}. {to_source(expr, hole_level(parent, hole))}")
        sections.append("\n".join(lines))
    return "\n\n".join(sections)


def main(argv=None):
    # Konzola mozda ne ume da prikaze neko slovo iz programa. Bolje \u010d nego pad.
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="backslashreplace")

    args = make_argument_parser().parse_args(argv)
    try:
        # utf-8-sig: Windows alati ponekad dodaju nevidljivi BOM na pocetak fajla.
        source = args.file.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as error:
        print(f"tessera: cannot read {args.file}: {error}", file=sys.stderr)
        return 2

    try:
        program = parse(source)
        errors = analyze(program)
    except (LexError, ParseError) as error:
        errors = [error]
    if errors:
        for error in errors:
            print(error, file=sys.stderr)
        return 1

    print(guess(program, args.top, args.max_size))
    return 0


if __name__ == "__main__":
    sys.exit(main())
