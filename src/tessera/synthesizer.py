"""Synthesizer: nabraja izraze koji mogu da stoje na mestu rupe

Pokrece se posle type checkera, i to samo za program bez gresaka. Tada svaka
rupa zna svoj ocekivani tip (resolved_type) i imena koja se na tom mestu vide
(visible), i nista drugo nam ne treba.

Izrazi se prave od manjih ka vecim. Velicina je broj cvorova u stablu:
    n je 1,  -n je 2,  n + m je 3,  add(n, m) je 3
Izraz velicine 3 pravi se od vec napravljenih manjih izraza, pa se za svaki par
(tip, velicina) lista pravi samo jednom i pamti.

Broj izraza raste vrlo brzo sa velicinom, zato postoji max_size. Zato se i
preskacu izrazi koji sigurno ne donose nista novo, npr. n + 0, m + n pored n + m,
ili not (a < b) pored a >= b. Jezik nema bocne efekte u izrazima, pa je takva
zamena bezbedna.

Redosled unutar iste velicine nije ocena koliko je izraz dobar. To je posao
rangiranja.
"""
from itertools import product

from tessera.ast_nodes import Binary, Call, Conversion, Literal, Unary, Variable

DEFAULT_MAX_SIZE = 3

LITERALS = {"int": (0, 1), "float": (0.0, 1.0), "bool": (True, False)}
ARITHMETIC = {"int": ("+", "-", "*", "/", "%"), "float": ("+", "-", "*", "/")}
COMPARISONS = {
    "int": ("<", "<=", ">", ">=", "==", "!="),
    "float": ("<", "<=", ">", ">=", "==", "!="),
    "bool": ("==", "!="),
}
ALL_COMPARISONS = COMPARISONS["int"]
CONVERSION_SOURCE = {"int": "float", "float": "int"}   # int(...) prima float, i obrnuto

# Kod ovih operatora zamena operanada ne daje nov izraz: n + m i m + n su isto,
# a n < m je isto sto i m > n. Zato pravimo samo jedan od ta dva redosleda.
SWAPPABLE = ("+", "*", "and", "or", *ALL_COMPARISONS)


def is_literal(expr, *values):
    """Literal, a ako su navedene vrednosti, onda bas jedna od njih."""
    return isinstance(expr, Literal) and (not values or expr.value in values)


def is_minus(expr):
    return isinstance(expr, Unary) and expr.op == "-"


def is_constant(expr):
    """Literal ili minus ispred literala, npr. 1 ili -1."""
    return is_literal(expr) or (is_minus(expr) and is_literal(expr.operand))


def useless_unary(op, operand):
    if op == "not":
        # not True, not not a, not (a < b)
        return (
            is_literal(operand)
            or (isinstance(operand, Unary) and operand.op == "not")
            or (isinstance(operand, Binary) and operand.op in ALL_COMPARISONS)
        )
    # -0, --n, -(a - b)
    return (
        is_literal(operand, 0)
        or is_minus(operand)
        or (isinstance(operand, Binary) and operand.op == "-")
    )


def useless_binary(op, left, right):
    if is_constant(left) and is_constant(right):
        return True                                     # 0 + 1, 1 < 0
    if op in ("and", "or") or left.resolved_type == "bool":
        return left == right or is_literal(left) or is_literal(right)
    if op in ALL_COMPARISONS:
        return left == right                            # n < n
    if is_minus(left) or is_minus(right):
        return True                                     # n + -m je n - m, -n * m je -(n * m)
    if is_literal(right, 0):
        return True                                     # n + 0, n * 0, i deljenje nulom
    if op in ("*", "/", "%") and is_literal(right, 1):
        return True                                     # n * 1, n / 1, n % 1
    if op in ("-", "/", "%"):
        return left == right or is_literal(left, 0)     # n - n, 0 - n, 0 / n
    return False


def useless_conversion(operand):
    """float(1) je 1.0, a int(float(n)) je n. float(int(x)) ostaje: odseca decimale."""
    return is_constant(operand) or (
        isinstance(operand, Conversion) and operand.target_type == "float"
    )


def splits(total, parts):
    """Svi nacini da se total podeli na parts pozitivnih brojeva: (3, 2) -> 1+2, 2+1."""
    if parts == 0:
        return [()] if total == 0 else []
    return [
        (first, *rest)
        for first in range(1, total - parts + 2)
        for rest in splits(total - first, parts - 1)
    ]


