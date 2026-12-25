"""Run the same small programmes on the Python runtime and on compiled JavaScript.

THE-LANGUAGE.md: "The same line gives the same result everywhere, or a clear
refusal that names the line. It never quietly does something else."

Compared: final state, whether the programme was refused, and printed text.
2 and 2.0 count as the same number here (JavaScript has only one number type);
true and 1 do not. JavaScript's own `_keys` and `_paused` are left out.

Where the language pages say which answer is right, a test asserts that answer.
Where they don't, a strict xfail only asserts that the engines agree: it does
not choose a side.

Notes, not asserted (differences that aren't about a programme's meaning, or
that this harness can't judge):

- `background "#0a0a1e"`: JavaScript also stores `_backgroundType`.
- `play` can't run here: the JavaScript needs a browser's `window` (case
  `sound-play` is left out below).
- `when start`: this harness sends `start` to JavaScript only, so it says
  nothing about the engines.
- `spawn`, timers, widgets, sprites, input and collisions were not compared.
- Compiled JavaScript accepts `on e when 5 < big box set x to 1` quietly: it
  emits nothing for the unknown action `box`. Python raises when `e` is sent
  (in BUGS.md).
- Both engines refuse `send constructor`; JavaScript does it by crashing
  ("Cannot read properties of undefined").
- Both engines accept `create scene n` while n holds a number, and change
  nothing. The pages don't say whether that should be refused.
- Both engines refuse `send e a="hi there"`, though `do f a="x=1 y=2"` takes
  quoted text with spaces.
"""
from __future__ import annotations

import io
import json

import pytest

from rosh_lang.core.parser import ParseError, parse_string
from rosh_lang.core.runtime import Runtime
from test_js_semantics import CASES, execute


def python(source):
    output = io.StringIO()
    runtime = None
    refusal = None
    try:
        programme = parse_string(source)
        runtime = Runtime(output=output)
        runtime.run(programme)
    except (ParseError, ValueError, KeyError, RuntimeError) as error:
        refusal = str(error)
    state = dict(runtime.state) if runtime else {}
    return state, output.getvalue().strip(), refusal


def javascript(source):
    try:
        result = execute(source)
    except ParseError as error:
        return {}, "", str(error)
    error = result["error"]
    output = result["output"]
    if error:
        output = output.split("Rosh error:")[0]
    return result["state"], output.strip(), error["message"] if error else None


def canonical(value):
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, dict):
        return {k: canonical(v) for k, v in value.items()
                if k not in ("_keys", "_paused", "_backgroundType")}
    if isinstance(value, list):
        return [canonical(v) for v in value]
    return value


def as_text(state):
    """JSON text, so that true and 1 stay different."""
    return json.dumps(canonical(state), sort_keys=True)


def outcome(result):
    state, output, refusal = result
    return as_text(state), refusal is not None, output


# --- Every conformance case, on both engines ---------------------------------

def _case_param(case):
    marks = []
    if case["id"] == "number-too-big":
        marks.append(pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
            "both refuse, but n is left as an exact integer in Python and a "
            "rounded one in JavaScript")))
    return pytest.param(case, id=case["id"], marks=marks)


@pytest.mark.parametrize("case", [_case_param(c) for c in CASES if c["id"] != "sound-play"])
def test_conformance_case_gives_the_same_result(case):
    assert outcome(javascript(case["code"])) == outcome(python(case["code"]))


# --- Programmes beyond the cases where the engines agree ---------------------

