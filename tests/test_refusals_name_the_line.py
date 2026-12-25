"""A refusal names the line (conformance/THE-LANGUAGE.md, "The rule everything
else follows"), at the top of a script, inside `when`, and in a one-line `on`
rule, counting blank lines.
"""
import io
import time

import pytest

from rosh_lang.core.parser import parse_string
from rosh_lang.core.runtime import Runtime


def refuse(source, carry_context=None):
    runtime = Runtime(output=io.StringIO())
    runtime.carry_context = carry_context
    with pytest.raises((ValueError, KeyError, RuntimeError)) as caught:
        runtime.run(parse_string(source))
    return runtime, str(caught.value.args[0])


# (id, lines that set up, the refused line, whole message with {n} for the line)
REFUSALS = [
    ("add-to-text", 'set n to "hi"', "add 1 to n", "add (line {n}): 'n' is not a list"),
    ("add-a-list", "add 1 to l", "add l to l",
     "a list can hold text and numbers, not l, which isn't one value (line {n})"),
    ("add-long-item", 'set t to "' + "x" * 1001 + '"', "add t to l",
     "a list item can be up to 1,000 characters (line {n})"),
    ("add-to-full-list", "repeat 10000\nadd 1 to l\nend", "add 2 to l",
     "l already has 10,000 items, which is as many as a list can hold (line {n})"),
    ("add-unworkable", "set a to 1", "add a / 0 to l",
     "can't work out a / 0: nothing can be divided by zero (line {n})"),
    ("remove-unworkable", "set a to 1", "remove a / 0 from l",
     "can't work out a / 0: nothing can be divided by zero (line {n})"),
    ("do-unknown", "set a to 1", "do f", "do (line {n}): nothing called 'f' has been defined"),
    ("do-unworkable-value", "set a to 1\ndefine f with p\nset got to p\nend", "do f p=[1,]",
     "can't read [1,] as a list: write it like [\"a\", \"b\", 3], "
     "with quoted text, commas between items and no trailing comma (line {n})"),
    ("for-each-text", 'set t to "ab"', "for each v in t\nend", "for each (line {n}): 't' is not a list"),
    ("repeat-text", 'set t to "ab"', "repeat t\nend", "repeat t (line {n}): that isn't a number of times"),
    ("repeat-too-many", "set a to 1", "repeat 20000\nend",
     "repeat 20,000 (line {n}): the most a loop can run is 10,000 times"),
    ("compare-kinds", 'set a to "x"', "if a > 1\nend",
     "if a > 1 (line {n}): can't compare text with a number"),
]


@pytest.mark.parametrize("name, setup, line, message", REFUSALS, ids=[c[0] for c in REFUSALS])
def test_at_the_top_after_blank_lines(name, setup, line, message):
    source = f"{setup}\n\n\n{line}\nset after to 1"
    number = setup.count("\n") + 4
    runtime, error = refuse(source)
    assert error == message.format(n=number)
    assert "after" not in runtime.state


@pytest.mark.parametrize("name, setup, line, message", REFUSALS, ids=[c[0] for c in REFUSALS])
def test_inside_a_when_block(name, setup, line, message):
    source = f"{setup}\n\nwhen e\n\nset before to 1\n\n{line}\nset after to 1\nend\n\nsend e"
    number = setup.count("\n") + 7
    runtime, error = refuse(source)
    assert error == message.format(n=number)
    assert runtime.state["before"] == 1
    assert "after" not in runtime.state


@pytest.mark.parametrize("rule, message", [
    ("on e do f", "do (line 3): nothing called 'f' has been defined"),
    ("on e set n to 5", "set n (line 3): n holds text, so it can't take a number."),
    ("on e when n > 1 set ok to 1", "if n > 1 (line 3): can't compare text with a number"),
])
def test_a_one_line_rule_names_its_own_line(rule, message):
    source = f'set n to "x"\n\n{rule}\n\nsend e\nset after to 1'
    runtime, error = refuse(source)
    assert error.startswith(message), error
    assert runtime.state["n"] == "x"
    assert "ok" not in runtime.state and "after" not in runtime.state


@pytest.mark.parametrize("condition, message", [
    ("m < o", "if m < o (line 5): can't compare a thing with a thing"),
    ("empty > nothing", "if empty > nothing (line 5): nothing has no order, so that can't be worked out"),
    ("nosuch > 1",
     "nosuch has no value yet, so if nosuch > 1 can't be worked out (line 5). Set it first."),
])
def test_an_if_that_cant_be_asked_names_the_line(condition, message):
    runtime, error = refuse(
        f"create object m\ncreate object o\n\n\nif {condition}\nset ok to 1\nend")
    assert error == message
    assert "ok" not in runtime.state


def test_an_else_if_names_its_own_line():
    _, error = refuse('set a to "x"\nif a == "y"\n\nelse if a > 1\nend')
    assert error == "if a > 1 (line 4): can't compare text with a number"


def test_recursion_names_the_line_of_the_do_that_calls_back():
    runtime, error = refuse("define f\ndo g\nend\ndefine g\n\ndo f\nend\ndo f")
    assert error == "Recursive call to 'f' is not allowed (line 6)"


@pytest.mark.parametrize("source, message", [
    ("set a to 1\n\ncarry lamp", "carry belongs inside a rule, for whoever caused it (line 3)."),
    ("set a to 1\n\nif carrying lamp\nend", "carrying belongs inside a rule, for whoever caused it (line 3)."),
])
def test_carry_outside_a_rule_names_the_line(source, message):
    calls = []
    _, error = refuse(source, carry_context=lambda *args: calls.append(args))
    assert error == message
    assert calls == []


@pytest.mark.parametrize("line", [
    'set t to "' + " " * 99_000 + '"\n\nrepeat t\nend',
    'set t to "\\"!, (line 9)"\n\nfor each v in t\nend',
    "set a to 1\n\nif a > " + " " * 99_000 + '"!\nend',
])
def test_long_and_odd_input_still_names_the_right_line(line):
    started = time.perf_counter()
    _, error = refuse(line)
    assert time.perf_counter() - started < 5
    assert "(line 3)" in error
