"""Data model for parsed Rosh programmes.

A programme is a list of statements. Each statement is a dataclass
representing one line of Rosh code. The parser produces these;
the runtime consumes them.

24 keywords + comments + blanks, per BUILDING-ROSH.md Sections 4 & 7.
"""

from __future__ import annotations

import re

from dataclasses import dataclass, field


# ── Statements ─────────────────────────────────────────────────


@dataclass
class PrintStatement:
    """print "hello world" or print "Score: {score}" """

    text: str
    line: int = 0
    # Unquoted text. `print score` prints score's value when score is a
    # name that holds one; other bare words print as written (1 Dec).
    bare: bool = False


@dataclass
class CreateStatement:
    """create object player / create number score"""

    kind: str
    name: str
    parent: str = ""
    count: int = 1
    line: int = 0


@dataclass
class SetStatement:
    """set player health to 100 / set score to score + 1"""

    target: str
    value: str  # raw — may be literal or arithmetic expression
    line: int = 0
    # Written with a space for the dot (`set big box to 1`): the runtime
    # decides between big.box and big_box from what's in the room.
    spaced: bool = False


@dataclass
class WhenStatement:
    """when start then / when collision hero enemy then"""

    event: str
    args: list[str] = field(default_factory=list)
    line: int = 0


@dataclass
class EndStatement:
    """end — closes a when block."""

    line: int = 0


@dataclass
class GetStatement:
    """get score / get all / get all bool"""

    target: str
    into: str = ""
    line: int = 0


@dataclass
class CarryStatement:
    """Put a room thing in the rule caller's pocket (P-059)."""

    name: str
    line: int = 0


@dataclass
class SayStatement:
    """say Welcome to the dungeon"""

    text: str
    line: int = 0


@dataclass
class SendStatement:
    """send timer_expired / send score_changed old=50 new=100"""

    event: str
    payload: dict[str, str] = field(default_factory=dict)
    line: int = 0


@dataclass
class EventStatement:
    """event timer_expired / event score_changed old new"""

    name: str
    payload_fields: list[str] = field(default_factory=list)
    line: int = 0


@dataclass
class OnStatement:
    """on alarm set status to "triggered" """

    event: str
    action: str
    args: str
    condition: str = ""
    line: int = 0


@dataclass
class GoStatement:
    """go corridor / go back"""

    target: str
    line: int = 0


@dataclass
class LookStatement:
    """look / look player"""

    target: str = ""
    into: str = ""
    line: int = 0


@dataclass
class ConnectStatement:
    """connect api https://example.com / connect api disconnect"""

    name: str
    url: str = ""
    line: int = 0


@dataclass
class DestroyStatement:
    """destroy bullet_7"""

    name: str
    line: int = 0


@dataclass
class ForgetStatement:
    """forget torc.color — the object no longer has that property.

    `set` can only add or change, so undoing a colour on something that had
    none could only write a colour nobody chose (31 Oct).
    """

    target: str
    line: int = 0


@dataclass
class SpriteStatement:
    """sprite player "pixel art spaceship" """

    name: str
    description: str
    line: int = 0


@dataclass
class SoundStatement:
    """sound laser "short sci-fi laser blast" """

    name: str
    description: str
    line: int = 0


@dataclass
class PlayStatement:
    """play explosion / play music loop / play music stop"""

    sound: str
    mode: str = ""
    line: int = 0


@dataclass
class IfStatement:
    """if score > 10 ... else ... end"""

    condition: str  # "field op value"
    then_body: list[Statement] = field(default_factory=list)
    else_body: list[Statement] = field(default_factory=list)
    line: int = 0


@dataclass
class ElseStatement:
    """else — used during parsing to separate if/else branches."""

    line: int = 0


@dataclass
class AnimateStatement:
    """animate player sheet "player-sheet.png" frames 4 speed 8 mode loop"""

    name: str  # object name
    sheet: str  # path to spritesheet
    frames: int  # number of frames
    speed: int = 8  # fps
    mode: str = "loop"  # loop | once | bounce
    line: int = 0


