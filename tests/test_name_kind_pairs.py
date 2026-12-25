"""Every pair of kinds against "a name's first value fixes its kind".

The rule is Decided 3 in conformance/THE-LANGUAGE.md. The kinds are text, a
number, true or false, a list and a thing; nothing frees the name.

Each xfail below is a real gap, with the exact input and what happened. They are
strict, so a fix has to remove its mark.

Notes, not assertions, because the language pages and cases don't settle them.
What was seen on 30 Nov:
- Copying a thing by its bare name (`set n to dragon`) stores the word "dragon"
  in a text, new or freed name. Onto another thing it is refused ("n holds a
  thing, so it can't take text").
- Copying or passing a name that holds nothing (`set src to nothing`, then
  `set n to src`, `do f p=src` or `add src to items`) passes on the word "src".
- `send e p=nothing` and `send e p=[1]` deliver the text "nothing" and "[1]",
  where `do` gives nothing and a list.
- `true == 1` holds in both engines.

A refusal has to name the line (THE-LANGUAGE.md, "The rule everything else
follows").
"""
import io
import time

import pytest

from rosh_lang.core.normalise import normalise
from rosh_lang.core.parser import ParseError, parse_string
from rosh_lang.core.runtime import Runtime
from test_js_semantics import execute

# kind -> (literal, value held, how a refusal names it)
VALUES = {
    "text": ('"hi"', "hi", "text"),
    "number": ("5", 5, "a number"),
    "yesno": ("true", True, "true or false"),
    "list": ("[1]", [1], "a list"),
    "thing": (None, {}, "a thing"),
    "nothing": ("nothing", None, None),
}
HELD = ["text", "number", "yesno", "list", "thing"]
PLAIN = ["text", "number", "yesno", "list"]  # held by `set`, no children
ALL = list(VALUES)


def make(kind, name="n"):
    return f"create object {name}" if kind == "thing" else f"set {name} to {VALUES[kind][0]}"


def attempt(source):
    """(runtime, the refusal or None). Keeps the state a refused script left."""
    runtime = Runtime(output=io.StringIO())
    try:
        runtime.run(parse_string(source))
    except (ValueError, KeyError) as error:
        return runtime, str(error.args[0])
    return runtime, None


def assert_holds(runtime, name, expected):
    # The type matters: True == 1 in Python.
    held = runtime.state[name]
    assert type(held) is type(expected) and held == expected, runtime.state


def fits(old, new):
    return old == new or "nothing" in (old, new)


def check_pair(old, new, runtime, error, line):
    if fits(old, new):
        assert error is None
        assert_holds(runtime, "n", VALUES[new][1])
    else:
        assert error is not None, runtime.state
        assert error.startswith(f"set n (line {line}): n holds {VALUES[old][2]}, so it can't take ")
        assert f"can't take {VALUES[new][2]}." in error
        assert_holds(runtime, "n", VALUES[old][1])


# ---- set --------------------------------------------------------------------

@pytest.mark.parametrize("new", [k for k in ALL if k != "thing"])  # a thing has no literal
@pytest.mark.parametrize("old", ALL)
def test_set_a_written_value(old, new):
    runtime, error = attempt(f"{make(old)}\nset n to {VALUES[new][0]}")
    check_pair(old, new, runtime, error, 2)


@pytest.mark.parametrize("new", PLAIN)
@pytest.mark.parametrize("old", ALL)
def test_set_a_value_copied_by_name(old, new):
    runtime, error = attempt(f"{make(old)}\n{make(new, 'src')}\nset n to src")
    check_pair(old, new, runtime, error, 3)
    assert_holds(runtime, "src", VALUES[new][1])


@pytest.mark.parametrize("old", ["number", "yesno", "list"])  # onto a thing: see the notes
def test_a_thing_copied_by_name_never_replaces_another_kind(old):
    runtime, error = attempt(f"{make(old)}\ncreate object src\nset n to src")
    assert error is not None and "n holds" in error
    assert_holds(runtime, "n", VALUES[old][1])


