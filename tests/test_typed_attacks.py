"""Attacks on two claims: a name's first value fixes its kind, and a refused line changes nothing.

The rules: LANGUAGE.md "The first value fixes what kind of thing a name holds" and the
reference rule below it, and conformance/THE-LANGUAGE.md ("The same line gives the same
result everywhere, or a clear refusal that names the line"). Each strict xfail is a way
round them. Run-time checking is the design, so an unrun branch raising nothing is fine.
Setting one name from another, parameters, loop names and event values are covered by
test_name_kind_pairs.py; comparisons in Python by test_comparisons.py.

Questions the docs and cases don't settle, so nothing here asserts them:
- `set ys to xs` shares the list rather than copying it: `add 2 to ys` changes `xs` too
  (also `set a.l to xs` and `do f l=xs`).
- A name holding nothing isn't equal to itself, and with `b` unset and `word` holding "b",
  `word == b` is true but `b == word` is false.
- Outside a condition, `set r to nosuch == 1` is refused: does "== and != always have
  an answer" cover it? `set r to a is 1` stores text.
- With `n` holding a number, `send e n.x=5` is accepted given a `when e` handler or an
  `event e` line (with neither, only Python refuses it: the event is undeclared), and
  `do f n.x=5` is accepted when `n.x` isn't a parameter of `f`. With
  `define f with n.x` it is refused.
- `destroy` frees a plain value's name for another kind (as `forget m.x` does a
  property's, in Python only); for a value, the docs only name `set x to nothing`.
- Lines a handler or function ran before the refused one stay done (both engines).
- `use score` over a text is refused without naming a line (widgets aren't in the cases).
- System names such as `_scene` and `_last_said` take any kind.
"""

import io

import pytest

from rosh_lang.core.parser import parse_string
from rosh_lang.core.runtime import Runtime
from test_js_semantics import execute

ENGINES = ["python", "javascript"]


def run(engine, source):
    """Return (state, refusal message or None)."""
    if engine == "javascript":
        result = execute(source)
        error = result["error"]
        return result["state"], error and error["message"]
    runtime = Runtime(output=io.StringIO())
    try:
        runtime.run(parse_string(source))
    except (ValueError, KeyError) as error:
        return runtime.state, str(error.args[0])
    return runtime.state, None


# -- bugs ----------------------------------------------------------------

@pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
    "`go` writes the scene's values over names without checking kinds: "
    "no refusal and the old kind is gone, in both engines"))
@pytest.mark.parametrize("engine", ENGINES)
@pytest.mark.parametrize("setup, name, scene_value, held", [
    ("set n to 5", "n", '"hi"', 5),
    ('set n to "t"', "n", "2", "t"),
    ("set n to true", "n", "2", True),
    ("set n to [1]", "n", "2", [1]),
    ("create object n\nset n.hp to 3", "n", "7", {"hp": 3}),
])
def test_go_cannot_change_a_names_kind(engine, setup, name, scene_value, held):
    source = f"{setup}\ncreate scene s\nset s.{name} to {scene_value}\ngo s"
    state, error = run(engine, source)
    assert error is not None, state[name]
    assert type(state[name]) is type(held) and state[name] == held


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
    "`go` adds a flat key such as 'hero.hp' beside the thing or number, with no "
    "refusal: 'lots' next to hero.hp = 3, or 'n.x' next to a number n"))
@pytest.mark.parametrize("engine", ENGINES)
@pytest.mark.parametrize("source", [
    'create object hero\nset hero.hp to 3\ncreate scene s\nset s.hero.hp to "lots"\ngo s',
    "set n to 5\ncreate scene s\nset s.n.x to 1\ngo s",
])
def test_go_checks_a_dotted_scene_value(engine, source):
    state, error = run(engine, source)
    assert error is not None, state


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
    "a scene's own property takes another kind with no refusal, in both engines"))
@pytest.mark.parametrize("engine", ENGINES)
@pytest.mark.parametrize("first, second", [("1", '"hi"'), ('"hi"', "1")])
def test_a_scene_property_keeps_its_kind(engine, first, second):
    source = f"create scene s\nset s.n to {first}\nset s.n to {second}"
    _, error = run(engine, source)
    assert error is not None


# `go b` would replace the referenced thing t, so it must be refused.
REFERENCE_MADE_ON_EXIT = """create scene a
create scene b
set b.t to nothing
create object t
create object h
when scene_exit
set h.p to object t
end
go a
go b"""


