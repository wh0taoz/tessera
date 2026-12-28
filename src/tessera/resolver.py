"""Resolver: provera imena i opsega (semanticka pravila 1-7 iz grammar.md)

Radi u dva prolaza:
  1. upise sve funkcije u globalni opseg, da bi mogle da se pozivaju pre
     definicije i rekurzivno (pravilo 3)
  2. obidje celo stablo redom: deklaracije upisuje u trenutni opseg, a za svaku
     upotrebu imena trazi deklaraciju i pamti je u node.symbol. Za rupu pamti
     sva imena koja se na tom mestu vide, u node.visible

Greske se skupljaju u listu, da korisnik vidi sve odjednom, a ne samo prvu.
Tipove ovde ne proveravamo, to radi type checker.
"""
import sys
from pathlib import Path

from tessera.ast_nodes import FunctionDef, Literal, Unary, Visitor
from tessera.lexer import LexError
from tessera.parser import ParseError, parse
from tessera.symbols import Scope, SemanticError, Symbol


def is_constant_literal(expr):
    """Literal, ili minus ispred broja (pravilo 7)."""
    if isinstance(expr, Unary) and expr.op == "-":
        return isinstance(expr.operand, Literal) and expr.operand.literal_type != "bool"
    return isinstance(expr, Literal)


class Resolver(Visitor):
    def __init__(self):
        self.globals = Scope()
        self.scope = self.globals   # trenutni opseg
        self.errors = []

    def resolve(self, program):
        """Obidji program i vrati listu gresaka, poredjanu po poziciji."""
        program.accept(self)
        self.errors.sort(key=lambda error: (error.line, error.column))
        return self.errors

    # pomocne metode
    def error(self, message, node):
        self.errors.append(SemanticError(message, node))

    def open_scope(self):
        self.scope = Scope(self.scope)

    def close_scope(self):
        self.scope = self.scope.parent

    def declare(self, node, kind, type_name, param_types=()):
        symbol = Symbol(node.name, kind, type_name, node.line, node.column, param_types)
        if not self.scope.declare(symbol):
            first = self.scope.symbols[node.name]
            self.error(f"'{node.name}' is already declared on line {first.line}", node)

    def lookup(self, node):
        """Nadji deklaraciju za ime u cvoru, a ako je nema, prijavi gresku."""
        symbol = self.scope.lookup(node.name)
        if symbol is None:
            self.error(f"'{node.name}' is not declared", node)
        return symbol

    # nivo programa
    def visit_program(self, node):
        for declaration in node.declarations:
            if isinstance(declaration, FunctionDef):
                param_types = tuple(param.type for param in declaration.params)
                self.declare(declaration, "function", declaration.return_type, param_types)
        for declaration in node.declarations:
            declaration.accept(self)

    def visit_function_def(self, node):
        # Ime funkcije je vec upisano u prvom prolazu.
        self.open_scope()
        for param in node.params:
            param.accept(self)
        # Ne ide kroz visit_block: telo i parametri dele isti opseg (pravilo 2).
        for statement in node.body.statements:
            statement.accept(self)
        self.close_scope()

    def visit_param(self, node):
        self.declare(node, "parameter", node.type)

    # naredbe
    def visit_block(self, node):
        self.open_scope()
        for statement in node.statements:
            statement.accept(self)
        self.close_scope()

    # Vrednost se obilazi pre upisa imena, pa je "int x = x;" greska.
    def visit_var_decl(self, node):
        node.value.accept(self)
        self.declare(node, "variable", node.type)

    def visit_const_decl(self, node):
        if self.scope is self.globals and not is_constant_literal(node.value):
            message = f"global constant '{node.name}' must be initialized with a literal"
            self.error(message, node.value)
        else:
            node.value.accept(self)
        self.declare(node, "constant", node.type)

    def visit_assign(self, node):
        node.value.accept(self)
        node.symbol = self.lookup(node)
        if node.symbol is not None and node.symbol.kind in ("constant", "function"):
            self.error(f"cannot assign to {node.symbol.kind} '{node.name}'", node)

    def visit_if(self, node):
        node.condition.accept(self)
        node.then_block.accept(self)
        if node.else_branch is not None:
            node.else_branch.accept(self)

    def visit_while(self, node):
        node.condition.accept(self)
        node.body.accept(self)

    def visit_for(self, node):
        self.open_scope()   # promenljiva iz init dela zivi samo u petlji (pravilo 4)
        node.init.accept(self)
        node.condition.accept(self)
        node.step.accept(self)
        node.body.accept(self)
        self.close_scope()

    def visit_return(self, node):
        if node.value is not None:
            node.value.accept(self)

    def visit_break(self, node):
        pass

    def visit_continue(self, node):
        pass

    def visit_expr_stmt(self, node):
        node.expr.accept(self)

    # izrazi
    def visit_literal(self, node):
        pass

    def visit_variable(self, node):
        node.symbol = self.lookup(node)
        if node.symbol is not None and node.symbol.kind == "function":
            self.error(f"'{node.name}' is a function and must be called", node)

    def visit_unary(self, node):
        node.operand.accept(self)

    def visit_binary(self, node):
        node.left.accept(self)
        node.right.accept(self)

    def visit_call(self, node):
        node.symbol = self.lookup(node)
        if node.symbol is not None and node.symbol.kind != "function":
            self.error(f"'{node.name}' is a {node.symbol.kind}, not a function", node)
        for arg in node.args:
            arg.accept(self)

    def visit_conversion(self, node):
        node.operand.accept(self)

    def visit_grouping(self, node):
        node.inner.accept(self)

    def visit_hole(self, node):
        # Opseg se kasnije menja i zatvara, pa odmah pamtimo sta se ovde vidi.
        node.visible = self.scope.visible()


def resolve(program):
    """Precica: stablo -> lista semantickih gresaka (prazna ako je sve u redu)."""
    return Resolver().resolve(program)


# Pokretanje iz terminala: python -m tessera.resolver examples/bad/nonDecl.tsr
if __name__ == "__main__":
    source = Path(sys.argv[1]).read_text(encoding="utf-8")
    try:
        errors = resolve(parse(source))
    except (LexError, ParseError) as error:
        errors = [error]
    for error in errors:
        print(error)
    if not errors:
        print("OK")
    sys.exit(1 if errors else 0)
