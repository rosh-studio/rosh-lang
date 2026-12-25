"""A keyword the parser accepts must be in the syntax guide.

The keywords are read from the parser's own dispatch table, so adding a
statement without documenting it fails here. `carry` and `forget` were found
this way (6 Dec 2026): parsed and tested, but in no doc.

The guide (rosh-portal/docs/reference/syntax.md) needs each keyword twice:
as a row of the Syntax Forms table, and in the Reserved Words list. The
definition itself, conformance/THE-LANGUAGE.md, is not checked: it changes
only by the maintainer's decision.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PARSER = ROOT / "src" / "rosh_lang" / "core" / "parser.py"
GUIDE = ROOT.parent / "rosh-portal" / "docs" / "reference" / "syntax.md"
if not GUIDE.exists():
    pytest.skip("the guide lives with rosh.cloud, not in this repo", allow_module_level=True)


def parser_keywords() -> list[str]:
    """Keys of the `dispatch` dict inside `_parse_line`."""
    tree = ast.parse(PARSER.read_text(encoding="utf-8"))
    for fn in ast.walk(tree):
        if isinstance(fn, ast.FunctionDef) and fn.name == "_parse_line":
            for node in ast.walk(fn):
                if (isinstance(node, ast.Assign)
                        and any(isinstance(t, ast.Name) and t.id == "dispatch" for t in node.targets)
                        and isinstance(node.value, ast.Dict)):
                    return [k.value for k in node.value.keys]
    raise AssertionError("no `dispatch` dict in _parse_line: update this test")


def guide_table_keywords(text: str) -> set[str]:
    """First word of each backticked keyword in the Syntax Forms table."""
    section = text.split("## Syntax Forms", 1)[1].split("\n---", 1)[0]
    return {m.group(1) for m in re.finditer(r"^\| `(\w+)(?: \w+)?` \|", section, re.M)}


def guide_reserved_words(text: str) -> set[str]:
    section = text.split("## Reserved Words", 1)[1]
    block = re.search(r"```\n(.*?)```", section, re.S)
    assert block, "Reserved Words has no code block"
    return set(block.group(1).split())


KEYWORDS = parser_keywords()
GUIDE_TEXT = GUIDE.read_text(encoding="utf-8")


def test_the_parser_keyword_list_was_found():
    assert len(KEYWORDS) > 25 and "print" in KEYWORDS


@pytest.mark.parametrize("keyword", KEYWORDS)
def test_keyword_has_a_row_in_the_syntax_forms_table(keyword):
    assert keyword in guide_table_keywords(GUIDE_TEXT), (
        f"`{keyword}` is a Rosh keyword with no row in {GUIDE.name}'s Syntax Forms table")


@pytest.mark.parametrize("keyword", KEYWORDS)
def test_keyword_is_in_the_reserved_words(keyword):
    assert keyword in guide_reserved_words(GUIDE_TEXT), (
        f"`{keyword}` is a Rosh keyword missing from {GUIDE.name}'s Reserved Words")
