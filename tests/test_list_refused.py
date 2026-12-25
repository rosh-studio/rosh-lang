"""`if role == "admin" or "manager"` compared role with the whole text and never matched."""
import pytest

from rosh_lang.core.parser import ParseError, parse_string


@pytest.mark.parametrize("condition", [
    'role == "admin" or "manager"', "role is admin, manager",
    "role is one of admin manager", "role == any of admin manager", "role != either a b",
])
def test_a_list_is_refused(condition):
    with pytest.raises(ParseError, match="not a list"):
        parse_string(f'if {condition}\nsay "x"\nend')


@pytest.mark.parametrize("condition", [
    'role == "admin"', 'note == "a, b"', "cost == 1,000", "who is Anyone",
    "note is oneof",
])
def test_single_values_still_parse(condition):
    parse_string(f'if {condition}\nsay "x"\nend')
