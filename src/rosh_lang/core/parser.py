"""Line-oriented parser for Rosh programmes.

Reads .rosh files and produces a Programme (list of Statements).
All 16 keywords per BUILDING-ROSH.md Section 3.

The parser ONLY produces data — no logic, no execution, no side effects.
"""

from __future__ import annotations

import re
import shlex
from pathlib import Path

from rosh_lang.core.model import unquote
from rosh_lang.core.model import (
    AddStatement,
    AfterStatement,
    AnimateStatement,
    BackgroundStatement,
    BlankStatement,
    CommentStatement,
    ConnectStatement,
    CreateStatement,
    DefineStatement,
    DestroyStatement,
    ForgetStatement,
    DoStatement,
    ElseStatement,
    EndStatement,
    EventStatement,
    ExtensionCommandStatement,
    ForEachStatement,
    GetStatement,
    GoStatement,
    IfStatement,
    LookStatement,
    OnStatement,
    PlayStatement,
    PrintStatement,
    Programme,
    RemoveStatement,
    RepeatStatement,
    SayStatement,
    CarryStatement,
    SendStatement,
    SetStatement,
    SoundStatement,
    SpriteStatement,
    Statement,
    UseStatement,
    WhenStatement,
)


class ParseError(Exception):
    """Raised when a programme line cannot be parsed."""

    def __init__(self, message: str, line: int = 0, source: str = "") -> None:
        loc = f"{source}:{line}" if source else f"line {line}"
        super().__init__(f"{loc}: {message}")
        self.line = line
        self.source = source


_INTO_DEST_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]*$")


def _split_into(rest: str, *, line: int, source: str) -> tuple[str, str]:
    """Split a trailing `into name` clause from a result-producing statement."""
    tokens = rest.split()
    if not tokens:
        return rest.strip(), ""

    into_positions = [i for i, tok in enumerate(tokens) if tok.lower() == "into"]
    if not into_positions:
        return rest.strip(), ""

    idx = into_positions[-1]
    target = " ".join(tokens[:idx]).strip()
    dest_tokens = tokens[idx + 1:]
    if not dest_tokens:
        raise ParseError("into requires a destination name", line=line, source=source)
    if len(dest_tokens) != 1:
        raise ParseError("into destination must be a single name", line=line, source=source)
    dest = dest_tokens[0]
    if not _INTO_DEST_RE.match(dest):
        raise ParseError("into destination must be a plain name", line=line, source=source)
    return target, dest


def parse_file(path: Path | str, *, allow_extensions: bool = False) -> Programme:
    """Parse a .rosh file into a Programme."""
    path = Path(path)
    text = path.read_text(encoding="utf-8")
    return parse_string(
        text,
        source=str(path),
        allow_extensions=allow_extensions,
        strict_blocks=True,
    )


def parse_string(
    text: str,
    source: str = "<string>",
    *,
    allow_extensions: bool = False,
    strict_blocks: bool = True,
    normalise: bool = True,
) -> Programme:
    """Parse a string of Rosh code into a Programme.

    `normalise=False` parses each line as written. The plain-English
    normaliser is for people; on canonical data it changes values (a string
    holding `" #` lost its end, `colour` became `color`: Task 19, 1 Nov).
    """
    from rosh_lang.core.normalise import normalise as _normalise
    # Normalise each line; a single line may expand to multiple canonical lines
    expanded_lines: list[tuple[int, str]] = []
    for i, raw_line in enumerate(text.splitlines(), start=1):
        result = _normalise(raw_line) if normalise else raw_line
        parts = result.splitlines()
        if parts:
            for expanded in parts:
                expanded_lines.append((i, expanded))
        else:
            expanded_lines.append((i, raw_line))

    statements: list[Statement] = []
    for i, raw_line in expanded_lines:
        stripped = raw_line.strip()
        # "else if ..." → ElseStatement + IfStatement (same line number)
        # Any space between them, a tab too (a tab made it a plain `else`, 30 Nov).
        if re.match(r"else\s+if\s", stripped, flags=re.IGNORECASE):
            statements.append(ElseStatement(line=i))
            if_part = stripped[4:].strip()
            statements.append(_parse_line(if_part, line=i, source=source, allow_extensions=allow_extensions))
        else:
            stmt = _parse_line(raw_line, line=i, source=source, allow_extensions=allow_extensions)
            statements.append(stmt)
    # Collect structured blocks in one recursive pass so different block types
    # can nest without an order-dependent post-pass losing their bodies.
    statements = _collect_structured_blocks(statements, source=source)
    # An `else` or `end` belonging to nothing, or a `when` never closed, used to
    # be accepted, and the lines after it just ran. strict_blocks=False is for
    # looking at a fragment of a block, never for running one.
    if strict_blocks:
        _validate_when_blocks(statements, source=source)
    return Programme(statements=statements, source=source, source_text=text)


_STRUCTURED_BLOCK_TYPES = (IfStatement, DefineStatement, RepeatStatement, ForEachStatement)


def _collect_structured_blocks(
    stmts: list[Statement], source: str = ""
) -> list[Statement]:
    """Collect if/define/repeat/for-each blocks, preserving top-level when/end."""
    result: list[Statement] = []
    i = 0
    while i < len(stmts):
        stmt = stmts[i]
        if isinstance(stmt, _STRUCTURED_BLOCK_TYPES):
            collected, i = _collect_structured_statement(stmts, i, source)
            result.append(collected)
        else:
            result.append(stmt)
            i += 1
    return result


def _validate_when_blocks(stmts: list[Statement], source: str) -> None:
    """Validate the flat when/end markers retained for event registration."""
    open_when: WhenStatement | None = None
    for stmt in stmts:
        if isinstance(stmt, WhenStatement):
            if open_when is not None:
                raise ParseError(
                    "when blocks cannot be nested",
                    line=stmt.line,
                    source=source,
                )
            open_when = stmt
        elif isinstance(stmt, EndStatement):
            if open_when is None:
                raise ParseError("end has no matching block", line=stmt.line, source=source)
            open_when = None
        elif isinstance(stmt, ElseStatement):
            raise ParseError("else has no matching if", line=stmt.line, source=source)

    if open_when is not None:
        raise ParseError(
            "when block has no matching end",
            line=open_when.line,
            source=source,
        )


def _collect_structured_statement(
    stmts: list[Statement], start: int, source: str
) -> tuple[Statement, int]:
    stmt = stmts[start]
    if isinstance(stmt, IfStatement):
        return _collect_structured_if(stmts, start, source)

    body, i, terminator = _collect_structured_body(stmts, start + 1, source)
    if terminator != "end":
        kind = type(stmt).__name__.removesuffix("Statement").lower()
        raise ParseError(f"{kind} block has no matching end", line=stmt.line, source=source)

    if isinstance(stmt, DefineStatement):
        return DefineStatement(
            name=stmt.name, params=stmt.params, body=body, line=stmt.line
        ), i
    if isinstance(stmt, RepeatStatement):
        return RepeatStatement(
            count=stmt.count, var=stmt.var, body=body, line=stmt.line
        ), i
    assert isinstance(stmt, ForEachStatement)
    return ForEachStatement(
        var=stmt.var, target=stmt.target, body=body, line=stmt.line
    ), i


