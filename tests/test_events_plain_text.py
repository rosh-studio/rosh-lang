"""event, on, send and when in plain text programmes, on Python and compiled JavaScript.

Where the language pages (LANGUAGE.md, conformance/THE-LANGUAGE.md and cases.json)
say what should happen, a test asserts it. Where they don't, a test only asserts
that the engines agree.

Notes, not asserted (the pages don't settle them). Seen on both engines:

- All-`when` and all-`on` listeners run in the order written. A `send` inside a
  handler runs that event's handlers before the handler's next line.
- A send that reaches itself stops after 10 sends deep; the programme carries on.
- Neither engine puts a message about that stop in programme output (Python only
  warns). The pages don't settle which channel counts.
- Python's depth warning names the event but no line.
- `send e a=k` delivers the text "k", not k's value.
- `send e key=" "` is refused, so the documented `on keydown when key == " "`
  can't be fired with `send` from a text programme.
- A nested `send f` with no values still sees the outer event's values.

Already in BUGS.md, so not repeated: `on` inside `when` and undeclared `send`
differ between engines; the 200,000 step budget differs; a failing one-line rule
names no line in Python; two spaces in a one-line rule's condition.
"""
from __future__ import annotations

import warnings

import pytest

from test_engines_agree import as_text, javascript, outcome, python

ENGINES = [python, javascript]


