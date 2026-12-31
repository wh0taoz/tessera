"""Ranker: redja izraze za rupu od najverovatnijeg ka najmanje verovatnom

Synthesizer kaze sta po tipu MOZE da stoji u rupi, a ranker pogadja sta je
programer verovatno hteo. Svaki izraz dobija cenu, a manja cena je bolja:
    - svaki cvor kosta, pa manji izrazi idu ispred vecih
    - literal, poziv funkcije i globalna konstanta kostaju jos malo
    - lokalno ime koje se jos nigde ne cita dobija popust: neko ga je
      napravio sa razlogom, a jos ga nije upotrebio
    - izraz koji na tom mestu gotovo sigurno nema smisla dobija veliku kaznu
    - u petlji popust dobijaju uobicajeni oblici: i = i + 1, total = total + x,
      i poredjenje brojaca sa granicom u uslovu

Kaznjeni izrazi se ne izbacuju, nego idu na kraj: while (True) je ponekad bas
ono sto treba. Ovo su pravila odoka, a ne dokaz da je prvi predlog tacan.

Pri istoj ceni ostaje redosled iz synthesizera, tj. unutrasnji opseg pre
spoljasnjeg, a u istom opsegu redosled deklarisanja.
"""
from dataclasses import dataclass, field, fields

from tessera.ast_nodes import (
    Assign,
    Binary,
    Call,
    ConstDecl,
    For,
    FunctionDef,
    Grouping,
    Hole,
    If,
    Literal,
    Node,
    Variable,
    While,
)
from tessera.symbols import Symbol
from tessera.synthesizer import DEFAULT_MAX_SIZE, synthesize

NODE_COST = 10
LITERAL_COST = 5
CALL_COST = 3
GLOBAL_COST = 2
UNUSED_DISCOUNT = 4
STEP_DISCOUNT = 32      # i + 1 ide ispred svakog pojedinacnog imena
UPDATE_DISCOUNT = 22    # total + x ide ispred imena koje se vec koristi
LIMIT_DISCOUNT = 15     # i < n ide ispred poziva, ali iza bool promenljive
POINTLESS_COST = 1000   # vece od svake obicne cene

# Isto poredjenje procitano sa druge strane: n > i je i < n.
MIRRORED = {"<": ">", "<=": ">=", ">": "<", ">=": "<="}


@dataclass(frozen=True)
class Place:
    """Sve sto ranker treba da zna o mestu na kom rupa stoji."""
    function: FunctionDef             # funkcija u kojoj je rupa
    is_condition: bool                # rupa je ceo uslov: if (?), while (?), for (...; ?; ...)
    target: Symbol | None             # rupa je cela desna strana dodele ovoj promenljivoj
    used: frozenset[Symbol]           # imena koja program negde cita
    global_constants: frozenset[tuple[int, int]]   # pozicije njihovih deklaracija
    # Samo za rupu koja je ceo uslov petlje:
    changing: frozenset[Symbol] = frozenset()      # promenljive kojima petlja menja vrednost
    counters: dict[Symbol, str] = field(default_factory=dict)   # brojac -> "+" ili "-"
    # Samo za dodelu unutar petlje:
    is_update: bool = False
    step_ops: tuple[str, ...] = ()    # "+" ako ima smisla target + 1, "-" za target - 1


def walk(node):
    """Cvor i svi cvorovi ispod njega.

    Nije Visitor, jer nas ovde vrsta cvora ne zanima: svima se radi isto.
    """
    yield node
    for field in fields(node):
        value = getattr(node, field.name)
        for child in value if isinstance(value, list) else [value]:
            if isinstance(child, Node):
                yield from walk(child)


def without_parentheses(expr):
    while isinstance(expr, Grouping):
        expr = expr.inner
    return expr


def reads(expr):
    """Imena koja izraz cita."""
    return {node.symbol for node in walk(expr) if isinstance(node, Variable)}


