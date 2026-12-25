"""Programmes generated from core/GRAMMAR.md, valid and slightly broken, fixed seed.

A valid programme is generated together with the state and output it should
leave. A broken one must be refused, naming the line. A broken form is asserted
only where conformance/THE-LANGUAGE.md or cases.json says it's refused; the
others are listed under "Open" in core/GRAMMAR.md, which also says what this
generator doesn't cover.

Some productions follow rosh-dev/tools/conformance/fuzz.py. That tool compares
the engine with portal rooms and needs the portal app, so it isn't imported.

Python engine in src/ only.
"""
from __future__ import annotations

import io
import random
import re
import time
import warnings

import pytest

from rosh_lang.core.parser import parse_string
from rosh_lang.core.runtime import Runtime

SEED = 20261130
ROUNDS = 40  # of every production and every breakage

COMPARE = {
    "==": lambda a, b: a == b,
    "!=": lambda a, b: a != b,
    ">": lambda a, b: a > b,
    "<": lambda a, b: a < b,
    ">=": lambda a, b: a >= b,
    "<=": lambda a, b: a <= b,
}
# Spellings of an operator that `if` accepts.
SPELLINGS = {"==": ("==", "is", "equals"), "!=": ("!=", "is not")}
# Words the generator uses as text. None is a name it ever sets, a keyword
# value, or a word the plain-English layer rewrites.
WORDS = ("oak", "granite", "north-wall", "amber", "slate_2", "kestrel")
QUOTED = ("two words", "a # not a comment", "1 + 1", "end", "set x to", "semi; colon!", "", "{unknown}")


def run(source):
    """(state without the engine's own _ keys, printed text, refusal or None)."""
    out = io.StringIO()
    runtime = Runtime(output=out)
    refusal = None
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            runtime.run(parse_string(source))
        except Exception as exc:  # the engine refuses with several types
            refusal = exc
    state = {k: v for k, v in runtime.state.items() if not k.startswith("_")}
    return state, out.getvalue(), refusal


def names_line(refusal, line):
    """Parse errors say `<string>:3:`; runtime refusals say `line 3`."""
    return re.search(rf"<string>:{line}:|\bline {line}\b", str(refusal)) is not None


def typed(value):
    """So that 1, 1.0 and True don't count as the same result."""
    if isinstance(value, dict):
        return {k: typed(v) for k, v in value.items()}
    if isinstance(value, list):
        return [typed(v) for v in value]
    return (type(value).__name__, value)


# ── Values and expressions ─────────────────────────────────────


def literal(rng):
    """(source, value)"""
    kind = rng.randrange(6)
    if kind == 0:
        n = rng.randint(-999, 999)
        return str(n), n
    if kind == 1:
        x = rng.randint(-99, 99) + rng.choice((0.25, 0.5, 0.75))
        return str(x), x
    if kind == 2:
        word = rng.choice(("true", "false", "True", "FALSE"))
        return word, word.lower() == "true"
    if kind == 3:
        text = rng.choice(QUOTED)
        return f'"{text}"', text
    if kind == 4:
        text = rng.choice([q for q in QUOTED if "'" not in q])
        return f"'{text}'", text
    word = rng.choice(WORDS)
    return word, word


def chain(rng, names):
    """A number expression of 2 to 6 operands: (source, value).

    Python's own arithmetic is the expected value: the same precedence and left
    association. Divisors are non-zero literals.
    """
    source, mirror = [], []
    previous = None
    for i in range(rng.randint(2, 6)):
        if i:
            previous = rng.choice("+-*/")
            source.append(previous)
            mirror.append(previous)
        if previous == "/":
            n = rng.choice((1, 2, 4, 5))
            source.append(str(n))
            mirror.append(str(n))
        elif names and rng.random() < 0.35:
            name = rng.choice(sorted(names))
            source.append(name)
            mirror.append(f"({names[name]})")
        else:
            n = rng.randint(-9, 12)
            source.append(str(n))
            mirror.append(f"({n})")
    return " ".join(source), eval(" ".join(mirror))  # noqa: S307 - generated digits only