def _collect_structured_if(
    stmts: list[Statement], start: int, source: str
) -> tuple[IfStatement, int]:
    stmt = stmts[start]
    assert isinstance(stmt, IfStatement)
    then_body, i, terminator = _collect_structured_body(stmts, start + 1, source)
    else_body: list[Statement] = []

    if terminator == "else":
        if i < len(stmts) and isinstance(stmts[i], IfStatement) and stmts[i].line == stmts[i - 1].line:
            nested, i = _collect_structured_if(stmts, i, source)
            else_body = [nested]
            return IfStatement(
                condition=stmt.condition,
                then_body=then_body,
                else_body=else_body,
                line=stmt.line,
            ), i
        else_body, i, terminator = _collect_structured_body(stmts, i, source)

    if terminator != "end":
        raise ParseError("if block has no matching end", line=stmt.line, source=source)
    return IfStatement(
        condition=stmt.condition,
        then_body=then_body,
        else_body=else_body,
        line=stmt.line,
    ), i


def _parse_else(stripped: str, line: int, source: str) -> ElseStatement:
    # `else` takes nothing after it; anything else there was dropped without a word.
    if stripped.split(None, 1)[1:]:
        raise ParseError(
            "else stands on its own line; put what it does on the next line",
            line=line, source=source,
        )
    return ElseStatement(line=line)


def _collect_structured_body(
    stmts: list[Statement], start: int, source: str
) -> tuple[list[Statement], int, str]:
    body: list[Statement] = []
    i = start
    while i < len(stmts):
        stmt = stmts[i]
        if isinstance(stmt, EndStatement):
            return body, i + 1, "end"
        if isinstance(stmt, ElseStatement):
            return body, i + 1, "else"
        # Its `end` closed the outer block, and its body ran at once with no
        # event sent (1 Dec).
        if isinstance(stmt, WhenStatement):
            raise ParseError(
                f"when {stmt.event} goes on its own, not inside if, repeat, for each or define; "
                "put it before or after that block",
                line=stmt.line, source=source,
            )
        if isinstance(stmt, _STRUCTURED_BLOCK_TYPES):
            collected, i = _collect_structured_statement(stmts, i, source)
            body.append(collected)
        else:
            body.append(stmt)
            i += 1
    return body, i, ""


def _parse_line(raw: str, line: int, source: str, *, allow_extensions: bool = False) -> Statement:
    """Parse a single line of Rosh code."""
    stripped = raw.strip()

    if not stripped:
        return BlankStatement(line=line)

    if stripped.startswith("#"):
        return CommentStatement(text=stripped[1:].strip(), line=line)

    # `# note` after code is a comment in canonical Rosh too, not part of a
    # name (`create object chair  # note` made `chair_#_note`).
    from rosh_lang.core.normalise import _strip_inline_comment
    stripped = _strip_inline_comment(stripped)

    keyword = stripped.split()[0].lower()

    dispatch = {
        "print": _parse_print,
        "create": _parse_create,
        "set": _parse_set,
        "when": _parse_when,
        "end": lambda _s, _l, _src: EndStatement(line=_l),
        "if": _parse_if,
        "else": _parse_else,
        "get": _parse_get,
        "say": _parse_say,
        "carry": _parse_carry,
        "send": _parse_send,
        "event": _parse_event,
        "on": _parse_on,
        "go": _parse_go,
        "look": _parse_look,
        "connect": _parse_connect,
        "destroy": _parse_destroy,
        "forget": _parse_forget,
        "sprite": _parse_sprite,
        "sound": _parse_sound,
        "play": _parse_play,
        "animate": _parse_animate,
        "use": _parse_use,
        "after": _parse_after,
        "background": _parse_background,
        "define": _parse_define,
        "do": _parse_do,
        "repeat": _parse_repeat,
        "add": _parse_add,
        "remove": _parse_remove,
        "for": _parse_for,
        "action": _parse_action,
        "block": _parse_block,
    }

    handler = dispatch.get(keyword)
    if handler is None:
        if allow_extensions:
            rest = stripped[len(keyword):].strip()
            return ExtensionCommandStatement(verb=keyword, args=rest, line=line)
        raise ParseError(f"Unknown keyword: '{keyword}'", line=line, source=source)
    return handler(stripped, line, source)


# ── Keyword parsers ────────────────────────────────────────────


def _parse_print(line_text: str, line: int, source: str) -> PrintStatement:
    rest = line_text[len("print"):].strip()
    if not rest:
        return PrintStatement(text="", line=line)
    if rest[0] in ('"', "'"):
        # A missing closing quote used to fall through to the bare-text
        # branch below, silently printing the stray leading quote
        # character instead of flagging the mistake — found by a blind
        # playtest: `print "hello world` (no closing quote) printed
        # `"hello world` with exit 0, no error.
        quote = rest[0]
        if len(rest) < 2 or rest[-1] != quote:
            raise ParseError(
                f"unterminated string literal in print — missing closing {quote}",
                line=line, source=source,
            )
        text = unquote(rest[1:-1]) if quote == '"' else rest[1:-1]
    else:
        return PrintStatement(text=rest, line=line, bare=True)
    return PrintStatement(text=text, line=line)


def _consume_multiword_name(tokens: list[str], start: int, stop_words: set[str]) -> tuple[str, int]:
    """Greedily consume tokens starting at `start` as a single identifier,
    stopping at a case-insensitive match in `stop_words` or the end of the
    line. Joins multiple words with underscores, so a natural phrase like
    "open door" reads as the identifier "open_door" without requiring quotes
    or a single word from the author.

    Returns (name, next_index). name is "" if nothing was consumed.
    """
    words: list[str] = []
    i = start
    while i < len(tokens) and tokens[i].lower() not in stop_words:
        words.append(tokens[i])
        i += 1
    return "_".join(words), i


def _parse_create(line_text: str, line: int, source: str) -> CreateStatement:
    tokens = line_text.split()
    if len(tokens) < 3:
        raise ParseError(
            "create requires at least: create <kind> <name>",
            line=line, source=source,
        )
    idx = 1
    count = 1
    if tokens[idx].isdigit():
        count = int(tokens[idx])
        idx += 1
    kind = tokens[idx].lower()
    idx += 1
    if kind == "objects":
        kind = "object"
    if idx < len(tokens) and tokens[idx].lower() == "as":
        idx += 1
        if idx >= len(tokens):
            raise ParseError("Expected name after 'as'", line=line, source=source)
        name, idx = _consume_multiword_name(tokens, idx, {"from", "as"})
        if not name:
            raise ParseError("Expected name after 'as'", line=line, source=source)
    else:
        if idx >= len(tokens):
            raise ParseError("create requires a name", line=line, source=source)
        name, idx = _consume_multiword_name(tokens, idx, {"from", "as"})
        if not name:
            raise ParseError("create requires a name", line=line, source=source)
    _check_name(name, line, source)
    parent = ""
    if idx < len(tokens) and tokens[idx].lower() == "from":
        idx += 1
        if idx >= len(tokens):
            raise ParseError("Expected parent name after 'from'", line=line, source=source)
        parent, idx = _consume_multiword_name(tokens, idx, set())
    return CreateStatement(kind=kind, name=name, parent=parent, count=count, line=line)


