"""`when big bang ... end` waited for `big`, so `send big_bang` did nothing.
A two-word event name is joined with `_`, as `event` and one-line rules do."""

from rosh_lang.core.parser import parse_string
from rosh_lang.core.runtime import Runtime


def _when(text):
    return parse_string(text).statements[0]


def test_two_word_event_is_joined():
    stmt = _when("when big bang\n  set hits to 1\nend\n")
    assert (stmt.event, stmt.args) == ("big_bang", [])


def test_events_that_take_words_keep_them():
    assert _when("when click door\nend\n").args == ["door"]
    assert _when("when collision ball wall\nend\n").args == ["ball", "wall"]
    assert _when("when keydown ArrowRight\nend\n").args == ["ArrowRight"]


def test_send_reaches_the_joined_event():
    rt = Runtime()
    rt.run(parse_string("event big_bang\nwhen big bang\n  set hits to 1\nend\nsend big_bang\n"))
    assert rt.state.get("hits") == 1
