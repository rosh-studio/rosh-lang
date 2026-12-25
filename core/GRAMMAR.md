# Rosh: the core grammar, as built

What the Python engine in `rosh-lang/src` reads, as run on 1 December 2026 at commit `b8f75ce2`. It isn't the
definition: `conformance/THE-LANGUAGE.md` and `cases.json` outrank it. The core is the one in `core/CORE.md`, which
also says what each statement does.

`tests/test_grammar_generated.py` generates programmes from this page with a fixed seed.

## 1. Lines

A source is a list of lines. One line is one statement, except `else if`, which is two on one line. There is no
statement separator and no continuation.

Each line goes through two stages:

1. **Plain English** (the normaliser, on by default; `parse_string(..., normalise=False)` skips it). See section 8.
2. **Parsing.** Outer whitespace is dropped, so indentation means nothing. A line that is empty or starts with `#`
   does nothing. The first whitespace-separated word, in any letter case, picks the statement. Any other first word
   is refused: `<string>:3: Unknown keyword: 'frobnicate'`.

**Comments.** `#` outside quotes starts a comment to the end of the line, even with no space before it. A `#` that
starts a hex colour (`#` then 3, 4, 6 or 8 hex digits, then a word boundary) is kept. `'` opens a quote only at the
start of a line or after whitespace, so `don't` doesn't. Inside `"…"`, a backslash escapes the next character.

**Line numbers** count source lines from 1. A parse refusal reads `<string>:N: …` and nothing runs. Most refusals
made while running read `… (line N) …`; see Open for one that doesn't.

## 2. Blocks

```ebnf
program     = { statement | block | when-block } ;
block       = if-block | repeat-block | for-block | define-block ;
if-block    = "if" condition [ "then" ] NL body
              { "else" "if" condition [ "then" ] NL body }
              [ "else" NL body ]
              "end" ;
repeat-block = "repeat" count [ "as" name ] NL body "end" ;
for-block    = "for" "each" name "in" name NL body "end" ;
define-block = "define" name [ "with" { name } ] NL body "end" ;
when-block   = "when" event-name { word } [ "then" ] NL body "end" ;
body         = { statement | block } ;
```

What EBNF can't say:

- One `end` closes a whole `if … else if … else` chain.
- Text after `end` or `else` is ignored when a space, a tab or `#` separates it: `End now` and `end .` work. A final
  `end.` is refused (`<string>:3: Unknown keyword: 'end.'`), and so is `else.`. `else if` is recognised only with a
  literal space after `else` (for a tab, see Open, bug 4).
- A stray `end` or `else`, or a block with no `end` (a top-level `when` too), is refused before anything runs. With
  `else if`, a missing `end` is reported at the last `else if` line, not at the outer `if`.
- The grammar puts `when` at top level only. `when` directly inside a `when` is refused, with one `end` or two.
- **`when` inside `if`, `repeat`, `for each` or `define`.** The parser collects these blocks first and reads the
  `when` line in them as an ordinary line, so it opens nothing:
  - **One `end`:** accepted. That `end` closes the surrounding block. The `when` line registers no handler, and the
    lines after it run as part of that block, with no `send` (Open, bug 6). Under a top-level `when`, this leaves the
    outer `when` still needing its own `end`.
  - **Two `end`s:** the first closes the surrounding block. If nothing else is open, the second is refused, naming its
    line. If another block is open around them, such as a top-level `when`, the second closes that, and the inner
    `when` line is still ignored.
  - **No `end`:** the surrounding block is refused as unclosed.
- `else` inside `repeat`, `for` or `define`, or a second `else` in an `if`, is refused as a block with no `end`.

## 3. Tokens

```ebnf
name        = part { "." part } ;
part        = ( ascii-letter | "_" ) { letter | digit | "_" | "-" } ;   (* 64 characters at most *)
ascii-letter = "A".."Z" | "a".."z" ;
string      = '"' { char | "\" char } '"' | "'" { char } "'" ;
integer     = [ "+" | "-" ] digit { digit | "_" digit } ;
float       = (* whatever Python's float() reads, if finite: 1.5, .5, 5., 1e3 *) ;
boolean     = "true" | "false" ;                                  (* any case *)
nothing     = "nothing" | "none" | "null" ;                       (* any case *)
list        = (* a flat JSON array: [1,"a",true,null] *) ;
arith-op    = "+" | "-" | "*" | "/" ;
compare-op  = "==" | "!=" | ">" | "<" | ">=" | "<=" ;
```