@pytest.mark.parametrize("new", ALL)
@pytest.mark.parametrize("old", HELD)
def test_nothing_frees_every_kind_for_every_other(old, new):
    runtime, error = attempt(f"{make(old)}\nset n to nothing")
    assert error is None
    assert_holds(runtime, "n", None)
    runtime.run(parse_string(make(new)))
    assert_holds(runtime, "n", VALUES[new][1])


@pytest.mark.parametrize("old", PLAIN)
def test_set_cannot_give_a_value_a_child(old):
    runtime, error = attempt(f"{make(old)}\nset n.x to 1")
    assert error is not None and error.startswith(f"set n.x (line 2): n holds {VALUES[old][2]}")
    assert_holds(runtime, "n", VALUES[old][1])


@pytest.mark.parametrize("child", ["n.x", "n.x.y"])
@pytest.mark.parametrize("kind", ["object", "number", "string", "list"])
@pytest.mark.parametrize("old", PLAIN)
def test_create_cannot_give_a_value_a_child(old, kind, child):
    runtime, error = attempt(f"{make(old)}\ncreate {kind} {child}")
    assert error is not None and error.startswith(
        f"create {child} (line 2): n holds {VALUES[old][2]}, so it can't have a .x.")
    assert_holds(runtime, "n", VALUES[old][1])


@pytest.mark.parametrize("old", ["nothing", "thing"])
def test_create_under_a_thing_or_a_freed_name_still_works(old):
    runtime, error = attempt(f"{make(old)}\ncreate number n.x")
    assert error is None
    assert_holds(runtime, "n", {"x": 0})


@pytest.mark.parametrize("old", PLAIN)
def test_sprite_cannot_turn_a_value_into_a_thing(old):
    runtime, error = attempt(f'{make(old)}\nsprite n "a.png"')
    assert error is not None and error.startswith(
        f"sprite n (line 2): n holds {VALUES[old][2]}, so it can't have a .sprite.")
    assert_holds(runtime, "n", VALUES[old][1])


@pytest.mark.parametrize("old", ["number", "yesno", "list"])
def test_sprite_cannot_replace_a_sprite_property_of_another_kind(old):
    runtime, error = attempt(
        f'create object n\nset n.sprite to {VALUES[old][0]}\nsprite n "a.png"')
    assert error is not None and error.startswith(
        f"sprite n (line 3): n.sprite holds {VALUES[old][2]}, so it can't take text.")
    assert_holds(runtime, "n", {"sprite": VALUES[old][1]})


@pytest.mark.parametrize("first", [
    "", "set n to nothing", "create object n", 'create object n\nsprite n "b.png"',
])
def test_sprite_still_works_where_no_value_is_replaced(first):
    runtime, error = attempt(f'{first}\nsprite n "a.png"')
    assert error is None
    assert_holds(runtime, "n", {"sprite": "a.png"})


# statement, what it captures, as a refusal names it
CAPTURES = [
    ("get src into n", "text"),
    ("get all into n", "a list"),
    ("get all text into n", "a list"),
    ("set l to [1]\nget count of l into n", "a number"),
    ("look src into n", "a list"),
    ("look into n", "a list"),
    ("look programme into n", "a list"),
    ("look components into n", "a list"),
]


@pytest.mark.parametrize("statement,captured", CAPTURES)
def test_into_cannot_change_a_names_kind(statement, captured):
    source = f'set n to true\nset src to "hi"\n{statement}'
    runtime, error = attempt(source)
    assert error is not None and error.startswith(
        f"into n (line {len(source.splitlines())}): n holds true or false, so it can't take {captured}.")
    assert_holds(runtime, "n", True)
    # Nothing else moved either: a refused count leaves no _count behind.
    assert "_count" not in runtime.state


