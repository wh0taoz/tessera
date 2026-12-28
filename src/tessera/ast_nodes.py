"""Cvorovi apstraktnog sintaksnog stabla (AST) jezika Tessera i bazna klasa Visitor

Parser pretvara listu tokena u stablo napravljeno od ovih klasa

Fajl se zove ast_nodes.py, a ne ast.py, zato sto Python vec ima ugrađen modul
"ast". Kad bismo fajl nazvali ast.py, Python bi pri pokretanju lexer.py iz
terminala ucitao nas fajl umesto svog i program bi pukao
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Optional, Union

if TYPE_CHECKING:   # samo za anotacije, da ne bi doslo do kruznog importa
    from tessera.symbols import Symbol



# Osnovne klase

# @dataclass sam pravi __init__, __repr__ i __eq__ na osnovu polja koja
# navedemo ispod imena klase. kw_only=True znači da se line i column uvek
# zadaju imenom: Binary("+", levo, desno, line=1, column=5).

@dataclass(kw_only=True)
class Node:
    """Svaki cvor pamti liniju i kolonu prvog tokena, za poruke o greskama."""
    line: int
    column: int


@dataclass(kw_only=True)
class Expr(Node):
    """Izraz: nesto sto ima vrednost (i tip)

    resolved_type je u pocetku None. Type checker (faza 6) ga popuni sa
    "int", "float" ili "bool". Za Hole je to tip koji kontekst ocekuje
    """
    resolved_type: Optional[str] = None


@dataclass(kw_only=True)
class Stmt(Node):
    """Naredba: nesto sto se izvrsava, a nema vrednost."""


# Izrazi

# Svaka klasa ima accept(visitor). Cvor ne zna sta se radi sa njim, samo
# kaze posetiocu "obradi me kao Binary". To je ceo Visitor obrazac.

@dataclass
class Literal(Expr):
    value: object       # Python int, float ili bool
    literal_type: str   # "int", "float" ili "bool"

    def accept(self, visitor):
        return visitor.visit_literal(self)


# symbol u Variable, Call i Assign je u pocetku None. Resolver (faza 5) ga
# popuni deklaracijom na koju se ime odnosi, pa type checker ne mora ponovo da
# trazi imena po opsezima. compare=False: ne ucestvuje u poredjenju cvorova.

@dataclass
class Variable(Expr):
    name: str
    symbol: Optional[Symbol] = field(default=None, kw_only=True, compare=False, repr=False)

    def accept(self, visitor):
        return visitor.visit_variable(self)


@dataclass
class Unary(Expr):
    op: str             # "-" ili "not"
    operand: Expr

    def accept(self, visitor):
        return visitor.visit_unary(self)


@dataclass
class Binary(Expr):
    op: str             # "+", "-", "*", "/", "%", "==", "!=", "<", "<=", ">", ">=", "and", "or"
    left: Expr
    right: Expr

    def accept(self, visitor):
        return visitor.visit_binary(self)


@dataclass
class Call(Expr):
    name: str
    args: list[Expr]
    symbol: Optional[Symbol] = field(default=None, kw_only=True, compare=False, repr=False)

    def accept(self, visitor):
        return visitor.visit_call(self)


@dataclass
class Conversion(Expr):
    target_type: str    # "int", "float" ili "bool", npr. float(x)
    operand: Expr

    def accept(self, visitor):
        return visitor.visit_conversion(self)


@dataclass
class Grouping(Expr):
    inner: Expr         # izraz u zagradama: (a + b)

    def accept(self, visitor):
        return visitor.visit_grouping(self)


@dataclass
class Hole(Expr):
    name: str           # tekst tokena zajedno sa upitnikom, npr. "?h" ili samo "?"
    # Imena koja se vide na mestu rupe, od unutrasnjeg opsega ka spoljasnjem.
    # Popuni ih resolver, a ocekivani tip (resolved_type) popuni type checker.
    visible: tuple[Symbol, ...] = field(default=(), kw_only=True, compare=False, repr=False)

    def accept(self, visitor):
        return visitor.visit_hole(self)


# Naredbe

@dataclass
class Block(Stmt):
    statements: list[Stmt]

    def accept(self, visitor):
        return visitor.visit_block(self)


@dataclass
class VarDecl(Stmt):
    type: str           # "int", "float", "bool" (void je zabranjen semantikom)
    name: str
    value: Expr

    def accept(self, visitor):
        return visitor.visit_var_decl(self)


@dataclass
class ConstDecl(Stmt):
    """Konstanta. Moze biti na vrhu programa ili unutar bloka."""
    type: str
    name: str
    value: Expr

    def accept(self, visitor):
        return visitor.visit_const_decl(self)


@dataclass
class Assign(Stmt):
    name: str
    value: Expr
    symbol: Optional[Symbol] = field(default=None, kw_only=True, compare=False, repr=False)

    def accept(self, visitor):
        return visitor.visit_assign(self)


@dataclass
class If(Stmt):
    """if / elif / else.

    Svaki elif je samo novi If unutar else grane:
        if (a) {..} elif (b) {..} else {..}
    je If(a, blok, If(b, blok, blok)). Tako nam ne treba petlja za elif.
    else_branch je None (nema else), Block (obican else) ili If (elif).
    """
    condition: Expr
    then_block: Block
    else_branch: Optional[Union[Block, If]]

    def accept(self, visitor):
        return visitor.visit_if(self)


@dataclass
class While(Stmt):
    condition: Expr
    body: Block

    def accept(self, visitor):
        return visitor.visit_while(self)


@dataclass
class For(Stmt):
    """for (init; condition; step) body.

    init je VarDecl ili Assign, a step je Assign (bez tačke-zareza).
    """
    init: Union[VarDecl, Assign]
    condition: Expr
    step: Assign
    body: Block

    def accept(self, visitor):
        return visitor.visit_for(self)


@dataclass
class Return(Stmt):
    value: Optional[Expr]   # None za "return;"

    def accept(self, visitor):
        return visitor.visit_return(self)


@dataclass
class Break(Stmt):
    def accept(self, visitor):
        return visitor.visit_break(self)


@dataclass
class Continue(Stmt):
    def accept(self, visitor):
        return visitor.visit_continue(self)


@dataclass
class ExprStmt(Stmt):
    """Izraz kao naredba, u praksi poziv funkcije: f(x);"""
    expr: Expr

    def accept(self, visitor):
        return visitor.visit_expr_stmt(self)


# Nivo programa

@dataclass
class Param(Node):
    type: str
    name: str

    def accept(self, visitor):
        return visitor.visit_param(self)


@dataclass
class FunctionDef(Node):
    name: str
    params: list[Param]
    return_type: str        # "int", "float", "bool" ili "void"
    body: Block

    def accept(self, visitor):
        return visitor.visit_function_def(self)


@dataclass
class Program(Node):
    declarations: list[Union[FunctionDef, ConstDecl]]

    def accept(self, visitor):
        return visitor.visit_program(self)


# Visitor

class Visitor:
    """Bazna klasa za sve obilaske stabla.

    Svaka faza koja obilazi stablo (printer, provera opsega, type checker,
    interpreter) nasledjuje Visitor i redefinise visit_ metode. Ako neka
    metoda nije redefinisana, dobijemo jasnu gresku umesto tihog preskakanja.
    """

    def _unhandled(self, node):
        raise NotImplementedError(
            f"{type(self).__name__} ne zna da obradi {type(node).__name__}"
        )

    # program
    def visit_program(self, node): return self._unhandled(node)
    def visit_function_def(self, node): return self._unhandled(node)
    def visit_param(self, node): return self._unhandled(node)

    # naredbe
    def visit_block(self, node): return self._unhandled(node)
    def visit_var_decl(self, node): return self._unhandled(node)
    def visit_const_decl(self, node): return self._unhandled(node)
    def visit_assign(self, node): return self._unhandled(node)
    def visit_if(self, node): return self._unhandled(node)
    def visit_while(self, node): return self._unhandled(node)
    def visit_for(self, node): return self._unhandled(node)
    def visit_return(self, node): return self._unhandled(node)
    def visit_break(self, node): return self._unhandled(node)
    def visit_continue(self, node): return self._unhandled(node)
    def visit_expr_stmt(self, node): return self._unhandled(node)

    # izrazi
    def visit_literal(self, node): return self._unhandled(node)
    def visit_variable(self, node): return self._unhandled(node)
    def visit_unary(self, node): return self._unhandled(node)
    def visit_binary(self, node): return self._unhandled(node)
    def visit_call(self, node): return self._unhandled(node)
    def visit_conversion(self, node): return self._unhandled(node)
    def visit_grouping(self, node): return self._unhandled(node)
    def visit_hole(self, node): return self._unhandled(node)