- **`name` is the rule `create` applies to the name it makes**; it doesn't check the kind or the `from` name. The
  first character of each part is an ASCII letter or `_`. Each later one is `-` or anything Python's `\w` matches,
  which isn't limited to ASCII: `create object café` and `create object _é` are accepted; `create object éclair` and
  `create object a.é` are refused. Other statements don't apply the rule where tried: `set éclair to 1` and
  `add 1 to éclair` are accepted (see Open).
- THE-LANGUAGE Decided 5 says a bad name is refused where it's made; it doesn't say whether "letter" means ASCII only.
- `letter` and `digit` here stand for what `\w` matches apart from `_`; that includes characters such as `²`.
- An operator in an expression needs a space on both sides. Without them the whole thing is a word: `m+1` and
  `rock-paper` are text.
- `nan`, `inf` and the like stay words. `1e309` is refused as too big.
- Limits: text 100,000 characters; integers 1,024 bits; 64 operands in one expression.

## 4. Statements

`REST` is the rest of the line as written. `word` has no spaces.

```ebnf
statement   = set | create | destroy | forget | print | say | add | remove
            | do | event | on | send ;

set         = "set" target "to" value
            | "set" word { word } word ;          (* no `to`: the last word is the value *)
create      = "create" [ digits ] kind [ "as" ] name-words [ "from" name-words ] { word } ;
kind        = "object" | "objects" | "number" | "string" | "list" | "scene" | word ;
destroy     = "destroy" REST ;
forget      = "forget" name "." part ;
print       = "print" [ string | REST ] ;
say         = "say" ( string | REST ) ;
add         = "add" REST "to" REST ;
remove      = "remove" REST "from" REST ;
do          = "do" name { key "=" ( string | word ) } ;
event       = "event" word { word } ;
send        = "send" word { key "=" word } ;
on          = "on" event-words action [ REST ]
            | "on" event-words "when" word word on-value word [ REST ] ;   (* that last word isn't checked *)
action      = "set" | "send" | "say" | "print" | "destroy" | "do" | "play" | "carry" ;
value       = expression | REST ;                 (* section 5 *)
```

Notes:

- **`set`.** It splits at the first ` to ` (lower case, with spaces). A line ending in `to` (any case) is refused.
  A target without a dot has its spaces turned into dots: `set m z to 1` sets `m.z`. With a dot, the words before
  the last dot are joined with `_`, and the property must be one word. `set a.p to object b` makes a checked
  reference.
- **`create`.** At least three words. Words up to `from` or `as` are joined with `_`, so `create object big door`
  makes `big_door`. The kind isn't limited by the parser. Words left over are ignored.
- **`print`.** Bare `print` writes a blank line. If the text starts with a quote it must end with the same one.
- **`say`.** Quotes come off only if both ends match; empty text is refused.
- **`add` / `remove`.** The parser splits at the first `to` / `from`, in any case (but see Open for `TO`).
- **`do`.** A quoted argument may hold spaces. Reading stops, silently, where there's no further `=`.
- **`send`.** Split at whitespace. Every word after the event needs an `=`; quotes don't group words.
- **`repeat`.** `count` is the first word: a number, or the name of one. A written number must be a whole one: `2`,
  `+2` and `1_0` are accepted; `2.5`, `2.0` and `2e1` are refused. A number held by a name has its fraction cut off:
  after `set k to 2.9`, `repeat k` runs twice. A name holding 0.5 or -2.9 runs nothing, with no refusal. More than
  10,000 is refused, counted after the cut (a name holding 10000.5 runs 10,000 times; 10001.5 is refused). Zero or
  less runs nothing. A name holding `true`, text, a list or nothing is refused. These refusals happen while running:
  `repeat 2.5 (line 1): that isn't a number of times`.
- **`when`.** A trailing `then` is dropped. Only the first word is the event.
- **`on`.** The event is every word up to `when` or an action word, joined with `_`. `if` there is refused. In the
  condition, `is` and `equals` become `==`, and `is not` becomes `!=`; a quoted value may hold spaces. The operator
  is only partly checked. When it isn't one of the six, some unquoted words containing `=` are refused
  (`k = 1`, `k==1`, `k =>1`, `k ~ k=1`), while `k ~ 1`, `k contains 1` and `k ~ "a=b"` are accepted,
  and in those tries the rule never fired. `k is greater` is different, because `is` has become `==`:
  `on ping when k is greater set r to 1` is stored as `k == greater` with action `set`. With `k` 1 it doesn't fire;
  with `k` holding `"greater"` it does. Without `when`, a line with no action word is refused: `on ping frobnicate`.
  With `when`, a word must follow the value, but **it isn't checked** against `action`: any word is accepted, and in
  the inputs of Open's bug 5 the rule then does nothing and says nothing. Without `when`, an unknown word before an
  action word is part of the event: `on ping frobnicate set r to 1` waits for `ping_frobnicate`.

