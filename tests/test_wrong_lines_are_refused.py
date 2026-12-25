"""Wrong, half-written and ambiguous lines are refused, naming the problem, and change nothing.

The rules are in conformance/THE-LANGUAGE.md: "The same line gives the same result
everywhere, or a clear refusal that names the line. It never quietly does something
else." Each xfail below is a real bug, listed in rosh-dev/BUGS.md.

Not asserted here, because the language pages don't settle them:
- An unterminated quote in `say`, `set` or `send` is kept as text (`print` refuses it).
- `set x to 1 +` stores the text "1 +".
- `destroy nosuch` and `destroy m now` do nothing in a script; a live room refuses both.
- `do up m=4` (no such parameter) and `do up` (parameter not given) run.
- `send e a=` sends an empty value.
- `play laser lop` is accepted with the mode "lop".
- `repeat 3 times` runs the body 3 times.
- `if n == 1 foo` compares n with the text "1 foo", so it is false.
- `add to items2` makes a thing called items2 (`add` also works as `create`).
- `add 1 items` and `add 1 to` are refused, but the message talks about create, not add.
"""
import io
import time
import warnings
from copy import deepcopy

import pytest

from rosh_lang.core.parser import parse_string
from rosh_lang.core.runtime import Runtime

SETUP = """create object m
set n to 1
set r to 0
event ping
event e
sound laser "laser shoot"
define up
set r to 7
end
define place with n
set r to n
end
add 1 to items"""

REGISTRIES = ("references", "handlers", "listeners", "event_registry", "scenes", "connections",
              "audio_registry", "animation_registry", "functions", "_function_params", "components")


def everything(runtime):
    return deepcopy({name: getattr(runtime, name, None) for name in REGISTRIES}), deepcopy(runtime.state)


def attempt(code):
    """Run `code` after SETUP. Returns (refusal message or None, before, after, runtime)."""
    runtime = Runtime(output=io.StringIO())
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        runtime.run(parse_string(SETUP, source="setup"))
        before = everything(runtime)
        try:
            runtime.run(parse_string(code, source="t"))
        except Exception as error:
            return str(error), before, everything(runtime), runtime
    return None, before, everything(runtime), runtime


# Each bad line is line 2, after a good line that would change n. The good line
# must not run either: "A script file is refused as a whole."
@pytest.mark.parametrize("line, names", [
    ("on ping dance", "on requires an action"),
    ("on ping add 1", "on requires an action"),
    ("on ping if n == 1 set r to 1", "uses when, not if"),
    ("when", "when requires an event name"),
    ("if", "if requires a condition"),
    ("repeat", "repeat requires a count"),
    ("define", "define requires a function name"),
    ("do", "do requires a function name"),
    ("event", "event requires a name"),
    ("send", "send requires an event name"),
    ("destroy", "destroy requires an object name"),
    ("forget", "forget needs a thing and one property"),
    ("forget n", "forget needs a thing and one property"),
    ("go", "go requires a scene name"),
    ("use", "use requires a widget name"),
    ("get", "get requires a target"),
    ("play", "play requires a sound name"),
    ("after", "after requires: after <seconds> send <event>"),
    ("after x send e", "after delay must be a number"),
    ("after 3 e", "after requires: after <seconds> send <event>"),
    ("background", "background requires a colour or image path"),
    ("carry", "carry requires one thing's name"),
    ('print "hello', "unterminated string literal in print"),
    ("animate m sheet \"a.png\" frames four", "animate requires: frames <N>"),
    ("dance m", "Unknown keyword: 'dance'"),
    ("send e n=1 junk", "can't tell what 'junk' is"),
])
def test_a_half_written_line_is_refused_by_line_number_and_nothing_runs(line, names):
    message, before, after, _ = attempt("set n to 99\n" + line)
    assert message is not None, line
    assert "t:2:" in message, message
    assert names in message, message
    assert after == before, line


@pytest.mark.parametrize("code, line_number, names", [
    ("set n to 99\nif n = 1\nset r to 1\nend", 2, "if doesn't know '='"),
    ("set n to 99\nif n\nset r to 1\nend", 2, "if condition must be: field op value"),
    ("set n to 99\nfor each in items\nset r to 1\nend", 2, "for requires: for each <var> in <list>"),
    ("set n to 99\nfor each v items\nset r to 1\nend", 2, "for requires: for each <var> in <list>"),
    ("set n to 99\nelse set r to 2", 2, "else stands on its own line"),
    ("set n to 99\non ping when n = 99 set r to 1", 2, "doesn't know '='"),
])
def test_a_wrong_block_line_is_refused_and_nothing_runs(code, line_number, names):
    message, before, after, _ = attempt(code)
    assert message is not None, code
    assert f"t:{line_number}:" in message, message
    assert names in message, message
    assert after == before, code


