"""Three silent faults in one-line rules and conditions (BUGS.md 30 Nov), on both engines."""
import io
import time

import pytest

from rosh_lang.core.parser import ParseError, parse_string
from rosh_lang.core.runtime import Runtime
from test_events_plain_text import ENGINES, assert_state, run

ORDER = (">", "<", ">=", "<=")


def rule(line, setup=""):
    return f"{setup}set hit to 0\nevent ping\n{line}\nsend ping"


# --- Spaces in quoted text ---------------------------------------------------

@pytest.mark.parametrize("engine", ENGINES)
@pytest.mark.parametrize("text", ["a  b", "  ", " a   b ", "a\tb", "a  b!", "it's   here", "x  to   y"])
def test_a_double_quoted_condition_and_value_keep_their_spaces(engine, text):
    source = rule(f'on ping when t == "{text}" set got to "{text}"',
                  f'set t to "{text}"\nset got to "no"\n')
    assert_state(engine, source, {"got": text})


@pytest.mark.parametrize("engine", ENGINES)
def test_single_quoted_text_keeps_its_spaces(engine):
    source = rule("on ping when t == 'a  b' set got to 'c  d'", 'set t to "a  b"\n')
    assert_state(engine, source, {"got": "c  d"})


@pytest.mark.parametrize("engine", ENGINES)
def test_a_one_line_print_keeps_two_spaces(engine):
    _, output = run(engine, rule('on ping print "a  b,   {hit}!"'))
    assert output == "a  b,   0!"


@pytest.mark.parametrize("engine", ENGINES)
def test_spaces_outside_quotes_are_still_one(engine):
    source = rule("on   ping   when  k  ==  5   set   hit    to    1", "set k to 5\n")
    assert_state(engine, source, {"hit": 1})


@pytest.mark.parametrize("engine", ENGINES)
def test_an_apostrophe_inside_a_word_does_not_start_quoted_text(engine):
    _, output = run(engine, rule("on ping print don't   stop,   can't"))
    assert output == "don't stop, can't"


@pytest.mark.parametrize("line", [
    'on ping say "' + " " * 100_000 + '"',
    "on ping say a" + " " * 100_000 + "b",
    'on ping say ="\\' * 20_000,
    'on ping say "' + '\\"' * 50_000,
    "on ping say " + "'" * 100_000,
    'on ping say ' + ' "\\' * 30_000,
    'on ping when t == "' + "  a" * 33_000 + '" set hit to 1',
    "on ping when t == " + '"' + " a" * 50_000 + " set hit to 1",
])
def test_a_long_or_unfinished_quoted_line_is_quick(line):
    started = time.perf_counter()
    try:
        parse_string(line)
    except ParseError:
        pass
    assert time.perf_counter() - started < 3


# --- An unset value on the right ---------------------------------------------

SETUP = ("set five to 5\nset word to \"five\"\nset yes to true\nset items to [1]\n"
         "set empty to nothing\ncreate object box\n")


@pytest.mark.parametrize("engine", ENGINES)
@pytest.mark.parametrize("op", ORDER)
@pytest.mark.parametrize("left,right", [
    ("5", "nosuch"), ("five", "box.nosuch"), ("5", "nosuché"), ("yes", "nosuch"),
    ("items", "nosuch"), ("box", "nosuch"), ("5", "empty"), ("word", "empty"),
    ("yes", "empty"), ("items", "empty"),
])
def test_an_unset_right_side_is_quiet_in_a_handler(engine, op, left, right):
    assert_state(engine, rule(f"on ping when {left} {op} {right} set hit to 1", SETUP), {"hit": 0})
    block = f"when ping\nif {left} {op} {right}\nset hit to 1\nelse\nset hit to 2\nend\nend"
    assert_state(engine, rule(block, SETUP), {"hit": 2})


@pytest.mark.parametrize("engine", ENGINES)
def test_a_waiting_rule_fires_once_the_right_side_is_set(engine):
    source = ("set hit to 0\nevent ping\non ping when 5 < limit set hit to 1\nsend ping\n"
              "set first to hit\nset limit to 10\nsend ping")
    assert_state(engine, source, {"first": 0, "hit": 1})


