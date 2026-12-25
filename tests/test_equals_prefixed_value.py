"""`k is =5` compared k with the text =5: never fired, or always did (BUGS, 1 Dec)."""

import pytest

from rosh_lang.core.parser import ParseError, parse_string


@pytest.mark.parametrize("cond", ["k is =5", "k is not =5", "k == =5", "k equals =5"])
def test_one_line_rule_refuses(cond):
    with pytest.raises(ParseError, match="doesn't know"):
        parse_string(f"set k to 5\non ping when {cond} set hit to 1\n")


@pytest.mark.parametrize("cond", ["k == =5", "k != =5"])
def test_if_refuses(cond):
    with pytest.raises(ParseError, match="doesn't know"):
        parse_string(f"set k to 5\nif {cond}\n  set hit to 1\nend\n")


def test_quoted_text_starting_with_equals_still_works():
    parse_string('set k to "=5"\non ping when k == "=5" set hit to 1\nif k == "=5"\n  set hit to 1\nend\n')
