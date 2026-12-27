"""Interpreter jezika Tessera: izvrsava program obilaskom stabla.

Nema generisanja koda, interpreter je samo jos jedan Visitor. Svaka visit_ metoda za izraz IZRACUNA vrednost i vrati je,
a za naredbu je IZVRSI.

Vrednosti u toku izvrsavanja su obicni Python objekti:
    int -> int,  float -> float,  bool -> bool,  void -> None

Pravila izvrsavanja (dopuna semantickih pravila iz docs/grammar.md):
    - izrazi se racunaju sleva nadesno, argumenti funkcije takodje
    - "and" i "or" ne racunaju desni operand ako je levi vec odlucio rezultat
    - int / int odseca ka nuli, kao u C-u: -7 / 2 je -3 (Python // bi dao -4)
    - a % b je ostatak za koji vazi (a / b) * b + a % b == a, pa -7 % 3 je -1
    - deljenje nulom i evaluacija rupe su greske u toku izvrsavanja
    - int(x) iz float odseca ka nuli: int(-3.9) je -3
"""
import sys
from pathlib import Path

from tessera.ast_nodes import Visitor
from tessera.lexer import LexError
from tessera.parser import ParseError, parse
from tessera.type_checker import analyze

# Najveca dubina poziva funkcija jezika Tessera. Bez ogranicenja bi
# beskonacna rekurzija srusila Python sa RecursionError i nejasnom porukom.
MAX_CALL_DEPTH = 400
# Svaki poziv u Tessera programu trosi desetak Python poziva, pa Python
# ogranicenje (podrazumevano 1000) moramo da podignemo.
PYTHON_RECURSION_LIMIT = 20000


class InterpreterError(Exception):
    """Greska u toku izvrsavanja: deljenje nulom, rupa, preduboka rekurzija."""

    def __init__(self, message, node=None):
        if node is not None:
            super().__init__(f"line {node.line}, column {node.column}: {message}")
            self.line = node.line
            self.column = node.column
        else:
            super().__init__(message)
            self.line = self.column = None
        self.message = message



# Signali za skokove iz ugnjezdenih naredbi

# return u dubini tela funkcije mora da prekine sve naredbe do poziva funkcije.
# Najjednostavniji nacin u Pythonu su izuzeci: return/break/continue "bace"
# signal, a petlja ili poziv funkcije ga "uhvate" i nastave odatle.

class BreakSignal(Exception):
    pass


class ContinueSignal(Exception):
    pass


class ReturnSignal(Exception):
    def __init__(self, value):
        self.value = value



# Okruzenje: gde zive vrednosti promenljivih

class Environment:
    """Jedan opseg u toku izvrsavanja: recnik ime -> vrednost i spoljasnji opseg.

    Isti mehanizam kao Scope u resolveru, samo sto ovde cuva stvarne vrednosti.
    """

    def __init__(self, parent=None):
        self.parent = parent
        self.values = {}

    def define(self, name, value):
        self.values[name] = value

    def get(self, name):
        env = self
        while env is not None:
            if name in env.values:
                return env.values[name]
            env = env.parent
        raise InterpreterError(f"'{name}' has no value (program was not analyzed?)")

    def assign(self, name, value):
        env = self
        while env is not None:
            if name in env.values:
                env.values[name] = value
                return
            env = env.parent
        raise InterpreterError(f"'{name}' has no value (program was not analyzed?)")


# Celobrojno deljenje kao u C-u

def int_div(a, b):
    """Deljenje koje odseca ka nuli: int_div(-7, 2) == -3."""
    quotient = abs(a) // abs(b)
    return -quotient if (a < 0) != (b < 0) else quotient


def int_mod(a, b):
    return a - b * int_div(a, b)


# Interpreter

