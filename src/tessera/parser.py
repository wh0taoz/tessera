"""Parser jezika Tessera: rekurzivni spust (recursive descent)

Parser dobija listu tokena od leksera i pravi stablo (AST) od klasa iz
ast_nodes.py. Za svaki neterminal iz gramatike postoji tacno jedna
metoda parse_..., i metode se pozivaju onim redom kojim gramatika raspisuje
pravila. Pravila prevodjenja gramatike u kod:

    A → B C            parse_B(); parse_C()
    A → B | C          if (sledeći token počinje sa B) parse_B() else parse_C()
    { B }              while (sledeći token počinje sa B): parse_B()
    [ B ]              if (sledeći token počinje sa B): parse_B()
    TERMINAL           consume(TERMINAL, ...)

"Pocinje sa B" je upravo FIRST(B) iz first/follow
"""
import sys
from pathlib import Path

from tessera.ast_nodes import (
    Assign, Binary, Block, Break, Call, ConstDecl, Continue, Conversion,
    ExprStmt, For, FunctionDef, Grouping, Hole, If, Literal, Param, Program,
    Return, Unary, VarDecl, Variable, While,
)
from tessera.ast_printer import AstPrinter
from tessera.lexer import LexError, Lexer
from tessera.tokens import TokenType as T

# Skupovi tokena koji se koriste na vise mesta.
TYPE_KINDS = (T.INT_KW, T.FLOAT_KW, T.BOOL_KW, T.VOID_KW)
COMPARISON_KINDS = (T.EQ_EQ, T.NOT_EQ, T.LT, T.LT_EQ, T.GT, T.GT_EQ)


class ParseError(Exception):
    """Sintaksna greska: pamti poruku i tacnu poziciju."""

    def __init__(self, message, token):
        super().__init__(f"line {token.line}, column {token.column}: {message}")
        self.message = message
        self.line = token.line
        self.column = token.column


def at(thing):
    """Pozicija tokena ili cvora, u obliku koji AST cvorovi traze: line=..., column=..."""
    return {"line": thing.line, "column": thing.column}


def describe(token):
    """Kako token izgleda u poruci o gresci."""
    if token.kind == T.EOF:
        return "end of file"
    return repr(token.text)