# ── Valid productions: each gives (lines, expected state, expected output) ──


def p_literal(rng):
    source, value = literal(rng)
    return [f"set v to {source}"], {"v": value}, ""


def p_nothing(rng):
    word = rng.choice(("nothing", "none", "null", "Nothing"))
    return ["set v to 1", f"set v to {word}", 'set v to "now text"', f"set w to {word}"], {
        "v": "now text", "w": None}, ""


def p_bare_word(rng):
    """A bare word is a name's value if the name has one, else text."""
    word, other = rng.sample(WORDS, 2)
    n = rng.randint(1, 99)
    return [
        f"set before to {word}",
        f"set {word} to {n}",
        f"set after to {word}",
        "create object thing_a",
        "set t to thing_a",  # a thing isn't copied: its name stays text
        f"set gone to {n}",
        "set gone to nothing",
        "set g to gone",  # a name holding nothing reads as the word
        f'set q to "{word}"',
        f"set u to {other}",
    ], {"before": word, word: n, "after": n, "thing_a": {}, "t": "thing_a", "gone": None,
        "g": "gone", "q": word, "u": other}, ""


def p_arithmetic(rng):
    a, b = rng.randint(-9, 12), rng.randint(1, 9)
    source, value = chain(rng, {"a": a, "b": b})
    return [f"set a to {a}", f"set b to {b}", f"set r to {source}"], {"a": a, "b": b, "r": value}, ""


def p_set_forms(rng):
    n, k = rng.randint(-99, 99), rng.randint(-99, 99)
    pad = " " * rng.randint(1, 4)
    keyword = rng.choice(("set", "SET", "Set"))
    return [
        "create object m",
        f"{pad}{keyword}{pad}m.x{pad}to{pad}{n}",
        f"set m.y {k}",  # without `to`
        f"set m z to {n}",  # a space for the dot
        f"set c to {k}  # a note",
        "# a whole-line comment",
        "",
        "set fresh.x to 1",
    ], {"m": {"x": n, "y": k, "z": n}, "c": k, "fresh": {"x": 1}}, ""


def p_join(rng):
    word, n = rng.choice(WORDS), rng.randint(0, 99)
    return [f'set s to "{word} " + {n}', f'set t to s + "!" + s'], {
        "s": f"{word} {n}", "t": f"{word} {n}!{word} {n}"}, ""


def p_compare_value(rng):
    a, b = rng.randint(-3, 3), rng.randint(-3, 3)
    op = rng.choice(sorted(COMPARE))
    return [f"set r to {a} {op} {b}"], {"r": COMPARE[op](a, b)}, ""


def p_if(rng):
    x, a, b = (rng.randint(-3, 3) for _ in range(3))
    first, second = rng.choice(sorted(COMPARE)), rng.choice(sorted(COMPARE))
    spelt = rng.choice(SPELLINGS.get(first, (first,)))
    then = rng.choice(("", " then"))
    expected = 1 if COMPARE[first](x, a) else 2 if COMPARE[second](x, b) else 3
    return [
        f"set x to {x}", f"set a to {a}",
        f"if x {spelt} a{then}", "  set r to 1",
        f"else if x {second} {b}", "  set r to 2",
        "else", "  set r to 3", "end",
    ], {"x": x, "a": a, "r": expected}, ""


def p_if_text_and_nothing(rng):
    word, other = rng.sample(WORDS, 2)
    tried = rng.choice((word, other))
    return [
        f"set phase to {word}",
        "set r to 0", f"if phase == {tried}", "set r to 1", "end",  # bare word with no value
        "set q to 0", f'if phase != "{tried}"', "set q to 1", "end",
        "set u to 0", "if unset_name == nothing", "set u to 1", "end",
        "set d to 0", "if unset_name != 1", "set d to 1", "end",
        "set e to 0", "if unset_name == 1", "set e to 1", "end",
    ], {"phase": word, "r": int(tried == word), "q": int(tried != word), "u": 1, "d": 1, "e": 0}, ""