# What a name may be (8 Nov 2026): the rule a live room already used for raw
# messages, now the language's, for each part of a dotted path (b.child). `create object dragon?` made a thing nobody
# could name again.
_NAME_RE = re.compile(r"\A[A-Za-z_][\w-]{0,63}\Z")


def _check_name(name: str, line: int, source: str) -> None:
    """Refuse a bad name where it is made (THE-LANGUAGE Decided 5), not only in create."""
    if not all(_NAME_RE.match(part) for part in name.split(".")):
        raise ParseError(
            f"{name!r} can't be a name: a name is a letter or _, then letters, digits, _ or - "
            "(up to 64), so it can be said again later; a dot joins names, as in b.child",
            line=line, source=source,
        )


def _parse_set(line_text: str, line: int, source: str) -> SetStatement:
    rest = line_text[len("set"):].strip()
    if not rest:
        raise ParseError("set requires target and value", line=line, source=source)
    # `set m.y to` once set m.y to the word "to", through the older `set a b`
    # form below. Nothing after `to` is a missing value, never a value.
    if rest.split()[-1].lower() == "to":
        target_name = " ".join(rest.split()[:-1])
        raise ParseError(
            f"set {target_name} to what? There is nothing after 'to'",
            line=line, source=source,
        )
    if " to " in rest:
        parts = rest.split(" to ", 1)
        target_str = parts[0].strip()
        value_str = parts[1].strip()
    else:
        tokens = rest.split()
        if len(tokens) < 2:
            raise ParseError("set requires target and value", line=line, source=source)
        value_str = tokens[-1]
        target_str = " ".join(tokens[:-1])
    spaced = False
    if "." not in target_str and " " in target_str:
        target = ".".join(target_str.split())
        spaced = True
    elif "." in target_str and " " in target_str:
        # "ancient oak door.material" -> "ancient_oak_door.material" — the
        # object name may be a multi-word phrase (see _consume_multiword_name
        # in _parse_create); only the property after the last dot is a
        # single word by convention.
        name_part, _, prop_part = target_str.rpartition(".")
        if len(prop_part.split()) > 1:
            # `set beetle.x too 0` read as a property called "x too": no
            # error, and the beetle silently lost its position. A property
            # is one word, so words after it are a mistyped `to`.
            first, *extra = prop_part.split()
            name = "_".join(name_part.split())
            raise ParseError(
                f"'{prop_part}' is not a property name (a property is one word). "
                f"Did you mean: set {name}.{first} to {value_str}",
                line=line, source=source,
            )
        target = f"{'_'.join(name_part.split())}.{prop_part}"
    else:
        target = target_str
    _check_name(target, line, source)
    return SetStatement(target=target, value=value_str, line=line, spaced=spaced)


# ── action / block action (P-066, ROGER-DECIDES 72a, 6 Dec 2026) ──
#
#   action knock on cabinet as "Knock"   -> set cabinet.custom_knock to "Knock"
#   action knock as "Knock"              -> set room.custom_knock to "Knock"
#   action open on cabinet as "Try it"   -> set cabinet.action_open to "Try it"
#   block action knock on wall           -> set wall.custom_knock to ""
#   block action take                    -> set room.action_take to ""
#
# Each is the `set` line it stands for, so the facts (and the JSON) are the same.

_ACTION_LINE_RE = re.compile(
    r"(?P<verb>\S+)(?:\s+on\s+(?P<thing>.+?))?(?:\s+as\s+(?P<label>.*))?", re.I | re.S)


def _one_slip(a: str, b: str) -> bool:
    """One letter added, dropped, changed, or two side by side swapped."""
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        diff = [i for i in range(len(a)) if a[i] != b[i]]
        return len(diff) == 1 or (len(diff) == 2 and diff[1] == diff[0] + 1
                                  and a[diff[0]] == b[diff[1]] and a[diff[1]] == b[diff[0]])
    short, long_ = sorted((a, b), key=len)
    return any(long_[:i] + long_[i + 1:] == short for i in range(len(long_)))


def _action_fact(verb: str, keyword: str, line: int, source: str) -> str:
    """The fact a verb names, `action_<standard play action>` or `custom_<own>`,
    or a ParseError saying why it can't be one."""
    from rosh_lang.core.actions import SPEC
    actions = SPEC["actions"]
    if verb in actions:
        if actions[verb].get("group", "play") == "build":
            raise ParseError(
                f"'{verb}' is a build action, which a room can't turn on or off one at a time. "
                "To turn all of them off: set room.build_actions to false",
                line=line, source=source)
        return f"action_{verb}"
    near = [name for name in actions if len(name) >= 4 and _one_slip(verb, name)]
    if near:
        raise ParseError(f"'{verb}' isn't an action. Did you mean '{near[0]}'?", line=line, source=source)
    if verb in SPEC["reserved"]:
        raise ParseError(
            f"'{verb}' is a Rosh word, so it can't name an action: '{verb} cabinet' would run as Rosh. "
            "Choose another word",
            line=line, source=source)
    if not re.fullmatch(SPEC["custom_name_pattern"], verb):
        raise ParseError(
            f"'{verb}' can't name an action: use one lowercase word, letters and _ only, up to 24 "
            f"(like: {keyword} knock)",
            line=line, source=source)
    return f"custom_{verb}"


def _action_target(thing: str | None, fact: str) -> str:
    owner = "_".join(thing.split()) if thing else "room"
    return f"{owner}.{fact}"


def _parse_action(line_text: str, line: int, source: str) -> SetStatement:
    rest = line_text[len("action"):].strip()
    parts = _ACTION_LINE_RE.fullmatch(rest) if rest else None
    if not parts:
        raise ParseError('action what? Write: action knock on cabinet as "Knock"', line=line, source=source)
    verb = parts["verb"].lower()
    thing = parts["thing"]
    where = f" on {thing}" if thing else ""
    fact = _action_fact(verb, "action", line, source)
    label = parts["label"]
    if label is None:
        raise ParseError(
            f"action {verb}{where} as what? Give its button's label: action {verb}{where} as \"{verb.capitalize()}\"",
            line=line, source=source)
    label = label.strip()
    if len(label) >= 2 and label[0] == label[-1] and label[0] in "\"'":
        text = label[1:-1]
    else:
        text = label
        label = f'"{label}"'
    if not text.strip():
        raise ParseError(
            f"An empty label turns the action off. Write that as: block action {verb}{where}",
            line=line, source=source)
    if '"' in label[1:-1] and label[0] == '"':
        raise ParseError("A label can't hold a double quote; use single quotes around it", line=line, source=source)
    return SetStatement(target=_action_target(thing, fact), value=label, line=line)


def _parse_block(line_text: str, line: int, source: str) -> SetStatement:
    rest = line_text[len("block"):].strip()
    words = rest.split(None, 1)
    if not words or words[0].lower() != "action" or len(words) < 2:
        raise ParseError("block what? Write: block action knock on wall, or block action take",
                         line=line, source=source)
    parts = _ACTION_LINE_RE.fullmatch(words[1].strip())
    if not parts:
        raise ParseError("block action what? Write: block action knock on wall", line=line, source=source)
    verb = parts["verb"].lower()
    if parts["label"] is not None:
        raise ParseError(f"block action {verb} takes no label: it turns the action off",
                         line=line, source=source)
    fact = _action_fact(verb, "block action", line, source)
    return SetStatement(target=_action_target(parts["thing"], fact), value='""', line=line)


