"""`"a b" == t` split the quoted text at its space and never fired (30 Nov)."""

from rosh_lang.core.parser import parse_string
from rosh_lang.core.runtime import Runtime


def _r(src):
    rt = Runtime()
    rt.run(parse_string(src))
    return rt.state.get("r")


def test_if_with_spaced_quoted_text_on_the_left():
    assert _r('set t to "a b"\nif "a b" == t\n  set r to 1\nend\n') == 1
    assert _r('set t to "x"\nif "a b" == t\n  set r to 1\nend\n') is None


def test_one_line_rule_with_spaced_quoted_text_on_the_left():
    assert _r('set t to "a b"\nevent go\non go when "a b" == t set r to 2\nsend go\n') == 2