def test_python_refuses_a_go_that_breaks_a_reference_made_on_exit():
    state, error = run("python", REFERENCE_MADE_ON_EXIT)
    assert "still refers to it" in error
    assert state["t"] == {} and state["_scene"] == "a"


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
    "compiled JavaScript checks references before scene_exit only: it accepts the go, "
    "t becomes nothing and h.p still refers to it"))
def test_javascript_refuses_a_go_that_breaks_a_reference_made_on_exit():
    state, error = run("javascript", REFERENCE_MADE_ON_EXIT)
    assert error is not None, state
    assert state["t"] == {}


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
    "after the same refused `go b`, Python has run the scene_exit handler (left = 1) "
    "and compiled JavaScript has not (left = 0)"))
def test_a_refused_go_leaves_the_same_state_in_both_engines():
    source = """create scene a
create scene b
create object t
create object h
set h.p to object t
set b.t to nothing
set left to 0
when scene_exit
set left to 1
end
go a
go b"""
    (python, python_error), (js, js_error) = (run(e, source) for e in ENGINES)
    assert "still refers to it" in python_error and "still refers to it" in js_error
    assert python["left"] == js["left"]


@pytest.mark.xfail(strict=True, raises=TypeError, reason=(
    "after `set _say_count to \"a\"` (or [1]), `say hello` prints, then Python raises a "
    "raw TypeError with no line; compiled JavaScript accepts it"))
@pytest.mark.parametrize("value", ['"a"', "[1]"])
def test_say_after_overwriting_its_counter_is_the_same_in_both_engines(value):
    source = f"set _say_count to {value}\nsay hello"
    # A TypeError from Python escapes run(), which is the failure.
    _, python_error = run("python", source)
    _, js_error = run("javascript", source)
    assert (python_error is None) == (js_error is None)
    if python_error is not None:
        assert "line 2" in python_error and "line 2" in js_error


# -- attacks that failed -------------------------------------------------

# Each of these either holds a value or is a name with none.
OPERANDS = [
    "one", "also", "t1", "yes", "tyes", "zero", "no", "blank", "empty", "nosuch",
    "xs", "ys", "ts", "bs", "none_list", "o", "p", "word", "b",
]

VALUES = """set one to 1
set also to 1.0
set t1 to "1"
set yes to true
set tyes to "true"
set zero to 0
set no to false
set blank to ""
set empty to nothing
set xs to [1]
set ys to [1]
set ts to ["1"]
set bs to [true]
set none_list to []
create object o
create object p
set word to "b"
"""


@pytest.mark.parametrize("engine", ENGINES)
def test_not_equal_is_the_exact_opposite_of_equal_for_every_pair(engine):
    pairs = [(a, b) for a in OPERANDS for b in OPERANDS]
    lines = [VALUES]
    for i, (a, b) in enumerate(pairs):
        for tag, comparison in (("e", "=="), ("n", "!=")):
            lines.append(
                f"event {tag}{i}\nset {tag}r{i} to 0\nwhen {tag}{i}\n"
                f"if {a} {comparison} {b}\nset {tag}r{i} to 1\nend\nend\nsend {tag}{i}\n")
    state, error = run(engine, "".join(lines))
    assert error is None
    wrong = [pair for i, pair in enumerate(pairs) if state[f"er{i}"] + state[f"nr{i}"] != 1]
    assert wrong == []


@pytest.mark.parametrize("engine", ENGINES)
def test_a_refusal_down_a_send_chain_gives_every_event_value_back(engine):
    source = """set v to "keep"
set w to true
set t to "x"
event outer
event inner
when outer
send inner w=2
end
when inner
set t to w
end
send outer v=5
set after to 1"""
    state, error = run(engine, source)
    assert "t holds text" in error
    assert (state["v"], state["t"]) == ("keep", "x")
    assert state["w"] is True
    assert "after" not in state


@pytest.mark.parametrize("engine", ENGINES)
def test_a_nested_event_value_of_another_kind_is_undone_in_order(engine):
    source = """set v to true
set seen to 0
event outer
event inner
when outer
send inner v="text"
set seen to v
end
when inner
set got to v
end
send outer v=5"""
    state, error = run(engine, source)
    assert error is None
    assert (state["got"], state["seen"]) == ("text", 5)
    assert state["v"] is True