def p_repeat(rng):
    k, j, start = rng.randint(0, 4), rng.randint(1, 3), rng.randint(-5, 5)
    return [
        f"set k to {k}", f"set total to {start}", "set last to 0", "set i to 77",
        "repeat k as i",
        f"  repeat {j}", "    set total to total + 1", "  end",
        "  set last to i",
        "end",
    ], {"k": k, "total": start + k * j, "last": k, "i": 77}, ""  # i is restored


def p_list(rng):
    items = [rng.randint(0, 3) for _ in range(rng.randint(1, 5))]
    gone = rng.randint(0, 3)
    left = list(items)
    if gone in left:
        left.remove(gone)
    return [
        *[f"add {n} to items" for n in items],
        f"remove {gone} from items",
        "create list names",
        f'add "{rng.choice(WORDS)} one" to names',
        "set size to count of items",
        "set seen to 0",
        "for each item in items",
        "  set seen to seen * 10 + item",
        "end",
    ], {"items": left, "names": None, "size": len(left),
        "seen": int("".join(map(str, left)) or 0)}, ""


def p_list_literal(rng):
    a, word = rng.randint(-9, 9), rng.choice(WORDS)
    return [f'set l to [{a}, "{word}", true, null]'], {"l": [a, word, True, None]}, ""


def p_define(rng):
    a, b = rng.randint(-99, 99), rng.randint(-99, 99)
    word = rng.choice(WORDS)
    return [
        "set first to 5", "set r to 0",
        "define change with first second",
        "  set r to first", "  set s to second",
        "end",
        f"set n to {b}",
        f'do change first={a} second="{word} two"',
        "set held to r",
        "do change first=n second=s",  # a bare word is that name's value
    ], {"first": 5, "r": b, "s": f"{word} two", "n": b, "held": a}, ""


def p_redefine(rng):
    a, b = rng.randint(0, 9), rng.randint(10, 19)
    return [
        "define f", f"set r to {a}", "end", "do f", "set first to r",
        "define f", f"set r to {b}", "end", "do f",
    ], {"r": b, "first": a}, ""


def p_when(rng):
    n = rng.randint(-99, 99)
    # The pages don't say what a sent bare word means when it names a value, so
    # the word sent here names nothing.
    name, word = rng.sample(WORDS, 2)
    return [
        f"set {name} to 4",
        "event scored value tag",
        "when scored",
        "  set r to value",
        "  set t to tag",
        "end",
        f"send scored value={n} tag={word}",
    ], {name: 4, "r": n, "t": word}, ""


def p_on(rng):
    k, limit, n = rng.randint(-3, 3), rng.randint(-3, 3), rng.randint(-99, 99)
    op = rng.choice(sorted(COMPARE))
    return [
        f"set k to {k}", "set r to 0", "set s to 0",
        f"on ping set r to {n}",
        f"on ping when k {op} {limit} set s to 1",
        "on ping send pong",
        'on pong say "heard it"',
        "send ping",
    ], {"k": k, "r": n, "s": int(COMPARE[op](k, limit))}, "heard it\n"


def p_print(rng):
    n, word = rng.randint(-99, 99), rng.choice(WORDS)
    return [
        f"set n to {n}", "create object m", f"set m.tag to {word}",
        'print "n is {n}, tag {m.tag}, {missing}"',
        f"print bare {word} and {{n}}",
        "print",
        f"say {word}",
    ], {"n": n, "m": {"tag": word}}, f"n is {n}, tag {word}, {{missing}}\nbare {word} and {n}\n\n{word}\n"


