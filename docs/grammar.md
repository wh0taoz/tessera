# Gramatika jezika Tessera

G = (N, Σ, P, S)

**N** (neterminali):
program, topDecl, constDecl, funcDef, params, param, type, block, stmt,
varDecl, assign, assignExpr, ifStmt, whileStmt, forStmt, forInit,
returnStmt, breakStmt, continueStmt, exprStmt, expr, orExpr, andExpr,
notExpr, comparison, cmpOp, additive, term, unary, primary, args

**Σ** (terminali, vrste tokena iz `tokens.py`):
DEF, RETURN, CONST, IF, ELIF, ELSE, WHILE, FOR, BREAK, CONTINUE,
AND, OR, NOT, TRUE, FALSE, INT_KW, FLOAT_KW, BOOL_KW, VOID_KW,
INT_LIT, FLOAT_LIT, IDENT, HOLE,
PLUS, MINUS, MUL, DIV, MOD, EQ, EQ_EQ, NOT_EQ, LT, LT_EQ, GT, GT_EQ, ARROW,
LPAREN, RPAREN, LCURLY, RCURLY, COMMA, SEMI, EOF

**S** (početni simbol): program

**P** (produkcije):

program     → { topDecl } EOF
topDecl     → funcDef | constDecl
constDecl   → CONST type IDENT EQ expr SEMI
funcDef     → DEF IDENT LPAREN [ params ] RPAREN ARROW type block
params      → param { COMMA param }
param       → type IDENT
type        → INT_KW | FLOAT_KW | BOOL_KW | VOID_KW

block       → LCURLY { stmt } RCURLY
stmt        → varDecl | constDecl | assign | ifStmt | whileStmt | forStmt
            | returnStmt | breakStmt | continueStmt | exprStmt
varDecl     → type IDENT EQ expr SEMI
assign      → assignExpr SEMI
assignExpr  → IDENT EQ expr
forStmt     → FOR LPAREN forInit expr SEMI assignExpr RPAREN block
forInit     → varDecl | assign
ifStmt      → IF LPAREN expr RPAREN block
              { ELIF LPAREN expr RPAREN block } [ ELSE block ]
whileStmt   → WHILE LPAREN expr RPAREN block
returnStmt  → RETURN [ expr ] SEMI
breakStmt   → BREAK SEMI
continueStmt→ CONTINUE SEMI
exprStmt    → expr SEMI

expr        → orExpr
orExpr      → andExpr { OR andExpr }
andExpr     → notExpr { AND notExpr }
notExpr     → NOT notExpr | comparison
comparison  → additive [ cmpOp additive ]
cmpOp       → EQ_EQ | NOT_EQ | LT | LT_EQ | GT | GT_EQ
additive    → term { ( PLUS | MINUS ) term }
term        → unary { ( MUL | DIV | MOD ) unary }
unary       → MINUS unary | primary
primary     → INT_LIT | FLOAT_LIT | TRUE | FALSE | HOLE
            | IDENT [ LPAREN [ args ] RPAREN ]
            | type LPAREN expr RPAREN
            | LPAREN expr RPAREN
args        → expr { COMMA expr }


**Tabela prioriteta i asocijativnosti**

Nivo    Operatori	                                Asocijativnost	    Neterminal
1	    or	                                        levo	            orExpr
2	    and	                                        levo	            andExpr
3	    not                                         (prefiksni)	desno   notExpr
4	    == != < <= > >=	                            nije asocijativno   comparison
5	    + -	                                        levo	            additive
6	    * / %	                                    levo	            term
7	    - (unarni)	                                desno	            unary
8	    literali, imena, pozivi, konverzije, zagrade    n/a	            primary


**Semanticka pravila**

Imena i opsezi
1. Blok { ... } otvara novi opseg. Unutrašnji blokovi vide imena iz spoljašnjih.
2. Ime ne sme biti deklarisano dvaput u istom bloku. Unutrašnji blok sme da zakloni ime iz spoljašnjeg. Parametri su u istom opsegu kao telo funkcije, pa telo ne sme ponovo da ih deklariše. Funkcije i globalne konstante dele globalni opseg.
3. Ime mora biti deklarisano pre upotrebe, osim funkcija: funkcije mogu da se pozivaju bez obzira na redosled definisanja, pa i rekurzivno.
4. Promenljiva iz for (int i = 0) vidljiva je samo unutar petlje.
5. Dve funkcije ne smeju imati isto ime.

Konstante
6. const mora imati početnu vrednost, i ne sme se menjati nakon deklaracije.
7. Početna vrednost globalne konstante je literal, uz dozvoljen minus ispred broja (-1). Pozivi funkcija, drugi izrazi i rupe nisu dozvoljeni.

Tipovi
8. Nema implicitnih konverzija: int i float se ne mešaju (1 + 2.0 je greška). Eksplicitno: float(1) + 2.0. Jedine dozvoljene konverzije su int → float i float → int.
9. Operandi aritmetičkih operatora (+ - * /) su istog tipa, int ili float. % radi samo nad int. Unarni minus radi nad int i float i ne menja tip.
10. Operandi and, or, not su bool. Poređenja < <= > >= rade nad int/float (oba istog tipa), == i != rade i nad bool. Rezultat poređenja je uvek bool.
11. Uslovi u if, elif i while (kao i u sredini for-a) moraju biti bool.
12. Dodela i početna vrednost moraju odgovarati deklarisanom tipu.
13. Poziv funkcije mora imati tačan broj i tipove argumenata.
14. void sme da se piše samo kao povratni tip funkcije, ne kao tip promenljive ili parametra.

Tok izvršavanja
15. return izraz; mora odgovarati povratnom tipu. U void funkciji piše se samo return;.
16. Svaka putanja kroz funkciju koja nije void mora da završi sa return. Petlja se nikad ne računa kao siguran return, pa ni while (True).
17. break i continue smeju da stoje samo unutar petlje.
18. Program mora imati funkciju main bez parametara koja vraća int.

Rupe
19. Rupa ?ime može da stoji gde god može izraz. Njen očekivani tip određuje kontekst (deklarisani tip, povratni tip, bool za uslov, tip parametra...). Ako kontekst ne određuje tip (?a == ?b, ili ?; kao naredba), to je greška. Program sa rupama je legalan u analizi, ali se ne može izvršiti.

Izvršavanje
20. Izrazi i argumenti funkcije računaju se sleva nadesno.
21. and i or ne računaju desni operand ako je rezultat već poznat.
22. int / int odseca ka nuli (-7 / 2 je -3). a % b ima znak deljenika (-7 % 3 je -1).
23. Deljenje nulom (int ili float) je greška u toku izvršavanja.
24. int(x) iz float odseca ka nuli. Celi brojevi nemaju ograničenje veličine.
25. Funkcija vidi globalne konstante i svoje lokalne promenljive, ne i promenljive pozivaoca.
26. Dubina poziva je ograničena na 400. Evaluacija rupe je greška u toku izvršavanja.