@dataclass
class AfterStatement:
    """after 2 send wave_2 / after 0.5 send scored value=5 — schedule a delayed event."""

    delay: float
    event: str
    payload: dict[str, str] = field(default_factory=dict)
    line: int = 0


@dataclass
class UseStatement:
    """use score / use score as hud1 / use player speed 0.02 / use enemy-grid rows 2 cols 5"""

    name: str
    alias: str | None = None
    config: dict[str, str] = field(default_factory=dict)
    line: int = 0


@dataclass
class BackgroundStatement:
    """background "#1a1a2e" / background "sky.png" """

    value: str  # colour string or image path/URL
    line: int = 0


class RoshValueError(ValueError):
    """A `set` whose value can't be worked out: said to whoever wrote it."""


_ESCAPE_RE = re.compile(r'\\(["\\])')


def unquote(text: str) -> str:
    """What a double-quoted string holds: backslash-quote is a quote, two
    backslashes are one. Any other backslash stays as written, so a Windows
    path keeps its meaning."""
    return _ESCAPE_RE.sub(r"\1", text)


@dataclass
class CommentStatement:
    """# this is a comment"""

    text: str
    line: int = 0


@dataclass
class BlankStatement:
    """Empty line — preserved for round-tripping."""

    line: int = 0


@dataclass
class DefineStatement:
    """define fire_bullet ... end / define f with p1 p2 — user-defined function."""

    name: str
    params: list[str] = field(default_factory=list)
    body: list[Statement] = field(default_factory=list)
    line: int = 0


@dataclass
class DoStatement:
    """do fire_bullet / do f p1=v1 p2=v2 — call a user-defined function."""

    name: str
    args: dict[str, str] = field(default_factory=dict)
    line: int = 0


@dataclass
class RepeatStatement:
    """repeat 5 / repeat 3 as i — counted loop."""

    count: str  # literal int or state variable name
    var: str = ""  # optional loop variable ("" = none)
    body: list[Statement] = field(default_factory=list)
    line: int = 0


@dataclass
class AddStatement:
    """add visitor to visitors"""

    item: str   # raw value — resolved at runtime
    target: str  # list name
    line: int = 0


@dataclass
class RemoveStatement:
    """remove visitor from visitors"""

    item: str   # raw value — resolved at runtime
    target: str  # list name
    line: int = 0


@dataclass
class ForEachStatement:
    """for each visitor in visitors ... end"""

    var: str
    target: str
    body: list[Statement] = field(default_factory=list)
    line: int = 0


@dataclass
class ExtensionCommandStatement:
    """An unknown verb dispatched to the active world extension registry.

    Produced by the parser for any unrecognised keyword followed by optional
    arguments. The world target maps this to a WS extension command.
    Examples: note "text", idea "thought", sign "text" title "Header"
    """

    verb: str
    args: str = ""  # raw argument string, quotes preserved
    line: int = 0


# Union of all statement types
Statement = (
    PrintStatement
    | CreateStatement
    | SetStatement
    | WhenStatement
    | EndStatement
    | GetStatement
    | SayStatement
    | CarryStatement
    | SendStatement
    | EventStatement
    | OnStatement
    | GoStatement
    | LookStatement
    | ConnectStatement
    | DestroyStatement
    | ForgetStatement
    | SpriteStatement
    | SoundStatement
    | PlayStatement
    | IfStatement
    | ElseStatement
    | AnimateStatement
    | AfterStatement
    | UseStatement
    | BackgroundStatement
    | CommentStatement
    | BlankStatement
    | DefineStatement
    | DoStatement
    | RepeatStatement
    | AddStatement
    | RemoveStatement
    | ForEachStatement
    | ExtensionCommandStatement
)


@dataclass
class Programme:
    """A parsed Rosh programme — a list of statements."""

    statements: list[Statement] = field(default_factory=list)
    source: str = ""       # source label — filename or "<string>" (for error messages)
    source_text: str = ""  # actual source text (populated by parse_string/parse_file)
