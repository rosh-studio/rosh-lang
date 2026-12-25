"""Every comparison form in `if` and `on ... when`, same and mixed kinds (30 Nov).

Each case asserts the final state, in three places: `if` at the top of a script,
the one-line `on ... when`, and `if` inside a `when` block. The rules are
LANGUAGE.md and conformance/THE-LANGUAGE.md (Decided 3). P-060's warnings are
a proposal and nothing here asks for them.

Notes from probing the Python runtime on 30 Nov. Not called bugs, since neither
LANGUAGE.md nor a conformance case settles them. These tests don't pin them,
apart from the refusal behind the first one. Compiled JavaScript wasn't run.

- `if 5 > nosuch` at the top is refused, but says "a number with text".
- `else if k is 5` is refused, though `if k is 5` works; so are `equals` and
  `is not`. LANGUAGE.md lists none of the three word forms.
- true compares as 1 (`b == 1`, `b >= 1`), and true/false and lists take `>` and `<`.
- With u set to nothing, `u == nothing` is true and `nothing == u` is false.
- A one-line rule silently never fires for `isnt` (Python), `k == 5 then`,
  or unquoted `big box` with `==`. (`if` takes `then` and unquoted `big box`.)
  Spaced quoted text on the left works in both since 2 Dec. `=`, `k==5` and `k ==5` are refused (1 Dec).
- `is equal to` and `is greater than` are silently false: the rest is read as text.
- `set n to nan` (or `inf`), then `n == nan` (or `inf`) is false.

Against P-060: equality and refusals match its settled points and its "Today"
table, apart from the one-line `is` and `equals` it records as since fixed.
Its warnings and strict mode aren't built. `set x to n > t` is still refused
with "only numbers can use - * and /".
"""

import io
import time

import pytest

from rosh_lang.core.parser import ParseError, parse_string
from rosh_lang.core.runtime import Runtime

PLACES = ("if", "on", "when-if")
HANDLERS = ("on", "when-if")
ORDER = (">", "<", ">=", "<=")
EQUAL = ("==", "is", "equals")
UNEQUAL = ("!=", "is not")

SETUP = """\
set five to 5
set also_five to 5.0
set four to 4
set six to 6
set text_five to "5"
set word to "apple"
set same_word to "apple"
set later_word to "pear"
set yes to true
set items to [1]
set same_items to [1]
create object thing
create object box
set box.size to 5
set empty to nothing
set hit to 0
event ping
"""


def _source(condition, place):
    if place == "if":
        return f"{SETUP}if {condition}\nset hit to 1\nelse\nset hit to 2\nend"
    if place == "on":
        return f"{SETUP}on ping when {condition} set hit to 1\nsend ping"
    return f"{SETUP}when ping\nif {condition}\nset hit to 1\nelse\nset hit to 2\nend\nend\nsend ping"


def _load(source):
    runtime = Runtime(output=io.StringIO())
    runtime.run(parse_string(source))
    return runtime


def _assert_answer(condition, place, expected):
    runtime = _load(_source(condition, place))
    # A listener has no else, so a false one leaves hit alone.
    false = 0 if place == "on" else 2
    assert runtime.state["hit"] == (1 if expected else false), f"{place}: {condition}"


def _assert_refused(condition, place, words):
    runtime = Runtime(output=io.StringIO())
    programme = parse_string(_source(condition, place))
    with pytest.raises(ValueError, match=words):
        runtime.run(programme)
    assert runtime.state["hit"] == 0, f"{place}: {condition}"


# ── numbers with numbers ──────────────────────────────────────

# left, right, how left stands to right: -1 smaller, 0 equal, 1 bigger
NUMBERS = [
    ("five", "5", 0), ("5", "five", 0), ("five", "also_five", 0), ("also_five", "5", 0),
    ("5", "also_five", 0), ("five", "5.0", 0), ("five", "six", -1), ("five", "6", -1),
    ("5", "six", -1), ("five", "four", 1), ("five", "4", 1), ("5", "four", 1),
    ("five", "-5", 1), ("-5", "five", -1), ("4.5", "five", -1), ("five", "4.5", 1),
    ("box.size", "5", 0), ("5", "box.size", 0), ("4", "5", -1), ("5", "5", 0),
]
TRUE_WHEN = {
    ">": lambda s: s > 0, "<": lambda s: s < 0, ">=": lambda s: s >= 0, "<=": lambda s: s <= 0,
    **{op: (lambda s: s == 0) for op in EQUAL},
    **{op: (lambda s: s != 0) for op in UNEQUAL},
}