The parser also reads `get`, `carry`, `go`, `look`, `connect`, `sprite`, `sound`, `play`, `animate`, `use`, `after`
and `background`. They are outside the core and this page.

## 5. Values and expressions

The value after `set … to` is **not** parsed as a tree. The engine tries these in order, on the whole text:

1. `nothing`, `none`, `null`.
2. `count of NAME`.
3. One `"…"` string, or `'…'`, or a flat `[…]` list.
4. `random [LOW HIGH]`, `clamp NAME LOW HIGH`.
5. An expression: operands with spaced operators.
6. Something that still looks like an expression but can't be worked out is refused.
7. An integer, a float, then `true` / `false`.
8. The name of something that has a value that isn't nothing or a thing: that value.
9. **Otherwise the text as written.**

```ebnf
expression  = comparison | sum ;
comparison  = operand compare-op operand ;
sum         = product { ( "+" | "-" ) product } ;
product     = operand { ( "*" | "/" ) operand } ;
operand     = integer | float | boolean | string | name ;
```

| Precedence | Operators | Association |
|---|---|---|
| higher | `*` `/` | left |
| lower | `+` `-` | left |

- There are no parentheses, no unary minus apart from a signed number, and no `and`, `or` or `not`.
- A comparison joins **two** operands. It doesn't combine with arithmetic: `set a to 1 + 2 == 3` is refused.
- In a chain of three or more operands, every operand needs a value. Text joins only if every operator is `+`.
- `/` gives a float.

## 6. Conditions

```ebnf
condition   = operand compare-op REST
            | [ "not" ] "carrying" word ;          (* outside the core *)
```

- `if` accepts only the six operators, plus `is`, `is not` and `equals`, which Plain English rewrites. Anything
  else is refused with the line.
- One comparison only. The right side is everything after the operator, as one value; it is never worked out as
  arithmetic.

## 7. When a bare word is text

A bare word is one that isn't quoted, a number, `true`, `false` or nothing-word.

