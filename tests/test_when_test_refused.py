"""`when a > 0` was read as an event called `a` and never fired."""
import pytest

from rosh_lang.core.parser import ParseError, parse_string


@pytest.mark.parametrize("head", [
    "when cost > 50", "when cost >= 50", "when cost < 5", "when cost == 3",
    "when cost != 3", "when cost is 3", "when cost>50",
])
def test_a_block_when_with_a_test_is_refused(head):
    with pytest.raises(ParseError, match="can't test a value"):
        parse_string(f'event cost\n{head}\nsay "x"\nend')


@pytest.mark.parametrize("source", [
    'event ping\nwhen ping\nsay "x"\nend',
    'event big_bang\nwhen big bang\nsay "x"\nend',
    'when click door\nsay "x"\nend',
    'event ping\nwhen ping then\nsay "x"\nend',
])
def test_plain_events_still_parse(source):
    parse_string(source)