@pytest.mark.parametrize("place", PLACES)
@pytest.mark.parametrize("op", list(TRUE_WHEN))
@pytest.mark.parametrize("left, right, stands", NUMBERS)
def test_numbers_with_numbers(left, op, right, stands, place):
    _assert_answer(f"{left} {op} {right}", place, TRUE_WHEN[op](stands))


# ── text with text ────────────────────────────────────────────

SAME_TEXT = [
    ("word", '"apple"'), ('"apple"', "word"), ("word", "'apple'"), ("word", "apple"),
    ("word", "same_word"), ("text_five", '"5"'), ('"5"', "text_five"),
]
OTHER_TEXT = [("word", '"pear"'), ('"pear"', "word"), ("word", "later_word"), ("word", '"Apple"')]


@pytest.mark.parametrize("place", PLACES)
@pytest.mark.parametrize("op", EQUAL + UNEQUAL)
@pytest.mark.parametrize("left, right, same", [(*p, True) for p in SAME_TEXT] + [(*p, False) for p in OTHER_TEXT])
def test_text_with_text(left, op, right, same, place):
    _assert_answer(f"{left} {op} {right}", place, same == (op in EQUAL))


@pytest.mark.parametrize("place", PLACES)
@pytest.mark.parametrize("value", [
    '""', '" "', '"big box"', '"big box!"', '"a, b."', '"is not real"', '"x equals y"',
    '"set hit to 9"', '"say \\"hi\\"!"', "'big box'", '"when 5 > 4"',
])
@pytest.mark.parametrize("op", EQUAL + UNEQUAL)
def test_odd_quoted_text_is_compared_whole(op, value, place):
    runtime = _load(_source(f"odd {op} {value}", place).replace("event ping\n", f"event ping\nset odd to {value}\n"))
    false = 0 if place == "on" else 2
    assert runtime.state["hit"] == (1 if op in EQUAL else false)


# ── mixed kinds ───────────────────────────────────────────────

MIXED = [
    ("five", "text_five"), ("text_five", "five"), ("five", '"5"'), ('"5"', "five"),
    ("text_five", "5"), ("5", "text_five"), ("five", "word"), ("word", "five"),
    ("word", "5"), ("5", "word"), ("items", "5"), ("5", "items"), ("thing", "5"), ("5", "thing"),
]


@pytest.mark.parametrize("place", PLACES)
@pytest.mark.parametrize("op", EQUAL + UNEQUAL)
@pytest.mark.parametrize("left, right", MIXED)
def test_equality_between_kinds_has_an_answer_and_it_is_not_equal(left, op, right, place):
    _assert_answer(f"{left} {op} {right}", place, op in UNEQUAL)


@pytest.mark.parametrize("place", PLACES)
@pytest.mark.parametrize("op", ORDER)
@pytest.mark.parametrize("left, right", MIXED)
def test_order_between_kinds_is_refused_and_changes_nothing(left, op, right, place):
    _assert_refused(f"{left} {op} {right}", place, "can't compare")


@pytest.mark.parametrize("place", PLACES)
@pytest.mark.parametrize("op", EQUAL + UNEQUAL)
@pytest.mark.parametrize("left, right", [("items", "same_items"), ("same_items", "items"), ("yes", "true"), ("true", "yes")])
def test_lists_and_true_or_false_compare_with_their_own_kind(left, op, right, place):
    _assert_answer(f"{left} {op} {right}", place, op in EQUAL)


# ── nothing, and values not set ───────────────────────────────

@pytest.mark.parametrize("place", PLACES)
@pytest.mark.parametrize("op", EQUAL + UNEQUAL)
@pytest.mark.parametrize("left, right, same", [
    ("empty", "nothing", True), ("empty", "none", True), ("empty", "null", True),
    ("nosuch", "nothing", True), ("five", "nothing", False), ("word", "nothing", False),
    ("empty", "5", False), ("5", "empty", False), ("nosuch", "5", False), ("5", "nosuch", False),
])
def test_equality_with_no_value_has_an_answer(left, op, right, same, place):
    _assert_answer(f"{left} {op} {right}", place, same == (op in EQUAL))


