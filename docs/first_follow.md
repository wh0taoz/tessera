# first

FIRST(type) = { INT_KW, FLOAT_KW, BOOL_KW, VOID_KW }
FIRST(param) = { INT_KW, FLOAT_KW, BOOL_KW, VOID_KW }
FIRST(params) = FIRST(param) = { INT_KW, FLOAT_KW, BOOL_KW, VOID_KW }

FIRST(cmpOp) = { EQ_EQ, NOT_EQ, LT, LT_EQ, GT, GT_EQ }

FIRST(primary) = { INT_LIT, FLOAT_LIT, TRUE, FALSE, HOLE, IDENT, LPAREN } ∪ FIRST(type)
               = { INT_LIT, FLOAT_LIT, TRUE, FALSE, HOLE, IDENT, LPAREN, INT_KW, FLOAT_KW, BOOL_KW, VOID_KW }
FIRST(unary) = { MINUS } ∪ FIRST(primary)
             = { MINUS, INT_LIT, FLOAT_LIT, TRUE, FALSE, HOLE, IDENT, LPAREN, INT_KW, FLOAT_KW, BOOL_KW, VOID_KW }
FIRST(term) = FIRST(unary)
FIRST(additive) = FIRST(term)
FIRST(comparison) = FIRST(additive)
FIRST(notExpr) = { NOT } ∪ FIRST(comparison)
               = { NOT, MINUS, INT_LIT, FLOAT_LIT, TRUE, FALSE, HOLE, IDENT, LPAREN, INT_KW, FLOAT_KW, BOOL_KW, VOID_KW }
FIRST(andExpr) = FIRST(notExpr)
FIRST(orExpr) = FIRST(andExpr)
FIRST(expr) = FIRST(orExpr)
FIRST(args) = FIRST(expr)

FIRST(assignExpr) = { IDENT }
FIRST(assign) = FIRST(assignExpr) = { IDENT }
FIRST(varDecl) = FIRST(type) = { INT_KW, FLOAT_KW, BOOL_KW, VOID_KW }
FIRST(forInit) = FIRST(varDecl) ∪ FIRST(assign) = { INT_KW, FLOAT_KW, BOOL_KW, VOID_KW, IDENT }
FIRST(ifStmt) = { IF }
FIRST(whileStmt) = { WHILE }
FIRST(forStmt) = { FOR }
FIRST(returnStmt) = { RETURN }
FIRST(breakStmt) = { BREAK }
FIRST(continueStmt) = { CONTINUE }
FIRST(exprStmt) = FIRST(expr)
FIRST(stmt) = FIRST(varDecl) ∪ FIRST(assign) ∪ FIRST(ifStmt) ∪ FIRST(whileStmt) ∪ FIRST(forStmt)
              ∪ FIRST(constDecl) ∪ FIRST(returnStmt) ∪ FIRST(breakStmt) ∪ FIRST(continueStmt) ∪ FIRST(exprStmt)
            = { CONST, IF, WHILE, FOR, RETURN, BREAK, CONTINUE,
                NOT, MINUS, INT_LIT, FLOAT_LIT, TRUE, FALSE, HOLE, IDENT, LPAREN, INT_KW, FLOAT_KW, BOOL_KW, VOID_KW }

FIRST(block) = { LCURLY }
FIRST(funcDef) = { DEF }
FIRST(constDecl) = { CONST }
FIRST(topDecl) = FIRST(funcDef) ∪ FIRST(constDecl) = { DEF, CONST }
FIRST(program) = FIRST(topDecl) ∪ { EOF } = { DEF, CONST, EOF }

# follow

FOLLOW(program) = { }   (početni simbol, posle njega nema ničega)
FOLLOW(topDecl) = FIRST(topDecl) ∪ { EOF } = { DEF, CONST, EOF }
FOLLOW(funcDef) = FOLLOW(topDecl) = { DEF, CONST, EOF }
FOLLOW(constDecl) = FOLLOW(topDecl) ∪ FOLLOW(stmt) = { DEF, CONST, EOF } ∪ FOLLOW(stmt)
FOLLOW(params) = { RPAREN }
FOLLOW(param) = { COMMA } ∪ FOLLOW(params) = { COMMA, RPAREN }
FOLLOW(type) = { IDENT } ∪ FIRST(block) ∪ { LPAREN } = { IDENT, LCURLY, LPAREN }