@pytest.mark.parametrize("engine", ENGINES)
def test_a_bare_word_beside_text_is_still_text(engine):
    assert_state(engine, rule("on ping when word < pear set hit to 1", 'set word to "apple"\n'), {"hit": 1})


@pytest.mark.parametrize("engine", ENGINES)
@pytest.mark.parametrize("right", ['"nosuch"', "word", "items", "box"])
def test_a_real_mismatch_is_still_refused_in_a_handler(engine, right):
    _, _, refusal = engine(rule(f"on ping when 5 < {right} set hit to 1", SETUP))
    assert "can't compare" in refusal


@pytest.mark.parametrize("engine", ENGINES)
@pytest.mark.parametrize("right", ["nosuch", "empty"])
def test_an_unset_right_side_is_still_refused_at_the_top(engine, right):
    _, _, refusal = engine(f"set empty to nothing\nif 5 < {right}\nset hit to 1\nend")
    assert refusal and "can't compare" in refusal


# A name of several words is joined with underscores, as create, event and set
# do (Roger, 1 Dec): `5 < big box set ...` compares with big_box.
@pytest.mark.parametrize("engine", ENGINES)
@pytest.mark.parametrize("op", ORDER)
@pytest.mark.parametrize("left,right", [
    ("score", "high score"), ("5", "big box"), ("5", "the limit"),
])
def test_a_two_word_name_on_the_right_is_joined(engine, op, left, right):
    joined = right.replace(" ", "_")
    holds = 1 if op in (">", ">=") else 100
    source = rule(f"on ping when {left} {op} {right} set hit to 1",
                  f"set score to 7\nset {joined} to {holds}\n")
    assert_state(engine, source, {"hit": 1})


@pytest.mark.parametrize("engine", ENGINES)
def test_a_two_word_name_on_the_left_is_joined(engine):
    source = rule("on ping when high score > 3 set hit to 1", "set high_score to 7\n")
    assert_state(engine, source, {"hit": 1})


# --- A single = --------------------------------------------------------------

@pytest.mark.parametrize("condition", ["k = 5", 'k = "a  b"', "5 = k", "k   =   5"])
def test_a_single_equals_is_refused_with_the_hint_and_the_line(condition):
    with pytest.raises(ParseError, match=r"doesn't know '='.*did you mean ==\?") as err:
        parse_string(f"set k to 5\nevent ping\non ping when {condition} set k to 1")
    assert err.value.line == 3


@pytest.mark.parametrize("engine", ENGINES)
def test_an_equals_sign_elsewhere_in_a_rule_is_fine(engine):
    assert_state(engine, rule('on ping when t == "=" set hit to 1', 'set t to "="\n'), {"hit": 1})


# The other ways of writing it with `=` were accepted too, and never fired.
@pytest.mark.parametrize("condition,named", [
    ("k =5", "=5"), ("k= 5", "k="), ("k=5", "k=5"), ("k==5", "k==5"), ("k ==5", "==5"),
    ("k === 5", "==="), ("the score = 5", "="), ("k => 5", "=>"), ('k="a  b"', 'k="a  b"'),
])
def test_other_spellings_with_an_equals_sign_are_refused(condition, named):
    with pytest.raises(ParseError) as err:
        parse_string(f"set k to 5\nevent ping\non ping when {condition} set k to 1")
    assert f"doesn't know '{named}'" in str(err.value)
    assert err.value.line == 3


@pytest.mark.parametrize("engine", ENGINES)
@pytest.mark.parametrize("condition", ['t == "k=5"', "t == k=5", '"k=5" == t', "t != =", "k >= 5"])
def test_an_equals_sign_beside_a_known_operator_is_still_accepted(engine, condition):
    assert_state(engine, rule(f"on ping when {condition} set hit to 1", 'set k to 5\nset t to "k=5"\n'),
                 {"hit": 1})