# (source, final state, refused)
AGREE = {
    "unknown-first-word": ("set a to 1\nfrobnicate the widget\nset b to 2", {}, True),
    "payload-goes-back": (
        "set v to 1\nwhen e\nset seen to v\nend\nsend e v=2", {"v": 1, "seen": 2}, False),
    "payload-goes-back-on-error": (
        "set v to 1\nwhen e\nset z to 1 / 0\nend\nsend e v=2", {"v": 1}, True),
    "parameter-goes-back-on-error": (
        "set a to 1\ndefine f with a\nset z to 1 / 0\nend\ndo f a=10", {"a": 1}, True),
    "counter-goes-back-on-error": (
        "set i to 9\nrepeat 3 as i\nset z to 1 / 0\nend", {"i": 9}, True),
    "loop-name-goes-back-on-error": (
        "set v to 5\nadd 1 to l\nfor each v in l\nset z to 1 / 0\nend",
        {"v": 5, "l": [1]}, True),
    "later-define-replaces": (
        "define f\nset b to 1\nend\ndefine f\nset b to 2\nend\ndo f", {"b": 2}, False),
    "do-above-define": ("do f\ndefine f\nset b to 1\nend", {}, True),
    "mutual-recursion": (
        "define f\ndo g\nend\ndefine g\ndo f\nend\ndo f", {}, True),
    "send-bare-value": ("when e\nset n to 1\nend\nsend e 8", {}, True),
    "value-after-quoted-value": (
        'when e\nset s to a\nend\nsend e a="hi", "there"!', {}, True),
    "punctuation-after-print-quote": ('set a to 1\nprint "hi"!', {}, True),
    "unclosed-quote-with-hash": ('set a to "#1" # note', {"a": "#1"}, False),
    "two-spaces-in-condition": (
        'set t to "a  b"\nif t == "a  b"\nset ok to 1\nend', {"t": "a  b", "ok": 1}, False),
    "many-spaces-after-to": ("set a to" + " " * 100000 + "1", {"a": 1}, False),
    "many-spaces-trailing": ("set a to 1" + " " * 100000, {"a": 1}, False),
    "many-spaces-unknown-word": ("zap" + " " * 100000 + "x", {}, True),
    "many-spaces-bad-send": ("send e a=1" + " " * 99000 + "!", {}, True),
    "many-spaces-in-if": ("if a" + " " * 99000 + "== 1\nset b to 1\nend", {}, False),
    "over-100000-characters": ('set a to "' + "x" * 100001 + '"', {}, True),
    "over-64-values": ("set a to 1" + " + 1" * 65, {}, True),
    "item-of-1001-characters": (
        'set t to "' + "x" * 1001 + '"\nadd t to l', {"t": "x" * 1001}, True),
    "list-in-list": ("add 1 to l\nadd l to l", {"l": [1]}, True),
    "remove-from-missing-list": ("remove 1 from l\nset ok to 1", {"ok": 1}, False),
    "kind-fixed-on-property": (
        "create object m\nset m.a to 1\nset m.a to true", {"m": {"a": 1}}, True),
    "nothing-frees-kind": (
        'set a to 1\nset a to nothing\nset a to "x"', {"a": "x"}, False),
    "nothing-while-referred-to": (
        "create object a\ncreate object b\nset a.parent to object b\nset b to nothing",
        {"a": {"parent": "b"}, "b": {}}, True),
    "scene-is-not-an-object": (
        "create object a\ncreate scene s\nset a.parent to object s", None, True),
    "stray-else": ("else", {}, True),
    "single-equals-in-if": ("if a = 1\nend", {}, True),
}


@pytest.mark.parametrize("engine", [python, javascript])
@pytest.mark.parametrize("name", AGREE)
def test_engines_agree(engine, name):
    source, expected, refused = AGREE[name]
    state, _, refusal = engine(source)
    assert (refusal is not None) == refused, refusal
    if expected is not None:
        assert as_text(state) == as_text(expected)


@pytest.mark.parametrize("name", AGREE)
def test_engines_agree_with_each_other(name):
    source = AGREE[name][0]
    assert outcome(javascript(source)) == outcome(python(source))


# --- Differences where the language pages say which answer is right ----------

def differs(reason):
    return pytest.mark.xfail(strict=True, raises=AssertionError, reason=reason)


def check(engine, source, state, refused=False):
    actual, _, refusal = engine(source)
    assert (refusal is not None) == refused, refusal
    assert as_text(actual) == as_text(state)


@pytest.mark.parametrize("engine", [python, javascript])
def test_create_object_keeps_a_number(engine):
    check(engine, "set n to 5\ncreate object n", {"n": 5}, refused=True)


def test_js_create_list_keeps_a_number():
    check(javascript, "set n to 5\ncreate list n", {"n": 5}, refused=True)


def test_js_create_number_keeps_text():
    check(javascript, 'set n to "a"\ncreate number n', {"n": "a"}, refused=True)


# Decided 5: a name is a letter or _, then letters, digits, _ or -.
@pytest.mark.parametrize("name", ["constructor", "toString", "hasOwnProperty", "__proto__"])
@differs('JavaScript: refuses, "NAME holds a thing, so it can\'t take a number"')
def test_js_name_can_be_set(name):
    check(javascript, f"set {name} to 1", {name: 1})


@differs("JavaScript: no refusal, but m is missing from state")
def test_js_can_create_a_thing_called_constructor():
    check(javascript, "create object constructor\nset constructor.x to 1",
          {"constructor": {"x": 1}})


@differs('JavaScript: "handlers[event].push is not a function"')
def test_js_on_event_called_constructor():
    check(javascript, "on constructor set ok to 1\nsend constructor", {"ok": 1})


@differs("JavaScript: `unset == nothing` is false for toString, so ok is never set")
def test_js_unset_name_is_nothing():
    check(javascript, "if toString == nothing\nset ok to 1\nend", {"ok": 1})