def run(engine, source):
    """Final state and printed text of a programme that must not be refused."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        state, output, refusal = engine(source)
    assert refusal is None
    return state, output


def assert_engines_agree(source):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        assert outcome(javascript(source)) == outcome(python(source))


def assert_state(engine, source, expected):
    state, _ = run(engine, source)
    for name, value in expected.items():
        assert as_text(state.get(name)) == as_text(value), name


# --- Order of several listeners ----------------------------------------------

def block(digit):
    return f"when e\nset s to s + \"{digit}\"\nend\n"


def line(digit):
    return f"on e set s to s + \"{digit}\"\n"


START = 'set s to "."\nevent e\n'

SAME_KIND_ORDER = {
    "three-when": START + block(1) + block(2) + block(3) + "send e",
    "three-on": START + line(1) + line(2) + line(3) + "send e",
    "when-then-on": START + block(1) + block(2) + line(3) + "send e",
    "nested-send": (
        START + 'when e\nset s to s + "1"\nsend f\nset s to s + "3"\nend\n'
        'when f\nset s to s + "2"\nend\n' + block(4) + "send e"),
}


@pytest.mark.parametrize("name", SAME_KIND_ORDER)
def test_listener_order_is_the_same_on_both_engines(name):
    assert_engines_agree(SAME_KIND_ORDER[name])


@pytest.mark.parametrize("engine", ENGINES)
@pytest.mark.parametrize("name, digits", [
    ("three-when", "123"), ("three-on", "123"), ("when-then-on", "123"), ("nested-send", "1234")])
def test_every_listener_runs_once(engine, name, digits):
    state, _ = run(engine, SAME_KIND_ORDER[name])
    assert sorted(state["s"][1:]) == list(digits)


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
    "BUG: with `on` a, then `when` b, then `on` c, one send leaves s as \".bac\" in "
    "Python (every `when` runs first) and \".abc\" in compiled JavaScript (order written)."))
def test_mixed_when_and_on_run_in_the_same_order_on_both_engines():
    assert_engines_agree(START + line("a") + block("b") + line("c") + "send e")


# LANGUAGE.md: a send before its `when` has been reached doesn't call it.
@pytest.mark.parametrize("engine", ENGINES)
@pytest.mark.parametrize("listener", ["when e\nset n to n + 1\nend", "on e set n to n + 1"])
def test_a_listener_misses_sends_above_it(engine, listener):
    assert_state(engine, f"set n to 0\nevent e\nsend e\n{listener}\nsend e\nsend e", {"n": 2})


# --- Payloads ------------------------------------------------------------------

PAYLOADS = {
    "two-values": (
        "set sum to 0\nevent e a b\nwhen e\nset sum to a + b\nend\nsend e a=2 b=3", {"sum": 5}),
    "number-true-text": (
        'when e\nset i to a\nset j to b\nset k to c\nend\nsend e a=-2.5 b=true c="7"',
        {"i": -2.5, "j": True, "k": "7"}),
    "quoted-punctuation": ('when e\nset got to a\nend\nsend e a="hi!,?"', {"got": "hi!,?"}),
    "quoted-apostrophe": ('when e\nset got to a\nend\nsend e a="it\'s"', {"got": "it's"}),
    "each-send-has-its-own": (
        "set sum to 0\nwhen e\nset sum to sum + v\nend\nsend e v=1\nsend e v=2\nsend e v=4",
        {"sum": 7}),
    "when-and-on-both-see-it": (
        "event e a\nwhen e\nset p to a\nend\non e set q to a\nsend e a=3",
        {"p": 3, "q": 3, "a": None}),
    # THE-LANGUAGE.md Decided 4: event values go back, and a hidden name isn't touched.
    "hidden-name-untouched": (
        "set a to 1\nwhen e\nset a to 9\nend\nsend e a=2", {"a": 1}),
    "nested-value-goes-back": (
        "when f\nset inner to a\nend\nwhen e\nsend f a=2\nset later to a\nend\nsend e a=1",
        {"inner": 2, "later": 1, "a": None}),
    "same-event-nested-value-goes-back": (
        "when e\nif v == 1\nsend e v=5\nset back to v\nend\nend\nsend e v=1",
        {"back": 1, "v": None}),
    "one-line-send-two-values": (
        "event a\nevent b x y\nwhen b\nset sum to x + y\nend\non a send b x=4 y=5\nsend a",
        {"sum": 9}),
    # Decided 3: a value not set yet is quietly false inside a handler.
    "value-not-sent": (
        "set hit to 0\nwhen e\nif a > 1\nset hit to 1\nend\nend\nsend e\nset done to 1",
        {"hit": 0, "done": 1}),
    "100000-spaces-in-send": (
        "when e\nset got to a\nend\nsend e" + " " * 100000 + "a=1", {"got": 1}),
}


@pytest.mark.parametrize("engine", ENGINES)
@pytest.mark.parametrize("name", PAYLOADS)
def test_payload(engine, name):
    assert_state(engine, *PAYLOADS[name])


@pytest.mark.parametrize("engine", ENGINES)
@pytest.mark.parametrize("sent", ["8", "a=1 8", 'a="hi" !', 'a="x" "y!"'])
def test_a_send_value_with_no_name_is_refused(engine, sent):
    state, _, refusal = engine(f"when e\nset n to 1\nend\nsend e {sent}")
    assert refusal is not None
    assert "n" not in state


# --- One-line `when` conditions ------------------------------------------------

# condition: should the rule run?  k is 5, lim is 2, t is "go!", f is true.
CONDITIONS = {
    "k > 4": True, "k > 5": False, "k >= 5": True, "k < 5": False, "k <= 5": True,
    "k == 5": True, "k != 5": False, "k is 5": True, "k is not 5": False,
    "k equals 5": True, "4 < k": True, "5 < k": False, "k > lim": True, "lim > k": False,
    "f == true": True, "m.x > lim": True,
    't == "go!"': True, 't != "go!"': False, 't == "send print"': False,
    "unset > 1": False, "unset == 1": False, "unset != 1": True,
    "unset == nothing": True, "unset != nothing": False,
}
SETUP = ('set k to 5\nset lim to 2\nset t to "go!"\nset f to true\n'
         "create object m\nset m.x to 3\nset hit to 0\nevent e\n")


@pytest.mark.parametrize("engine", ENGINES)
@pytest.mark.parametrize("condition", CONDITIONS)
def test_one_line_condition(engine, condition):
    assert_state(engine, f"{SETUP}on e when {condition} set hit to 1\nsend e",
                 {"hit": int(CONDITIONS[condition])})


@pytest.mark.parametrize("engine", ENGINES)
@pytest.mark.parametrize("text", ["a b", "send print", "when, then!"])
def test_condition_text_may_hold_spaces_and_action_words(engine, text):
    source = f'set t to "{text}"\nset hit to 0\nevent e\non e when t == "{text}" set hit to 1\nsend e'
    assert_state(engine, source, {"hit": 1})


@pytest.mark.parametrize("engine", ENGINES)
def test_condition_reads_each_sends_value(engine):
    assert_state(engine, "set n to 0\nevent e v\non e when v > 1 set n to n + v\n"
                         "send e v=1\nsend e v=2\nsend e v=4", {"n": 6})


@pytest.mark.parametrize("engine", ENGINES)
def test_condition_is_read_when_the_event_fires(engine):
    assert_state(engine, "set k to 0\nset n to 0\nevent e\non e when k == 1 set n to n + 1\n"
                         "send e\nset k to 1\nsend e\nset k to 2\nsend e", {"n": 1})


@pytest.mark.parametrize("engine", ENGINES)
@pytest.mark.parametrize("action, state, printed", [
    ("send f v=7", {"got": 7}, ""),
    ("do up", {"got": 1}, ""),
    ('print "yes!"', {"got": 0}, "yes!"),
])
def test_conditional_actions(engine, action, state, printed):
    source = ("set got to 0\nset k to 1\nevent e\nevent f v\nwhen f\nset got to v\nend\n"
              f"define up\nset got to 1\nend\non e when k == 1 {action}\nsend e")
    final, output = run(engine, source)
    assert final["got"] == state["got"]
    assert output == printed


# LANGUAGE.md "Conditional listeners": on update when score.value > 100 send level_up
@pytest.mark.parametrize("engine", ENGINES)
def test_documented_conditional_send(engine):
    assert_state(engine, (
        "create object score\nset score.value to 100\nset ups to 0\nevent level_up\n"
        "when level_up\nset ups to ups + 1\nend\n"
        "on update when score.value > 100 send level_up\n"
        "send update\nset score.value to 101\nsend update"), {"ups": 1})


@pytest.mark.parametrize("engine", ENGINES)
@pytest.mark.parametrize("rule", [
    "on e when" + " " * 100000 + "x",
    'on e when t == "' + " x" * 40000 + " set hit to 1",
])
def test_long_unfinished_condition_is_refused(engine, rule):
    assert engine(f"event e\n{rule}\nsend e")[2] is not None


# --- Spaces inside quoted text in a one-line action ----------------------------

# THE-LANGUAGE.md: `on e <action>` is the one-line form of `when`.
@pytest.mark.parametrize("engine", ENGINES)
def test_block_handler_keeps_two_spaces(engine):
    assert_state(engine, 'when e\nset got to "a  b"\nend\nsend e', {"got": "a  b"})


@pytest.mark.parametrize("engine", ENGINES)
def test_one_line_set_keeps_two_spaces(engine):
    assert_state(engine, 'event e\non e set got to "a  b"\nsend e', {"got": "a  b"})


@pytest.mark.parametrize("engine", ENGINES)
@pytest.mark.parametrize("word", ["print", "say"])
def test_one_line_text_keeps_two_spaces(engine, word):
    _, output = run(engine, f'event e\non e {word} "a  b"\nsend e')
    assert output == "a  b"


# --- Events sent from inside a listener, and loops back to themselves ----------

@pytest.mark.parametrize("engine", ENGINES)
def test_chain_of_events_from_listeners(engine):
    assert_state(engine, (
        "event a\nevent b\nevent c\non a send b\nwhen b\nsend c\nend\n"
        "on c set got to 1\nsend a"), {"got": 1})


@pytest.mark.parametrize("engine", ENGINES)
def test_a_loop_that_its_condition_ends(engine):
    assert_state(engine, "set n to 0\nevent e\non e set n to n + 1\non e when n < 3 send e\n"
                         "send e\nset done to 1", {"n": 3, "done": 1})


@pytest.mark.parametrize("engine", ENGINES)
def test_many_sends_that_do_not_nest_all_run(engine):
    assert_state(engine, "set n to 0\nwhen e\nset n to n + 1\nend\nrepeat 150\nsend e\nend",
                 {"n": 150})


LOOPS = {
    "when-itself": "set n to 0\nevent e\nwhen e\nset n to n + 1\nsend e\nend\nsend e",
    "on-itself": "set n to 0\nevent e\non e set n to n + 1\non e send e\nsend e",
    "send-before-count": "set n to 0\nevent e\non e send e\non e set n to n + 1\nsend e",
    "two-events": (
        "set n to 0\nevent a\nevent b\nwhen a\nset n to n + 1\nsend b\nend\n"
        "when b\nset n to n + 1\nsend a\nend\nsend a"),
    "inside-repeat": (
        "set n to 0\nevent e\nwhen e\nrepeat 2\nset n to n + 1\nsend e\nend\nend\nsend e"),
}


@pytest.mark.parametrize("name", LOOPS)
def test_loop_stops_with_the_same_state_on_both_engines(name):
    source = LOOPS[name] + "\nset done to 1"
    assert_engines_agree(source)
    for engine in ENGINES:
        state, _ = run(engine, source)
        assert 0 < state["n"] < 10_000


@pytest.mark.parametrize("name", LOOPS)
def test_python_says_the_loop_was_stopped(name):
    with pytest.warns(UserWarning, match="Max event depth"):
        assert python(LOOPS[name])[2] is None


# THE-LANGUAGE.md: the same result everywhere or a clear refusal; never quietly.
@pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
    "BUG: compiled JavaScript drops the send at depth 10 with no error and no output; "
    "Python warns \"Max event depth (10) reached, skipping 'e'\"."))
@pytest.mark.parametrize("name", LOOPS)
def test_javascript_says_the_loop_was_stopped(name):
    _, output, refusal = javascript(LOOPS[name])
    assert refusal or output


def test_python_stops_a_branching_loop_with_a_message():
    """Each handler sends four more. Compiled JavaScript's budget is in BUGS.md."""
    source = "set n to 0\nevent e\nwhen e\nset n to n + 1\n" + "send e\n" * 4 + "end\nsend e"
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        refusal = python(source)[2]
    assert refusal is not None
    assert "execution stopped" in refusal