def _parse_when(line_text: str, line: int, source: str) -> WhenStatement:
    rest = line_text[len("when"):].strip()
    if rest.lower().endswith(" then"):
        rest = rest[:-5].strip()
    elif rest.lower() == "then":
        rest = ""
    if not rest:
        raise ParseError("when requires an event name", line=line, source=source)
    try:
        tokens = shlex.split(rest)
    except ValueError:
        tokens = rest.split()
    event = tokens[0]
    args = tokens[1:]
    # `when a > 0` registered an event called `a` and never fired. A block
    # `when` names an event; a test belongs in `if` inside it.
    if event.lower() not in _WHEN_EVENTS_WITH_ARGS and _WHEN_TEST_RE.search(
            re.sub(r"\"[^\"]*\"|'[^']*'", "", rest)):
        raise ParseError(
            "when names an event, it can't test a value; use 'when <event>' and put "
            "'if <name> > <value>' inside it",
            line=line, source=source)
    # `when big bang` registered `big` and never fired for `send big_bang`:
    # only these events take words after them. Elsewhere a two-word name is
    # joined with `_`, as in `event` and a one-line rule (Roger, 1 Dec).
    if (args and event.lower() not in _WHEN_EVENTS_WITH_ARGS
            and all(re.fullmatch(r"[A-Za-z_]\w*", t) for t in args)):
        event = "_".join(tokens)
        args = []
    return WhenStatement(event=event, args=args, line=line)


_WHEN_TEST_RE = re.compile(r"[<>]|[=!]=|\s(?:is|equals)\s")
_WHEN_EVENTS_WITH_ARGS = {"click", "collision", "keydown", "keyup", "key"}


def _parse_get(line_text: str, line: int, source: str) -> GetStatement:
    rest = line_text[len("get"):].strip()
    if not rest:
        raise ParseError("get requires a target", line=line, source=source)
    target, into = _split_into(rest, line=line, source=source)
    if not target:
        raise ParseError("get requires a target", line=line, source=source)
    return GetStatement(target=target, into=into, line=line)


def _parse_carry(line_text: str, line: int, source: str) -> CarryStatement:
    name = line_text[len("carry"):].strip()
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
        raise ParseError("carry requires one thing's name", line=line, source=source)
    return CarryStatement(name=name, line=line)


def _parse_say(line_text: str, line: int, source: str) -> SayStatement:
    rest = line_text[len("say"):].strip()
    if rest.startswith('"') and rest.endswith('"'):
        text = unquote(rest[1:-1])
    elif rest.startswith("'") and rest.endswith("'"):
        text = rest[1:-1]
    else:
        text = rest
    if not text:
        raise ParseError("say requires text", line=line, source=source)
    return SayStatement(text=text, line=line)


def _parse_send(line_text: str, line: int, source: str) -> SendStatement:
    rest = line_text[len("send"):].strip()
    if not rest:
        raise ParseError("send requires an event name", line=line, source=source)
    tokens = rest.split()
    event = tokens[0]
    payload: dict[str, str] = {}
    for tok in tokens[1:]:
        if "=" not in tok:
            # `send scored 8` used to drop the 8 without a word.
            raise ParseError(
                f"send can't tell what '{tok}' is; name it, like: send {event} value={tok}",
                line=line, source=source,
            )
        k, v = tok.split("=", 1)
        payload[k] = v
    return SendStatement(event=event, payload=payload, line=line)


def _parse_event(line_text: str, line: int, source: str) -> EventStatement:
    rest = line_text[len("event"):].strip()
    if not rest:
        raise ParseError("event requires a name", line=line, source=source)
    tokens = rest.split()
    name = tokens[0]
    payload_fields = tokens[1:]
    return EventStatement(name=name, payload_fields=payload_fields, line=line)


# What the one-line `on` form can do (Runtime._fire_listener runs each); an
# event's name ends at the first of these, so adding one renames events that
# contain it (`on ready go say hi` is the event ready_go).
_PLAIN_WORD_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
ON_ACTIONS = ("set", "send", "say", "print", "destroy", "do", "play", "carry")
_ON_ACTION_WORDS = {"when", *ON_ACTIONS}

# A word of a one-line rule, with any quoted text in it kept whole, spaces and
# all. A quote opens text only at the start of a word or after = [ , ( +, so the
# one in `don't` doesn't. Unfinished text runs to the end of the line, which
# also stops a long line being scanned again from every quote.
_RULE_WORD_RE = re.compile(
    r"""(?:(?<![^\s=\[,(+])(?:"(?:\\.|[^"\\])*(?:"|\\?\Z)|'(?:\\.|[^'\\])*(?:'|\\?\Z))|\S)+""",
    re.DOTALL,
)