@pytest.mark.parametrize("source", ['print "{constructor}"',
                                    'create object m\nprint "{m.toString}"'])
@differs("JavaScript prints 'function ...() { [native code] }' for a value never set")
def test_js_prints_nothing_internal(source):
    assert javascript(source)[1] == python(source)[1]


@pytest.mark.parametrize("engine", [python, javascript])
def test_forget_removes_the_property(engine):
    check(engine, "create object m\nset m.x to 1\nforget m.x", {"m": {}})


@pytest.mark.parametrize("engine", [python, javascript])
def test_forgetting_a_reference_lets_go_of_it(engine):
    check(engine, "create object a\ncreate object b\nset a.parent to object b\nforget a.parent\ndestroy b",
          {"a": {}})


@differs("JavaScript: `get all into r` is silently ignored, r is never made")
def test_js_get_all_is_not_ignored():
    source = "create object m\nget all into r"
    assert outcome(javascript(source)) == outcome(python(source))


# "a clear refusal that names the line"
@pytest.mark.parametrize("source, line", [
    ('set a to "x"\n\non e when a > 1 set ok to 1\nsend e', 3),
    ("create object a\ncreate object b\nif a < b\nend", 3),
    ("set ok to 1\n\ndo f", 3),
    ("define f\ndo g\nend\ndefine g\ndo f\nend\ndo f", 5),
    ('set t to "ab"\n\nfor each v in t\nend', 3),
    ('set t to "' + "x" * 1001 + '"\n\nadd t to l', 3),
    ("add 1 to l\nadd l to l", 2),
    ("create object m\nadd 1 to m", 2),
    ("repeat 10000\nadd 1 to l\nend\nadd 2 to l", 4),
], ids=["compare-text-number", "compare-things", "do-undefined", "do-recursion",
        "for-each-text", "item-too-long", "list-in-list", "add-to-thing", "list-full"])
def test_python_refusal_names_the_line(source, line):
    refusal = python(source)[2]
    assert refusal is not None
    assert f"line {line}" in refusal


def test_javascript_names_the_line():
    assert "line 3" in javascript("set ok to 1\n\ndo f")[2]


# --- Wrong in both engines the same way ---------------------------------------

@pytest.mark.parametrize("engine", [python, javascript])
@differs('send e a="x=1 y=2" is accepted and delivers the text \'"x=1\', quote mark included')
def test_quoted_payload_with_equals_is_kept_whole_or_refused(engine):
    state, _, refusal = engine('when e\nset s to a\nend\nsend e a="x=1 y=2"')
    assert refusal is not None or state["s"] == "x=1 y=2"


# --- Differences the pages don't settle between: only agreement is asserted ---