def p_create(rng):
    name = rng.choice(("m", "lamp", "x_", "a-1", "n" * 64, "Box_2"))
    return [
        f"create object {name}", "create number count_a", "create string label_a",
        "create list list_a", "create object spare", "destroy spare",
        f"set {name}.size to 2", f"set {name}.colour_a to red", f"forget {name}.size",
        "create object b", f"set b.parent_ref to object {name}",
    ], {name: {"colour_a": "red"}, "count_a": 0, "label_a": "", "list_a": [], "b": {"parent_ref": name}}, ""


PRODUCTIONS = (
    p_literal, p_nothing, p_bare_word, p_arithmetic, p_set_forms, p_join, p_compare_value,
    p_if, p_if_text_and_nothing, p_repeat, p_list, p_list_literal, p_define, p_redefine,
    p_when, p_on, p_print, p_create,
)


def fix_expected(production, lines, expected):
    """The one value p_list can't know before its text is chosen."""
    if production is p_list:
        added = next(line for line in lines if line.endswith(" to names"))
        expected["names"] = [added.split('"')[1]]
    return expected


def generate(rng, production):
    lines, expected, output = production(rng)
    return lines, fix_expected(production, lines, expected), output


@pytest.mark.parametrize("production", PRODUCTIONS, ids=lambda p: p.__name__)
def test_valid_programmes_leave_the_expected_state(production):
    rng = random.Random(f"{SEED}:{production.__name__}")
    for _ in range(ROUNDS):
        lines, expected, output = generate(rng, production)
        source = "\n".join(lines)
        state, printed, refusal = run(source)
        assert refusal is None, f"refused a valid programme: {refusal}\n{source}"
        assert typed(state) == typed(expected), source
        assert printed == output, source


# ── Slightly broken: refused before anything runs ──────────────

# An unclosed `if` with an `else if` is reported at the `else if` line.
OPENER = re.compile(r"^\s*(else\s+if|if|repeat|define|when|for)\b", re.I)
UNKNOWN = ("frobnicate widget", "sett v to 1", "st v to 1", "iff v == 1", "wen ping", "ned", "v = 1", "} end")
BAD_NAMES = ("dragon?", "9a", "-x", "a!b", "o..p", "o.9", "n" * 65)


def lines_of(rng):
    return generate(rng, rng.choice(PRODUCTIONS))[0]


def insert(rng, lines, bad):
    """Put `bad` somewhere; returns (lines, its 1-based number)."""
    at = rng.randrange(len(lines) + 1)
    return lines[:at] + [bad] + lines[at:], at + 1


def b_unknown_word(rng):
    lines, at = insert(rng, lines_of(rng), rng.choice(UNKNOWN))
    return lines, {at}


def b_nothing_after_to(rng):
    bad = rng.choice(("set v to", "set m.y to", "set m.y to   ", "set v TO", "set v to # a note"))
    lines, at = insert(rng, lines_of(rng), bad)
    return lines, {at}


def b_stray_end(rng):
    lines = lines_of(rng) + [rng.choice(("end", "End", "  end  "))]
    return lines, {len(lines)}


def b_stray_else(rng):
    lines = lines_of(rng) + [rng.choice(("else", "  else", "else if v == 1"))]
    # `else if` is read as `else` and an `if` that then has no end.
    return lines, {len(lines)}


def b_missing_end(rng):
    """Lose the last `end` of a programme with blocks. Which opener is then
    unclosed depends on nesting, so any opener's line will do."""
    lines = generate(rng, rng.choice((p_if, p_repeat, p_list, p_define, p_redefine, p_when)))[0]
    last = max(i for i, line in enumerate(lines) if line.strip() == "end")
    lines = lines[:last] + lines[last + 1:]
    return lines, {i + 1 for i, line in enumerate(lines) if OPENER.match(line)}


def b_if_operator(rng):
    op = rng.choice(("=", "<>", "=<", "=>", "contains", "~", "!"))
    lines = lines_of(rng)
    at = len(lines) + 1
    return lines + [f"if v {op} 1", "set v to 2", "end"], {at}


