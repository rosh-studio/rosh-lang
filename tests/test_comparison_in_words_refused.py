"""`if cost is more than 50` compared cost with the text "more than 50" and never fired."""
import pytest

from rosh_lang.core.parser import ParseError, parse_string


@pytest.mark.parametrize("condition, advice", [
    ("cost is more than 50", "cost > 50"),
    ("cost is less than limit", "cost < limit"),
    ("cost equals fewer than 3", "cost < 3"),
    ("cost is greater  than 50", "cost > 50"),
    ("cost is over 50", "cost > 50"),
    ("cost is under £50", "cost < £50"),
    ("cost is at least 50", "cost >= 50"),
    ("cost is at most 50", "cost <= 50"),
    ("cost is no more than 50", "cost <= 50"),
    ("cost == above -1", "cost > -1"),
    ("cost is not more than 50", "one of"),
    ("cost is between 10 and 20", "test each end"),
])
def test_if_refuses_a_comparison_in_words(condition, advice):
    with pytest.raises(ParseError, match="compare in words") as error:
        parse_string(f'if {condition}\nsay "x"\nend')
    assert advice in str(error.value)


@pytest.mark.parametrize("condition", [
    "cost is more than 50", "cost is over 50", "cost is at most 50",
    "cost is more than limit", "cost is between 10 and 20",
])
def test_a_one_line_rule_refuses_it_too(condition):
    with pytest.raises(ParseError, match="compare in words"):
        parse_string(f'on ping when {condition} say "x"')


@pytest.mark.parametrize("source", [
    'if state is over\nsay "x"\nend',
    'if state is under review\nsay "x"\nend',
    'if note is "more than 50"\nsay "x"\nend',
    'on ping when state is over say "x"',
    'on ping when note == "over 50" say "x"',
])
def test_text_is_still_text(source):
    parse_string(source)