class Parser:
    def __init__(self, tokens):
        self.tokens = tokens   # cela lista tokena, na kraju je EOF
        self.pos = 0           # indeks tokena koji sledeci treba obraditi


    # Pomocne metode
    def peek(self):
        """Trenutni token, ne trosi se"""
        return self.tokens[self.pos]

    def peek_next(self):
        """Token iza trenutnog (drugi token unapred). Potreban samo u parse_statement."""
        if self.pos + 1 >= len(self.tokens):
            return self.tokens[-1]  # EOF
        return self.tokens[self.pos + 1]

    def previous(self):
        """Poslednji potroseni token."""
        return self.tokens[self.pos - 1]

    def at_end(self):
        return self.peek().kind == T.EOF

    def advance(self):
        """Potrosi trenutni token i vrati ga. Na kraju ulaza ostaje na EOF."""
        if not self.at_end():
            self.pos += 1
        return self.previous()

    def check(self, kind):
        """Da li je trenutni token ove vrste? Ne trosi ga."""
        return self.peek().kind == kind

    def match(self, *kinds):
        """Ako je trenutni token jedna od ovih vrsta, potrosi ga i vrati True."""
        if self.peek().kind in kinds:
            self.advance()
            return True
        return False

    def error(self, expected):
        """Pravi gresku 'ocekivano X, pronadjeno Y' na trenutnom tokenu."""
        return ParseError(f"expected {expected}, found {describe(self.peek())}", self.peek())

    def consume(self, kind, expected):
        """Potrosi token trazene vrste, a ako nije takav, prijavi gresku."""
        if self.check(kind):
            return self.advance()
        raise self.error(expected)

    
    # program, funkcije, konstante
    # program → { topDecl } EOF
    def parse_program(self):
        first = self.peek()
        declarations = []
        while not self.at_end():
            declarations.append(self.parse_top_decl())
        return Program(declarations, **at(first))

    # topDecl → funcDef | constDecl
    def parse_top_decl(self):
        if self.check(T.DEF):
            return self.parse_function_def()
        if self.check(T.CONST):
            return self.parse_const_decl()
        raise self.error("'def' or 'const' at the top level")

    # constDecl → CONST type IDENT EQ expr SEMI
    def parse_const_decl(self):
        start = self.consume(T.CONST, "'const'")
        type_name = self.parse_type()
        name = self.consume(T.IDENT, "constant name").text
        self.consume(T.EQ, "'=' after constant name")
        value = self.parse_expression()
        self.consume(T.SEMI, "';' after constant value")
        return ConstDecl(type_name, name, value, **at(start))

    # funcDef → DEF IDENT LPAREN [ params ] RPAREN ARROW type block
    def parse_function_def(self):
        start = self.consume(T.DEF, "'def'")
        name = self.consume(T.IDENT, "function name").text
        self.consume(T.LPAREN, "'(' after function name")
        params = []
        if not self.check(T.RPAREN):
            params = self.parse_params()
        self.consume(T.RPAREN, "')' after parameters")
        self.consume(T.ARROW, "'->' before the return type")
        return_type = self.parse_type()
        body = self.parse_block()
        return FunctionDef(name, params, return_type, body, **at(start))

    # params → param { COMMA param }
    def parse_params(self):
        params = [self.parse_param()]
        while self.match(T.COMMA):
            params.append(self.parse_param())
        return params

    # param → type IDENT
    def parse_param(self):
        start = self.peek()
        type_name = self.parse_type()
        name = self.consume(T.IDENT, "parameter name").text
        return Param(type_name, name, **at(start))

    # type → INT_KW | FLOAT_KW | BOOL_KW | VOID_KW
    def parse_type(self):
        if self.match(*TYPE_KINDS):
            return self.previous().text   # "int", "float", "bool" ili "void"
        raise self.error("a type (int, float, bool or void)")

    
    # naredbe
    # block → LCURLY { stmt } RCURLY
    def parse_block(self):
        start = self.consume(T.LCURLY, "'{'")
        statements = []
        # Petlja se zavrsava na '}'. Ako stigne EOF, parse_statement ili
        # consume ispod prijavljuju gresku, pa se petlja nikad ne vrti beskonacno.
        while not self.check(T.RCURLY) and not self.at_end():
            statements.append(self.parse_statement())
        self.consume(T.RCURLY, "'}' at the end of the block")
        return Block(statements, **at(start))

    # stmt → varDecl | constDecl | assign | ifStmt | whileStmt | forStmt
    #      | returnStmt | breakStmt | continueStmt | exprStmt
    def parse_statement(self):
        kind = self.peek().kind

        # Ovde se rešava jedini LL(1) konflikt gramatike: drugi token odlučuje.
        if kind in TYPE_KINDS:
            if self.peek_next().kind == T.IDENT:
                return self.parse_var_decl()       # int x = ...;
            return self.parse_expr_stmt()          # int(x);  (konverzija)
        if kind == T.IDENT and self.peek_next().kind == T.EQ:
            return self.parse_assign()             # x = ...;
        # Ako je IDENT iza kog nije '=', pada se na parse_expr_stmt (poziv f(x);)

        if kind == T.CONST:
            return self.parse_const_decl()
        if kind == T.IF:
            return self.parse_if()
        if kind == T.WHILE:
            return self.parse_while()
        if kind == T.FOR:
            return self.parse_for()
        if kind == T.RETURN:
            return self.parse_return()
        if kind == T.BREAK:
            return self.parse_break()
        if kind == T.CONTINUE:
            return self.parse_continue()
        return self.parse_expr_stmt()

    # varDecl → type IDENT EQ expr SEMI
    def parse_var_decl(self):
        start = self.peek()
        type_name = self.parse_type()
        name = self.consume(T.IDENT, "variable name").text
        self.consume(T.EQ, "'=' after variable name")
        value = self.parse_expression()
        self.consume(T.SEMI, "';' after variable declaration")
        return VarDecl(type_name, name, value, **at(start))

    # assign → assignExpr SEMI
    def parse_assign(self):
        node = self.parse_assign_expr()
        self.consume(T.SEMI, "';' after assignment")
        return node

    # assignExpr → IDENT EQ expr      (bez tacke-zareza, koristi se i u for petlji)
    def parse_assign_expr(self):
        start = self.consume(T.IDENT, "variable name")
        self.consume(T.EQ, "'=' after variable name")
        value = self.parse_expression()
        return Assign(start.text, value, **at(start))

    # ifStmt → IF LPAREN expr RPAREN block { ELIF LPAREN expr RPAREN block } [ ELSE block ]
    #
    # Svaki elif je u stablu novi If unutar else grane, pa se elif obradjuje
    # rekurzivnim pozivom iste metode (zato se ovde trosi ili IF ili ELIF).
    def parse_if(self):
        start = self.advance()   # IF ili ELIF; pozivalac je već proverio koji je
        self.consume(T.LPAREN, f"'(' after '{start.text}'")
        condition = self.parse_expression()
        self.consume(T.RPAREN, "')' after the condition")
        then_block = self.parse_block()

        else_branch = None
        if self.check(T.ELIF):
            else_branch = self.parse_if()
        elif self.match(T.ELSE):
            else_branch = self.parse_block()
        return If(condition, then_block, else_branch, **at(start))

    # whileStmt → WHILE LPAREN expr RPAREN block
    def parse_while(self):
        start = self.consume(T.WHILE, "'while'")
        self.consume(T.LPAREN, "'(' after 'while'")
        condition = self.parse_expression()
        self.consume(T.RPAREN, "')' after the condition")
        body = self.parse_block()
        return While(condition, body, **at(start))

    # forStmt → FOR LPAREN forInit expr SEMI assignExpr RPAREN block
    # forInit → varDecl | assign        (oba sama trosi svoj ';')
    def parse_for(self):
        start = self.consume(T.FOR, "'for'")
        self.consume(T.LPAREN, "'(' after 'for'")
        if self.peek().kind in TYPE_KINDS:
            init = self.parse_var_decl()
        elif self.check(T.IDENT):
            init = self.parse_assign()
        else:
            raise self.error("a variable declaration or assignment to start the 'for'")
        condition = self.parse_expression()
        self.consume(T.SEMI, "';' after the 'for' condition")
        step = self.parse_assign_expr()
        self.consume(T.RPAREN, "')' after the 'for' clauses")
        body = self.parse_block()
        return For(init, condition, step, body, **at(start))

    # returnStmt → RETURN [ expr ] SEMI
    def parse_return(self):
        start = self.consume(T.RETURN, "'return'")
        value = None
        if not self.check(T.SEMI):
            value = self.parse_expression()
        self.consume(T.SEMI, "';' after return value")
        return Return(value, **at(start))

    # breakStmt → BREAK SEMI
    def parse_break(self):
        start = self.consume(T.BREAK, "'break'")
        self.consume(T.SEMI, "';' after 'break'")
        return Break(**at(start))

    # continueStmt → CONTINUE SEMI
    def parse_continue(self):
        start = self.consume(T.CONTINUE, "'continue'")
        self.consume(T.SEMI, "';' after 'continue'")
        return Continue(**at(start))

    # exprStmt → expr SEMI
    def parse_expr_stmt(self):
        start = self.peek()
        expr = self.parse_expression()
        self.consume(T.SEMI, "';' after expression")
        return ExprStmt(expr, **at(start))

    # izrazi: jedna metoda po nivou prioriteta, od najnižeg ka najvišem
    # expr → orExpr
    def parse_expression(self):
        return self.parse_or()

    # orExpr → andExpr { OR andExpr }
    def parse_or(self):
        left = self.parse_and()
        while self.match(T.OR):
            right = self.parse_and()
            left = Binary("or", left, right, **at(left))
        return left

    # andExpr → notExpr { AND notExpr }
    def parse_and(self):
        left = self.parse_not()
        while self.match(T.AND):
            right = self.parse_not()
            left = Binary("and", left, right, **at(left))
        return left

    # notExpr → NOT notExpr | comparison
    def parse_not(self):
        if self.match(T.NOT):
            start = self.previous()
            operand = self.parse_not()
            return Unary("not", operand, **at(start))
        return self.parse_comparison()

    # comparison → additive [ cmpOp additive ]      (nije asocijativno)
    def parse_comparison(self):
        left = self.parse_additive()
        if self.match(*COMPARISON_KINDS):
            op = self.previous().text
            right = self.parse_additive()
            if self.peek().kind in COMPARISON_KINDS:
                raise ParseError(
                    "comparison operators cannot be chained (a < b < c is not allowed)",
                    self.peek(),
                )
            return Binary(op, left, right, **at(left))
        return left

    # additive → term { ( PLUS | MINUS ) term }
    def parse_additive(self):
        left = self.parse_term()
        while self.match(T.PLUS, T.MINUS):
            op = self.previous().text
            right = self.parse_term()
            left = Binary(op, left, right, **at(left))
        return left

    # term → unary { ( MUL | DIV | MOD ) unary }
    def parse_term(self):
        left = self.parse_unary()
        while self.match(T.MUL, T.DIV, T.MOD):
            op = self.previous().text
            right = self.parse_unary()
            left = Binary(op, left, right, **at(left))
        return left

    # unary → MINUS unary | primary
    def parse_unary(self):
        if self.match(T.MINUS):
            start = self.previous()
            operand = self.parse_unary()
            return Unary("-", operand, **at(start))
        return self.parse_primary()

    # primary → INT_LIT | FLOAT_LIT | TRUE | FALSE | HOLE
    #         | IDENT [ LPAREN [ args ] RPAREN ]
    #         | type LPAREN expr RPAREN
    #         | LPAREN expr RPAREN
    def parse_primary(self):
        token = self.peek()

        if self.match(T.INT_LIT):
            return Literal(int(token.text), "int", **at(token))
        if self.match(T.FLOAT_LIT):
            return Literal(float(token.text), "float", **at(token))
        if self.match(T.TRUE):
            return Literal(True, "bool", **at(token))
        if self.match(T.FALSE):
            return Literal(False, "bool", **at(token))
        if self.match(T.HOLE):
            return Hole(token.text, **at(token))

        if self.match(T.IDENT):
            if self.match(T.LPAREN):                     # poziv funkcije
                args = []
                if not self.check(T.RPAREN):
                    args = self.parse_args()
                self.consume(T.RPAREN, "')' after the arguments")
                return Call(token.text, args, **at(token))
            return Variable(token.text, **at(token))

        if self.match(*TYPE_KINDS):                      # konverzija: float(x)
            self.consume(T.LPAREN, f"'(' after '{token.text}' (type conversion)")
            operand = self.parse_expression()
            self.consume(T.RPAREN, "')' after the conversion operand")
            return Conversion(token.text, operand, **at(token))

        if self.match(T.LPAREN):                         # (izraz)
            inner = self.parse_expression()
            self.consume(T.RPAREN, "')' after the expression")
            return Grouping(inner, **at(token))

        raise self.error("an expression")

    # args → expr { COMMA expr }
    def parse_args(self):
        args = [self.parse_expression()]
        while self.match(T.COMMA):
            args.append(self.parse_expression())
        return args


def parse(source):
    """Precica: tekst programa -> stablo (Program)."""
    parser = Parser(Lexer(source).tokenize())
    try:
        return parser.parse_program()
    except RecursionError:
        # Npr. stotine zagrada jedna u drugoj: rekurzivni spust potrosi Python stek.
        raise ParseError("program is nested too deeply", parser.peek()) from None


# Pokretanje iz terminala: python src/tessera/parser.py examples/ok/max.tsr
if __name__ == "__main__":
    source = Path(sys.argv[1]).read_text(encoding="utf-8")
    try:
        print(AstPrinter().to_string(parse(source)))
    except (LexError, ParseError) as error:
        print(error)
        sys.exit(1)