def _parse_on(line_text: str, line: int, source: str) -> OnStatement:
    rest = line_text[len("on"):].strip()
    if not rest:
        raise ParseError("on requires an event and action", line=line, source=source)
    tokens = rest.split()
    event, idx = _consume_multiword_name(tokens, 0, _ON_ACTION_WORDS)
    if not event:
        raise ParseError("on requires an event and action", line=line, source=source)
    # `" ".join` of plain split words squeezed the spaces inside quoted text.
    after_event = rest.split(None, idx)[idx:]
    remaining = _RULE_WORD_RE.findall(after_event[0]) if after_event else []

    # `on ping if t > 1 ...` was read as an event called ping_if_t_>_1, which never fires.
    if any(token.lower() == "if" for token in tokens[1:idx + 1]):
        raise ParseError(
            f"a one-line rule uses when, not if: on {tokens[0]} when ...", line=line, source=source
        )
    # Check for conditional form: on <event> when <field> <op> <value> <action...>
    condition = ""
    if remaining and remaining[0].lower() == "when":
        # on check when level > 3 set message to "high"
        # Parse condition: field op value
        if len(remaining) < 4:
            raise ParseError("on ... when requires: field op value action", line=line, source=source)
        # A name of several words is joined with underscores, as create, event
        # and set already do: `when high score > 3` reads high_score (Roger, 1 Dec).
        while (len(remaining) > 4 and _PLAIN_WORD_RE.fullmatch(remaining[2])
               and remaining[2].lower() not in ("is", "equals")
               and (remaining[3] in _IF_OPERATORS or remaining[3].lower() in ("is", "equals"))):
            remaining[1:3] = [remaining[1] + "_" + remaining[2]]
        cond_field = remaining[1]
        cond_op = remaining[2]
        # `is` and `equals` mean ==, as in `if`. Left as typed they matched
        # nothing, so the rule never fired and said nothing (30 Nov).
        if cond_op.lower() in ("is", "equals"):
            if cond_op.lower() == "is" and remaining[3].lower() == "not" and len(remaining) > 4:
                cond_op = "!="
                del remaining[3]
            else:
                cond_op = "=="
        # `=`, `===`, `k =5` and `k=5` were accepted, and never fired on Python.
        if cond_op not in _IF_OPERATORS:
            stuck = next((word for word in (cond_op, cond_field, remaining[3])
                          if "=" in word and word not in _IF_OPERATORS
                          and word[0] not in "\"'"), "")
            if stuck:
                raise ParseError(
                    f"on ... when doesn't know '{stuck}'; it compares with one of: "
                    + " ".join(_IF_OPERATORS) + " (did you mean ==?)"
                    + ("" if stuck == "=" else " Leave a space each side."),
                    line=line, source=source,
                )
            # Any other word there was read as an operator that matches nothing,
            # so the rule never fired and said nothing (1 Dec).
            hint = (" Two things meeting needs the block form: when collision A B ... end."
                    if cond_field.lower() == "collision" else "")
            raise ParseError(
                f"'{cond_op}' is not a valid comparison operator in on ... when; it compares "
                f"with one of: " + " ".join(_IF_OPERATORS) + ", as in on ping when k == 1 set r to 1." + hint,
                line=line, source=source,
            )
        # `k is =5` and `k is not =5` compared k with the text =5 (1 Dec).
        if remaining[3].startswith("=") and remaining[3] != "=" and remaining[3] not in _IF_OPERATORS:
            raise ParseError(
                f"on ... when doesn't know '{remaining[2]} {remaining[3]}'; write on ping when "
                f"{cond_field} {cond_op} {remaining[3].lstrip('=')} ...",
                line=line, source=source,
            )
        # Handle quoted condition values (e.g., when key == " ")
        # .split() breaks quoted strings with spaces into multiple tokens
        if remaining[3].startswith('"') or remaining[3].startswith("'"):
            quote_char = remaining[3][0]
            if remaining[3].endswith(quote_char) and len(remaining[3]) > 1:
                # Single-token quoted value like "ArrowUp"
                cond_value = remaining[3]
                remaining = remaining[4:]
            else:
                # Multi-token quoted value — rejoin until closing quote
                end_idx = 4
                joined = remaining[3]
                while end_idx < len(remaining):
                    joined += " " + remaining[end_idx]
                    if remaining[end_idx].endswith(quote_char):
                        end_idx += 1
                        break
                    end_idx += 1
                cond_value = joined
                remaining = remaining[end_idx:]
        else:
            cond_value = remaining[3]
            remaining = remaining[4:]
            # `when 5 < big box set ...` reads big_box, up to the action word.
            while (_PLAIN_WORD_RE.fullmatch(cond_value) and len(remaining) > 1
                   and _PLAIN_WORD_RE.fullmatch(remaining[0])
                   and remaining[0].lower() not in ON_ACTIONS
                   and remaining[0].lower() not in ("then", "and", "or")):
                cond_value += "_" + remaining.pop(0)
        if cond_op in ("==", "!="):
            _refuse_comparison_in_words(
                cond_field, cond_op, " ".join([cond_value.replace("_", " "), *remaining]),
                "on ... when", line, source)
        condition = f"{cond_field} {cond_op} {cond_value}"

    if not remaining:
        raise ParseError("on requires an action (" + ", ".join(ON_ACTIONS) + ")", line=line, source=source)

    action = remaining[0].lower()
    args = " ".join(remaining[1:])
    # Any other word was kept as the action, and the rule did nothing when it fired (1 Dec).
    if action not in ON_ACTIONS:
        if action in ("then", "and", "or"):
            why = ("a one-line rule has no then; the action follows the condition"
                   if action == "then" else
                   "a one-line rule tests one thing; for both, use a when block with one if inside another")
        else:
            why = (f"after the condition, '{remaining[0]}' isn't something a one-line rule can do"
                   " (a name is one word, as in big_box)")
        raise ParseError(
            why + "; it does one of: " + ", ".join(ON_ACTIONS) + ", as in on ping when k == 1 set r to 1",
            line=line, source=source,
        )

    return OnStatement(event=event, action=action, args=args, condition=condition, line=line)


def _parse_go(line_text: str, line: int, source: str) -> GoStatement:
    rest = line_text[len("go"):].strip()
    if not rest:
        raise ParseError("go requires a scene name", line=line, source=source)
    return GoStatement(target=rest, line=line)


def _parse_look(line_text: str, line: int, source: str) -> LookStatement:
    rest = line_text[len("look"):].strip()
    target, into = _split_into(rest, line=line, source=source)
    return LookStatement(target=target, into=into, line=line)


def _parse_connect(line_text: str, line: int, source: str) -> ConnectStatement:
    rest = line_text[len("connect"):].strip()
    if not rest:
        return ConnectStatement(name="", url="", line=line)
    tokens = rest.split()
    name = tokens[0]
    url = tokens[1] if len(tokens) > 1 else ""
    return ConnectStatement(name=name, url=url, line=line)


def _parse_destroy(line_text: str, line: int, source: str) -> DestroyStatement:
    rest = line_text[len("destroy"):].strip()
    if not rest:
        raise ParseError("destroy requires an object name", line=line, source=source)
    return DestroyStatement(name=rest, line=line)


def _parse_forget(line_text: str, line: int, source: str) -> ForgetStatement:
    rest = line_text[len("forget"):].strip()
    # No space either side of the dot: the server's guards read `torc.locked`
    # as written, so `forget torc. locked` must not mean the same.
    m = re.fullmatch(r"(.*\S)\.([A-Za-z_][\w-]*)", rest)
    if not m:
        raise ParseError(
            "forget needs a thing and one property, like: forget torc.color",
            line=line, source=source,
        )
    return ForgetStatement(target=f"{'_'.join(m.group(1).split())}.{m.group(2)}", line=line)


def _parse_sprite(line_text: str, line: int, source: str) -> SpriteStatement:
    rest = line_text[len("sprite"):].strip()
    if not rest:
        raise ParseError("sprite requires a name and description", line=line, source=source)
    tokens = rest.split(None, 1)
    name = tokens[0]
    desc = ""
    if len(tokens) > 1:
        desc = tokens[1]
        if desc.startswith('"') and desc.endswith('"'):
            desc = unquote(desc[1:-1])
        elif desc.startswith("'") and desc.endswith("'"):
            desc = desc[1:-1]
    return SpriteStatement(name=name, description=desc, line=line)


def _parse_sound(line_text: str, line: int, source: str) -> SoundStatement:
    rest = line_text[len("sound"):].strip()
    if not rest:
        raise ParseError("sound requires a name and description", line=line, source=source)
    tokens = rest.split(None, 1)
    name = tokens[0]
    desc = ""
    if len(tokens) > 1:
        desc = tokens[1]
        if desc.startswith('"') and desc.endswith('"'):
            desc = unquote(desc[1:-1])
        elif desc.startswith("'") and desc.endswith("'"):
            desc = desc[1:-1]
    return SoundStatement(name=name, description=desc, line=line)


def _parse_play(line_text: str, line: int, source: str) -> PlayStatement:
    rest = line_text[len("play"):].strip()
    if not rest:
        raise ParseError("play requires a sound name", line=line, source=source)
    tokens = rest.split()
    sound = tokens[0]
    mode = tokens[1].lower() if len(tokens) > 1 else ""
    return PlayStatement(sound=sound, mode=mode, line=line)


