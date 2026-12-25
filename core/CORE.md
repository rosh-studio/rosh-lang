# Rosh: the research core

The Python interpreter in `rosh-lang/src`, probed 1 December 2026 at `b8f75ce2`. Not the definition
(`conformance/THE-LANGUAGE.md` and `cases.json` are), nor a proof. Outside the core: Plain English, rendering,
widgets, rooms, JavaScript; the default normaliser changes core input. **PROVISIONAL:** type behaviour with no
maintainer decision found. `R:` and `P:` are lines in `runtime.py` and `parser.py`.

**Run:** `parse_string`, `Runtime.run`; normaliser on unless “off”. All 107 cases, both ways: 106 correct, 1 known
limit wrong (`bad-unknown-name`); case refusals named a line. **Not checked:** command line, script files,
JavaScript, live rooms, the portal's engine. Claims cover tried inputs.

## Execution and blocks

Tried parse errors (P:104) stopped a script before output. `run` (R:153) executes in order over one global store. A
runtime refusal stops it; earlier effects stay.

Blocks close with `end`. Stray `else`/`end`, unclosed `when`, a second `else` and `when` directly inside `when` were
refused (P:172). For `when` in `if`, `repeat`, `define` or `for each`: **with one `end`, it was accepted**, the `when`
line ignored and its body run with that block. `when a`, `if 1 == 1`, `when b`, `print x`, `end`, `end` printed `x`
on `send a`; `b` was not registered. With two `end`s it was refused only with no other block around that one:
`event b`, `if 1 == 1`, `repeat 1`, `when b`, `set r to 1`, `end`, `end` set `r` with no `send`. An outer `when`
also takes the second `end`.

## Values (R:74)

Types are dynamic: **number** (`7`, `1e3`; `4 / 2` is `2.0`), **text** (quoted, or words not read otherwise),
**true/false**, **list** (`[1,"a"]`, `create list l`; nested literals refused), **thing** (`create object o`),
**nothing** (`nothing`, `none`, `null`, omitted argument).

- **Decided** (THE-LANGUAGE 3): a first non-nothing value fixes a name's kind; `nothing` frees it. Tried changes
  were refused (R:505).
- **PROVISIONAL:** `1` then `1.5` is allowed; `1.0 == 1` is true; `true + 1` is `2`, `true + 1 + 1` refused;
  `1 > true` is false. `set b to a` copies a number, shares a list, and gives a new `b` text `'a'` if `a` is a thing
  or nothing.
- **Decided in P-060 (30 November), not built:** dynamic but strict; `"5" + 1` is a type error (normal mode guesses
  and warns, strict halts); `number of`, `text of`; text–number equality is false, warns, doesn't halt. Today
  `"5" + 1` gives `'51'`; `5 == "5"` is false, unwarned.
- **Refused:** text times number, division by zero, `if` ordering text against number.

## Statements

- `set` makes a missing parent thing; `set a 5` works. `set a.p to object b` needs thing `b`.
- `create object o from s` makes a shallow copy; reuse of `o` is refused. `destroy x` fires `destroy`; missing does
  nothing, a referenced thing is refused.
- `repeat n as i` reads `n` once, counts from 1, restores `i`; variable `2.9` runs twice, literal `2.5` is refused.
  `for each v in l` walks a snapshot; missing or non-list `l` is refused.
- `add` appends, making a missing undotted list; a number target is refused. `remove` takes the first equal item; a
  missing or non-list target does nothing.
- `define`/`do` procedures use globals, return nothing and restore parameters. Parameters need `with`, space-separated:
  `define f with n m`, then `do f n=1 m=2`. Early `do` and tried recursion are refused.
- `when` and `on` register when reached. Without its own `when`, `on` allows only the actions
  `set send say print destroy do play carry` (last two non-core). `send` synchronously runs handlers, then listeners.

## Default normaliser

It rewrites some lines before parsing, and some rewrites quietly change what a line does. They are listed in
[CORE-QUIRKS.md](CORE-QUIRKS.md).

## Expressions, conditions, events

**Expressions** (R:1179): spaced `+ - * /` with usual precedence, comparisons, `count of x`, `random a b`,
`set x to random`, and `set x to clamp n lo hi` where `n` names a number (`clamp 5 0 1` is stored as text). A bare
unknown word is text; `nosuch + 1` is refused.