@pytest.mark.parametrize("statement", ["look into n", "look programme into n"])
def test_a_refused_look_prints_nothing(statement):
    output = io.StringIO()
    runtime = Runtime(output=output)
    with pytest.raises(ValueError):
        runtime.run(parse_string(f'set _scene to "hall"\nset n to 5\n{statement}'))
    assert output.getvalue() == ""
    assert_holds(runtime, "n", 5)


@pytest.mark.parametrize("first", ["", "set n to nothing", 'set n to "old"'])
def test_into_still_works_where_the_kind_fits(first):
    runtime, error = attempt(f'{first}\nset src to "hi"\nget src into n')
    assert error is None
    assert_holds(runtime, "n", "hi")


def test_into_can_be_run_twice_and_capturing_nothing_frees_the_name():
    runtime, error = attempt("get all into n\nget all into n")
    assert error is None and isinstance(runtime.state["n"], list)
    runtime, error = attempt("set n to 5\nset src to nothing\nget src into n")
    assert error is None
    assert_holds(runtime, "n", None)


# ---- change (plain English only; there is no `change` statement) ------------
#
# Plain English may guess how it likes, so these check what the guess does when it
# runs as Rosh: the kind rule still holds (cases kind-child-of-value and
# kind-stays-text). Notes, not assertions:
# - On a freed or unused name, `change n colour to red` depends on "Does
#   `set nosuch.x to 1` make `nosuch`?", which is not settled.
# - What `change n colour to 5`, `... to true` or `... to nothing` should mean.
# - `change n colour to dark blue` becomes two lines (.color, .color_desc). The
#   pages don't say whether a refused second line should undo the first.
# - `change n to red` is left as written by plain English.

CHANGES = [
    "change n colour to red",
    "change n color to red",
    "Change the n colour to red",
    "CHANGE n COLOUR TO RED",
    "change n colour to red.",
    "change n colour to dark blue",
    "change n colour to #ff0000",
]
WRITTEN = ["red", '"red"', "5", "true", "nothing", "[1]"]


@pytest.mark.parametrize("sentence", CHANGES)
@pytest.mark.parametrize("old", PLAIN)
def test_change_cannot_give_a_value_a_colour(old, sentence):
    runtime, error = attempt(f"{make(old)}\n\n{normalise(sentence)}")
    assert error is not None, runtime.state
    assert f"n holds {VALUES[old][2]}" in error and "line 3" in error
    assert_holds(runtime, "n", VALUES[old][1])


@pytest.mark.parametrize("written", WRITTEN)
@pytest.mark.parametrize("old", PLAIN)
def test_change_to_any_kind_of_word_leaves_a_value_alone(old, written):
    runtime, error = attempt(f"{make(old)}\n{normalise(f'change n colour to {written}')}")
    assert error is not None, runtime.state
    assert_holds(runtime, "n", VALUES[old][1])


@pytest.mark.parametrize("sentence,colour", zip(
    CHANGES, ["red", "red", "red", "red", "red", "darkblue", "#ff0000"]))
def test_change_colours_a_thing(sentence, colour):
    runtime, error = attempt(f"create object n\n{normalise(sentence)}")
    assert error is None
    assert runtime.state["n"]["color"] == colour


# what n.color already holds -> (the line that makes it, value held)
PROPERTY = {
    "text": ('set n.color to "blue"', "blue"),
    "number": ("set n.color to 5", 5),
    "yesno": ("set n.color to true", True),
    "list": ("set n.color to [1]", [1]),
    "thing": ("create object n.color", {}),
    "nothing": ("set n.color to nothing", None),
}