def _parse_use(line_text: str, line: int, source: str) -> UseStatement:
    rest = line_text[len("use"):].strip()
    if not rest:
        raise ParseError("use requires a widget name", line=line, source=source)
    try:
        tokens = shlex.split(rest)
    except ValueError as exc:
        raise ParseError(f"invalid use config: {exc}", line=line, source=source) from exc
    name = tokens[0]
    # Detect optional alias: use <name> as <alias> [config...]
    alias: str | None = None
    i = 1
    if i + 1 < len(tokens) and tokens[i].lower() == "as":
        alias = tokens[i + 1]
        i += 2
    # Parse config: key value pairs after name (and optional alias)
    config: dict[str, str] = {}
    while i < len(tokens):
        key = tokens[i]
        if i + 1 < len(tokens):
            config[key] = tokens[i + 1]
            i += 2
        else:
            # Odd trailing token — treat as flag with empty value
            config[key] = ""
            i += 1
    return UseStatement(name=name, alias=alias, config=config, line=line)


def _parse_after(line_text: str, line: int, source: str) -> AfterStatement:
    """Parse 'after <seconds> send <event>'."""
    rest = line_text[len("after"):].strip()
    if not rest:
        raise ParseError("after requires: after <seconds> send <event>", line=line, source=source)
    tokens = rest.split()
    if len(tokens) < 3:
        raise ParseError("after requires: after <seconds> send <event>", line=line, source=source)
    # Parse delay
    try:
        delay = float(tokens[0])
    except ValueError:
        raise ParseError(f"after delay must be a number, got: {tokens[0]!r}", line=line, source=source)
    # Expect "send"
    if tokens[1].lower() != "send":
        raise ParseError("after requires 'send' keyword: after <seconds> send <event>", line=line, source=source)
    event = tokens[2]
    payload: dict[str, str] = {}
    for tok in tokens[3:]:
        if "=" in tok:
            k, v = tok.split("=", 1)
            payload[k] = v
    return AfterStatement(delay=delay, event=event, payload=payload, line=line)


def _parse_animate(line_text: str, line: int, source: str) -> AnimateStatement:
    """Parse 'animate player sheet "player-sheet.png" frames 4 [speed 8] [mode loop]'."""
    rest = line_text[len("animate"):].strip()
    if not rest:
        raise ParseError("animate requires an object name", line=line, source=source)

    # Extract the object name (first token)
    tokens = rest.split()
    name = tokens[0]

    # Extract sheet path (must be quoted)
    if "sheet" not in rest.lower():
        raise ParseError("animate requires: sheet \"path\"", line=line, source=source)

    # Find sheet "..." — extract quoted path
    sheet_match = re.search(r'sheet\s+"([^"]+)"', rest, re.IGNORECASE)
    if not sheet_match:
        sheet_match = re.search(r"sheet\s+'([^']+)'", rest, re.IGNORECASE)
    if not sheet_match:
        raise ParseError('animate sheet requires a quoted path: sheet "file.png"', line=line, source=source)
    sheet = sheet_match.group(1)

    # Extract frames N (required)
    frames_match = re.search(r'frames\s+(\d+)', rest, re.IGNORECASE)
    if not frames_match:
        raise ParseError("animate requires: frames <N>", line=line, source=source)
    frames = int(frames_match.group(1))

    # Extract optional speed N (default 8)
    speed = 8
    speed_match = re.search(r'speed\s+(\d+)', rest, re.IGNORECASE)
    if speed_match:
        speed = int(speed_match.group(1))

    # Extract optional mode (default "loop")
    mode = "loop"
    mode_match = re.search(r'mode\s+(loop|once|bounce)', rest, re.IGNORECASE)
    if mode_match:
        mode = mode_match.group(1).lower()

    return AnimateStatement(
        name=name, sheet=sheet, frames=frames, speed=speed, mode=mode, line=line,
    )


def _parse_background(line_text: str, line: int, source: str) -> BackgroundStatement:
    """Parse 'background "#1a1a2e"' or 'background "sky.png"'."""
    rest = line_text[len("background"):].strip()
    if not rest:
        raise ParseError("background requires a colour or image path", line=line, source=source)
    if rest.startswith('"') and rest.endswith('"'):
        value = unquote(rest[1:-1])
    elif rest.startswith("'") and rest.endswith("'"):
        value = rest[1:-1]
    else:
        value = rest
    if not value:
        raise ParseError("background requires a colour or image path", line=line, source=source)
    return BackgroundStatement(value=value, line=line)


def _parse_if(line_text: str, line: int, source: str) -> IfStatement:
    """Parse 'if <field> <op> <value>' — body collected in post-pass."""
    rest = line_text[len("if"):].strip()
    # Strip optional trailing "then"
    if rest.lower().endswith(" then"):
        rest = rest[:-5].strip()
    if not rest:
        raise ParseError("if requires a condition (field op value)", line=line, source=source)
    # Quoted text on the left is one thing: `if "a b" == t` (noted 30 Nov).
    quoted_left = re.match(r"""("[^"]*"|'[^']*')\s+(.*)$""", rest)
    tokens = [quoted_left.group(1), *quoted_left.group(2).split()] if quoted_left else rest.split()
    # A name, or a kind from `fits` (hyphens, a UUID), quoted or not (Codex, 20 Nov).
    if re.fullmatch(r"""(?:not )?carrying (["']?)[A-Za-z0-9_][A-Za-z0-9_-]*\1""", " ".join(tokens), re.I):
        return IfStatement(condition=" ".join(tokens), line=line)
    if len(tokens) < 3:
        raise ParseError(
            "if condition must be: field op value",
            line=line, source=source,
        )
    # Any other word here was a condition that could never be true, with no
    # error at all: `if visits = 5`, `if visits is 5` (BUGS.md 27 Oct).
    op = tokens[1]
    if op.lower() in ("and", "or"):
        raise ParseError(_one_test_only(op), line=line, source=source)
    if op not in _IF_OPERATORS:
        hint = {"=": "==", "is": "==", "equals": "==", "<>": "!=", "=>": ">=", "=<": "<="}.get(op.lower())
        if op.lower() == "is" and tokens[2].lower() == "not":
            hint = "!="
        raise ParseError(
            f"if doesn't know {op!r}; it compares with one of: " + " ".join(_IF_OPERATORS)
            + (f" (did you mean {hint}?)" if hint else ""),
            line=line, source=source,
        )
    # The whole value, not its first word: `if t.label == "big box"` compared
    # with `"big` and was never true.
    value = quoted_left.group(2).split(None, 1)[1] if quoted_left else rest.split(None, 2)[2]
    if value.startswith("=") and value.split()[0] not in ("=", *_IF_OPERATORS):
        raise ParseError(
            f"if doesn't know '{op} {value.split()[0]}'; write if {tokens[0]} {op} {value.lstrip('=')}",
            line=line, source=source,
        )
    # `and` / `or` were never read: the rest of the line became the value, so
    # `if a == 1 and b == 1` was quietly never true (BUGS.md 20 Dec).
    bare = re.sub(r""""[^"]*"|'[^']*'""", '""', value)
    joined = _JOINED_TEST_RE.search(bare) or _NUMBER_THEN_JOIN_RE.match(bare)
    if joined:
        raise ParseError(_one_test_only(joined.group(1)), line=line, source=source)
    if op in ("==", "!="):
        _refuse_comparison_in_words(tokens[0], op, value, "if", line, source)
        _refuse_a_list(tokens[0], bare, "if", line, source)
    condition = " ".join([tokens[0], op, value])
    return IfStatement(condition=condition, line=line)


