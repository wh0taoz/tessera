"""Type checker: provera tipova i toka izvrsavanja (pravila 8-18 iz grammar.md)

Pokrece se posle resolvera, i to samo ako resolver nije nasao greske, jer se
oslanja na polje symbol koje resolver popunjava.

Metode za izraze vracaju tip izraza ("int", "float", "bool" ili "void") i
upisuju ga u node.resolved_type. Vracaju None kad tip nije poznat: za rupu, ili
kad je u izrazu vec prijavljena greska. Provere preskacu None, pa jedna greska
ne pravi lanac novih.

Rupe se ovde samo propustaju, njihov ocekivani tip se odredjuje kasnije.
"""
import sys
from pathlib import Path

from tessera.ast_nodes import Block, FunctionDef, If, Return, Visitor
from tessera.lexer import LexError
from tessera.parser import ParseError, parse
from tessera.resolver import resolve
from tessera.symbols import SemanticError

NUMERIC = ("int", "float")
VALUE_TYPES = ("int", "float", "bool")   # sve osim void


def always_returns(stmt):
    """Da li naredba sigurno zavrsava sa return (pravilo 16)?

    Blok: ako to vazi za bar jednu naredbu u njemu. If: samo ako ima else i obe
    grane vracaju. Petlja nikad, jer njeno telo mozda nece ni da se izvrsi.
    """
    if isinstance(stmt, Return):
        return True
    if isinstance(stmt, Block):
        return any(always_returns(inner) for inner in stmt.statements)
    if isinstance(stmt, If):
        return (
            stmt.else_branch is not None
            and always_returns(stmt.then_block)
            and always_returns(stmt.else_branch)
        )
    return False