@pytest.mark.parametrize("op", ORDER)
@pytest.mark.parametrize("condition", ["nosuch {} 5", "empty {} 5", "five {} nothing", "5 {} nothing"])
def test_order_with_no_value_is_an_error_at_the_top_of_a_script(condition, op):
    _assert_refused(condition.format(op), "if", "has no value yet|nothing has no order")


@pytest.mark.parametrize("op", ORDER)
@pytest.mark.parametrize("condition", ["5 {} nosuch", "five {} nosuch", "5 {} empty", "five {} empty"])
def test_order_with_an_unset_right_side_is_still_refused_at_the_top(condition, op):
    # Refused, as it should be. The words ("with text") are in the notes.
    _assert_refused(condition.format(op), "if", "can't compare|has no value")


@pytest.mark.parametrize("place", HANDLERS)
@pytest.mark.parametrize("op", ORDER)
@pytest.mark.parametrize("condition", ["nosuch {} 5", "empty {} 5"])
def test_an_unset_left_side_is_quietly_false_in_a_handler(condition, op, place):
    _assert_answer(condition.format(op), place, False)


@pytest.mark.parametrize("place", HANDLERS)
@pytest.mark.parametrize("op", ORDER)
@pytest.mark.parametrize("condition", ["5 {} nosuch", "five {} nosuch", "5 {} empty", "five {} empty"])
def test_an_unset_right_side_is_quietly_false_in_a_handler(condition, op, place):
    _assert_answer(condition.format(op), place, False)


# ── quoted text in a one-line rule ────────────────────────────

@pytest.mark.parametrize("op", EQUAL + UNEQUAL)
def test_if_keeps_two_spaces_inside_quoted_text(op):
    runtime = _load(f'set hit to 0\nset t to "a  b"\nif t {op} "a  b"\nset hit to 1\nend')
    assert runtime.state["hit"] == (1 if op in EQUAL else 0)


@pytest.mark.parametrize("op", EQUAL + UNEQUAL)
def test_a_one_line_rule_keeps_two_spaces_inside_quoted_text(op):
    runtime = _load(f'set hit to 0\nset t to "a  b"\nevent ping\non ping when t {op} "a  b" set hit to 1\nsend ping')
    assert runtime.state["hit"] == (1 if op in EQUAL else 0)


# ── event values, chains, spelling, refusals ──────────────────

@pytest.mark.parametrize("condition, sent, expected", [
    ("value == 5", "5", 1), ("5 == value", "5", 1), ("value is 5", '"5"', 0), ("5 is not value", '"5"', 1),
    ("5 < value", "6", 1), ("value <= 5", "6", 0),
])
def test_a_one_line_rule_compares_an_event_value(condition, sent, expected):
    runtime = _load(f"set hit to 0\nevent e value\non e when {condition} set hit to 1\nsend e value={sent}")
    assert runtime.state["hit"] == expected


@pytest.mark.parametrize("op", ["==", "!=", ">", "<", ">=", "<="])
def test_else_if_takes_the_six_operators(op):
    runtime = _load(f"set hit to 0\nset k to 5\nif k > 9\nset hit to 9\nelse if 5 {op} k\nset hit to 1\nelse\nset hit to 2\nend")
    assert runtime.state["hit"] == (1 if op in ("==", ">=", "<=") else 2)


@pytest.mark.parametrize("place", PLACES)
@pytest.mark.parametrize("condition", ["five IS 5", "five Is Not 4", "five EQUALS 5", "five   is   not   4", "5  ==  five"])
def test_the_word_forms_ignore_case_and_extra_spaces(condition, place):
    _assert_answer(condition, place, True)


@pytest.mark.parametrize("op", ["=", "=>", "<>", "isnt", "~"])
def test_if_refuses_any_other_operator(op):
    with pytest.raises(ParseError, match="if doesn't know") as err:
        parse_string(f"set k to 5\nif k {op} 5\nset k to 1\nend")
    assert err.value.line == 2


@pytest.mark.parametrize("source", [
    "set hit to 0\nset k to 5\nif k{s}is{s}5\nset hit to 1\nend",
    "set hit to 0\nset k to 5\nif 4{s}is{s}not{s}k\nset hit to 1\nend",
    "set hit to 0\nset k to 5\nevent ping\non ping when k{s}is{s}not{s}4 set hit to 1\nsend ping",
])
def test_a_very_long_condition_is_quick(source):
    started = time.perf_counter()
    runtime = _load(source.format(s=" " * 100_000))
    assert time.perf_counter() - started < 3
    assert runtime.state["hit"] == 1