def b_send_without_a_name(rng):
    lines, at = insert(rng, lines_of(rng), rng.choice(("send ping 8", "send ping loud", "send ping a=1 8")))
    return lines, {at}


def b_bad_create_name(rng):
    lines, at = insert(rng, lines_of(rng), f"create object {rng.choice(BAD_NAMES)}")
    return lines, {at}


PARSE_BREAKS = (
    b_unknown_word, b_nothing_after_to, b_stray_end, b_stray_else, b_missing_end,
    b_if_operator, b_send_without_a_name, b_bad_create_name,
)


@pytest.mark.parametrize("breakage", PARSE_BREAKS, ids=lambda b: b.__name__)
def test_broken_lines_are_refused_with_their_line_and_nothing_runs(breakage):
    rng = random.Random(f"{SEED}:{breakage.__name__}")
    for _ in range(ROUNDS):
        lines, numbers = breakage(rng)
        source = "\n".join(lines)
        state, printed, refusal = run(source)
        assert refusal is not None, f"accepted a broken programme:\n{source}"
        assert any(names_line(refusal, n) for n in numbers), f"{refusal}\nexpected line in {numbers}\n{source}"
        assert (state, printed) == ({}, ""), source


# ── Slightly broken: refused when the line runs ────────────────
# Each is (lines to add after a valid programme, which of them is refused).
# The added names start `z_`, so they can't meet the valid programme's.

RUNTIME_BREAKS = {
    "do-undefined": (["do z_nowhere"], 1, {}),
    "do-above-define": (["do z_later", "define z_later", "end"], 1, {}),
    "do-itself": (["define z_loop", "do z_loop", "end", "do z_loop"], 2, {}),
    "add-to-number": (["set z_n to 5", "add 1 to z_n"], 2, {"z_n": 5}),
    "add-to-text": (['set z_s to "a"', "add 1 to z_s"], 2, {"z_s": "a"}),
    "list-into-itself": (["add 1 to z_l", "add z_l to z_l"], 2, {"z_l": [1]}),
    "for-each-number": (["set z_n to 5", "for each z_v in z_n", "set z_hit to 1", "end"], 2, {"z_n": 5}),
    "repeat-too-many": (["repeat 20000", "set z_hit to 1", "end"], 1, {}),
    "number-then-text": (["set z_n to 5", 'set z_n to "five"'], 2, {"z_n": 5}),
    "text-times-number": (['set z_s to "a"', "set z_r to z_s * 3"], 2, {"z_s": "a"}),
    "divide-by-zero": (["set z_r to 1 / 0"], 1, {}),
    "unset-more-than": (["if z_nosuch > 1", "set z_hit to 1", "end"], 1, {}),
    "number-more-than-text": (["set z_n to 5", "if z_n > oak", "set z_hit to 1", "end"], 2, {"z_n": 5}),
    "reference-to-nothing": (["create object z_a", "set z_a.parent to object z_gone"], 2, {"z_a": {}}),
    "number-too-big": (["set z_r to 1e309"], 1, {}),
    "too-many-operands": (["set z_r to " + " + ".join(["1"] * 65)], 1, {}),
    "text-too-long": (['set z_r to "' + "x" * 100_001 + '"'], 1, {}),
}


@pytest.mark.parametrize("kind", RUNTIME_BREAKS)
def test_a_line_that_cannot_run_is_refused_and_changes_nothing(kind):
    added, bad, left = RUNTIME_BREAKS[kind]
    rng = random.Random(f"{SEED}:{kind}")
    for _ in range(5):
        lines, expected, output = generate(rng, rng.choice(PRODUCTIONS))
        source = "\n".join(lines + added)
        state, printed, refusal = run(source)
        assert refusal is not None, f"accepted a broken programme:\n{source[:2000]}"
        assert names_line(refusal, len(lines) + bad), f"{str(refusal)[:300]}\n{source[:2000]}"
        assert typed(state) == typed({**expected, **left}), source[:2000]
        assert printed == output, source[:2000]