class TypeChecker(Visitor):
    def __init__(self):
        self.errors = []
        self.function = None   # funkcija cije telo trenutno proveravamo
        self.loop_depth = 0    # u koliko petlji smo trenutno (0 = van petlje)

    def check(self, program):
        """Obidji program i vrati listu gresaka, poredjanu po poziciji."""
        program.accept(self)
        self.errors.sort(key=lambda error: (error.line, error.column))
        return self.errors

    # pomocne metode
    def error(self, message, node):
        self.errors.append(SemanticError(message, node))

    def type_of(self, expr):
        """Izracunaj tip izraza i zapamti ga u samom cvoru."""
        expr.resolved_type = expr.accept(self)
        return expr.resolved_type

    def check_declared_type(self, node):
        """Promenljiva, konstanta i parametar ne mogu biti void (pravilo 14)."""
        if node.type == "void":
            self.error(f"'{node.name}' cannot have type void", node)

    def check_value(self, expr, expected, description):
        """Izraz mora imati tacno ocekivani tip (nema implicitnih konverzija)."""
        found = self.type_of(expr)
        # expected je void samo kad je los tip vec prijavljen kod deklaracije.
        if found is not None and expected != "void" and found != expected:
            self.error(f"{description} must be {expected}, found {found}", expr)

    # nivo programa
    def visit_program(self, node):
        for declaration in node.declarations:
            declaration.accept(self)
        self.check_main(node)

    def check_main(self, program):
        """Pravilo 18: def main() -> int."""
        for declaration in program.declarations:
            if isinstance(declaration, FunctionDef) and declaration.name == "main":
                if declaration.params or declaration.return_type != "int":
                    self.error("'main' must have no parameters and return int", declaration)
                return
        self.error("program must have a function 'main'", program)

    def visit_function_def(self, node):
        self.function = node
        for param in node.params:
            param.accept(self)
        node.body.accept(self)
        if node.return_type != "void" and not always_returns(node.body):
            self.error(f"not every path through '{node.name}' returns a value", node)

    def visit_param(self, node):
        self.check_declared_type(node)

    # naredbe
    def visit_block(self, node):
        for statement in node.statements:
            statement.accept(self)

    def visit_var_decl(self, node):
        self.check_declared_type(node)
        self.check_value(node.value, node.type, f"value of '{node.name}'")

    def visit_const_decl(self, node):
        self.check_declared_type(node)
        self.check_value(node.value, node.type, f"value of '{node.name}'")

    def visit_assign(self, node):
        self.check_value(node.value, node.symbol.type, f"value of '{node.name}'")

    def visit_if(self, node):
        self.check_value(node.condition, "bool", "condition")
        node.then_block.accept(self)
        if node.else_branch is not None:
            node.else_branch.accept(self)

    def visit_while(self, node):
        self.check_value(node.condition, "bool", "condition")
        self.check_loop_body(node.body)

    def visit_for(self, node):
        node.init.accept(self)
        self.check_value(node.condition, "bool", "condition")
        node.step.accept(self)
        self.check_loop_body(node.body)

    def check_loop_body(self, body):
        self.loop_depth += 1
        body.accept(self)
        self.loop_depth -= 1

    def visit_return(self, node):
        name, expected = self.function.name, self.function.return_type
        if node.value is None:
            if expected != "void":
                self.error(f"'{name}' must return a value of type {expected}", node)
        elif expected == "void":
            self.type_of(node.value)
            self.error(f"void function '{name}' cannot return a value", node)
        else:
            self.check_value(node.value, expected, f"return value of '{name}'")

    def visit_break(self, node):
        if self.loop_depth == 0:
            self.error("'break' outside of a loop", node)

    def visit_continue(self, node):
        if self.loop_depth == 0:
            self.error("'continue' outside of a loop", node)

    def visit_expr_stmt(self, node):
        self.type_of(node.expr)

    # izrazi
    def visit_literal(self, node):
        return node.literal_type

    def visit_variable(self, node):
        # Promenljiva tipa void je vec prijavljena kod deklaracije.
        return None if node.symbol.type == "void" else node.symbol.type

    def visit_grouping(self, node):
        return self.type_of(node.inner)

    def visit_hole(self, node):
        return None

    def visit_unary(self, node):
        found = self.type_of(node.operand)
        if found is None:
            return None
        if node.op == "not":
            allowed, wanted = ("bool",), "bool"
        else:
            allowed, wanted = NUMERIC, "int or float"
        if found not in allowed:
            self.error(f"operand of '{node.op}' must be {wanted}, found {found}", node)
            return None
        return found

    def visit_binary(self, node):
        types = [self.type_of(node.left), self.type_of(node.right)]

        # allowed: tipovi koje operator prima. result None: isti tip kao operandi.
        if node.op in ("and", "or"):
            allowed, result, wanted = ("bool",), "bool", "must be bool"
        elif node.op == "%":
            allowed, result, wanted = ("int",), "int", "must be int"
        elif node.op in ("==", "!="):
            allowed, result, wanted = VALUE_TYPES, "bool", "must have the same type"
        elif node.op in ("<", "<=", ">", ">="):
            allowed, result, wanted = NUMERIC, "bool", "must both be int or both float"
        else:
            allowed, result, wanted = NUMERIC, None, "must both be int or both float"

        known = [t for t in types if t is not None]
        if any(t not in allowed for t in known) or len(set(known)) > 1:
            self.error(f"operands of '{node.op}' {wanted}, found {' and '.join(known)}", node)
            return None
        if len(known) < 2:
            return None
        return result or known[0]

    def visit_call(self, node):
        expected = node.symbol.param_types
        if len(node.args) != len(expected):
            for arg in node.args:
                self.type_of(arg)
            self.error(
                f"'{node.name}' expects {len(expected)} argument(s), found {len(node.args)}", node
            )
        else:
            for number, (arg, param_type) in enumerate(zip(node.args, expected, strict=True), 1):
                self.check_value(arg, param_type, f"argument {number} of '{node.name}'")
        return node.symbol.type   # povratni tip je poznat i kad su argumenti pogresni

    def visit_conversion(self, node):
        found = self.type_of(node.operand)
        target = node.target_type
        if target not in NUMERIC:
            self.error(f"cannot convert to {target}, only to int or float", node)
            return None
        source = "int" if target == "float" else "float"
        if found is not None and found != source:
            self.error(f"operand of '{target}(...)' must be {source}, found {found}", node)
        return target


def analyze(program):
    """Cela semanticka analiza: prvo imena, pa tipovi ako su imena u redu."""
    return resolve(program) or TypeChecker().check(program)


# Pokretanje iz terminala: python -m tessera.type_checker examples/bad/mixedType.tsr
if __name__ == "__main__":
    source = Path(sys.argv[1]).read_text(encoding="utf-8")
    try:
        errors = analyze(parse(source))
    except (LexError, ParseError) as error:
        errors = [error]
    for error in errors:
        print(error)
    if not errors:
        print("OK")
    sys.exit(1 if errors else 0)
