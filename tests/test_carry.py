"""P-059's host boundary: a plain interpreter has no visitor pocket."""
import io
import pytest
from rosh_lang.parser import parse_string, ParseError
from rosh_lang.runtime import Runtime


def test_carry_without_a_shared_room_explains_the_missing_caller():
    output = io.StringIO()
    runtime = Runtime(output=output)
    runtime.run(parse_string('''when click_key
  carry key
  if carrying key
    print "carried"
  end
end
send click_key
'''))
    assert "no one to carry for" in output.getvalue()
    assert "carried" not in output.getvalue()


@pytest.mark.parametrize("code", ["carry", "carry two things", "if carrying\nend", "if carrying key extra\nend", "if not carrying key extra\nend", "if not carrying\nend"])
def test_invalid_carry_forms_are_refused(code):
    with pytest.raises(ParseError):
        parse_string(code)


@pytest.mark.parametrize(('value', 'condition'), [
    ('true', 'carrying == true'), ('true', 'carrying is true'),
    ('true', 'carrying equals true'), ('true', 'carrying is not false'),
    ('true', 'carrying != false'), ('1', 'carrying > 0'),
    ('1', 'carrying >= 1'), ('1', 'carrying < 2'), ('1', 'carrying <= 1'),
])
def test_carrying_remains_an_ordinary_variable(value, condition):
    output = io.StringIO()
    runtime = Runtime(output=output)
    runtime.run(parse_string(f'set carrying to {value}\nif {condition}\n  print "yes"\nend'))
    assert output.getvalue().strip() == 'yes'


def test_positive_and_negative_carry_conditions_use_the_caller():
    output = io.StringIO()
    runtime = Runtime(output=output)
    runtime.carry_context = lambda action, name: name == 'key'
    runtime.run(parse_string('''when test
  if carrying key
    print "key"
  end
  if not carrying oil_can
    print "no oil"
  end
end
send test
'''))
    assert output.getvalue().splitlines() == ['key', 'no oil']


def test_carrying_takes_a_kind_with_hyphens_or_quotes():
    # A `fits` kind can be a UUID or keepers-light-iron (Codex final review, 20 Nov).
    from rosh_lang.parser import parse_string
    for line in ('if carrying keepers-light-iron', 'if not carrying "7f3c-11aa"', "if carrying 'a-b'"):
        parse_string(line + "\n  print 1\nend\n")
