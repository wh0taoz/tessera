"""Type checker: provera tipova i toka izvrsavanja (pravila 8-19 iz grammar.md)

Pokrece se posle resolvera, i to samo ako resolver nije nasao greske, jer se
oslanja na polje symbol koje resolver popunjava.

Metode za izraze vracaju tip izraza ("int", "float", "bool" ili "void") i
upisuju ga u node.resolved_type. Vracaju None kad tip nije poznat: kad
zavisi samo od rupa, ili kad je u izrazu vec prijavljena greska. Provere
preskacu None, pa jedna greska ne pravi lanac novih.

Tip rupe odredjuje kontekst (pravilo 19). Izraz ciji tip zavisi samo od rupa,
npr. ?a + ?b, je "otvoren". Cim kontekst odredi njegov tip, fill ga spusti do
svake rupe u njemu. Ako kontekst ne odredjuje tip, to je greska. Zato u programu
bez gresaka svaka rupa ima resolved_type.
"""
import sys
from pathlib import Path

from tessera.ast_nodes import (
    Binary,
    Block,
    FunctionDef,
    Grouping,
    Hole,
    If,
    Return,
    Unary,
    Visitor,
)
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


def open_types(expr):
    """Tipovi koje otvoren izraz moze da dobije, ili () ako izraz nije otvoren.

    Izraz u kome je vec prijavljena greska nije otvoren, iako mu je tip None.
    """
    if expr.resolved_type is not None:
        return ()
    if isinstance(expr, Hole):
        return VALUE_TYPES
    if isinstance(expr, Grouping):
        return open_types(expr.inner)
    if isinstance(expr, Unary) and expr.op == "-" and open_types(expr.operand):
        return NUMERIC
    if (
        isinstance(expr, Binary)
        and expr.op in ("+", "-", "*", "/")
        and open_types(expr.left)
        and open_types(expr.right)
    ):
        return NUMERIC
    return ()


def children(expr):
    """Delovi otvorenog izraza koji imaju isti tip kao i ceo izraz."""
    if isinstance(expr, Grouping):
        return [expr.inner]
    if isinstance(expr, Unary):
        return [expr.operand]
    if isinstance(expr, Binary):
        return [expr.left, expr.right]
    return []


def fill(expr, type_name):
    """Upisi tip u otvoren izraz i u sve rupe u njemu."""
    expr.resolved_type = type_name
    for child in children(expr):
        fill(child, type_name)


def hole_names(expr):
    """Imena rupa u otvorenom izrazu, sleva nadesno."""
    if isinstance(expr, Hole):
        return [expr.name]
    return [name for child in children(expr) for name in hole_names(child)]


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
        if expected == "void":
            return
        possible = open_types(expr)
        if expected in possible:
            fill(expr, expected)
        elif possible:
            self.error(f"{description} must be {expected}, found {' or '.join(possible)}", expr)
        elif found is not None and found != expected:
            self.error(f"{description} must be {expected}, found {found}", expr)

    def undetermined(self, *exprs):
        """Kontekst ne odredjuje tip rupa u ovim izrazima (pravilo 19)."""
        names = [name for expr in exprs for name in hole_names(expr)]
        self.error(f"cannot determine the type of {' and '.join(names)}", exprs[0])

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
        if open_types(node.expr):
            self.undetermined(node.expr)

    # izrazi
    def visit_literal(self, node):
        return node.literal_type

    def visit_variable(self, node):
        # Promenljiva tipa void je vec prijavljena kod deklaracije.
        return None if node.symbol.type == "void" else node.symbol.type

    def visit_grouping(self, node):
        return self.type_of(node.inner)

    def visit_hole(self, node):
        return None   # tip upisuje fill, kad ga kontekst odredi

    def visit_unary(self, node):
        found = self.type_of(node.operand)
        possible = open_types(node.operand)
        if node.op == "not":
            allowed, wanted = ("bool",), "bool"
            if "bool" in possible:
                fill(node.operand, "bool")
                return "bool"
            if possible:
                found = " or ".join(possible)
        else:
            allowed, wanted = NUMERIC, "int or float"
        if found is None:
            return None   # greska je vec prijavljena, ili je izraz otvoren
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

        still_open = [e for e in (node.left, node.right) if open_types(e)]
        if len(known) + len(still_open) < 2:
            return None   # u jednom operandu je vec prijavljena greska

        # Tip otvorenih operanada: jedini koji operator prima, ili tip drugog operanda.
        if len(allowed) == 1:
            operand_type = allowed[0]
        elif known:
            operand_type = known[0]
        elif result is None:
            return None   # ?a + ?b: tip odredjuje spoljasnji izraz
        else:
            self.undetermined(*still_open)   # ?a == ?b
            return result

        for operand in still_open:
            possible = open_types(operand)
            if operand_type not in possible:
                found = " or ".join(possible)
                self.error(f"operands of '{node.op}' {wanted}, found {found}", node)
                return None
            fill(operand, operand_type)
        return result or operand_type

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
        if open_types(node.operand):
            fill(node.operand, source)   # float(?) trazi int, int(?) trazi float
        elif found is not None and found != source:
            self.error(f"operand of '{target}(...)' must be {source}, found {found}", node)
        return target


def analyze(program):
    """Cela semanticka analiza: prvo imena, pa tipovi ako su imena u redu."""
    try:
        return resolve(program) or TypeChecker().check(program)
    except RecursionError:
        # Zbir od nekoliko stotina sabiraka parser procita petljom, ali je stablo duboko.
        return [SemanticError("program is nested too deeply", program)]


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