FOLLOW(stmt) = FIRST(stmt) ∪ { RCURLY }
             = { CONST, IF, WHILE, FOR, RETURN, BREAK, CONTINUE,
                 NOT, MINUS, INT_LIT, FLOAT_LIT, TRUE, FALSE, HOLE, IDENT, LPAREN, INT_KW, FLOAT_KW, BOOL_KW, VOID_KW,
                 RCURLY }
FOLLOW(ifStmt) = FOLLOW(stmt)
FOLLOW(whileStmt) = FOLLOW(stmt)
FOLLOW(forStmt) = FOLLOW(stmt)
FOLLOW(returnStmt) = FOLLOW(stmt)
FOLLOW(breakStmt) = FOLLOW(stmt)
FOLLOW(continueStmt) = FOLLOW(stmt)
FOLLOW(exprStmt) = FOLLOW(stmt)
FOLLOW(forInit) = FIRST(expr)
FOLLOW(varDecl) = FOLLOW(stmt) ∪ FOLLOW(forInit) = FOLLOW(stmt)   (FIRST(expr) je već u FOLLOW(stmt))
FOLLOW(assign) = FOLLOW(stmt) ∪ FOLLOW(forInit) = FOLLOW(stmt)
FOLLOW(assignExpr) = { SEMI, RPAREN }
FOLLOW(block) = FOLLOW(funcDef) ∪ { ELIF, ELSE } ∪ FOLLOW(ifStmt) ∪ FOLLOW(whileStmt) ∪ FOLLOW(forStmt)
              = { DEF, CONST, EOF, ELIF, ELSE } ∪ FOLLOW(stmt)

FOLLOW(args) = { RPAREN }
FOLLOW(expr) = { SEMI, RPAREN, COMMA }
FOLLOW(orExpr) = FOLLOW(expr) = { SEMI, RPAREN, COMMA }
FOLLOW(andExpr) = { OR } ∪ FOLLOW(orExpr) = { OR, SEMI, RPAREN, COMMA }
FOLLOW(notExpr) = { AND } ∪ FOLLOW(andExpr) = { AND, OR, SEMI, RPAREN, COMMA }
FOLLOW(comparison) = FOLLOW(notExpr) = { AND, OR, SEMI, RPAREN, COMMA }
FOLLOW(cmpOp) = FIRST(additive)
              = { MINUS, INT_LIT, FLOAT_LIT, TRUE, FALSE, HOLE, IDENT, LPAREN, INT_KW, FLOAT_KW, BOOL_KW, VOID_KW }
FOLLOW(additive) = FIRST(cmpOp) ∪ FOLLOW(comparison)
                 = { EQ_EQ, NOT_EQ, LT, LT_EQ, GT, GT_EQ, AND, OR, SEMI, RPAREN, COMMA }
FOLLOW(term) = { PLUS, MINUS } ∪ FOLLOW(additive)
             = { PLUS, MINUS, EQ_EQ, NOT_EQ, LT, LT_EQ, GT, GT_EQ, AND, OR, SEMI, RPAREN, COMMA }
FOLLOW(unary) = { MUL, DIV, MOD } ∪ FOLLOW(term)
              = { MUL, DIV, MOD, PLUS, MINUS, EQ_EQ, NOT_EQ, LT, LT_EQ, GT, GT_EQ, AND, OR, SEMI, RPAREN, COMMA }
FOLLOW(primary) = FOLLOW(unary)

# LL(1)

Provera 1: alternative (|), FIRST skupovi opcija ne smeju da se seku