@pytest.mark.parametrize("old", ALL)
def test_change_obeys_the_kind_the_colour_already_holds(old):
    line, held = PROPERTY[old]
    runtime, error = attempt(f"create object n\n{line}\n\n{normalise('change n colour to red')}")
    if old in ("text", "nothing"):
        assert error is None
        expected = "red"
    else:
        assert error is not None, runtime.state
        assert f"n.color holds {VALUES[old][2]}" in error and "line 4" in error
        expected = held
    colour = runtime.state["n"]["color"]
    assert type(colour) is type(expected) and colour == expected, runtime.state


@pytest.mark.parametrize("written", [w for w in WRITTEN if w != "nothing"])  # nothing frees
def test_change_never_turns_a_text_colour_into_another_kind(written):
    rosh = normalise(f"change n colour to {written}")
    runtime, _ = attempt(f'create object n\nset n.color to "blue"\n{rosh}')
    # Refused or not, it stays text.
    assert type(runtime.state["n"]["color"]) is str, runtime.state


@pytest.mark.parametrize("old", PLAIN)
def test_change_cannot_give_a_property_value_a_colour(old):
    rosh = normalise("change n.part colour to red")
    source = f"create object n\nset n.part to {VALUES[old][0]}\n{rosh}"
    runtime, error = attempt(source)
    assert error is not None and f"n.part holds {VALUES[old][2]}" in error
    part = runtime.state["n"]["part"]
    assert type(part) is type(VALUES[old][1]) and part == VALUES[old][1]


@pytest.mark.parametrize("written", ["red", "5", '"hi"', "true", "[1]", "nothing"])
def test_change_is_not_a_rosh_statement(written):
    # THE-LANGUAGE: any other first word on a line is refused, naming the line.
    with pytest.raises(ParseError, match="<string>:3: .*'change'"):
        parse_string(f"set n to 5\n\nchange n to {written}")


@pytest.mark.parametrize("sentence", [
    "change" + " " * 99_000 + "n colour to red",
    "change n colour to" + " " * 99_000 + "red",
    "change n colour to red" + '"!' * 5_000,
])
def test_long_and_odd_change_sentences_still_leave_a_value_alone(sentence):
    started = time.perf_counter()
    rosh = normalise(sentence)
    assert time.perf_counter() - started < 5
    runtime, error = attempt(f"set n to 5\n{rosh}")
    assert error is not None
    assert_holds(runtime, "n", 5)


# ---- add and remove ---------------------------------------------------------

@pytest.mark.parametrize("old", ["text", "number", "yesno", "thing"])
def test_add_refuses_a_name_holding_another_kind(old):
    runtime, error = attempt(f"{make(old)}\nadd 1 to n")
    assert error is not None and "'n' is not a list" in error
    assert_holds(runtime, "n", VALUES[old][1])


@pytest.mark.parametrize("old", ["text", "number", "yesno", "thing"])
def test_an_add_refusal_names_the_line(old):
    _, error = attempt(f"{make(old)}\n\n\nadd 1 to n")
    assert "line 4" in error


@pytest.mark.parametrize("first", ["", "set n to nothing", "set n to 5\nset n to nothing", "set n to [7]"])
def test_add_starts_or_extends_a_list(first):
    runtime, error = attempt(f"{first}\nadd 1 to n")
    assert error is None
    assert runtime.state["n"] == ([7, 1] if "[7]" in first else [1])
    runtime, error = attempt(f"{first}\nadd 1 to n\nset n to 5")
    assert error is not None and "n holds a list" in error


@pytest.mark.parametrize("first", ["create object a", "create object a\nset a.b to 5\nset a.b to nothing"])
@pytest.mark.xfail(strict=True, reason=(
    "BUG: `add 1 to a.b` where a.b was never set, or was set to nothing, is refused "
    "with \"add: 'a.b' is not a list\" instead of starting the list"))
def test_add_starts_a_list_under_a_dot(first):
    runtime, error = attempt(f"{first}\nadd 1 to a.b")
    assert error is None
    assert runtime.state["a"]["b"] == [1]