# name: (source, what happened)
UNDECIDED = {
    # create over a name already in use
    "create-object-twice": ("create object m\nset m.x to 1\ncreate object m",
        "Python refuses; JavaScript accepts"),
    "create-list-twice": ("create list l\nadd 1 to l\ncreate list l",
        "Python refuses, l is [1]; JavaScript accepts and empties l"),
    # statements JavaScript has no code for
    "on-without-to": ("set x to 1\non e set x 5\nsend e", "x is 5 in Python, 1 in JavaScript"),
    "on-inside-when": ("set x to 0\nwhen a\non b set x to 1\nend\nsend a\nsend b",
        "x is 1 in Python, 0 in JavaScript"),
    # "carry" (Python printed 'There is no one to carry for...', JavaScript nothing)
    # agrees since 7 Dec 2026: test_carry_compiles.py.
    "send-undeclared": ("send nobody\nset ok to 1",
        "Python refuses 'Undeclared event'; JavaScript accepts and sets ok"),
    # how a value is written as text
    "print-true": ('set b to true\nprint "{b}"', "True in Python, true in JavaScript"),
    "say-true": ('set b to true\nsay "{b}"', "_last_said is 'True' / 'true'"),
    "print-whole-result": ('set n to 4 / 2\nprint "{n}"', "2.0 / 2"),
    "print-written-decimal": ('set n to 2.0\nprint "{n}"', "2.0 / 2"),
    "print-1e3": ('set n to 1e3\nprint "{n}"', "1000.0 / 1000"),
    "print-small": ('set n to 1 / 10000000\nprint "{n}"', "1e-07 / 1e-7"),
    "print-list": ('add 1 to l\nadd "a" to l\nprint "{l}"', "[1, 'a'] / 1,a"),
    "print-empty-list": ('create list l\nprint "{l}"', "[] / nothing printed"),
    "print-thing": ('create object m\nset m.x to 1\nprint "{m}"',
        "{'x': 1} / [object Object]"),
    "join-small": ('set n to 1 / 10000000\nset t to "v" + n', "v1e-07 / v1e-7"),
    "join-large": ('set n to 100000000000 * 1000000000000\nset t to "v" + n',
        "v100000000000000000000000 / v1e+23"),
    "join-list": ('add 1 to l\nset t to "v" + l', "v[1] / v1"),
    # true and false as numbers
    "true-plus-one": ("set b to true\nset n to b + 1", "n is 2 / refused"),
    "true-times-two": ("set b to true\nset n to b * 2", "n is 2 / refused"),
    "five-minus-true": ("set b to true\nset n to 5 - b", "n is 4 / refused"),
    "literal-true-plus-one": ("set n to true + 1", "n is 2 / refused"),
    "payload-true-plus-one": ("when e\nset s to v + 1\nend\nsend e v=true",
        "s is 2 / refused"),
    # lists and things compared
    "remove-1-matches-true": ("add true to l\nremove 1 from l", "l is [] / [true]"),
    "remove-true-matches-1": ("add 1 to l\nremove true from l", "l is [] / [1]"),
    "lists-1-equals-true": ("add 1 to a\nadd true to b\nif a == b\nset ok to 1\nend",
        "equal in Python only"),
    "lists-1-not-equal-true": ("add 1 to a\nadd true to b\nif a != b\nset ok to 1\nend",
        "unequal in JavaScript only"),
    "empty-things-equal": ("create object a\ncreate object b\nif a == b\nset ok to 1\nend",
        "equal in Python only"),
    "order-two-lists": ("add 1 to a\nadd 2 to b\nif a < b\nset ok to 1\nend",
        "Python sets ok; JavaScript refuses"),
    # what counts as a number
    "underscore-number": ("set n to 1_000\nset m to n + 1",
        "m is 1001 / the text '1_0001'"),
    "underscore-keeps-kind": ("set a to 1\nset a to 1_000", "a is 1000 / refused"),
    "underscore-list-item": ("add 1_000 to l", "l is [1000] / ['1_000']"),
    "underscore-in-chain": ("set n to 1_000 + 1 + 1", "n is 1002 / refused"),
    "underscore-in-if": ("set n to 1000\nif n == 1_000\nset ok to 1\nend",
        "true in Python only"),
    "underscore-payload": ("when e\nset seen to v\nend\nsend e v=1_000",
        "seen is 1000 / '1_000'"),
    "arabic-digits": ("set n to ١٢\nset m to n + 1",
        "m is 13 / the digits as text with 1 joined on"),
    "hex-in-chain": ("set n to 0x10 + 1 + 1", "refused / n is 18"),
    "hex-in-if": ("set n to 16\nif n == 0x10\nset ok to 1\nend",
        "true in JavaScript only"),
    "hex-payload": ("when e\nset seen to v\nend\nsend e v=0x10", "seen is '0x10' / 16"),
    "inf-in-if": ("set n to 16\nif n < inf\nset ok to 1\nend",
        "Python sets ok; JavaScript refuses"),
    "inf-payload": ("when e\nset seen to v\nend\nsend e v=inf",
        "Python: seen is 'v', as if no value was sent; JavaScript: 'inf'"),
    "nan-payload": ("when e\nset seen to v\nend\nsend e v=nan", "'v' / 'nan'"),
    "1e999-payload": ("when e\nset seen to v\nend\nsend e v=1e999", "'v' / '1e999'"),
    # limits
    "integer-past-2-to-53": ("set n to 9007199254740993\nset m to n - 9007199254740992",
        "m is 1 / 0"),
    "integer-past-2-to-53-in-if": (
        "set n to 9007199254740993\nif n == 9007199254740992\nset ok to 1\nend",
        "true in JavaScript only"),
    "repeat-10000-and-a-half": (
        "set k to 10000.5\nset n to 0\nrepeat k\nset n to n + 1\nend",
        "Python runs 10,000 times; JavaScript refuses"),
    "step-budget": (
        "set n to 0\nrepeat 50\nrepeat 100\n" + "set n to n + 1\n" * 50 + "end\nend",
        "Python stops at 200,000 statements, n is 199958; JavaScript counts loop "
        "turns only and finishes at 250000"),
    "emoji-text-length": ('set a to "' + "\U0001F600" * 60000 + '"',
        "60,000 emoji: Python keeps it; JavaScript refuses as over 100,000"),
    "emoji-item-length": ('add "' + "\U0001F600" * 600 + '" to l',
        "600 emoji: Python keeps it; JavaScript refuses as over 1,000"),
}


@pytest.mark.parametrize("source", [
    pytest.param(source, id=name, marks=differs(happened))
    for name, (source, happened) in UNDECIDED.items()
])
def test_undecided_difference(source):
    assert outcome(javascript(source)) == outcome(python(source))