class Interpreter(Visitor):
    def __init__(self):
        self.globals = Environment()
        self.env = self.globals    # trenutno okruzenje
        self.functions = {}        # ime -> FunctionDef
        self.depth = 0             # koliko je poziva funkcija trenutno aktivno

    # pomocne metode
    def execute_block(self, statements, env):
        """Izvrsi naredbe u datom okruzenju, pa se vrati na prethodno."""
        previous = self.env
        self.env = env
        try:
            for statement in statements:
                statement.accept(self)
        finally:
            self.env = previous   # i kad je izlaz preko return/break/continue

    def call_function(self, function, args, call_node):
        if self.depth >= MAX_CALL_DEPTH:
            raise InterpreterError(
                f"maximum call depth ({MAX_CALL_DEPTH}) exceeded in '{function.name}'",
                call_node,
            )
        # Novo okruzenje za svaki poziv. Njegov roditelj su GLOBALNA imena,
        # ne okruzenje pozivaoca: funkcija ne sme da vidi lokalne promenljive
        # onoga ko je pozvao.
        env = Environment(self.globals)
        for param, value in zip(function.params, args):
            env.define(param.name, value)

        self.depth += 1
        try:
            # Parametri i telo dele isti opseg (pravilo 2), pa se naredbe tela
            # izvrsavaju direktno u env, bez novog bloka.
            self.execute_block(function.body.statements, env)
            result = None          # funkcija je stigla do kraja bez return (void)
        except ReturnSignal as signal:
            result = signal.value
        finally:
            self.depth -= 1
        return result

    # nivo programa
    def run(self, program):
        """Pokreni program: izvrsi main i vrati njegovu vrednost."""
        program.accept(self)
        if "main" not in self.functions:
            raise InterpreterError("program has no function 'main'", program)
        return self.call_function(self.functions["main"], [], program)

    def visit_program(self, node):
        # Funkcije se samo upisuju, a globalne konstante se izracunavaju.
        # Telo funkcije se ne izvrsava dok neko ne pozove funkciju.
        for declaration in node.declarations:
            declaration.accept(self)

    def visit_function_def(self, node):
        self.functions[node.name] = node

    # naredbe
    def visit_block(self, node):
        self.execute_block(node.statements, Environment(self.env))

    def visit_var_decl(self, node):
        self.env.define(node.name, node.value.accept(self))

    def visit_const_decl(self, node):
        self.env.define(node.name, node.value.accept(self))

    def visit_assign(self, node):
        self.env.assign(node.name, node.value.accept(self))

    def visit_if(self, node):
        if node.condition.accept(self):
            node.then_block.accept(self)
        elif node.else_branch is not None:
            node.else_branch.accept(self)     # Block ili ugnjezdeni If (elif)

    def visit_while(self, node):
        while node.condition.accept(self):
            try:
                node.body.accept(self)
            except BreakSignal:
                break
            except ContinueSignal:
                continue

    def visit_for(self, node):
        # Promenljiva iz init dela zivi samo u petlji (pravilo 4).
        previous = self.env
        self.env = Environment(previous)
        try:
            node.init.accept(self)
            while node.condition.accept(self):
                try:
                    node.body.accept(self)
                except BreakSignal:
                    break
                except ContinueSignal:
                    pass                  # continue ipak izvrsava korak petlje
                node.step.accept(self)
        finally:
            self.env = previous

    def visit_return(self, node):
        value = None if node.value is None else node.value.accept(self)
        raise ReturnSignal(value)

    def visit_break(self, node):
        raise BreakSignal()

    def visit_continue(self, node):
        raise ContinueSignal()

    def visit_expr_stmt(self, node):
        node.expr.accept(self)

    # izrazi
    def visit_literal(self, node):
        return node.value

    def visit_variable(self, node):
        return self.env.get(node.name)

    def visit_grouping(self, node):
        return node.inner.accept(self)

    def visit_hole(self, node):
        raise InterpreterError(
            f"hole {node.name} has no value, a program with holes cannot be run", node
        )

    def visit_unary(self, node):
        value = node.operand.accept(self)
        if node.op == "not":
            return not value
        return -value

    def visit_binary(self, node):
        op = node.op

        # and / or: desni operand se racuna samo ako je potreban.
        if op == "and":
            return node.left.accept(self) and node.right.accept(self)
        if op == "or":
            return node.left.accept(self) or node.right.accept(self)

        left = node.left.accept(self)
        right = node.right.accept(self)

        if op == "+":
            return left + right
        if op == "-":
            return left - right
        if op == "*":
            return left * right
        if op in ("/", "%"):
            if right == 0:
                raise InterpreterError("division by zero", node)
            if type(left) is float:
                return left / right
            return int_div(left, right) if op == "/" else int_mod(left, right)
        if op == "==":
            return left == right
        if op == "!=":
            return left != right
        if op == "<":
            return left < right
        if op == "<=":
            return left <= right
        if op == ">":
            return left > right
        return left >= right              # ">="

    def visit_conversion(self, node):
        value = node.operand.accept(self)
        try:
            return int(value) if node.target_type == "int" else float(value)
        except (OverflowError, ValueError):
            raise InterpreterError(f"cannot convert {value} to {node.target_type}", node)

    def visit_call(self, node):
        function = self.functions.get(node.name)
        if function is None:
            raise InterpreterError(f"'{node.name}' is not a function", node)
        args = [arg.accept(self) for arg in node.args]    # u okruzenju pozivaoca
        return self.call_function(function, args, node)


def interpret(program):
    """Izvrsi program (stablo) i vrati ono sto main vraća."""
    limit = sys.getrecursionlimit()
    sys.setrecursionlimit(max(limit, PYTHON_RECURSION_LIMIT))
    try:
        return Interpreter().run(program)
    except RecursionError:
        raise InterpreterError("expression nested too deeply to evaluate")
    finally:
        sys.setrecursionlimit(limit)


# Pokretanje iz terminala:  python -m tessera.interpreter examples/ok/maxOk.tsr
# (iz korena projekta, uz PYTHONPATH=src ili PyCharm "Sources Root")
if __name__ == "__main__":
    source = Path(sys.argv[1]).read_text(encoding="utf-8")
    try:
        program = parse(source)
    except (LexError, ParseError) as error:
        print(error)
        sys.exit(1)

    errors = analyze(program)
    if errors:
        for error in errors:
            print(error)
        sys.exit(1)

    try:
        print(interpret(program))
    except InterpreterError as error:
        print(f"runtime error: {error}")
        sys.exit(2)