@pytest.mark.parametrize("line", [
    "if n = 1", "send e{gap}8", "on ping dance{gap}x", "on ping when{gap}x", "dance{gap}m", "repeat{gap}",
    "print \"hello{gap}", "for each{gap}items",
])
def test_a_very_long_wrong_line_is_refused_quickly(line):
    line = line.replace("{gap}", " " * 100_000)
    started = time.monotonic()
    message, before, after, _ = attempt(line)
    assert time.monotonic() - started < 5
    assert message is not None
    assert after == before


def bug(code, what):
    return pytest.param(code, id=repr(code), marks=pytest.mark.xfail(
        strict=True, raises=AssertionError, reason=f"{code!r}: {what}"))


@pytest.mark.parametrize("code", [
    bug("on ping set", "accepted; does nothing when ping fires"),
    bug("on ping set n", "accepted; does nothing when ping fires"),
    bug("on ping send", "accepted; does nothing when ping fires"),
    bug("on ping destroy", "accepted; does nothing when ping fires"),
    bug("on ping do", "accepted; does nothing when ping fires"),
    bug("on ping play", "accepted; does nothing when ping fires"),
    bug("on ping say", "accepted; only fails when ping fires, as <on>:0:"),
])
def test_a_half_written_one_line_rule_is_refused_when_written(code):
    message, before, after, _ = attempt(code)
    assert message is not None, f"accepted: {code!r}"
    assert after == before


@pytest.mark.parametrize("code", [
    "on ping when n > set r to 1",  # fixed 1 Dec
    # Fixed 1 Dec: text after a bare else is refused.
    "if 1 == 2\nset r to 1\nelse set r to 2\nend",
    "if 1 == 2\nset r to 1\nelse n > 0\nset r to 3\nend",
    bug("repeat 3 i\nset r to r + 1\nend", "accepted; 'i' is ignored"),
    bug("repeat 3 as\nset r to r + 1\nend", "accepted; 'as' with no name is ignored"),
    bug("repeat 3 as i junk\nset r to i\nend", "accepted; 'junk' is ignored"),
    bug("define down now\nset r to 1\nend", "accepted; 'now' is ignored"),
    bug("do up 5", "accepted and run; '5' is ignored"),
    bug("do place n=4 junk", "accepted and run; 'junk' is ignored"),
    bug("after 3 send e 8", "accepted; the unnamed value 8 is thrown away"),
    bug("send e =5", "accepted; a value with no name is sent under the name ''"),
    bug("remove 1 from", "read as destroy '1 from' and accepted, doing nothing"),
    bug("play laser loop now", "accepted; 'now' is ignored"),
    bug('animate m sheet "a.png" frames 4 mode backwards', "accepted with the mode 'loop'"),
])
def test_a_wrong_line_is_refused_and_changes_nothing(code):
    message, before, after, _ = attempt(code)
    assert message is not None, f"accepted: {code!r}"
    assert after == before


@pytest.mark.xfail(strict=True, raises=AssertionError,
                   reason="LANGUAGE.md's 'animate player sheet \"player-sheet.png\" frames 4 speed 0.1 mode loop' "
                          "is accepted with speed 0, not 0.1")
def test_the_documented_animate_line_keeps_its_speed_and_mode():
    code = 'animate player sheet "player-sheet.png" frames 4 speed 0.1 mode loop'
    statement = parse_string(code, source="t").statements[0]
    assert (float(statement.speed), statement.mode) == (0.1, "loop"), (statement.speed, statement.mode)


@pytest.mark.xfail(strict=True, raises=AssertionError,
                   reason="'animate player sheet \"player-sheet.png\" frames 4 mode pingpong' "
                          "is accepted with the mode 'loop'")
def test_the_documented_pingpong_mode_is_kept():
    code = 'animate player sheet "player-sheet.png" frames 4 mode pingpong'
    statement = parse_string(code, source="t").statements[0]
    assert statement.mode == "pingpong", statement.mode