@pytest.mark.parametrize("kind", HELD)
def test_remove_never_changes_another_kind(kind):
    # THE-LANGUAGE: no match changes nothing.
    runtime, _ = attempt(f"{make(kind)}\nremove 999 from n")
    assert_holds(runtime, "n", VALUES[kind][1])


# ---- functions, repeat, for each: a hidden name comes back ------------------

@pytest.mark.parametrize("old", ALL)
def test_a_parameter_hides_any_kind_and_gives_it_back(old):
    runtime, error = attempt(f"{make(old)}\ndefine f with n\nset seen to n\nend\ndo f n=9")
    assert error is None
    assert runtime.state["seen"] == 9
    assert_holds(runtime, "n", VALUES[old][1])


@pytest.mark.parametrize("old", ALL)
def test_a_parameter_keeps_its_kind_and_a_failure_gives_the_old_value_back(old):
    runtime, error = attempt(f'{make(old)}\ndefine f with n\nset n to "z"\nend\ndo f n=9')
    assert error is not None and "n holds a number, so it can't take text" in error
    assert_holds(runtime, "n", VALUES[old][1])


@pytest.mark.parametrize("new", PLAIN)
@pytest.mark.parametrize("old", PLAIN)
def test_a_function_body_cannot_change_a_global_name(old, new):
    runtime, error = attempt(f"{make(old)}\ndefine f\nset n to {VALUES[new][0]}\nend\ndo f")
    check_pair(old, new, runtime, error, 3)


@pytest.mark.parametrize("old", PLAIN)
def test_do_arguments_copied_by_name_keep_their_kind(old):
    runtime, error = attempt(f"{make(old, 'src')}\ndefine f with p\nset got to p\nend\ndo f p=src")
    assert error is None
    assert_holds(runtime, "got", VALUES[old][1])


@pytest.mark.parametrize("call", ["do f p.x=1", "do f"])
@pytest.mark.parametrize("old", PLAIN)
def test_a_dotted_parameter_does_not_destroy_the_name_above_it(old, call):
    output = io.StringIO()
    runtime = Runtime(output=output)
    with pytest.raises(ValueError) as refusal:
        runtime.run(parse_string(
            f'{make(old, "p")}\nset a to "old"\ndefine f with a p.x\nprint "in"\nend\n{call}'))
    assert str(refusal.value).startswith(
        f"do f (line 6): p holds {VALUES[old][2]}, so it can't have a .x.")
    assert_holds(runtime, "p", VALUES[old][1])
    # Refused before any parameter was bound and before the body ran.
    assert_holds(runtime, "a", "old")
    assert output.getvalue() == ""
    # Nothing is left marked as temporary or as still running.
    assert not runtime._temporary_names and not runtime._call_stack


def test_a_dotted_parameter_is_checked_against_an_earlier_parameters_new_value():
    runtime, error = attempt('define f with p p.x\nprint "in"\nend\ndo f p=5 p.x=1')
    assert error is not None and error.startswith(
        "do f (line 4): p holds a number, so it can't have a .x.")
    assert "p" not in runtime.state


def test_a_dotted_parameter_listed_first_still_protects_the_hidden_value():
    runtime, error = attempt('set p to "keep"\ndefine f with p.x p\nprint "in"\nend\ndo f p.x=1')
    assert error is not None and "p holds text" in error
    assert_holds(runtime, "p", "keep")


def test_a_dotted_parameter_on_a_thing_still_works_and_is_given_back():
    runtime, error = attempt(
        "create object p\nset p.x to 7\ndefine f with p.x\nset got to p.x\nend\ndo f p.x=1")
    assert error is None
    assert_holds(runtime, "got", 1)
    assert_holds(runtime, "p", {"x": 7})


def test_a_one_line_rule_calling_a_dotted_parameter_is_refused_with_its_line():
    runtime, error = attempt('set p to "keep"\ndefine f with p.x\nprint "in"\nend\non e do f\nsend e')
    assert error is not None and error.startswith("do f (line 5): p holds text")
    assert_holds(runtime, "p", "keep")


