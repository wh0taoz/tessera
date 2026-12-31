"""SourcePrinter: ispisuje izraz onako kako se pise u jeziku Tessera

AstPrinter pokazuje oblik stabla, (* (+ a b) 2), a ovaj ispis moze da se
prekopira u program: (a + b) * 2.

Stablo iz synthesizera nema Grouping cvorove, pa zagrade dodajemo ovde, i to
samo gde bi bez njih parser napravio drugacije stablo. Svaki izraz ima nivo iz
tabele prioriteta u grammar.md, a svako mesto trazi neki najmanji nivo. Ako je
nivo izraza manji od trazenog, izraz ide u zagrade.
"""
from decimal import Decimal

from tessera.ast_nodes import Binary, Unary, Visitor

BINARY_LEVELS = {
    "or": 1,
    "and": 2,
    "==": 4, "!=": 4, "<": 4, "<=": 4, ">": 4, ">=": 4,
    "+": 5, "-": 5,
    "*": 6, "/": 6, "%": 6,
}
UNARY_LEVELS = {"not": 3, "-": 7}
ANY_LEVEL = 1       # mesto gde moze da stoji bilo koji izraz bez zagrada
COMPARISON = 4
PRIMARY = 8         # literali, imena, pozivi, konverzije i zagrade


def level_of(expr):
    if isinstance(expr, Binary):
        return BINARY_LEVELS[expr.op]
    if isinstance(expr, Unary):
        return UNARY_LEVELS[expr.op]
    return PRIMARY


def operand_levels(op):
    """Najmanji nivo koji binarni operator trazi levo i desno.

    Operatori su levo asocijativni: a - b - c je (a - b) - c, pa desno isti
    nivo mora u zagrade. Poredjenja ne mogu da se nadovezuju ni sa jedne strane.
    """
    level = BINARY_LEVELS[op]
    return (level + 1 if level == COMPARISON else level), level + 1


def hole_level(parent, hole):
    """Najmanji nivo izraza koji moze bez zagrada da zameni rupu u cvoru parent."""
    if isinstance(parent, Binary):
        left, right = operand_levels(parent.op)
        return left if parent.left is hole else right
    if isinstance(parent, Unary):
        return UNARY_LEVELS[parent.op]
    return ANY_LEVEL


class SourcePrinter(Visitor):
    """Samo za izraze: naredbe nam ne trebaju, jer rupa stoji na mestu izraza."""

    def to_string(self, expr, min_level=ANY_LEVEL):
        text = expr.accept(self)
        return f"({text})" if level_of(expr) < min_level else text

    def visit_literal(self, node):
        if node.literal_type == "float":
            # Lekser ne zna za zapis 1e+16, koji bi dao obican str.
            text = format(Decimal(str(node.value)), "f")
            return text if "." in text else text + ".0"
        return str(node.value)

    def visit_variable(self, node):
        return node.name

    def visit_hole(self, node):
        return node.name

    def visit_unary(self, node):
        space = " " if node.op == "not" else ""
        return node.op + space + self.to_string(node.operand, UNARY_LEVELS[node.op])

    def visit_binary(self, node):
        left, right = operand_levels(node.op)
        return f"{self.to_string(node.left, left)} {node.op} {self.to_string(node.right, right)}"

    def visit_call(self, node):
        return f"{node.name}({', '.join(self.to_string(arg) for arg in node.args)})"

    def visit_conversion(self, node):
        return f"{node.target_type}({self.to_string(node.operand)})"

    def visit_grouping(self, node):
        return f"({self.to_string(node.inner)})"


def to_source(expr, min_level=ANY_LEVEL):
    """Precica: izraz -> tekst koji moze da se upise u program."""
    return SourcePrinter().to_string(expr, min_level)