| Where | If the word names a value | If it doesn't |
|---|---|---|
| `set … to W`, `add W to l`, `remove W from l`, `do f p=W` | that value | text |
| the same, when the name holds a thing or nothing | text (the word itself) | |
| `send e p=W` | text, as built (unsettled: see Open) | text |
| left of `if` or `on … when` | that value | **no value**, never text |
| right of `if` or `on … when` | that value (a thing too) | text |
| an operand in a chain of three or more | that value | refused |
| either side of a two-operand sum or comparison in `set` | that value (two properties referring to one thing compare equal; one against the thing's own name was false) | refused |
| `repeat W` | that number, any fraction cut off; refused if it isn't a number | refused |
| `print W`, `say W` | text: use `{W}` for the value | text |

- Quoting always means text, on either side: `if "a" == a` compares two texts.
- On the left of a condition, "no value" makes `!=` true and `==` false (`== nothing` is true). Ordering it
  (`>`, `<`, `>=`, `<=`) is refused, except inside a handler or listener, where it's quietly false.
- On the right, a word with no value stays text, so `==` and `!=` compare it as text. After `set a to 5`,
  `if a > nosuch` is refused (`can't compare a number with text`); inside a `when`, or in `on … when`, it's quietly
  false. That doesn't cover every case: in a listener, `a < pear` with `a` holding `"b"` compared two texts and fired,
  and `a > oak!` with `a` 5 was refused.
- In `print` and `say`, `{name}` is replaced by the value. An unknown `{name}` stays as written; a name holding
  nothing prints as empty.

## 8. Plain English comes first

The normaliser rewrites a line before it's parsed, and can turn one line into two. This page doesn't give a grammar
for it. What touches core-looking lines:

- Courtesy words come off the start and end (`please`, `thanks`, `ok`, `can you`, …), but not in `say`, not inside
  quotes, and not straight after words such as `to` or `object`.
- `if a is b` / `equals` / `is not` become `==` / `!=`.
- `delete`, `get rid of`, `take away` and `remove` (without `from`) become `destroy`.
- `make`, `add` (without ` to `), `spawn`, `build`, `put`, `place` become `create`.
- `colour`, `paint`, `turn`, `change … colour to` and some `make the …` forms become `set`.
- `set X.color to V` and `set X.material to V` may become two `set` lines (see Open).

## Open

Exact inputs, with the normaliser on. "Bug" is used only where THE-LANGUAGE.md or a case settles it.

### Bugs (strict xfail in the test, one line each in `rosh-dev/BUGS.md`)

1. **Bad names are accepted** (Decided 5: refused where made). Accepted: `set dragon? to 1`, `set 1a to 1`,
   `set -x to 1`, `set o.bad! to 1` after `create object o`, `set a.. to 1` (stores `{'a': {'': {'': 1}}}`), `set`
   with a 65-letter name, `add 1 to dragon?`, `repeat 2 as 9?`, `for each 9? in items`, `define 9?`,
   `define f with 9?`.
2. **An undeclared send names no line** (a refusal must name the line). `set a to 1`, two blank lines,
   `send nosuch`: `Undeclared event: 'nosuch'. Use 'event nosuch' to declare it first.`
3. **Plain English changes a valid colour or material line** (it must never read valid Rosh as something else).
   After `set preferred to "#123456"`, `set m.color to preferred` stores `red` (a colour found inside the word) and
   `color_desc` `#123456`. After `set old to 3`, `set m.material to old + 1` stores `material` 1 and
   `material_desc` 4. Both are right with `normalise=False`. BUGS.md already had the colour matching in general
   (1 Aug, 1 Nov). Also seen: `set m.color to "not red, blue"` stores `red`.
4. **`else`, a tab, `if` loses its condition** (it never quietly does something else). With `x` 3, in
   `if x == 1` / `set r to 1` / `else<tab>if x == 2` / `set r to 2` / `end`, line 4 is read as a plain `else`, so `r`
   becomes 2. With a space, `r` stays unset, which is right.
5. **`on … when` takes any word as its action** (it never quietly does something else). After `event ping` and
   `set k to 1`, each of these is accepted, and `send ping` then changes nothing, with no refusal:
   `on ping when k == 1 frobnicate it`, `on ping when k frobnicate 1 set r to 1` (`r` is never set),
   `on ping when k == 1 sett r to 1`, `on ping when k == 1 then set r to 1`,
   `on ping when k == 1 and k == 2 set r to 1`.
6. **A `when` inside a block, with one `end`, doesn't wait for its event** (THE-LANGUAGE's `when e` ... `end`: it
   stores the body and waits for `e`). Each of these is accepted and sets `r` to 1 with no `send`; `b` gets no
   handler:
   - `event b` / `if 1 == 1` / `when b` / `set r to 1` / `end`
   - `event b` / `repeat 1` / `when b` / `set r to 1` / `end`
   - `event b` / `add 1 to items` / `for each v in items` / `when b` / `set r to 1` / `end`
   - `event b` / `define f` / `when b` / `set r to 1` / `end` / `do f`

   With `if 1 == 2` instead, nothing happens and nothing is refused. In the `if` form, `when b then`, and
   `When b extra words` closed by `End now`, also set `r` with no `send`.

### Already logged elsewhere

- `create object a`, `add 1 to a.b`: refused `'a.b' is not a list`, where `add` should start a list
  (`tests/test_name_kind_pairs.py`). `add 1 to o.items` with no `o` is refused too; whether it should make `o` is
  undecided (THE-LANGUAGE 7).
- `send ping v="two words"` is refused. `send e a="x=1 y=2"` delivers the text `"x=1`.

### Unsettled: accepted lines that look broken

Neither page settles these, so the test doesn't assert them.

- **The correctly closed form of a `when` inside a block is refused.** `event b` / `if 1 == 1` / `when b` /
  `set r to 1` / `end` / `end` / `send b` is refused: `<string>:6: end has no matching block`. In THE-LANGUAGE.md
  and the cases looked at, nothing says whether a `when` may sit inside a block, so whether this should run or be
  refused with a clearer message isn't settled. CORE.md records both this and bug 6's behaviour.
- **A fraction held by a name in `repeat`** is cut off, while a written one is refused (section 4). CORE.md records
  it; in THE-LANGUAGE.md and the cases searched, nothing settles it.