# ── Long and odd lines ─────────────────────────────────────────

GAP = " " * 100_000
ODD_ACCEPTED = {
    "gap-before-value": ("set v to" + GAP + "5", {"v": 5}),
    "gap-before-to": ("set v" + GAP + "to 5", {"v": 5}),
    "trailing-gap": ("set v to 5" + GAP, {"v": 5}),
    "gap-in-if": ("set v to 0\nif v ==" + GAP + "0\nset v to 1\nend", {"v": 1}),
    "gap-in-on": ("on start" + GAP + "set v to 1\nsend start", {"v": 1}),
    "64-operands": ("set v to " + " + ".join(["1"] * 64), {"v": 64}),
    "64-letter-name": ("create object " + "a" * 64, {"a" * 64: {}}),
    "quote-then-comment": ('set v to "x, y." # note', {"v": "x, y."}),
    "quote-with-punctuation": ('set v to "?!.,;:)"', {"v": "?!.,;:)"}),
    "hex-colour": ("set v to #fff", {"v": "#fff"}),
}
ODD_REFUSED = {
    "100000-letter-word": "z" * 100_000,
    "nothing-but-hashes-after-to": "set v to " + "#" * 100_000,
    "20001-operands": "set v to " + "1 + " * 20_000 + "1",
    "65-letter-name": "create object " + "a" * 65,
}


@pytest.mark.parametrize("kind", ODD_ACCEPTED)
def test_long_and_odd_valid_lines(kind):
    source, expected = ODD_ACCEPTED[kind]
    started = time.perf_counter()
    state, _, refusal = run(source)
    assert time.perf_counter() - started < 5
    assert refusal is None, str(refusal)[:300]
    assert typed(state) == typed(expected)


@pytest.mark.parametrize("kind", ODD_REFUSED)
def test_long_broken_lines_are_refused(kind):
    started = time.perf_counter()
    state, _, refusal = run(ODD_REFUSED[kind])
    assert time.perf_counter() - started < 5
    assert refusal is not None and names_line(refusal, 1), str(refusal)[:300]
    assert state == {}


# ── Known bugs ─────────────────────────────────────────────────

BAD_NAME_SITES = {
    "set-question-mark": ("set dragon? to 1", 1),
    "set-digit-first": ("set 1a to 1", 1),
    "set-hyphen-first": ("set -x to 1", 1),
    "set-bad-property": ("create object o\nset o.bad! to 1", 2),
    "set-empty-parts": ("set a.. to 1", 1),
    "set-65-letters": ("set " + "a" * 65 + " to 1", 1),
    "add-new-list": ("add 1 to dragon?", 1),
    "repeat-as": ("repeat 2 as 9?\nset a to 9?\nend", 1),
    "for-each-variable": ("add 1 to items\nfor each 9? in items\nset a to 9?\nend", 2),
    "define-name": ("define 9?\nset a to 1\nend", 1),
    "define-parameter": ("define f with 9?\nset a to 1\nend", 1),
}


# Fixed 1 Dec: set, add, repeat as, for each and define check names as create does.
@pytest.mark.parametrize("site", BAD_NAME_SITES)
def test_a_bad_name_is_refused_where_it_is_made(site):
    source, line = BAD_NAME_SITES[site]
    _, _, refusal = run(source)
    assert refusal is not None and names_line(refusal, line), f"{source!r}: {refusal}"


REWRITTEN = {
    "colour-from-a-name": (
        'set preferred to "#123456"\nset m.color to preferred',
        {"preferred": "#123456", "m": {"color": "#123456"}},
    ),
    "material-from-a-sum": (
        "set old to 3\nset m.material to old + 1",
        {"old": 3, "m": {"material": 4}},
    ),
}