@pytest.mark.parametrize("old", ALL)
@pytest.mark.parametrize("loop", ["repeat 2 as n", "for each n in items"])
def test_a_loop_name_hides_any_kind_and_gives_it_back(loop, old):
    runtime, error = attempt(f'{make(old)}\nset items to [1, "a"]\n{loop}\nprint n\nend')
    assert error is None
    assert_holds(runtime, "n", VALUES[old][1])


@pytest.mark.parametrize("old", ALL)
def test_a_failing_repeat_gives_the_hidden_name_back(old):
    runtime, error = attempt(f'{make(old)}\nrepeat 2 as n\nset n to "a"\nend')
    assert error is not None and "n holds a number, so it can't take text" in error
    assert_holds(runtime, "n", VALUES[old][1])


def test_a_repeat_body_cannot_change_a_names_kind():
    runtime, error = attempt('set total to 0\nrepeat 3\nset total to "a"\nend')
    assert error is not None and error.startswith("set total (line 3)")
    assert_holds(runtime, "total", 0)


def test_for_each_over_mixed_items_cannot_change_a_names_kind():
    runtime, error = attempt('set items to [1, "a"]\nset t to 0\nfor each v in items\nset t to v\nend')
    assert error is not None and "t holds a number, so it can't take text" in error
    assert_holds(runtime, "t", 1)


@pytest.mark.parametrize("kind", ["text", "yesno", "list", "thing", "nothing"])
def test_repeat_refuses_a_count_that_is_not_a_number(kind):
    runtime, error = attempt(f"{make(kind, 'src')}\nset c to 0\nrepeat src\nset c to c + 1\nend")
    assert error is not None and "isn't a number of times" in error
    assert runtime.state["c"] == 0


@pytest.mark.parametrize("kind", ["text", "yesno", "list", "thing", "nothing"])
def test_a_repeat_count_refusal_names_the_line(kind):
    _, error = attempt(f'{make(kind, "src")}\n\n\nrepeat src\nprint "in"\nend')
    assert "line 4" in error


# ---- event rules ------------------------------------------------------------

@pytest.mark.parametrize("new", [k for k in ALL if k != "thing"])
@pytest.mark.parametrize("old", ALL)
def test_a_when_block_obeys_the_rule(old, new):
    runtime, error = attempt(f"{make(old)}\nwhen e\nset n to {VALUES[new][0]}\nend\nsend e")
    check_pair(old, new, runtime, error, 3)


@pytest.mark.parametrize("new", [k for k in ALL if k != "thing"])
@pytest.mark.parametrize("old", ALL)
def test_a_one_line_rule_obeys_the_rule(old, new):
    runtime, error = attempt(f"{make(old)}\non e set n to {VALUES[new][0]}\nsend e")
    if fits(old, new):
        assert error is None
        assert_holds(runtime, "n", VALUES[new][1])
    else:
        assert error is not None and f"n holds {VALUES[old][2]}" in error
        assert_holds(runtime, "n", VALUES[old][1])


def test_a_one_line_rules_refusal_names_the_line():
    _, error = attempt('set n to 5\n\non e set n to "x"\n\nsend e')
    assert "line 3" in error


@pytest.mark.parametrize("old", ALL)
def test_an_event_value_hides_any_kind_and_gives_it_back(old):
    runtime, error = attempt(f"{make(old)}\nwhen e\nset seen to n\nend\nsend e n=9")
    assert error is None
    assert runtime.state["seen"] == 9
    assert_holds(runtime, "n", VALUES[old][1])


@pytest.mark.parametrize("old", ALL)
def test_a_failing_handler_gives_the_hidden_name_back(old):
    runtime, error = attempt(f'{make(old)}\nwhen e\nset n to "z"\nend\nsend e n=9')
    assert error is not None and "n holds a number, so it can't take text" in error
    assert_holds(runtime, "n", VALUES[old][1])


