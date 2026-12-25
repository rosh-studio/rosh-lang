# Rosh research core: rewrites and accepted lines

An appendix to [CORE.md](CORE.md), probed with it on 1 December 2026 at `b8f75ce2`. The same limits on what was checked
apply. `N:` is a line in `normalise.py`.

## Default normaliser rewrites

- `spawn thing y`, `make a y` create `y`; `spawn y` and `make object y` are refused.
- `delete x`, `remove x`, `get rid of x`, `take away x` destroy `x`; these and `destroy x` with a full stop
  (`delete x.`) quietly leave it, as do `delete x junk` and `destroy x junk`. `delete the x` quietly does nothing;
  `zap`, `erase`, bare `delete` are refused.
- `colour o red`, `paint o red`, `turn o red`, `change o colour to red`, `make the o red` set `o.color`;
  `make the o spin` sets `o.spin` to `0.5`. Close forms differ, with `o` existing: `make o red` or `make o spin`
  creates `red` or `spin`, leaving `o` (refused if that name exists); `make the o to red` creates `o_to`, coloured red;
  `colour o to red` (also `paint`, `turn`) sets `color` and also `color_desc` `to red`.
- Typos: with list `l`, `remove 1 form l` quietly leaves it and `add apple too l` makes thing `too_l`;
  `add 2 too l` is refused (`l` exists). All three are refused off.
- Politeness: `print hello thanks` prints `hello`; `print thanks` and quoted words stay. `set a to yes please`
  stores `'yes'`; `event e thanks` loses its payload name. `repeat 2 as ty` loses `ty`; with list `ty`,
  `remove 1 from ty` quietly leaves it.
- `set` on `.color`, `.colour`, `.material` can change values and add `_desc` (N:550), also in `when`/`define`,
  not one-line listeners. For existing `o`: `material to very old text` stores `'text'`; `material to a + b` (1, 2)
  stores `2`; `color to preferred` (holding `"blue"`) stores `'red'`; `colour to dark blue` sets `color` to
  `'darkblue'`.

## Wrong or half-written lines that are accepted

- `else junk`, even `else iff 1 == 2`, as plain `else`; `end junk`, `end end`.
- With `a` 5, `else` ran for `a is greater than 1` (refused off), `a == 1 + 2`, `a == 5 and a == 6`;
  `(a == 5)`, `a == (5)` were false.
- In `on … when`, `~`, `contains`, `≥`, parentheses, `and`, `is greater than 1` never fired (`a = 5`, `k==5` are
  refused). Unknown actions after `when` pass: with `k` 1, `on e when k == 1 fly away` (or `junk`, or `forget a.b`
  as the action) did nothing. Known actions read trailing words their own way: `print ok junk` prints `ok junk`,
  `set x to 1 junk` stores `1 junk`, `say hi forget a.b` says all of it.
- `on e do f p=1` drops the argument; `on e set y` does nothing; `on e set y to` stores `'to'`; junk after `do`
  is ignored; `on e destroy a junk` leaves `a`. LANGUAGE.md's `after 1 send e` does nothing.
- Stored as text: `1+2`, `(1+2)`, `1+2*3`, `7 % 2`, `-a`, `2 ** 3`, Unicode minus, unclosed/curly quotes,
  `random x y`; spaced `(1 + 2) * 3` is refused. `set` mangles `"10" > "9"` and `"a" == "a"` into text.
- `Set a To 1` makes `a.To`; tab-separated `set a to 5` makes `a.to`. Parameters without `with` (`define f p`,
  `define f n m`) are ignored, as are `with n,m`; `with n, m` drops `n`.
- `do f p = 1` and `p= 1` pass empty text, not nothing; `p =1` passes `1`. `do f p=m + 1` (`m` 4) passes `4`.
  `do f 5`, unknown arguments and extras in `when e extra words` are ignored. `repeat k + 1` (`k` 1) ran once;
  `repeat 2 times`, twice.
- `create 3 objects box` makes one `box`; `create banana x` passes; `create object o junk` makes `o_junk`.
  `from nosuch`, existing dotted `from a.b`, or `from s junk` gave empty `o`.
- `add "go to bed" to chores` makes list `bed" to chores` holding `"go`. A quoted
  `remove "back from town" from l` quietly leaves that item.