class Synthesizer:
    """Pravi izraze za jednu rupu. Novi cvorovi dobijaju poziciju te rupe."""

    def __init__(self, hole):
        self.position = {"line": hole.line, "column": hole.column}
        self.values = [s for s in hole.visible if s.kind != "function"]
        # main se ne predlaze: poziv main iz programa bi skoro uvek bio beskonacan.
        self.functions = [s for s in hole.visible if s.kind == "function" and s.name != "main"]
        self.cache = {}   # (tip, velicina) -> lista izraza

    def expressions(self, type_name, size):
        """Svi izrazi datog tipa i tacno date velicine."""
        key = (type_name, size)
        if key not in self.cache:
            self.cache[key] = list(self.build(type_name, size))
        return self.cache[key]

    def build(self, type_name, size):
        # Literali idu posle imena, pa SWAPPABLE pravilo daje n + 1, a ne 1 + n.
        if size == 1:
            yield from self.variables(type_name)
        yield from self.calls(type_name, size)
        if size == 1:
            yield from self.literals(type_name)
        else:
            yield from self.unaries(type_name, size)
            yield from self.conversions(type_name, size)
            yield from self.binaries(type_name, size)

    def node_info(self, type_name):
        return {"resolved_type": type_name, **self.position}

    def variables(self, type_name):
        for symbol in self.values:
            if symbol.type == type_name:
                yield Variable(symbol.name, symbol=symbol, **self.node_info(type_name))

    def literals(self, type_name):
        for value in LITERALS[type_name]:
            yield Literal(value, type_name, **self.node_info(type_name))

    def calls(self, type_name, size):
        for symbol in self.functions:
            if symbol.type != type_name:
                continue
            for sizes in splits(size - 1, len(symbol.param_types)):
                choices = [
                    self.expressions(param_type, arg_size)
                    for param_type, arg_size in zip(symbol.param_types, sizes, strict=True)
                ]
                for args in product(*choices):
                    yield Call(symbol.name, list(args), symbol=symbol, **self.node_info(type_name))

    def unaries(self, type_name, size):
        op = "not" if type_name == "bool" else "-"
        for operand in self.expressions(type_name, size - 1):
            if not useless_unary(op, operand):
                yield Unary(op, operand, **self.node_info(type_name))

    def conversions(self, type_name, size):
        if type_name not in CONVERSION_SOURCE:
            return
        for operand in self.expressions(CONVERSION_SOURCE[type_name], size - 1):
            if not useless_conversion(operand):
                yield Conversion(type_name, operand, **self.node_info(type_name))

    def binaries(self, type_name, size):
        if type_name != "bool":
            yield from self.binaries_with(ARITHMETIC[type_name], type_name, type_name, size)
            return
        for operand_type, ops in COMPARISONS.items():
            yield from self.binaries_with(ops, operand_type, "bool", size)
        yield from self.binaries_with(("and", "or"), "bool", "bool", size)

    def binaries_with(self, ops, operand_type, result_type, size):
        # Za SWAPPABLE operatore levi operand je veci, a kod jednakih velicina
        # onaj koji je ranije u listi.
        for left_size, right_size in splits(size - 1, 2):
            lefts = self.expressions(operand_type, left_size)
            rights = self.expressions(operand_type, right_size)
            for i, left in enumerate(lefts):
                for j, right in enumerate(rights):
                    in_order = left_size > right_size or (left_size == right_size and i <= j)
                    for op in ops:
                        if op in SWAPPABLE and not in_order:
                            continue
                        if not useless_binary(op, left, right):
                            yield Binary(op, left, right, **self.node_info(result_type))


def synthesize(hole, max_size=DEFAULT_MAX_SIZE):
    """Izrazi za rupu, od najmanjih ka najvecim, jedan po jedan.

    Generator je: ko trazi samo prvih nekoliko izraza, ne ceka da se naprave
    i oni vecih velicina. Razliciti izrazi mogu da dele iste podizraze, pa
    dobijene cvorove ne treba menjati.
    """
    if hole.resolved_type is None:
        raise ValueError(f"hole {hole.name} has no type (program was not analyzed?)")
    synthesizer = Synthesizer(hole)
    for size in range(1, max_size + 1):
        yield from synthesizer.expressions(hole.resolved_type, size)