**Conditions** (R:1083): one spaced comparison, `== != > < >= <=`. In `if`, `a==5`, `if ok`, `a = 5`, `contains` were
refused; `is`, `equals`, `is not` need the normaliser, and `if a is =5` compares with text `=5`. `on … when` parses
those three itself.

**Unset. Decided** (THE-LANGUAGE 3): `==` and `!=` always answer; in a handler or listener condition, an unset value
is quietly false. Observed: `nosuch != 1` was **true** inside and outside handlers and fired `on … when`.
`nosuch > 1` and `a > nosuch` (`a` 5) were quietly false in `when` and `on … when`, but refused outside a handler.

**Events** (R:59, R:269). Built-ins need no declaration. Another event with neither declaration nor handler is
refused; with only a handler, Python warns. At ten nested sends the next is skipped with only a Python warning. Runs
stop at 200,000 statements. 2,000 nested `if`s or calls raised `RecursionError`.

## Open

None is settled here; a difference may not be a bug.

### Disagreements: engine, LANGUAGE.md, THE-LANGUAGE.md

1. **Authority:** LANGUAGE.md calls itself ground truth for parsing; THE-LANGUAGE says it and cases outrank all.
2. **Refusals should name the line:** undeclared sends, the step limit, `RecursionError` did not, nor a raw
   `TypeError` from `set _say_count to "abc"` then `say hi`.
3. **Two rules not kept.** THE-LANGUAGE says a line “never quietly does something else”, and that Plain English must
   never read valid Rosh as something else. The default rewrites and the one-`end` `when` above conflict with these.
   So do many wrong or half-written lines that are accepted: see [CORE-QUIRKS.md](CORE-QUIRKS.md).
4. **`on` as one-line `when`:** listeners follow all handlers even if written first; actions and arguments differ.
5. **`add`:** THE-LANGUAGE says it starts a list if needed; `add 1 to o.items` is refused even when `o` exists.
6. **Names:** Decided 5 refuses bad names where made. `create object` wants each dot part to start `A–Z`, `a–z` or
   `_`, then Unicode letters, digits, `_`, `-`, at most 64 (P:424): precomposed `café`, `a名`, `_é` pass;
   decomposed `café`, `éa`, `π`, `名` fail; `ab é` becomes `ab_é`. It refuses `dragon?` and 65 characters; `set`
   accepts both (also `1a`, `-x`, `π`, `a..b`). `repeat 2 as bad name`, `define bad name!` silently keep `bad`;
   `add 1 to bad name`, `repeat 2 as bad!`, `define bad! name`, `event 9?` make bad names. `event my event` declares
   `my` with payload `event`. “Letter” needs definition.
7. **LANGUAGE.md**, in passages checked, omits `add`/`remove` statements, procedure parameters, `do` arguments and
   `forget`. It says terminal events are inactive; `Runtime.run` ran them. Its built-ins include `click_<name>`,
   `timer_done`, `game_*` (tried ones were refused when undeclared and unhandled) and omit `message`, `say`.
8. **`say`:** “to whoever is there” and “broadcast” omit that it sends event `say` and writes `_last_said`,
   `_say_count`, overwriting user values.
9. **P-060** (not in THE-LANGUAGE): today's joining conflicts with it, but cases `join-text-in-room`,
   `join-text-last-in-room` require it. Guessing rules and warning wording are **PROVISIONAL**.
10. **Unset `!=`:** does “quietly false” (Decided 3) or “always have an answer” govern it?

### Unmade or unstated choices

- Should `set nosuch.x` create a thing (it does)? Who may add properties? (Not settled 6–7.)
- **PROVISIONAL:** `do f n=m` evaluates `m`; `n=m+1` and `send e v=m` pass text; omitted parameters hide globals;
  payloads and `for each` can change a name's kind; `remove 1` can remove `true`; printing gives `True`, joining
  `true`; missing or number `count of` gives `0`; copies share nested lists; scene properties bypass kinds.
- Should blocks be atomic, and skipped sends or deep recursion be refusals? Is `forget` core?