@pytest.mark.parametrize("written,expected", [("5", 5), ("true", True), ('"5"', "5"), ("hi", "hi")])
def test_an_event_value_has_the_kind_it_was_written_as(written, expected):
    runtime, error = attempt(f"when e\nset got to p\nend\nsend e p={written}")
    assert error is None
    assert_holds(runtime, "got", expected)


@pytest.mark.parametrize("old", ALL)
def test_a_listener_condition_never_changes_the_name_it_reads(old):
    runtime, error = attempt(f"{make(old)}\nset hit to 0\nevent e\non e when n is 5 set hit to 1\nsend e")
    assert error is None
    assert runtime.state["hit"] == (1 if old == "number" else 0)
    assert_holds(runtime, "n", VALUES[old][1])


# ---- long and odd inputs ----------------------------------------------------

@pytest.mark.parametrize("written", [
    '"' + " " * 99_000 + '"', '"5"', '"nothing"', '"true"', '"[1]"', '"a"!',
])
def test_long_and_odd_text_is_still_text(written):
    runtime, error = attempt(f"set n to 5\nset n to {written}")
    assert error is not None and "n holds a number, so it can't take text" in error
    assert_holds(runtime, "n", 5)


# ---- compiled JavaScript ----------------------------------------------------

@pytest.mark.parametrize("old", ALL)
def test_compiled_javascript_agrees_on_every_pair(old):
    for new in ALL:
        sources = []
        if new != "thing":
            sources.append(f"{make(old)}\nset n to {VALUES[new][0]}")
        if new in PLAIN:
            sources.append(f"{make(old)}\n{make(new, 'src')}\nset n to src")
        for source in sources:
            runtime, error = attempt(source)
            result = execute(source)
            assert (result["error"] is None) == (error is None), (source, result)
            assert result["state"]["n"] == runtime.state["n"], source
            assert type(result["state"]["n"]) is type(runtime.state["n"]), source


@pytest.mark.parametrize("source", [
    *[f"{make(old)}\n{normalise('change n colour to red')}" for old in [*PLAIN, "thing"]],
    *[f"create object n\n{PROPERTY[old][0]}\n{normalise('change n colour to red')}" for old in ALL],
])
def test_compiled_javascript_agrees_on_change(source):
    runtime, error = attempt(source)
    result = execute(source)
    assert (result["error"] is None) == (error is None), result
    # repr tells true from 1, at any depth.
    assert repr(result["state"]["n"]) == repr(runtime.state["n"]), result


def refused_in_javascript(source, message, name, expected):
    result = execute(source)
    assert result["error"] is not None, result
    assert message in result["error"]["message"], result
    # repr tells true from 1, at any depth.
    assert repr(result["state"][name]) == repr(expected), result


@pytest.mark.parametrize("child", ["n.x", "n.x.y"])
@pytest.mark.parametrize("kind", ["object", "number", "string", "list"])
@pytest.mark.parametrize("old", PLAIN)
def test_compiled_javascript_create_cannot_give_a_value_a_child(old, kind, child):
    refused_in_javascript(
        f"{make(old)}\ncreate {kind} {child}",
        f"line 2: Rosh create {child}: n holds {VALUES[old][2]}, so it can't have a .x.",
        "n", VALUES[old][1])


@pytest.mark.parametrize("kind,new", [("number", "a number"), ("string", "text"),
                                      ("list", "a list"), ("object", "a thing")])
@pytest.mark.parametrize("old", PLAIN)
def test_compiled_javascript_create_cannot_replace_another_kind(old, kind, new):
    if VALUES[old][2] == new:
        return  # the same kind: not this rule
    source = f"{make(old)}\ncreate {kind} n"
    refused_in_javascript(
        source, f"line 2: Rosh create n: n holds {VALUES[old][2]}, so it can't take {new}.",
        "n", VALUES[old][1])
    runtime, error = attempt(source)
    assert error is not None and "(line 2)" in error
    assert_holds(runtime, "n", VALUES[old][1])