_IF_OPERATORS = ("==", "!=", ">", "<", ">=", "<=")

# `role == "admin" or "manager"`, `role is admin, manager`, `role is one of a b`
# compared role with the whole text, so the rule never matched.
_LIST_RE = re.compile(r'^(?:one\s+of|any\s+of|either)\s|"\s+or\s+"|[^\s",]\s*,\s', re.I)


def _refuse_a_list(field: str, bare: str, form: str, line: int, source: str) -> None:
    if _LIST_RE.search(bare):
        raise ParseError(
            f"{form} compares with one value, not a list; test each value in its own {form} "
            f"(or use else if), or quote the text if you meant it as one piece",
            line=line, source=source,
        )

# `cost is more than 50` compared cost with the text "more than 50", so the rule
# never fired. `over` and the like need a number after them: "over" can be text.
_COMPARISON_IN_WORDS_RE = re.compile(
    r"(?P<word>(?:no\s+)?(?:more|less|fewer|greater|higher|lower|bigger|smaller|larger)\s+than(?=\s+\S)"
    r"|(?:at\s+least|at\s+most|over|under|above|below)(?=\s+[£$€]?-?\.?\d)"
    r"|between(?=\s+\S+\s+and\s+\S))", re.I)


def _refuse_comparison_in_words(field: str, op: str, value: str, form: str, line: int, source: str) -> None:
    found = _COMPARISON_IN_WORDS_RE.match(value)
    if not found:
        return
    words = " ".join(found.group("word").lower().split())
    if words == "between":
        how = f"test each end: {field} >= the low one and, inside that, {field} <= the high one"
    else:
        how = f"use one of: {' '.join(_IF_OPERATORS)}"
        sign = {"at least": ">=", "no less than": ">=", "at most": "<=", "no more than": "<="}.get(words)
        if not sign and not words.startswith("no "):
            sign = "<" if words.split()[0] in ("less", "fewer", "lower", "smaller", "under", "below") else ">"
        if op == "==" and sign:
            how = f"write {field} {sign} {value[found.end():].strip()}"
    raise ParseError(
        f"{form} can't compare in words ('{words}'); {how} (quote the text if you meant those words)",
        line=line, source=source,
    )


# A second test after `and` / `or`, as opposed to text such as `salt and pepper`.
_JOINED_TEST_RE = re.compile(
    r"\s(and|or)\s+(?:(?:not\s+)?carrying\s|(?:\S+\s+)?(?:==|!=|>=|<=|>|<|is|equals)(?:\s|$))", re.I)
_NUMBER_THEN_JOIN_RE = re.compile(r"-?\d+(?:\.\d+)?\s+(and|or)\s", re.I)


def _one_test_only(word: str) -> str:
    how = ("for both, put one if inside another" if word.lower() == "and"
           else "for either, use if and then else if")
    return f"if tests one thing, so it doesn't understand '{word}'; {how} (quote the text if '{word}' is part of it)"


def _collect_if_blocks(
    stmts: list[Statement], source: str = ""
) -> list[Statement]:
    """Post-pass: collect if/else/end into IfStatement with then_body/else_body.

    Handles nesting: if blocks inside if blocks, if blocks inside when blocks.
    Does NOT consume end statements that belong to when blocks — only those
    that match an open if.
    """
    result: list[Statement] = []
    i = 0
    while i < len(stmts):
        stmt = stmts[i]
        if isinstance(stmt, IfStatement):
            if_stmt, i = _collect_one_if(stmts, i, source)
            result.append(if_stmt)
        else:
            result.append(stmt)
            i += 1
    return result


def _collect_one_if(
    stmts: list[Statement], start: int, source: str
) -> tuple[IfStatement, int]:
    """Collect a single if/else/end block starting at index `start`.

    Returns (populated IfStatement, next index after the closing end).
    """
    if_stmt = stmts[start]
    assert isinstance(if_stmt, IfStatement)
    then_body: list[Statement] = []
    else_body: list[Statement] = []
    in_else = False
    i = start + 1

    while i < len(stmts):
        s = stmts[i]

        # Nested if — recurse
        if isinstance(s, IfStatement):
            nested, i = _collect_one_if(stmts, i, source)
            if in_else:
                else_body.append(nested)
            else:
                then_body.append(nested)
            continue

        # Else — switch to else branch
        if isinstance(s, ElseStatement):
            in_else = True
            i += 1
            # else-if chain: if next stmt is IfStatement on the SAME line,
            # it came from "else if ..." and shares the closing end
            if i < len(stmts) and isinstance(stmts[i], IfStatement) and stmts[i].line == s.line:
                nested_if, i = _collect_one_if(stmts, i, source)
                else_body.append(nested_if)
                return IfStatement(
                    condition=if_stmt.condition,
                    then_body=then_body,
                    else_body=else_body,
                    line=if_stmt.line,
                ), i
            continue

        # End — closes this if block
        if isinstance(s, EndStatement):
            return IfStatement(
                condition=if_stmt.condition,
                then_body=then_body,
                else_body=else_body,
                line=if_stmt.line,
            ), i + 1

        # Regular statement — add to current branch
        if in_else:
            else_body.append(s)
        else:
            then_body.append(s)
        i += 1

    raise ParseError(
        "if block has no matching end",
        line=if_stmt.line, source=source,
    )


def _parse_define(line_text: str, line: int, source: str) -> DefineStatement:
    rest = line_text[len("define"):].strip()
    if not rest:
        raise ParseError("define requires a function name", line=line, source=source)
    tokens = rest.split()
    name = tokens[0]
    params: list[str] = []
    if len(tokens) > 1 and tokens[1].lower() == "with":
        params = tokens[2:]
    for each in [name, *params]:
        _check_name(each, line, source)
    return DefineStatement(name=name, params=params, line=line)


def _parse_do(line_text: str, line: int, source: str) -> DoStatement:
    rest = line_text[len("do"):].strip()
    if not rest:
        raise ParseError("do requires a function name", line=line, source=source)
    name = rest.split()[0]
    args = _parse_do_args(rest[len(name):].strip())
    return DoStatement(name=name, args=args, line=line)


def _parse_do_args(text: str) -> dict[str, str]:
    """Parse 'k1=v1 k2="v2 with spaces"' into a dict.

    Values may be quoted strings (preserving quotes for _eval_set_value) or
    bare tokens. Quoted values may contain spaces.
    """
    args: dict[str, str] = {}
    i = 0
    while i < len(text):
        while i < len(text) and text[i] == " ":
            i += 1
        if i >= len(text):
            break
        eq = text.find("=", i)
        if eq == -1:
            break
        key = text[i:eq].strip()
        i = eq + 1
        if i < len(text) and text[i] in ('"', "'"):
            quote = text[i]
            i += 1
            start = i
            while i < len(text) and text[i] != quote:
                i += 1
            value = quote + text[start:i] + quote
            if i < len(text):
                i += 1
        else:
            start = i
            while i < len(text) and text[i] != " ":
                i += 1
            value = text[start:i]
        if key:
            args[key] = value
    return args