@pytest.mark.parametrize("kind", REWRITTEN)
def test_the_lines_plain_english_rewrites_are_valid_as_written(kind):
    source, expected = REWRITTEN[kind]
    runtime = Runtime(output=io.StringIO())
    runtime.run(parse_string(source, normalise=False))
    assert typed({k: v for k, v in runtime.state.items() if not k.startswith("_")}) == typed(expected)


# Fixed 1 Dec: a bare word is only a colour when it IS a colour word; a sum is left alone.
@pytest.mark.parametrize("kind", REWRITTEN)
def test_plain_english_leaves_a_valid_colour_or_material_line_alone(kind):
    source, expected = REWRITTEN[kind]
    state, _, refusal = run(source)
    assert refusal is None
    assert typed(state) == typed(expected)


# Fixed 1 Dec: any space between else and if; text after a bare else is refused.
def test_else_after_text_is_refused():
    _, _, refusal = run("if 1 == 1\nset r to 1\nelse set r to 2\nend")
    assert refusal is not None and names_line(refusal, 3), str(refusal)


def test_else_tab_if_keeps_its_condition_or_is_refused():
    state, _, refusal = run("set x to 3\nif x == 1\nset r to 1\nelse\tif x == 2\nset r to 2\nend")
    if refusal is not None:
        assert names_line(refusal, 4), str(refusal)
    else:
        assert typed(state) == typed({"x": 3})


# Fixed 1 Dec: an undeclared send now names its line.
def test_an_undeclared_send_names_its_line():
    state, _, refusal = run("set a to 1\n\n\nsend nosuch")
    if refusal is None or "Undeclared event" not in str(refusal) or state != {"a": 1}:
        raise RuntimeError(f"not the known behaviour: {refusal!r} {state}")
    assert names_line(refusal, 4), str(refusal)


UNSENT_WHENS = {
    # name: (lines before the `when`, lines after its one `end`)
    "if": ("if 1 == 1", ""),
    "repeat": ("repeat 1", ""),
    "for-each": ("add 1 to items\nfor each v in items", ""),
    "define": ("define f", "\ndo f"),
}


# Fixed 1 Dec: a when inside if, repeat, for each or define is refused.
@pytest.mark.parametrize("kind", UNSENT_WHENS)
def test_a_when_inside_a_block_does_not_run_before_its_event(kind):
    """Nothing here sends b. Either refusing or waiting would pass: no page says
    whether a `when` may sit inside a block."""
    before, after = UNSENT_WHENS[kind]
    source = f"event b\n{before}\nwhen b\nset r to 1\nend{after}"
    state, _, refusal = run(source)
    if refusal is not None:
        assert re.search(r"<string>:\d+:|\bline \d+\b", str(refusal)), str(refusal)
        return
    if "r" in state and typed(state["r"]) != typed(1):
        raise RuntimeError(f"not the known behaviour: {state}")
    assert "r" not in state, f"the body ran with no send: {state}\n{source}"


DEAD_RULES = {
    "unknown-action": "on ping when k == 1 frobnicate it",
    "no-operator": "on ping when k frobnicate 1 set r to 1",
    "misspelt-action": "on ping when k == 1 sett r to 1",
    "then-before-action": "on ping when k == 1 then set r to 1",
    "and-before-action": "on ping when k == 1 and k == 2 set r to 1",
}


# Fixed 1 Dec: `on ... when` refuses an action or operator it doesn't know.
@pytest.mark.parametrize("kind", DEAD_RULES)
def test_a_one_line_rule_with_no_real_action_is_refused(kind):
    state, printed, refusal = run(f"event ping\nset k to 1\n{DEAD_RULES[kind]}\nsend ping")
    if refusal is None and (state, printed) != ({"k": 1}, ""):
        raise RuntimeError(f"not the known behaviour: {state} {printed!r}")
    assert refusal is not None and names_line(refusal, 3), f"{DEAD_RULES[kind]!r}: {refusal}"