- **Capital `TO` or `FROM` in `add` and `remove`.** In the pages and cases searched, nothing says whether these words
  may be written in capitals, so whether such a line is valid Rosh isn't settled. The parser takes them: with
  `normalise=False`, `add 1 To items` appends and `remove 1 FROM l` removes. Plain English only sees a lower-case
  ` to ` or ` from `, so with it on (the default):
  - `add 1 To items`, `add 1 TO items`, `ADD 1 TO items` and `Add 1 To items` become `create …` and make a thing
    called `items`. `Add 1 to items` and `ADD 1 to items` append.
  - `add 1 to l`, then `add 2 TO l`, is refused: `'l' already exists`.
  - `add 1 to l`, then `remove 1 FROM l` (also `remove 1 From l` or `REMOVE 1 FROM l`), leaves `l` as `[1]` with no
    error: the line becomes `destroy 1 FROM l`.

  If capitals are valid, the `add` lines are the misreading THE-LANGUAGE names for `add 1 to items` (case
  `list-add-each`), and the `remove` lines quietly do something else. If they aren't, the page asks for a clear
  refusal, which the `add 1 To items` and `remove 1 FROM l` lines don't give. Which it is, is the maintainer's choice.
- `create object éclair` is refused (`'éclair' can't be a name`), and so is `create object a.é`; `create object café`
  and `set éclair to 1` are accepted. No page says whether a name may use non-ASCII letters.
- After `set oak to 4`, `send scored value=1 tag=oak` gives the handler the text `oak`, where `do f p=oak` would give
  `4`. Neither page says what a bare word in `send` means when it names a value, so the test doesn't assert it.
- `else whatever words` is a plain `else`. `End now` is `end`.
- `set a TO 5` sets `a.TO`. `set`, tab, `a`, tab, `to`, tab, `5` sets `a.to` to 5.
- `repeat -1` runs nothing. `add to items` makes a thing called `items`. `remove 1 items` is accepted.
- `on ping set`, `on ping when k set a to 1` and `say "x` are accepted; the last says `"x`.
- `create object a b` makes `a_b`. `create widget w` is accepted. `make a ball` creates `ball`.
- `event ping 9?`: event and field names aren't checked.
- `set a to "x`, `set a to 1 +`, `set a to 5;` and `set a to + 1` store the text.
- [CORE-QUIRKS.md](CORE-QUIRKS.md) has more (extra words after `repeat`, `when`, `do` and `define`; `if x == 1 + 2`).

### Courtesy words

- `set a to yes please` stores `yes`; with `normalise=False`, `yes please`. `print hello thanks` prints `hello`.
  The page's rule about valid Rosh argues against this, but the stripping is deliberate and tested
  (`tests/test_politeness_is_not_syntax.py`), so it's left as a question.
- Many courtesy words used to be slow to run. On 1 December `"set a to " + "please " * n` took under 0.01 s at
  n = 1,000 (7,009 characters) and under 0.1 s at 15,000 (105,009 characters), and stored `please`. This test leaves
  that input out.

## What the generator doesn't cover

- Almost all of Plain English: only `is`, `is not` and `equals` in `if`, and comments, pass through it on purpose.
  No courtesy words, verbs, colour or material lines (apart from bug 3's two fixed inputs).
- `random`, `clamp`, `count of` anything but a list, non-ASCII names, capital `TO` / `FROM`, escapes in strings, exponent and underscore
  numbers.
- Random arithmetic uses numbers and names of numbers: no booleans, no text except two fixed joins. Comparisons are
  between small whole numbers, plus fixed text and nothing forms. No `if` against a thing or list.
- Nesting is shallow: `repeat` in `repeat`, an `if` chain, a loop body. No random block nesting.
- `when` inside `if`, `repeat`, `for each` or `define` is never generated. Bug 6's four blocks are fixed inputs.
- Multi-word names, `create` with a count, `from` or `as`, `create scene`.
- `on` with `destroy`, `do`, `print`, `play` or `carry`; a quoted `on … when` value; built-in events apart from
  `start` in one fixed line; `when` with filter words.
- `destroy` of a property or missing name, and its `destroy` event; refusals to destroy a referenced thing.
- `carrying`, and every statement outside the core.
- **`on` lines are never mutated.** The generator makes only valid ones, so passing says nothing about which broken
  `on` lines are refused. Bug 5's inputs are fixed ones.
- A `send` bare word that is also the name of a value: the generator sends only words that name nothing.
- Broken lines are mutations chosen where a page settles the refusal. It doesn't make random character damage, so
  passing doesn't mean every broken line is refused.
- The portal's engine copy, compiled JavaScript and live rooms aren't run.

`rosh-dev/tools/conformance/fuzz.py` already generates programmes to compare the engine with portal rooms. This test
follows its productions and mutations but doesn't import it, because it needs the portal app.
