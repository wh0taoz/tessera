"""Tabela simbola: sta koje ime znaci i gde se vidi

Symbol je jedna deklaracija (promenljiva, konstanta, parametar ili funkcija).
Scope je jedan opseg: recnik imena i pokazivac na spoljasnji opseg. Trazenje
imena ide od unutrasnjeg opsega ka spoljasnjem, pa unutrasnje ime zaklanja
spoljasnje.
"""
from __future__ import annotations

from dataclasses import dataclass


class SemanticError(Exception):
    """Semanticka greska: pamti poruku i tacnu poziciju, kao ParseError."""

    def __init__(self, message, node):
        super().__init__(f"line {node.line}, column {node.column}: {message}")
        self.message = message
        self.line = node.line
        self.column = node.column


@dataclass(frozen=True)
class Symbol:
    name: str
    kind: str                           # "variable", "constant", "parameter" ili "function"
    type: str                           # tip vrednosti, a za funkciju povratni tip
    line: int
    column: int
    param_types: tuple[str, ...] = ()   # samo za funkcije


class Scope:
    def __init__(self, parent: Scope | None = None):
        self.parent = parent
        self.symbols: dict[str, Symbol] = {}

    def declare(self, symbol):
        """Upisi simbol. Vraca False ako ime vec postoji u ovom istom opsegu."""
        if symbol.name in self.symbols:
            return False
        self.symbols[symbol.name] = symbol
        return True

    def lookup(self, name):
        """Najblizi simbol sa tim imenom, ili None ako ga nema."""
        scope = self
        while scope is not None:
            if name in scope.symbols:
                return scope.symbols[name]
            scope = scope.parent
        return None

    def visible(self):
        """Svi simboli koji se odavde vide, od unutrasnjeg opsega ka spoljasnjem.

        Zaklonjeno ime se ne pojavljuje: vazi samo najblizi simbol, kao u lookup.
        """
        found = {}
        scope = self
        while scope is not None:
            for name, symbol in scope.symbols.items():
                found.setdefault(name, symbol)
            scope = scope.parent
        return tuple(found.values())