@pytest.mark.parametrize("old", PLAIN)
def test_compiled_javascript_sprite_cannot_turn_a_value_into_a_thing(old):
    refused_in_javascript(
        f'{make(old)}\nsprite n "a.png"',
        f"line 2: Rosh sprite n: n holds {VALUES[old][2]}, so it can't have a .sprite.",
        "n", VALUES[old][1])


@pytest.mark.parametrize("old", ["number", "yesno", "list"])
def test_compiled_javascript_sprite_cannot_replace_a_sprite_of_another_kind(old):
    refused_in_javascript(
        f'create object n\nset n.sprite to {VALUES[old][0]}\nsprite n "a.png"',
        f"line 3: Rosh sprite n: n.sprite holds {VALUES[old][2]}, so it can't take text.",
        "n", {"sprite": VALUES[old][1]})


@pytest.mark.parametrize("old", PLAIN)
def test_compiled_javascript_a_dotted_parameter_does_not_destroy_the_name_above_it(old):
    source = f'{make(old, "p")}\nset a to "old"\ndefine f with a p.x\nset a to "in"\nend\ndo f p.x=1'
    refused_in_javascript(
        source, f"line 6: Rosh do f: p holds {VALUES[old][2]}, so it can't have a .x.",
        "p", VALUES[old][1])
    assert execute(source)["state"]["a"] == "old"


def test_compiled_javascript_dotted_parameter_other_orders():
    refused_in_javascript(
        'set p to "keep"\ndefine f with p.x p\nprint "in"\nend\ndo f p.x=1',
        "line 5: Rosh do f: p holds text", "p", "keep")
    result = execute('define f with p p.x\nprint "in"\nend\ndo f p=5 p.x=1')
    assert "line 4: Rosh do f: p holds a number" in result["error"]["message"], result
    # The body never ran: the only output is the refusal itself.
    assert "p" not in result["state"] and "in\n" not in result["output"], result
    refused_in_javascript(
        'set p to "keep"\ndefine f with p.x\nprint "in"\nend\non e do f\nsend e',
        "Rosh do f: p holds text", "p", "keep")


@pytest.mark.parametrize("source,name,expected", [
    ('sprite n "a.png"', "n", {"sprite": "a.png"}),
    ('create object n\nsprite n "b.png"\nsprite n "a.png"', "n", {"sprite": "a.png"}),
    ('set n to nothing\nsprite n "a.png"', "n", {"sprite": "a.png"}),
    ("set n to nothing\ncreate number n.x", "n", {"x": 0}),
    ("create object n\ncreate number n.x", "n", {"x": 0}),
    ("set n to nothing\ncreate list n", "n", []),
    ("create object p\nset p.x to 7\ndefine f with p.x\nset got to p.x\nend\ndo f p.x=1",
     "p", {"x": 7}),
])
def test_compiled_javascript_still_allows_what_replaces_nothing(source, name, expected):
    result = execute(source)
    assert result["error"] is None, result
    assert result["state"][name] == expected, result


# ---- long and odd names and values against the new refusals ------------------

@pytest.mark.parametrize("line", [
    'sprite n "' + " " * 99_000 + '"',
    'sprite n "a\\"!, b."',
    "create number n." + "x" * 64,  # 64 is the longest a name can be
    "create number n" + ".x" * 2_000,
], ids=["spaces", "quotes", "long-name", "many-dots"])
def test_long_and_odd_lines_are_refused_quickly_and_change_nothing(line):
    began = time.monotonic()
    runtime, error = attempt(f"set n to 5\n{line}")
    assert time.monotonic() - began < 5
    assert error is not None and "(line 2): n holds a number" in error
    assert_holds(runtime, "n", 5)