def repeated_parts(loop):
    """Delovi koji se izvrsavaju u svakom krugu, osim uslova. Init nije medju njima."""
    return [loop.body, loop.step] if isinstance(loop, For) else [loop.body]


def loop_assignments(loop):
    return [
        node for part in repeated_parts(loop) for node in walk(part) if isinstance(node, Assign)
    ]


def find_counters(loop):
    """Brojaci petlje i smer u kom se menjaju: "+" (raste) ili "-" (opada).

    U petlji { total = total + i; i = i + 1; } brojac je samo i. Vrednost total
    zavisi od druge promenljive koja se menja, pa on ne odlucuje kad je kraj.
    Ako se smer ne vidi (npr. i = ?), pretpostavljamo da brojac raste.
    """
    assignments = loop_assignments(loop)
    changing = {node.symbol for node in assignments}
    counters, not_counters = {}, set()
    for node in assignments:
        value = without_parentheses(node.value)
        if reads(value) & (changing - {node.symbol}):
            not_counters.add(node.symbol)
        goes_down = (
            isinstance(value, Binary)
            and value.op in ("-", "/")
            and isinstance(value.left, Variable)
            and value.left.symbol == node.symbol
        )
        if goes_down:
            counters[node.symbol] = "-"
        else:
            counters.setdefault(node.symbol, "+")
    return {symbol: way for symbol, way in counters.items() if symbol not in not_counters}


def find_step_ops(condition, target):
    """U kom smeru target treba da se menja da bi petlja stigla do kraja.

    i < n trazi i + 1, n > 0 trazi n - 1. Ako uslov ne cita target, on nije
    brojac, pa nijedan. Ako se smer ne vidi, moguca su oba.
    """
    nodes = list(walk(condition))
    for node in nodes:
        if isinstance(node, Binary) and node.op in MIRRORED:
            in_left, in_right = target in reads(node.left), target in reads(node.right)
            if in_left != in_right:
                op = node.op if in_left else MIRRORED[node.op]
                return ("+",) if op in ("<", "<=") else ("-",)
    if target in reads(condition) or any(isinstance(node, Hole) for node in nodes):
        return ("+", "-")
    return ()


def describe_loop(function, hole, target):
    """Polja za Place koja zavise od petlje. Prazno ako petlja ovde nije bitna."""
    loops = [node for node in walk(function) if isinstance(node, (While, For))]
    for loop in loops:
        if without_parentheses(loop.condition) is hole:
            return {
                "changing": frozenset(node.symbol for node in loop_assignments(loop)),
                "counters": find_counters(loop),
            }
        # for (i = ?; ...) je pocetna vrednost, cak i kad je taj for u drugoj petlji.
        if isinstance(loop, For) and any(node is hole for node in walk(loop.init)):
            return {}
    around = [
        loop
        for loop in loops
        if any(node is hole for part in repeated_parts(loop) for node in walk(part))
    ]
    if target is None or not around:
        return {}
    # walk ide od spolja ka unutra, pa je poslednja petlja najbliza rupi.
    return {"is_update": True, "step_ops": find_step_ops(around[-1].condition, target)}


def find_place(program, hole):
    """Nadji rupu u analiziranom programu i opisi mesto na kom stoji."""
    # Poredi se sa "is": dve rupe mogu da budu jednake, a trazimo bas ovu.
    function = next(
        (
            declaration
            for declaration in program.declarations
            if isinstance(declaration, FunctionDef)
            and any(node is hole for node in walk(declaration))
        ),
        None,
    )
    if function is None:
        raise ValueError(f"hole {hole.name} is not in this program")

    is_condition, target = False, None
    for node in walk(function):
        if isinstance(node, (If, While, For)) and without_parentheses(node.condition) is hole:
            is_condition = True
        elif isinstance(node, Assign) and without_parentheses(node.value) is hole:
            target = node.symbol

    return Place(
        function=function,
        is_condition=is_condition,
        target=target,
        # Samo citanje: x = 5; ne znaci da je x iskoriscen.
        used=frozenset(node.symbol for node in walk(program) if isinstance(node, Variable)),
        global_constants=frozenset(
            (declaration.line, declaration.column)
            for declaration in program.declarations
            if isinstance(declaration, ConstDecl)
        ),
        **describe_loop(function, hole, target),
    )