topDecl:  FIRST(funcDef) ∩ FIRST(constDecl) = { DEF } ∩ { CONST } = ∅   → OK
type:     INT_KW, FLOAT_KW, BOOL_KW, VOID_KW su različiti tokeni   → OK
forInit:  FIRST(varDecl) ∩ FIRST(assign) = { INT_KW, FLOAT_KW, BOOL_KW, VOID_KW } ∩ { IDENT } = ∅   → OK
notExpr:  { NOT } ∩ FIRST(comparison) = ∅   → OK
cmpOp:    EQ_EQ, NOT_EQ, LT, LT_EQ, GT, GT_EQ su različiti tokeni   → OK
unary:    { MINUS } ∩ FIRST(primary) = ∅   → OK
primary:  INT_LIT | FLOAT_LIT | TRUE | FALSE | HOLE | IDENT | FIRST(type) | LPAREN
          svaka opcija počinje drugim tokenom   → OK
additive: ( PLUS | MINUS ) su različiti tokeni   → OK
term:     ( MUL | DIV | MOD ) su različiti tokeni   → OK

stmt:     CONST, IF, WHILE, FOR, RETURN, BREAK, CONTINUE se ne pojavljuju nigde drugde, i
          FIRST(varDecl) ∩ FIRST(assign) = ∅, ali:
          FIRST(assign)  ∩ FIRST(exprStmt) = { IDENT }                              → KONFLIKT
          FIRST(varDecl) ∩ FIRST(exprStmt) = { INT_KW, FLOAT_KW, BOOL_KW, VOID_KW } → KONFLIKT

Provera 2: opcioni i ponovljeni delovi ([ ] i { }),
FIRST(unutra) ne sme da se seče sa onim što dolazi posle zagrada

program:    { topDecl } EOF                  FIRST(topDecl) = { DEF, CONST }  vs  { EOF }   → OK
funcDef:    [ params ] RPAREN                FIRST(params) = tipovi  vs  { RPAREN }   → OK
params:     { COMMA param }                  { COMMA }  vs  FOLLOW(params) = { RPAREN }   → OK
block:      { stmt } RCURLY                  FIRST(stmt)  vs  { RCURLY }   → OK
ifStmt:     { ELIF ... }                     { ELIF }  vs  { ELSE } ∪ FOLLOW(ifStmt)   → OK
ifStmt:     [ ELSE block ]                   { ELSE }  vs  FOLLOW(ifStmt)   → OK
returnStmt: [ expr ] SEMI                    FIRST(expr)  vs  { SEMI }   → OK
orExpr:     { OR andExpr }                   { OR }  vs  FOLLOW(orExpr) = { SEMI, RPAREN, COMMA }   → OK
andExpr:    { AND notExpr }                  { AND }  vs  FOLLOW(andExpr) = { OR, SEMI, RPAREN, COMMA }   → OK
comparison: [ cmpOp additive ]               FIRST(cmpOp)  vs  FOLLOW(comparison) = { AND, OR, SEMI, RPAREN, COMMA }   → OK
additive:   { ( PLUS | MINUS ) term }        { PLUS, MINUS }  vs  FOLLOW(additive)   → OK
term:       { ( MUL | DIV | MOD ) unary }    { MUL, DIV, MOD }  vs  FOLLOW(term)   → OK
primary:    IDENT [ LPAREN ... ]             { LPAREN }  vs  FOLLOW(primary)   → OK
primary:    LPAREN [ args ] RPAREN           FIRST(args)  vs  { RPAREN }   → OK
args:       { COMMA expr }                   { COMMA }  vs  FOLLOW(args) = { RPAREN }   → OK

Zaključak

Gramatika je LL(1) svuda osim u pravilu stmt.

Primer konflikta:
  x = 5;        → assign,    počinje sa IDENT
  f(x);         → exprStmt,  počinje sa IDENT
  int y = 1;    → varDecl,   počinje sa INT_KW
  int(z);       → exprStmt,  počinje sa INT_KW (konverzija)

Rešenje: u stmt parser gleda dva tokena unapred (LL(2) samo na tom mestu):
  IDENT, pa EQ        → assign    (EQ nije u FOLLOW(primary), pa izraz ne može da nastavi sa =)
  IDENT, pa bilo šta  → exprStmt
  tip, pa IDENT       → varDecl
  tip, pa LPAREN      → exprStmt  (konverzija tipa)
Ostatak gramatike ostaje LL(1).