def _parse_repeat(line_text: str, line: int, source: str) -> RepeatStatement:
    """Parse 'repeat <count>' or 'repeat <count> as <var>'."""
    rest = line_text[len("repeat"):].strip()
    if not rest:
        raise ParseError("repeat requires a count", line=line, source=source)
    tokens = rest.split()
    count = tokens[0]
    var = ""
    if len(tokens) >= 3 and tokens[1].lower() == "as":
        var = tokens[2]
        _check_name(var, line, source)
    return RepeatStatement(count=count, var=var, line=line)


def _collect_repeat_blocks(
    stmts: list[Statement], source: str = ""
) -> list[Statement]:
    """Post-pass: collect repeat...end into RepeatStatement with body."""
    result: list[Statement] = []
    i = 0
    while i < len(stmts):
        stmt = stmts[i]
        if isinstance(stmt, RepeatStatement):
            repeat_stmt, i = _collect_one_repeat(stmts, i, source)
            result.append(repeat_stmt)
        else:
            result.append(stmt)
            i += 1
    return result


def _collect_one_repeat(
    stmts: list[Statement], start: int, source: str
) -> tuple[RepeatStatement, int]:
    """Collect a single repeat...end block starting at index `start`."""
    repeat_stmt = stmts[start]
    assert isinstance(repeat_stmt, RepeatStatement)
    body: list[Statement] = []
    i = start + 1

    while i < len(stmts):
        s = stmts[i]

        if isinstance(s, EndStatement):
            return RepeatStatement(
                count=repeat_stmt.count,
                var=repeat_stmt.var,
                body=body,
                line=repeat_stmt.line,
            ), i + 1

        # Nested repeat — recurse
        if isinstance(s, RepeatStatement):
            nested, i = _collect_one_repeat(stmts, i, source)
            body.append(nested)
            continue

        body.append(s)
        i += 1

    raise ParseError(
        "repeat block has no matching end",
        line=repeat_stmt.line, source=source,
    )


def _parse_add(line_text: str, line: int, source: str) -> AddStatement:
    """Parse 'add <item> to <list>'."""
    rest = line_text[len("add"):].strip()
    tokens = rest.split()
    lowers = [t.lower() for t in tokens]
    if "to" not in lowers:
        raise ParseError("add requires: add <item> to <list>", line=line, source=source)
    to_idx = lowers.index("to")
    item = " ".join(tokens[:to_idx])
    target = " ".join(tokens[to_idx + 1:])
    if not item or not target:
        raise ParseError("add requires: add <item> to <list>", line=line, source=source)
    if " " not in target:  # a one-word list name; longer phrases are read elsewhere
        _check_name(target, line, source)
    return AddStatement(item=item, target=target, line=line)


def _parse_remove(line_text: str, line: int, source: str) -> RemoveStatement:
    """Parse 'remove <item> from <list>'."""
    rest = line_text[len("remove"):].strip()
    tokens = rest.split()
    lowers = [t.lower() for t in tokens]
    if "from" not in lowers:
        raise ParseError("remove requires: remove <item> from <list>", line=line, source=source)
    from_idx = lowers.index("from")
    item = " ".join(tokens[:from_idx])
    target = " ".join(tokens[from_idx + 1:])
    if not item or not target:
        raise ParseError("remove requires: remove <item> from <list>", line=line, source=source)
    return RemoveStatement(item=item, target=target, line=line)


def _parse_for(line_text: str, line: int, source: str) -> ForEachStatement:
    """Parse 'for each <var> in <list>'."""
    rest = line_text[len("for"):].strip()
    tokens = rest.split()
    lowers = [t.lower() for t in tokens]
    if len(tokens) < 4 or lowers[0] != "each" or "in" not in lowers[2:]:
        raise ParseError(
            "for requires: for each <var> in <list>", line=line, source=source
        )
    in_idx = lowers.index("in", 2)
    var = " ".join(tokens[1:in_idx])
    target = " ".join(tokens[in_idx + 1:])
    if not var or not target:
        raise ParseError(
            "for requires: for each <var> in <list>", line=line, source=source
        )
    _check_name(var, line, source)
    return ForEachStatement(var=var, target=target, line=line)


def _collect_foreach_blocks(
    stmts: list[Statement], source: str = ""
) -> list[Statement]:
    """Post-pass: collect for each...end into ForEachStatement with body."""
    result: list[Statement] = []
    i = 0
    while i < len(stmts):
        stmt = stmts[i]
        if isinstance(stmt, ForEachStatement):
            foreach_stmt, i = _collect_one_foreach(stmts, i, source)
            result.append(foreach_stmt)
        else:
            result.append(stmt)
            i += 1
    return result


def _collect_one_foreach(
    stmts: list[Statement], start: int, source: str
) -> tuple[ForEachStatement, int]:
    """Collect a single for each...end block."""
    foreach_stmt = stmts[start]
    assert isinstance(foreach_stmt, ForEachStatement)
    body: list[Statement] = []
    i = start + 1

    while i < len(stmts):
        s = stmts[i]

        if isinstance(s, EndStatement):
            return ForEachStatement(
                var=foreach_stmt.var,
                target=foreach_stmt.target,
                body=body,
                line=foreach_stmt.line,
            ), i + 1

        if isinstance(s, ForEachStatement):
            nested, i = _collect_one_foreach(stmts, i, source)
            body.append(nested)
            continue

        body.append(s)
        i += 1

    raise ParseError(
        "for each block has no matching end",
        line=foreach_stmt.line, source=source,
    )


def _collect_define_blocks(
    stmts: list[Statement], source: str = ""
) -> list[Statement]:
    """Post-pass: collect define...end into DefineStatement with body.

    Runs after _collect_if_blocks so if blocks inside define bodies
    are already nested. Only consumes EndStatements that match a define.
    """
    result: list[Statement] = []
    i = 0
    while i < len(stmts):
        stmt = stmts[i]
        if isinstance(stmt, DefineStatement):
            define_stmt, i = _collect_one_define(stmts, i, source)
            result.append(define_stmt)
        else:
            result.append(stmt)
            i += 1
    return result


def _collect_one_define(
    stmts: list[Statement], start: int, source: str
) -> tuple[DefineStatement, int]:
    """Collect a single define...end block starting at index `start`."""
    define_stmt = stmts[start]
    assert isinstance(define_stmt, DefineStatement)
    body: list[Statement] = []
    i = start + 1

    while i < len(stmts):
        s = stmts[i]

        if isinstance(s, EndStatement):
            return DefineStatement(
                name=define_stmt.name,
                params=define_stmt.params,
                body=body,
                line=define_stmt.line,
            ), i + 1

        # Nested define — recurse
        if isinstance(s, DefineStatement):
            nested, i = _collect_one_define(stmts, i, source)
            body.append(nested)
            continue

        body.append(s)
        i += 1

    raise ParseError(
        "define block has no matching end",
        line=define_stmt.line, source=source,
    )