def is_global(symbol, place):
    return (symbol.line, symbol.column) in place.global_constants


def repeats_current_call(node, place):
    """f(a, b) unutar def f(int a, int b): poziva samu sebe sa istim argumentima."""
    return (
        isinstance(node, Call)
        and node.name == place.function.name
        and all(
            isinstance(arg, Variable)
            and arg.symbol.kind == "parameter"
            and arg.name == param.name
            for arg, param in zip(node.args, place.function.params, strict=True)
        )
    )


def is_pointless(expr, place):
    """Izraz odgovara po tipu, ali na ovom mestu gotovo sigurno nema smisla."""
    nodes = list(walk(expr))
    if any(repeats_current_call(node, place) for node in nodes):
        return True
    if place.target is not None and isinstance(expr, Variable) and expr.symbol == place.target:
        return True                                     # x = x
    if place.changing and not reads(expr) & place.changing:
        return True                                     # petlja ne utice na svoj uslov
    # Uslov bez ijednog lokalnog imena uvek ima istu vrednost: if (True), if (PI > 0.0)
    return place.is_condition and not any(
        isinstance(node, Variable) and not is_global(node.symbol, place) for node in nodes
    )


def update_discount(expr, place):
    """Popust za novu vrednost izracunatu iz stare: i + 1, total + x."""
    if not place.is_update or not isinstance(expr, Binary):
        return 0
    old, other = expr.left, expr.right
    if expr.op in ("+", "*", "and", "or") and isinstance(other, Variable):
        if other.symbol == place.target:
            old, other = other, old      # x + total je isto sto i total + x
    if expr.op not in ("+", "-", "*", "/", "%", "and", "or"):
        return 0
    if not isinstance(old, Variable) or old.symbol != place.target:
        return 0
    if place.target in reads(other):
        return 0                         # i + i
    if expr.op in place.step_ops and isinstance(other, Literal) and other.value == 1:
        return STEP_DISCOUNT
    return UPDATE_DISCOUNT


def limit_discount(expr, place):
    """Popust za uslov petlje koji poredi brojac sa necim sto se ne menja.

    Brojac koji raste treba da bude manji od granice, a koji opada veci.
    """
    if not isinstance(expr, Binary) or expr.op not in MIRRORED:
        return 0
    for side, limit, op in (
        (expr.left, expr.right, expr.op),
        (expr.right, expr.left, MIRRORED[expr.op]),
    ):
        way = place.counters.get(side.symbol) if isinstance(side, Variable) else None
        wanted = {"+": ("<", "<="), "-": (">", ">=")}.get(way, ())
        if op in wanted and not reads(limit) & place.changing:
            return LIMIT_DISCOUNT
    return 0


def cost(expr, place):
    """Cena izraza na datom mestu. Manja je bolja."""
    total = POINTLESS_COST if is_pointless(expr, place) else 0
    unused = set()   # skup, pa n * n ne dobija popust dvaput
    for node in walk(expr):
        total += NODE_COST
        if isinstance(node, Literal):
            total += LITERAL_COST
        elif isinstance(node, Call):
            total += CALL_COST
        elif isinstance(node, Variable):
            if is_global(node.symbol, place):
                total += GLOBAL_COST
            elif node.symbol not in place.used:
                unused.add(node.symbol)
    total -= UNUSED_DISCOUNT * len(unused)
    return total - update_discount(expr, place) - limit_discount(expr, place)


def rank(program, hole, max_size=DEFAULT_MAX_SIZE):
    """Lista izraza za rupu, od najverovatnijeg. Program mora biti bez gresaka."""
    place = find_place(program, hole)
    return sorted(synthesize(hole, max_size), key=lambda expr: cost(expr, place))
