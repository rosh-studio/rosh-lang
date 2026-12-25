"""Full runtime — executes a Rosh Programme statement by statement.

Implements 17 keywords per BUILDING-ROSH.md Sections 5 & 7.
"""

from __future__ import annotations

import json
import math
import random
import re
import sys
import warnings
from typing import Any, TextIO

from rosh_lang.core.model import RoshValueError, unquote
from rosh_lang.core.parser import _NAME_RE, ON_ACTIONS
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
    EndStatement,
    EventStatement,
    ForEachStatement,
    GetStatement,
    ExtensionCommandStatement,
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

_INTERP_RE = re.compile(r"\{([^}]+)\}")

# Universal events — never need declaration
UNIVERSAL_EVENTS = frozenset({
    "start", "update", "collision", "click", "keydown",
    "keyup", "destroy", "message",
    "scene_exit", "scene_enter", "say",
})

# Max send depth to prevent infinite cascading
_MAX_SEND_DEPTH = 10


_BARE_NAME_RE = re.compile(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*")


def _at(line: int) -> str:
    """` (line 4)` for a refusal, or nothing where the line isn't known."""
    return f" (line {line})" if line else ""


def _kind_of(value: Any) -> str:
    """A value's kind, in the words a refusal uses."""
    if isinstance(value, bool):
        return "true or false"
    if isinstance(value, (int, float)):
        return "a number"
    if isinstance(value, str):
        return "text"
    if isinstance(value, list):
        return "a list"
    return "a thing"


class Runtime:
    """Execute a Rosh programme."""

    # Shared with _try_arithmetic and _looks_like_expression — multi-char
    # before single-char to avoid ambiguous splits (>= before >, <= before <).
    _ARITHMETIC_OPS = (">=", "<=", "==", "!=", ">", "<", "+", "-", "*", "/")

    def __init__(
        self,
        output: TextIO = sys.stdout,
        search_paths: list[Any] | None = None,
    ) -> None:
        # Host-supplied, only while executing this caller's rule. Never room state.
        self.carry_context = None
        # Host-set: a strict room refuses to guess what a line means.
        self.strict = False
        self.state: dict[str, Any] = {}
        # Checked references: "a.parent" -> "b", from `set a.parent to object b`.
        self.references: dict[str, str] = {}
        # Parameters, loop names and event fields in use just now. Such a name
        # hides whatever it shadows, and that comes back; nothing it does touches it.
        self._temporary_names: list[str] = []
        self.handlers: dict[str, list[list[Statement]]] = {}
        self.listeners: dict[str, list[OnStatement]] = {}
        # What really fired, for whoever keeps a log of it; text can't tell.
        self.events_fired: list[str] = []
        self.functions_called: list[str] = []
        self.event_registry: dict[str, list[str]] = {}  # name → payload_fields
        self.scenes: dict[str, dict[str, Any]] = {}
        self.connections: dict[str, str] = {}
        self.audio_registry: dict[str, str] = {}  # sound_name → description
        self.animation_registry: dict[str, dict[str, Any]] = {}  # name → {sheet, frames, speed, mode}
        self.functions: dict[str, list[Statement]] = {}
        self._function_params: dict[str, list[str]] = {}
        self.output = output
        self.search_paths = search_paths
        self._send_depth = 0
        self._call_stack: set[str] = set()
        self._programme: Programme | None = None
        self._run_depth = 0
        # Total-statement-execution budget for one outermost run()/execute()
        # call, shared across however deep the call nests (repeat-in-repeat,
        # send()-fired handlers, do-call bodies, ...). _MAX_REPEAT/
        # _MAX_FOREACH below only cap a single loop's own iteration count —
        # nested loops each get their own fresh budget, so they multiply
        # rather than add (repeat 10000 as i / repeat 10000 as j / ... /
        # end / end is 100,000,000 executed statements, not 20,000). That's
        # cheap enough per-statement (~0.3µs) to be invisible for one
        # request, but this Runtime also backs a live multiplayer world's
        # shared, synchronous, single-worker WS command loop
        # (rosh-portal/main.py's ROSH_COMMAND handler) — there, one small
        # message from any connected guest can occupy the whole shared
        # event loop for the extrapolated ~30s+ this multiplication allows,
        # freezing every other user's every world, not just the sender's.
        # Found by adversarial review, confirmed via direct interpreter
        # benchmarking (16-Aug-2026). _exec_depth tracks whether an
        # execute()/run() call is the outermost one (reset the budget) or a
        # nested one (share the parent's budget, so the total across the
        # whole call tree is what's actually bounded).
        self._exec_depth = 0
        self._step_count = 0
        # Tracks loaded components: namespace → {name, description, provides, exposes, alias}
        self.components: dict[str, dict[str, Any]] = {}

    # ── public API ────────────────────────────────────────────

    _MAX_STEPS = 200_000

    def run(self, programme: Programme) -> None:
        """Execute a programme statement by statement."""
        if self._run_depth == 0:
            self._programme = programme
        self._run_depth += 1
        fresh_budget = self._exec_depth == 0
        if fresh_budget:
            self._step_count = 0
        self._exec_depth += 1
        try:
            stmts = programme.statements
            i = 0
            while i < len(stmts):
                stmt = stmts[i]
                if isinstance(stmt, WhenStatement):
                    body: list[Statement] = []
                    i += 1
                    while i < len(stmts) and not isinstance(stmts[i], EndStatement):
                        body.append(stmts[i])
                        i += 1
                    i += 1  # skip end
                    self.handlers.setdefault(stmt.event, []).append(body)
                    continue
                self.execute(stmt)
                i += 1
        finally:
            self._run_depth -= 1
            self._exec_depth -= 1

    def execute(self, stmt: Statement) -> Any:
        """Execute a single statement. Returns result for get."""
        fresh_budget = self._exec_depth == 0
        if fresh_budget:
            self._step_count = 0
        self._exec_depth += 1
        try:
            self._step_count += 1
            if self._step_count > self._MAX_STEPS:
                raise RuntimeError(
                    f"Programme exceeded the maximum of {self._MAX_STEPS} executed "
                    f"statements for one run (likely a runaway or deeply-nested "
                    f"loop) — execution stopped."
                )
            return self._dispatch(stmt)
        finally:
            self._exec_depth -= 1

    def _dispatch(self, stmt: Statement) -> Any:
        if isinstance(stmt, PrintStatement):
            self._exec_print(stmt)
        elif isinstance(stmt, CreateStatement):
            self._exec_create(stmt)
        elif isinstance(stmt, SetStatement):
            self._exec_set(stmt)
        elif isinstance(stmt, GetStatement):
            return self._exec_get(stmt)
        elif isinstance(stmt, CarryStatement):
            if self.carry_context is None:
                print("There is no one to carry for outside a shared room.", file=self.output)
            elif not self._send_depth:
                raise ValueError(f"carry belongs inside a rule, for whoever caused it{_at(stmt.line)}.")
            else:
                self.carry_context("carry", stmt.name)
        elif isinstance(stmt, SayStatement):
            self._exec_say(stmt)
        elif isinstance(stmt, SendStatement):
            self._exec_send_stmt(stmt)
        elif isinstance(stmt, EventStatement):
            self._exec_event(stmt)
        elif isinstance(stmt, OnStatement):
            self._exec_on(stmt)
        elif isinstance(stmt, GoStatement):
            self._exec_go(stmt)
        elif isinstance(stmt, LookStatement):
            return self._exec_look(stmt)
        elif isinstance(stmt, ConnectStatement):
            self._exec_connect(stmt)
        elif isinstance(stmt, DestroyStatement):
            self._exec_destroy(stmt)
        elif isinstance(stmt, ForgetStatement):
            self._exec_forget(stmt)
        elif isinstance(stmt, SpriteStatement):
            self._exec_sprite(stmt)
        elif isinstance(stmt, SoundStatement):
            self._exec_sound(stmt)
        elif isinstance(stmt, PlayStatement):
            self._exec_play(stmt)
        elif isinstance(stmt, AnimateStatement):
            self._exec_animate(stmt)
        elif isinstance(stmt, IfStatement):
            self._exec_if(stmt)
        elif isinstance(stmt, UseStatement):
            self._exec_use(stmt)
        elif isinstance(stmt, AfterStatement):
            pass  # Terminal has no setTimeout — noop
        elif isinstance(stmt, BackgroundStatement):
            self.state["_background"] = stmt.value
        elif isinstance(stmt, DefineStatement):
            self.functions[stmt.name] = stmt.body
            self._function_params[stmt.name] = stmt.params
        elif isinstance(stmt, DoStatement):
            self._exec_do(stmt)
        elif isinstance(stmt, RepeatStatement):
            self._exec_repeat(stmt)
        elif isinstance(stmt, AddStatement):
            self._exec_add(stmt)
        elif isinstance(stmt, RemoveStatement):
            self._exec_remove(stmt)
        elif isinstance(stmt, ForEachStatement):
            self._exec_foreach(stmt)
        elif isinstance(stmt, (CommentStatement, BlankStatement, EndStatement)):
            pass
        elif isinstance(stmt, ExtensionCommandStatement):
            raise KeyError(f"Unknown command: '{stmt.verb}'")
        return None

    def send(self, event: str, **payload: Any) -> None:
        """Fire an event — runs all handlers and listeners."""
        if len(self.events_fired) < 1000:
            self.events_fired.append(event)
        has_handlers = event in self.handlers or event in self.listeners
        if event not in UNIVERSAL_EVENTS and event not in self.event_registry:
            if not has_handlers:
                raise KeyError(
                    f"Undeclared event: {event!r}. "
                    f"Use 'event {event}' to declare it first."
                )
            warnings.warn(
                f"Event {event!r} not declared. Consider adding: event {event}"
            )

        if self._send_depth >= _MAX_SEND_DEPTH:
            warnings.warn(f"Max event depth ({_MAX_SEND_DEPTH}) reached, skipping {event!r}")
            return

        self._send_depth += 1
        try:
            # Payload injection: save originals, inject, execute, restore
            kept = self._enter_temporary(list(payload))
            originals: dict[str, Any] = {}
            missing_keys: list[str] = []
            for k, v in payload.items():
                if k in self.state:
                    originals[k] = self.state[k]
                else:
                    missing_keys.append(k)
                self.state[k] = v

            try:
                # Fire when/end handlers
                for body in self.handlers.get(event, []):
                    for stmt in body:
                        self.execute(stmt)

                # Fire on listeners
                for listener in self.listeners.get(event, []):
                    self._fire_listener(listener)
            finally:
                # Restore originals, remove injected keys
                for k in payload:
                    if k in originals:
                        self.state[k] = originals[k]
                    elif k in self.state:
                        del self.state[k]
                self._leave_temporary(list(payload), kept)
        finally:
            self._send_depth -= 1

    def execute_get(self, target: str) -> list[dict[str, Any]]:
        """Public API for get — returns structured list."""
        return self._exec_get(GetStatement(target=target))

    def execute_send(self, event: str, **payload: Any) -> None:
        """Public API for send."""
        self.send(event, **payload)

    # ── private dispatch ──────────────────────────────────────

    def _exec_print(self, stmt: PrintStatement) -> None:
        text = stmt.text
        # `print score` prints the value of score, as `print {score}` does,
        # when the whole line is one name that holds something (Roger, 1 Dec).
        if (getattr(stmt, "bare", False) and _BARE_NAME_RE.fullmatch(text)
                and self._resolve(text) is not None):
            text = "{" + text + "}"
        text = self._interpolate(text)
        self.output.write(text + "\n")

    def _exec_create(self, stmt: CreateStatement) -> None:
        kind = stmt.kind.lower()
        if kind == "scene":
            # Register a scene — creates an empty scene definition
            self.scenes[stmt.name] = {}
            return
        # Creating a name that already exists used to replace it with an empty
        # one, silently wiping every property (15 Oct, the Rosh-vs-JSON pass).
        # A language whose point is honesty must not lose data quietly: say
        # so, and say what to do instead (principle 11).
        if self._resolve(stmt.name) is not None:
            where = f" (line {stmt.line})" if getattr(stmt, "line", 0) else ""
            raise KeyError(
                f"'{stmt.name}' already exists{where}, so creating it again would "
                f"wipe it. To change it, use set; to start again, destroy it first."
            )
        self._keep_parents(f"create {stmt.name}", stmt.name, stmt.line)
        if stmt.parent and stmt.parent in self.state:
            parent_val = self._resolve(stmt.parent)
            if isinstance(parent_val, dict):
                value: Any = dict(parent_val)
            else:
                value = parent_val
        elif kind == "object":
            value = {}
        elif kind == "number":
            value = 0
        elif kind == "string":
            value = ""
        elif kind == "list":
            value = []
        else:
            value = {}
        # Use dotted navigation (consistent with _exec_set)
        self._set_path(stmt.name, value)

    def _exec_set(self, stmt: SetStatement) -> None:
        if stmt.spaced:
            stmt = self._read_spaced_target(stmt)
        # A checked reference: `set a.parent to object b`. A plain word stays
        # a plain word (`set ball.color to red`), so references must say so;
        # then b has to exist, now and for as long as a.parent points at it
        # (roadmap step 1, 15 Oct). Stored as b's name, so exports stay plain.
        ref = re.fullmatch(r"object\s+([A-Za-z_][\w.-]*)", stmt.value.strip())
        if ref:
            name = ref.group(1)
            where = f" (line {stmt.line})" if getattr(stmt, "line", 0) else ""
            if not isinstance(self._resolve(name), dict):
                raise KeyError(
                    f"set {stmt.target}{where}: there's no object '{name}' to refer to. "
                    f"Create it first, or check the name."
                )
            self._keep_kind(f"set {stmt.target}", stmt.target, name, stmt.line)
            scene_part = stmt.target.split(".", 1)
            if len(scene_part) == 2 and scene_part[0] in self.scenes:
                self.scenes[scene_part[0]][scene_part[1]] = name
            else:
                self._set_path(stmt.target, name)
            self.references[stmt.target] = name
            return
        try:
            value = self._eval_set_value(stmt.target, stmt.value)
        except ValueError as exc:
            where = f" (line {stmt.line})" if getattr(stmt, "line", 0) else ""
            raise RoshValueError(f"set {stmt.target}{where}: {exc}") from None
        parts = stmt.target.split(".", 1)
        if not (len(parts) == 2 and parts[0] in self.scenes):
            self._keep_kind(f"set {stmt.target}", stmt.target, value, stmt.line)
            self._keep_references_good(stmt, value)
        # Only now: a refused value leaves a checked reference standing.
        self._let_go_of_references(stmt.target)
        # Check if target is a scene property (e.g. "corridor.description")
        if len(parts) == 2 and parts[0] in self.scenes:
            scene_name, prop = parts
            if prop == "exits":
                # Parse exits as a list: "courtyard entrance" → ["courtyard", "entrance"]
                if isinstance(value, str):
                    self.scenes[scene_name]["exits"] = value.split()
                else:
                    self.scenes[scene_name]["exits"] = value
            else:
                self.scenes[scene_name][prop] = value
            return
        self._set_path(stmt.target, value)

    def _read_spaced_target(self, stmt: SetStatement) -> SetStatement:
        """`set big box to 1`: the box of big, or the thing called big_box?

        The room decides when it can. When it can't (both are there, or
        neither is) the guess is the box of big, as it always was, and the
        reply says how the line was read; a strict room refuses to guess
        (Roger, 2 Dec).
        """
        from dataclasses import replace

        words = stmt.target.split(".")
        joined = "_".join(words)
        owner = words[0] in self.scenes or isinstance(self.state.get(words[0]), dict)
        named = joined in self.state
        if owner and not named:
            return replace(stmt, spaced=False)
        if named and not owner:
            return replace(stmt, target=joined, spaced=False)
        spoken = " ".join(words)
        what = f"{stmt.target} (the {' '.join(words[1:])} of {words[0]})"
        if self.strict:
            where = f" (line {stmt.line})" if stmt.line else ""
            raise RoshValueError(
                f'set {spoken}{where}: this room is strict, and "{spoken}" could mean '
                f"{what} or a thing called {joined}, so nothing changed. "
                f"Write {stmt.target} or {joined}."
            )
        also = f"; there is also a thing called {joined}" if named else ""
        self.output.write(
            f'Read "{spoken}" as {what}{also}. To say which you mean, write {stmt.target} or {joined}.\n'
        )
        return replace(stmt, spaced=False)

    def references_into(self, name: str) -> list[str]:
        """What points at this name or at anything inside it, from outside it."""
        if name.split(".")[0] in self._temporary_names:
            return []
        inside = name + "."
        return sorted(
            held for held, target in self.references.items()
            if (target == name or target.startswith(inside))
            and held != name and not held.startswith(inside)
        )

    def _let_go_of_references(self, name: str) -> None:
        """This name and anything inside it stop pointing at anything."""
        inside = name + "."
        for held in [h for h in self.references if h == name or h.startswith(inside)]:
            del self.references[held]

    def _enter_temporary(self, names: list[str]) -> dict[str, str]:
        kept = {held: target for held, target in self.references.items()
                if any(held == name or held.startswith(name + ".") for name in names)}
        self._temporary_names.extend(names)
        return kept

    def _leave_temporary(self, names: list[str], kept: dict[str, str]) -> None:
        """After the values are back: what they held is theirs again, and a
        reference made to the temporary name itself goes with it."""
        for name in names:
            self._temporary_names.remove(name)
            self._let_go_of_references(name)
        self.references.update(kept)
        for name in names:
            if name in self._temporary_names or isinstance(self._resolve(name), dict):
                continue
            for held, target in list(self.references.items()):
                if target == name or target.startswith(name + "."):
                    del self.references[held]

    def _held_at(self, path: str) -> Any:
        root, _, rest = path.partition(".")
        return self.scenes[root].get(rest) if rest and root in self.scenes else self._resolve(path)

    def prune_references(self) -> None:
        """For a change made from outside the language (a reset, a raw message):
        a reference that no longer holds is no longer one. The value stays, as text."""
        for held, target in list(self.references.items()):
            if self._held_at(held) != target or not isinstance(self._resolve(target), dict):
                del self.references[held]

    def _refuse_if_referred_to(self, name: str, what: str, line: int = 0, referrers: list[str] | None = None) -> None:
        referrers = self.references_into(name) if referrers is None else referrers
        if referrers:
            where = f" (line {line})" if line else ""
            raise KeyError(
                f"can't {what}{where}: {', '.join(referrers)} still refer"
                f"{'s' if len(referrers) == 1 else ''} to it. Change or remove "
                f"{'that' if len(referrers) == 1 else 'those'} first."
            )

    def _keep_references_good(self, stmt: SetStatement, value: Any) -> None:
        """`set b to nothing` must not take away what a reference points at, and
        replacing b must not take away anything inside it that one points at."""
        target, line = stmt.target, getattr(stmt, "line", 0)
        if value is None:
            self._refuse_if_referred_to(target, f"set {target} to nothing", line)
            return
        inside = target + "."
        self._refuse_if_referred_to(target, f"replace {target}", line, [
            r for r in self.references_into(target) if self.references[r].startswith(inside)])

    def _keep_parents(
        self, who: str, target: str, line: int, bound: dict[str, Any] | None = None,
    ) -> None:
        """Writing `n.x` must not turn a value held by n into a thing.

        `bound` holds values about to be written, so not in state yet.
        """
        where = f" (line {line})" if line else ""
        parts = target.split(".")
        for end in range(1, len(parts)):
            above = ".".join(parts[:end])
            held = bound[above] if bound and above in bound else self._resolve(above)
            if held is not None and not isinstance(held, dict):
                raise RoshValueError(
                    f"{who}{where}: {above} holds {_kind_of(held)}, so it can't have a "
                    f".{parts[end]}. Use a new name, or set {above} to nothing first."
                )

    def _keep_kind(self, who: str, target: str, value: Any, line: int) -> None:
        """The first value fixes what kind of thing a name holds.

        `set x to nothing` frees the name. Counting numbers and fractions are
        one kind. `who` says which line is refused.
        """
        self._keep_parents(who, target, line)
        held = self._resolve(target)
        if held is None or value is None or _kind_of(held) == _kind_of(value):
            return
        where = f" (line {line})" if line else ""
        raise RoshValueError(
            f"{who}{where}: {target} holds {_kind_of(held)}, so it can't take "
            f"{_kind_of(value)}. Use a new name, or set {target} to nothing first."
        )

    def _set_path(self, key: str, value: Any) -> None:
        """Set a value at a dotted key path, creating parent dicts as needed."""
        parts = key.split(".")
        if len(parts) == 1:
            self.state[parts[0]] = value
        else:
            obj = self.state
            for part in parts[:-1]:
                if part not in obj or not isinstance(obj[part], dict):
                    obj[part] = {}
                obj = obj[part]
            obj[parts[-1]] = value

    def _capture_result(
        self,
        into: str,
        result: list[dict[str, Any]],
        *,
        line: int,
        unwrap_single: bool = False,
    ) -> None:
        """Store a structured command result under `into` when requested."""
        if not into:
            return
        value: Any = result
        if unwrap_single and len(result) == 1 and "value" in result[0]:
            value = result[0]["value"]
        self._keep_kind(f"into {into}", into, value, line)
        self.state[into] = value

    def _delete_path(self, key: str) -> None:
        """Delete a dotted key path if it exists."""
        parts = key.split(".")
        obj: Any = self.state
        for part in parts[:-1]:
            if not isinstance(obj, dict) or part not in obj:
                return
            obj = obj[part]
        if isinstance(obj, dict):
            obj.pop(parts[-1], None)

    def _exec_get(self, stmt: GetStatement) -> list[dict[str, Any]]:
        target = stmt.target.strip()

        # get count of <list>
        if target.startswith("count of "):
            list_name = target[len("count of "):].strip()
            lst = self._resolve(list_name)
            count = len(lst) if isinstance(lst, list) else 0
            if stmt.into:  # before _count, so a refusal changes nothing
                self._keep_kind(f"into {stmt.into}", stmt.into, count, stmt.line)
            self.state["_count"] = count
            result = [{"key": "_count", "value": count}]
            self._capture_result(stmt.into, result, line=stmt.line, unwrap_single=True)
            return result

        # get all / get all <type>
        if target.startswith("all"):
            parts = target.split(None, 1)
            type_filter = parts[1] if len(parts) > 1 else None
            results = []
            for k, v in self.state.items():
                if k.startswith("_"):
                    continue
                t = _type_name(v)
                if type_filter and t != type_filter:
                    continue
                results.append({"key": k, "value": v, "type": t})
            self._capture_result(stmt.into, results, line=stmt.line)
            return results

        # get specific key
        val = self._resolve(target)
        if val is None and target not in self.state:
            # Check nested
            parts = target.split(".")
            obj: Any = self.state
            found = True
            for part in parts:
                if isinstance(obj, dict) and part in obj:
                    obj = obj[part]
                else:
                    found = False
                    break
            if not found:
                raise KeyError(f"Unknown key: {target!r}")
            val = obj

        result = [{"key": target, "value": val, "type": _type_name(val)}]
        self._capture_result(stmt.into, result, line=stmt.line, unwrap_single=True)
        return result

    def _exec_say(self, stmt: SayStatement) -> None:
        text = self._interpolate(stmt.text)
        self.output.write(text + "\n")
        self.state["_last_said"] = text
        self.state["_say_count"] = self.state.get("_say_count", 0) + 1
        self.send("say", text=text)

    def _exec_send_stmt(self, stmt: SendStatement) -> None:
        payload = {k: self._coerce(v) for k, v in stmt.payload.items()}
        try:
            self.send(stmt.event, **payload)
        except KeyError as exc:
            # send() refuses an undeclared event; say which line sent it (1 Dec).
            text = exc.args[0] if exc.args else ""
            if (isinstance(text, str) and text.startswith(f"Undeclared event: {stmt.event!r}.")
                    and stmt.line and "(line " not in text):
                raise KeyError(text.rstrip(".") + f"{_at(stmt.line)}.") from None
            raise

    def _exec_event(self, stmt: EventStatement) -> None:
        # Idempotent: widgets may auto-declare events that the game also declares
        self.event_registry[stmt.name] = list(stmt.payload_fields)

    def _exec_on(self, stmt: OnStatement) -> None:
        self.listeners.setdefault(stmt.event, []).append(stmt)

    def _exec_go(self, stmt: GoStatement) -> None:
        target = stmt.target.strip()

        if target == "back":
            prev = self.state.get("_prev_scene")
            if not prev:
                raise KeyError("No previous scene to go back to")
            target = prev

        if target not in self.scenes:
            available = list(self.scenes.keys())
            raise KeyError(
                f"Scene {target!r} not found. Available: {available}"
            )

        current = self.state.get("_scene", "")

        # Check exits restriction
        if current and current in self.scenes:
            current_scene = self.scenes[current]
            exits = current_scene.get("exits")
            if exits is not None and target not in exits:
                raise KeyError(
                    f"Cannot go to {target!r} from {current!r}. "
                    f"Available exits: {exits}"
                )

        # Fire scene_exit
        if current:
            self.send("scene_exit", scene=current)

        # A scene sets names as it's entered: it mustn't take away what a reference needs.
        for name, value in self.scenes[target].items():
            if name != "exits" and not isinstance(value, dict):
                self._refuse_if_referred_to(name, f"go to {target}, which changes {name}")

        # Update state
        self.state["_prev_scene"] = current
        self.state["_scene"] = target

        # Apply scene overrides
        scene_data = self.scenes[target]
        for k, v in scene_data.items():
            if k not in ("exits",):
                self._let_go_of_references(k)
                self.state[k] = v

        # Fire scene_enter
        self.send("scene_enter", scene=target)

    def _exec_look(self, stmt: LookStatement) -> list[dict[str, Any]]:
        target = stmt.target.strip() if stmt.target else ""
        if stmt.into:
            # Every look gives a list; refuse before it prints anything.
            self._keep_kind(f"into {stmt.into}", stmt.into, [], stmt.line)

        if target == "programme":
            result = self._look_programme()
            self._capture_result(stmt.into, result, line=stmt.line)
            return result

        if target == "components":
            result = self._look_components()
            self._capture_result(stmt.into, result, line=stmt.line)
            return result

        if target:
            # Look at specific object/field
            val = self._resolve(target)
            if val is None:
                raise KeyError(f"Unknown: {target!r}")
            result = [{"key": target, "value": val, "type": _type_name(val)}]
            self._capture_result(stmt.into, result, line=stmt.line)
            return result

        # Full scene inspection
        result: list[dict[str, Any]] = []
        scene_name = self.state.get("_scene", "")
        if scene_name:
            result.append({"key": "_scene", "value": scene_name, "type": "str"})
            if scene_name in self.scenes:
                scene = self.scenes[scene_name]
                desc = scene.get("description") or scene.get("room_description", "")
                if desc:
                    result.append({"key": "description", "value": desc, "type": "str"})
                exits = scene.get("exits")
                if exits is not None:
                    result.append({"key": "exits", "value": exits, "type": "list"})

        # Non-internal state
        for k, v in self.state.items():
            if k.startswith("_"):
                continue
            result.append({"key": k, "value": v, "type": _type_name(v)})

        # Write scene info to output
        if scene_name:
            self.output.write(f"[{scene_name}]\n")
            if scene_name in self.scenes:
                desc = self.scenes[scene_name].get("description") or self.scenes[scene_name].get("room_description", "")
                if desc:
                    self.output.write(f"{desc}\n")
                exits = self.scenes[scene_name].get("exits")
                if exits:
                    self.output.write(f"Exits: {', '.join(exits)}\n")

        self._capture_result(stmt.into, result, line=stmt.line)
        return result

    def _look_programme(self) -> list[dict[str, Any]]:
        """Return the current programme's statements as structured data."""
        if self._programme is None:
            self.output.write("programme: no programme loaded\n")
            return []
        stmts = self._programme.statements
        result = [_stmt_to_dict(s) for s in stmts]
        semantic = [d for d in result if d["type"] not in ("blank", "comment")]
        self.output.write(f"programme ({len(stmts)} statements)\n")
        for i, rd in enumerate(result, 1):
            if rd["type"] in ("blank", "comment"):
                continue
            summary = _stmt_summary(rd)
            self.output.write(f"  {i:>3}  {rd['type']:<12}{summary}\n")
        return semantic

    def _look_components(self) -> list[dict[str, Any]]:
        """Return loaded component manifest — namespace, name, provides, exposes."""
        if not self.components:
            self.output.write("components: none loaded\n")
            return []
        self.output.write(f"components ({len(self.components)} loaded)\n")
        result: list[dict[str, Any]] = []
        for ns, info in sorted(self.components.items()):
            name = info["name"]
            alias_str = f" as {ns}" if info.get("alias") else ""
            desc = f" — {info['description']}" if info.get("description") else ""
            parts: list[str] = []
            if info.get("provides"):
                parts.append(f"provides: {' '.join(info['provides'])}")
            if info.get("exposes"):
                parts.append(f"exposes: {' '.join(info['exposes'])}")
            contract = f" [{', '.join(parts)}]" if parts else ""
            self.output.write(f"  {name}{alias_str}{desc}{contract}\n")
            result.append({"namespace": ns, **info})
        return result

    def _exec_connect(self, stmt: ConnectStatement) -> None:
        if not stmt.name:
            # List all connections
            return

        if stmt.url == "disconnect":
            if stmt.name not in self.connections:
                raise KeyError(f"Connection {stmt.name!r} not found")
            del self.connections[stmt.name]
        elif stmt.url:
            self.connections[stmt.name] = stmt.url
        # No url and not disconnect = list (name only, no-op for now)

    def _exec_forget(self, stmt: ForgetStatement) -> None:
        name, _, prop = stmt.target.rpartition(".")
        if not isinstance(self._resolve(name), dict):
            where = f" (line {stmt.line})" if getattr(stmt, "line", 0) else ""
            raise KeyError(f"forget {stmt.target}{where}: there's no object '{name}'.")
        self._refuse_if_referred_to(stmt.target, f"forget {stmt.target}", getattr(stmt, "line", 0))
        self._let_go_of_references(stmt.target)
        self._delete_path(stmt.target)

    def _exec_destroy(self, stmt: DestroyStatement) -> None:
        name = stmt.name
        # Something still points at it: destroying it would leave that
        # reference pointing at nothing, so refuse and say what refers to it.
        self._refuse_if_referred_to(name, f"destroy '{name}'", getattr(stmt, "line", 0))
        self._let_go_of_references(name)
        # Handle dotted paths (e.g. widget.object)
        parts = name.split(".")
        if len(parts) == 1:
            existed = name in self.state
            if existed:
                del self.state[name]
        else:
            obj = self.state
            existed = True
            for part in parts[:-1]:
                if isinstance(obj, dict) and part in obj:
                    obj = obj[part]
                else:
                    existed = False
                    break
            if existed and isinstance(obj, dict) and parts[-1] in obj:
                del obj[parts[-1]]
            else:
                existed = False
        # Fire destroy event (universal — no declaration needed)
        if existed:
            self.send("destroy", name=name)

    def _exec_sprite(self, stmt: SpriteStatement) -> None:
        # Navigate dotted names (e.g. "enemy-grid.e0_0") to the nested dict
        path = f"{stmt.name}.sprite"
        self._keep_kind(f"sprite {stmt.name}", path, stmt.description, stmt.line)
        self._set_path(path, stmt.description)

    def _exec_sound(self, stmt: SoundStatement) -> None:
        # Store in audio registry
        self.audio_registry[stmt.name] = stmt.description

    def _exec_play(self, stmt: PlayStatement) -> None:
        # Stub — no-op without adapter. Sound must exist.
        if stmt.sound not in self.audio_registry:
            return  # no-op if sound doesn't exist

    def _exec_animate(self, stmt: AnimateStatement) -> None:
        """Record animation metadata for the web/phaser targets to pick up."""
        self.animation_registry[stmt.name] = {
            "sheet": stmt.sheet,
            "frames": stmt.frames,
            "speed": stmt.speed,
            "mode": stmt.mode,
        }

    def _exec_if(self, stmt: IfStatement) -> None:
        """Execute an if/else block."""
        if self._eval_condition(stmt.condition, strict=True, line=stmt.line):
            for s in stmt.then_body:
                self.execute(s)
        else:
            for s in stmt.else_body:
                self.execute(s)

    def _exec_do(self, stmt: DoStatement) -> None:
        """Execute a user-defined function, binding named args as local state."""
        name = stmt.name
        if name not in self.functions:
            raise KeyError(f"do{_at(stmt.line)}: nothing called {name!r} has been defined")
        self.functions_called.append(name)
        if name in self._call_stack:
            raise RuntimeError(f"Recursive call to {name!r} is not allowed{_at(stmt.line)}")

        # Bind params: save current state values, set to resolved arg values
        params = self._function_params.get(name, [])
        _MISSING = object()
        saved: dict[str, Any] = {}
        # All worked out first, so one that fails has changed nothing, and none
        # sees another's new value; the compiled code does the same.
        values = {param: self._value_on_line(param, stmt.args[param], stmt.line) if param in stmt.args else None
                  for param in params}
        bound: dict[str, Any] = {}
        for param in params:
            self._keep_parents(f"do {name}", param, stmt.line, bound)
            bound[param] = values[param]
        kept = self._enter_temporary(list(params))
        for param in params:
            saved[param] = self._resolve(param) if self._key_exists(param) else _MISSING
            self._set_path(param, values[param])

        self._call_stack.add(name)
        try:
            for s in self.functions[name]:
                self.execute(s)
        finally:
            self._call_stack.discard(name)
            # Restore saved state
            for param, prev in saved.items():
                if prev is _MISSING:
                    self._delete_path(param)
                else:
                    self._set_path(param, prev)
            self._leave_temporary(list(params), kept)

    _MAX_REPEAT = 10_000

    def _exec_repeat(self, stmt: RepeatStatement) -> None:
        """Execute a counted repeat loop."""
        # Resolve count — literal int or state variable
        try:
            count = int(stmt.count)
        except ValueError:
            val = self._resolve(stmt.count)
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                count = int(val)
            else:
                raise ValueError(f"repeat {stmt.count}{_at(stmt.line)}: that isn't a number of times")

        if count <= 0:
            return

        # Stopping quietly at the limit looked like finishing (#38).
        if count > self._MAX_REPEAT:
            raise ValueError(
                f"repeat {count:,}{_at(stmt.line)}: the most a loop can run is {self._MAX_REPEAT:,} times")

        had_var = stmt.var in self.state if stmt.var else False
        old_val = self.state.get(stmt.var) if stmt.var else None
        kept = self._enter_temporary([stmt.var] if stmt.var else [])

        try:
            for i in range(1, count + 1):
                if stmt.var:
                    self.state[stmt.var] = i
                for s in stmt.body:
                    self.execute(s)
        finally:
            if stmt.var:
                if had_var:
                    self.state[stmt.var] = old_val
                else:
                    self.state.pop(stmt.var, None)
            self._leave_temporary([stmt.var] if stmt.var else [], kept)

    _MAX_FOREACH = 10_000

    def _exec_add(self, stmt: AddStatement) -> None:
        """Append an item to a list."""
        item = self._value_on_line(stmt.item, stmt.item, stmt.line)
        if isinstance(item, (list, dict)):
            # `add items to items` made a list inside itself, which then broke
            # everything that reads the room.
            raise ValueError(
                f"a list can hold text and numbers, not {stmt.item}, which isn't one value{_at(stmt.line)}")
        if isinstance(item, str) and len(item) > self._MAX_LIST_ITEM:
            raise ValueError(f"a list item can be up to {self._MAX_LIST_ITEM:,} characters{_at(stmt.line)}")
        lst = self._resolve(stmt.target)
        if lst is None and "." not in stmt.target:
            # The reference's own example: `add "Alice" to visitors` starts the list.
            lst = self.state[stmt.target] = []
        if not isinstance(lst, list):
            raise KeyError(f"add{_at(stmt.line)}: {stmt.target!r} is not a list")
        if len(lst) >= self._MAX_LIST:
            raise ValueError(f"{stmt.target} already has {self._MAX_LIST:,} items, "
                             f"which is as many as a list can hold{_at(stmt.line)}")
        lst.append(item)

    def _exec_remove(self, stmt: RemoveStatement) -> None:
        """Remove first occurrence of an item from a list (no-op if not found)."""
        item = self._value_on_line(stmt.item, stmt.item, stmt.line)
        lst = self._resolve(stmt.target)
        if not isinstance(lst, list):
            return
        try:
            lst.remove(item)
        except ValueError:
            pass

    def _exec_foreach(self, stmt: ForEachStatement) -> None:
        """Iterate over a list, binding each item to var."""
        lst = self._resolve(stmt.target)
        if not isinstance(lst, list):
            raise KeyError(f"for each{_at(stmt.line)}: {stmt.target!r} is not a list")
        _MISSING = object()
        saved = self.state.get(stmt.var, _MISSING)
        kept = self._enter_temporary([stmt.var])
        try:
            for item in list(lst)[: self._MAX_FOREACH]:
                self.state[stmt.var] = item
                for s in stmt.body:
                    self.execute(s)
        finally:
            if saved is _MISSING:
                self.state.pop(stmt.var, None)
            else:
                self.state[stmt.var] = saved
            self._leave_temporary([stmt.var], kept)

    def _exec_use(self, stmt: UseStatement) -> None:
        """Load a widget: find, namespace-prefix, apply config, execute."""
        from rosh_lang.core.widgets import find_widget, load_widget, parse_metadata

        stmts = load_widget(
            stmt.name,
            config=stmt.config if stmt.config else None,
            namespace=stmt.alias,
            search_paths=self.search_paths,
        )
        if not stmts:
            return

        # Register component in the loaded-components manifest.
        ns = stmt.alias or stmt.name
        path = find_widget(stmt.name, self.search_paths)
        if path is not None:
            meta = parse_metadata(path)
            self.components[ns] = {
                "name": stmt.name,
                "alias": stmt.alias,
                "description": meta.get("description", ""),
                "provides": meta.get("provides", []),
                "exposes": meta.get("exposes", []),
            }

        # Run the loaded statements as a mini-programme
        # (handles when/end block collection correctly)
        self.run(Programme(statements=stmts))

    # ── listener execution ────────────────────────────────────

    def _fire_listener(self, listener: OnStatement) -> None:
        """Execute a single on-listener."""
        # Check condition if present
        if listener.condition:
            # `5 < big box set ...` reads as `5 < big`, then an action `box` that
            # does nothing: quiet there would hide the rule for good.
            if not self._eval_condition(listener.condition, strict=True, line=listener.line,
                                        may_wait=listener.action in ON_ACTIONS):
                return

        action = listener.action
        args = listener.args

        if action == "set":
            # Parse "target to value" from args
            if " to " in args:
                t, v = args.split(" to ", 1)
                target = t.strip()
                if "." not in target and " " in target:
                    target = ".".join(target.split())
                stmt = SetStatement(target=target, value=v.strip(), line=listener.line)
                self._exec_set(stmt)
            else:
                tokens = args.split()
                if len(tokens) >= 2:
                    stmt = SetStatement(target=tokens[0], value=tokens[-1], line=listener.line)
                    self._exec_set(stmt)
        elif action == "send":
            if args.strip():
                # Read as `send` on its own line reads: the payload used to be lost.
                from rosh_lang.core.parser import _parse_send
                self._exec_send_stmt(_parse_send("send " + args.strip(), line=listener.line, source="<on>"))
        # Read as the parser reads `say` and `print` on their own line: in the
        # one-line form, `on e say "hello"` said the quote marks too (BUGS.md 26 Oct).
        elif action == "carry":
            from rosh_lang.core.parser import _parse_carry
            self.execute(_parse_carry("carry " + args.strip(), line=listener.line, source="<on>"))
        elif action == "say":
            from rosh_lang.core.parser import _parse_say
            self._exec_say(_parse_say("say " + args.strip(), line=listener.line, source="<on>"))
        elif action == "print":
            from rosh_lang.core.parser import _parse_print
            self._exec_print(_parse_print("print " + args.strip(), line=listener.line, source="<on>"))
        elif action == "destroy":
            name = args.strip()
            if name:
                self._exec_destroy(DestroyStatement(name=name, line=listener.line))
        elif action == "do":
            func_name = args.strip().split()[0] if args.strip() else ""
            if func_name:
                self._exec_do(DoStatement(name=func_name, line=listener.line))
        elif action == "play":
            sound = args.strip().split()[0] if args.strip() else ""
            if sound:
                self._exec_play(PlayStatement(sound=sound, mode="", line=listener.line))

    def _eval_condition(self, condition: str, strict: bool = False, line: int = 0,
                        may_wait: bool = True) -> bool:
        """Evaluate a simple condition: field op value.

        Strict for `if`: asking whether nothing is more than 1, or whether text
        is more than a number, is an error. No value at all
        is quietly false in a listener's condition or inside a handler, which may
        be waiting for state not set yet. `==` and `!=` always have an answer.
        """
        carried = re.fullmatch(r"""(not )?carrying (["']?)([A-Za-z0-9_][A-Za-z0-9_-]*)\2""", condition, re.I)
        if carried:
            if self.carry_context is None:
                print("There is no one to carry for outside a shared room.", file=self.output)
                return False
            if not self._send_depth:
                raise ValueError(f"carrying belongs inside a rule, for whoever caused it{_at(line)}.")
            has_thing = self.carry_context("carrying", carried.group(3))
            return not has_thing if carried.group(1) else has_thing
        # `when "a b" == t` split the quoted text at its space and never
        # fired (noted 30 Nov): quoted text on the left is kept whole.
        quoted_left = re.match(r"""("[^"]*"|'[^']*')\s+(\S+)\s+(.+)$""", condition)
        if quoted_left:
            parts = list(quoted_left.groups())
        else:
            parts = condition.split(None, 2)
        if len(parts) != 3:
            return False
        field, op, raw_value = parts[0], parts[1], parts[2]
        # The left side may be a number or text too. `if 5 < v` looked up
        # something called "5", found nothing, and was quietly false.
        current = self._resolve_atom(field)

        # nothing comparisons: work whether or not field is in state.
        # A bare `null` means the same (JSON's word); the quoted "null" is text.
        if raw_value.lower() in ("nothing", "none", "null"):
            if op == "==":
                return current is None
            if op == "!=":
                return current is not None
            if strict and not self._send_depth:
                raise ValueError(f"if {condition}{_at(line)}: nothing has no order, so that can't be worked out")
            return False

        # All other comparisons: missing field means condition fails, and
        # something with no value is different from 1, as == says it isn't 1.
        if current is None:
            if op == "!=":
                return True
            if strict and not self._send_depth and op in (">", "<", ">=", "<="):
                raise ValueError(
                    f"{field} has no value yet, so if {condition} can't be worked out{_at(line)}. Set it first."
                )
            return False

        target_val = self._coerce(raw_value)
        # `if a > b` compares with b's value when there is a b; a bare word
        # with no value stays text, as in `if phase == playing`.
        if isinstance(target_val, str) and raw_value == target_val:
            known = self._resolve(raw_value)
            if known is not None:
                target_val = known
            elif (
                may_wait
                and op in (">", "<", ">=", "<=")
                and (not strict or self._send_depth)
                and all(_NAME_RE.match(part) for part in raw_value.split("."))
                # Set to nothing, or never set where text would not do. A bare
                # word beside text is still text, as in `word < pear`.
                and (self._key_exists(raw_value) or not isinstance(current, str))
            ):
                # No value on the right is quiet too, as on the left.
                return False
        try:
            if op == ">":
                return current > target_val
            if op == "<":
                return current < target_val
            if op == ">=":
                return current >= target_val
            if op == "<=":
                return current <= target_val
            if op == "==":
                return current == target_val
            if op == "!=":
                return current != target_val
        except TypeError:
            if strict:
                raise ValueError(
                    f"if {condition}{_at(line)}: can't compare {_kind_of(current)} with {_kind_of(target_val)}"
                ) from None
            return False
        return False

    # ── set value evaluation ──────────────────────────────────

    def _value_on_line(self, target: str, raw: str, line: int) -> Any:
        """The value for `add`, `remove` or `do`: a refusal names the line."""
        try:
            return self._eval_set_value(target, raw)
        except ValueError as exc:
            raise type(exc)(f"{exc}{_at(line)}") from None

    def _eval_set_value(self, target: str, raw: str) -> Any:
        """A set's value, within the limits everything held must fit."""
        value = self._eval_unbounded_value(target, raw)
        if isinstance(value, float) and not math.isfinite(value):
            # `set m.name to nan` is a word; `set m.x to 1e309` is a number too big.
            # Infinity can't cross the wire: browsers can't read that message.
            if not any(c.isdigit() for c in raw) and " " not in raw.strip():
                return raw
            raise ValueError(f"{raw} is too big a number to keep")
        return self._bounded(value)

    def _eval_unbounded_value(self, target: str, raw: str) -> Any:
        """Evaluate the value for a set statement.

        Order: nothing → quoted string → count-of → random → clamp → arithmetic → int → float → raw string.
        """
        # nothing: explicit absence value. A bare `null` (JSON's word) used to
        # be stored as the text "null", indistinguishable from it (15 Oct).
        if raw.lower() in ("nothing", "none", "null"):
            return None

        # count of <list>: set n to count of visitors
        if raw.startswith("count of "):
            list_name = raw[len("count of "):].strip()
            lst = self._resolve(list_name)
            return len(lst) if isinstance(lst, list) else 0

        # Quoted string; `"a" + "b"` starts and ends with a quote but is two.
        if raw.startswith('"') and raw.endswith('"') and len(self._split_chain(raw)) == 1:
            return unquote(raw[1:-1])
        if raw.startswith("'") and raw.endswith("'"):
            return raw[1:-1]

        # A list written out: ["p", "q"], [1, 2.5, true, null]. It used to be
        # stored as the text '["p", "q"]', so `count of` it was 0 (15 Oct).
        # Written as JSON writes lists; a malformed one is an error, not text.
        if raw.startswith("[") and raw.endswith("]"):
            try:
                items = json.loads(raw)
            except ValueError:
                raise ValueError(
                    f"can't read {raw} as a list: write it like [\"a\", \"b\", 3], "
                    f"with quoted text, commas between items and no trailing comma"
                ) from None
            if not isinstance(items, list) or any(isinstance(i, (list, dict)) for i in items):
                raise ValueError(
                    f"{raw}: a list can hold text, numbers, true, false and null, "
                    f"but not lists or objects inside it"
                )
            if len(items) > self._MAX_LIST:
                raise ValueError(f"a list can hold up to {self._MAX_LIST:,} items")
            if any(isinstance(i, float) and not math.isfinite(i) for i in items):
                raise ValueError(f"{raw[:80]}: a number in that list is too big to keep")
            if any(isinstance(i, str) and len(i) > self._MAX_LIST_ITEM for i in items):
                raise ValueError(f"a list item can be up to {self._MAX_LIST_ITEM:,} characters")
            return items

        # Random: "random" or "random min max"
        if raw == "random":
            return random.random()
        if raw.startswith("random "):
            parts = raw.split()
            if len(parts) == 3:
                try:
                    lo, hi = float(parts[1]), float(parts[2])
                    return lo + random.random() * (hi - lo)
                except ValueError:
                    pass

        # Clamp: "clamp field min max"
        if raw.startswith("clamp "):
            parts = raw.split()
            if len(parts) == 4:
                val = self._resolve(parts[1])
                if isinstance(val, (int, float)):
                    try:
                        lo, hi = float(parts[2]), float(parts[3])
                        return max(lo, min(hi, val))
                    except ValueError:
                        pass

        # Expression: <atom> <op> <atom>
        arith = self._try_arithmetic(raw)
        if arith is not None:
            return arith

        # "ball.width * 1.25" (relative resize, etc.) looks like an
        # arithmetic expression but _try_arithmetic returned None because
        # an operand — typically a property that hasn't been explicitly
        # set yet — couldn't be resolved to a number. Falling through to
        # the raw-text fallback below would silently store the literal,
        # un-evaluated source ("ball.width * 1.25") as the property's
        # value instead of a number, with nothing signalling the failure.
        # An operand with no value is an error that names it. So is anything
        # else that can't be worked out, such as text times a number.
        if self._looks_like_expression(raw):
            missing = self._operand_without_value(raw)
            if missing is not None:
                raise ValueError(
                    f"{missing} has no value yet, so {raw} can't be worked out. "
                    f"Set it first, or put text in quotes."
                )
            raise ValueError(f"can't work out {raw}: only numbers can use - * and /, and only + joins text")

        # Integer
        try:
            return int(raw)
        except ValueError:
            pass

        # Float
        try:
            return float(raw)
        except ValueError:
            pass

        # Boolean
        if raw.lower() == "true":
            return True
        if raw.lower() == "false":
            return False

        # Variable reference: resolve name or dotted name from state (scalars only)
        resolved = self._resolve(raw)
        if resolved is not None and not isinstance(resolved, dict):
            return resolved

        return raw

    def _resolve_atom(self, raw: str) -> Any | None:
        """Resolve a single expression atom to a Python value.

        Handles: quoted strings, booleans, integers, floats, state references.
        Returns None if the atom cannot be resolved (e.g. unknown state key).
        """
        if raw.startswith('"') and raw.endswith('"'):
            return unquote(raw[1:-1])
        if raw.startswith("'") and raw.endswith("'"):
            return raw[1:-1]
        if raw.lower() == "true":
            return True
        if raw.lower() == "false":
            return False
        try:
            return int(raw)
        except ValueError:
            pass
        try:
            return float(raw)
        except ValueError:
            pass
        return self._resolve(raw)

    # A value can grow by itself in a loop, and one line can name any number of
    # operands, so both are bounded: the step budget counts statements, not bytes.
    _MAX_TEXT = 100_000
    _MAX_NUMBER_BITS = 1024
    _MAX_OPERANDS = 64
    _MAX_LIST = 10_000
    _MAX_LIST_ITEM = 1_000

    @staticmethod
    def _split_chain(raw: str) -> list[str]:
        """[atom, op, atom, ...], split on ` + - * / ` outside double quotes.

        One pass with no regex: a suffix-scanning pattern here took over a second
        on one long line, on the shared server.
        """
        parts: list[str] = []
        start, i, quoted = 0, 0, False
        length = len(raw)
        while i < length:
            ch = raw[i]
            if quoted and ch == "\\":
                i += 2
                continue
            if ch == '"':
                quoted = not quoted
            elif (not quoted and ch == " " and i + 2 < length and raw[i + 1] in "+-*/" and raw[i + 2] == " "):
                parts += [raw[start:i], raw[i + 1]]
                i += 3
                start = i
                continue
            i += 1
        parts.append(raw[start:])
        return parts

    def _bounded(self, value: Any) -> Any:
        """Refuse a value too big to hold, before it can take the server with it."""
        if isinstance(value, str) and len(value) > self._MAX_TEXT:
            raise ValueError(f"that text is over {self._MAX_TEXT:,} characters, which is too long to keep")
        if isinstance(value, int) and not isinstance(value, bool) and value.bit_length() > self._MAX_NUMBER_BITS:
            raise ValueError("that number is too big to keep")
        return value

    @staticmethod
    def _as_text(value: Any) -> str:
        """A value joined into text: 1.0 reads 1, as it does on every other surface."""
        if isinstance(value, bool):
            return "true" if value else "false"
        if isinstance(value, float) and value.is_integer() and abs(value) < 1e15:
            return str(int(value))
        return str(value)

    def _eval_chain(self, raw: str, chain: list[str]) -> Any | None:
        """`a + 1 + 2`, `2 + 3 * 4`: more than one operator, * and / first.

        Taking one operator at a time left `set x to x + 1 + 1` quietly doing
        nothing. None means it can't be worked out, as for one operator.
        """
        if (len(chain) + 1) // 2 > self._MAX_OPERANDS:
            raise ValueError(f"that has over {self._MAX_OPERANDS} values to work out; split it over several lines")
        values: list[Any] = []
        for atom in chain[0::2]:
            value = self._resolve_atom(atom.strip())
            if value is None:
                raise ValueError(
                    f"{atom.strip()} has no value yet, so {raw} can't be worked out. "
                    f"Set it first, or put text in quotes."
                )
            values.append(value)
        ops = chain[1::2]
        if any(isinstance(v, str) for v in values):
            if set(ops) != {"+"}:
                return None
            return self._bounded("".join(self._as_text(v) for v in values))
        if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in values):
            return None
        reduced, pending = [values[0]], []
        for op, value in zip(ops, values[1:]):
            if op == "*":
                reduced[-1] = self._bounded(reduced[-1] * value)
            elif op == "/":
                if value == 0:
                    raise ValueError(f"can't work out {raw}: nothing can be divided by zero")
                reduced[-1] /= value
            else:
                pending.append(op)
                reduced.append(value)
        total = reduced[0]
        for op, value in zip(pending, reduced[1:]):
            total = total + value if op == "+" else total - value
        return self._bounded(total)

    def _try_arithmetic(self, raw: str) -> Any | None:
        """Evaluate a single binary expression: atom op atom.

        Operators tried in order — multi-char before single-char to avoid
        ambiguous splits (>= before >, <= before <):

          Comparisons: >= <= == !=  then  > <
          Arithmetic:  + - * /

        Arithmetic on non-numeric operands is a no-op (returns None).
        String concatenation: if either operand is a string, + joins them.
        Comparisons return Python bool (True/False).
        """
        chain = self._split_chain(raw)
        if (len(chain) > 3 or (len(chain) == 3 and '"' in raw)) and not any(f" {c} " in raw for c in (">=", "<=", "==", "!=", ">", "<")):
            return self._eval_chain(raw, chain)

        for op in self._ARITHMETIC_OPS:
            sep = f" {op} "
            if sep not in raw:
                continue
            parts = raw.split(sep, 1)
            left_raw = parts[0].strip()
            right_raw = parts[1].strip()

            left_val = self._resolve_atom(left_raw)
            right_val = self._resolve_atom(right_raw)

            if op == "+":
                # String concatenation if either side is a string
                if isinstance(left_val, str) or isinstance(right_val, str):
                    if left_val is None or right_val is None:
                        continue
                    return self._bounded(self._as_text(left_val) + self._as_text(right_val))
                # Numeric addition
                if isinstance(left_val, (int, float)) and isinstance(right_val, (int, float)):
                    return self._bounded(left_val + right_val)
                continue

            if op in ("-", "*", "/"):
                if not isinstance(left_val, (int, float)) or \
                   not isinstance(right_val, (int, float)):
                    continue
                if op == "-":
                    return self._bounded(left_val - right_val)
                if op == "*":
                    return self._bounded(left_val * right_val)
                if op == "/":
                    if right_val == 0:
                        raise ValueError(f"can't work out {raw}: nothing can be divided by zero")
                    return left_val / right_val

            if op in ("==", "!=", "<", ">", "<=", ">="):
                if left_val is None or right_val is None:
                    continue
                try:
                    if op == "==":
                        return left_val == right_val
                    if op == "!=":
                        return left_val != right_val
                    if op == "<":
                        return left_val < right_val
                    if op == ">":
                        return left_val > right_val
                    if op == "<=":
                        return left_val <= right_val
                    if op == ">=":
                        return left_val >= right_val
                except TypeError:
                    continue

        return None

    def _looks_like_expression(self, raw: str) -> bool:
        """True if raw contains one of the recognised binary operators.

        Used to tell apart the two reasons _try_arithmetic can return
        None: "not an expression at all" vs. "was an expression attempt
        that failed to resolve" — only the latter should avoid the
        raw-text fallback in _eval_set_value.
        """
        return any(f" {op} " in raw for op in self._ARITHMETIC_OPS)

    def _operand_without_value(self, raw: str) -> str | None:
        """The first operand of `raw` that resolves to nothing, or None."""
        for op in self._ARITHMETIC_OPS:
            sep = f" {op} "
            if sep in raw:
                left, right = (part.strip() for part in raw.split(sep, 1))
                for atom in (left, right):
                    # `1 + 2 + 3`: one operator at a time, so `2 + 3` isn't a
                    # value that's missing.
                    if self._looks_like_expression(atom):
                        return None
                    if self._resolve_atom(atom) is None:
                        return atom
                return None
        return None

    # ── helpers ────────────────────────────────────────────────

    def _interpolate(self, text: str) -> str:
        """Replace {name} and {obj.prop} with values from state."""

        def _replace(match: re.Match[str]) -> str:
            key = match.group(1)
            val = self._resolve(key)
            if val is None:
                # Explicitly set to nothing → empty string
                # Genuinely missing → keep template text for error visibility
                return "" if self._key_exists(key) else match.group(0)
            return str(val)

        return self._bounded(_INTERP_RE.sub(_replace, text))

    def _key_exists(self, key: str) -> bool:
        """Return True if key exists in state (even if its value is None)."""
        parts = key.split(".")
        obj: Any = self.state
        for i, part in enumerate(parts):
            if isinstance(obj, dict) and part in obj:
                if i == len(parts) - 1:
                    return True
                obj = obj[part]
            else:
                return False
        return False

    def _resolve(self, key: str) -> Any | None:
        """Look up a dotted key in state. Returns None if missing."""
        parts = key.split(".")
        obj: Any = self.state
        for part in parts:
            if isinstance(obj, dict) and part in obj:
                obj = obj[part]
            else:
                return None
        return obj

    @staticmethod
    def _coerce(value: str) -> Any:
        """Coerce a raw value string to a Python type."""
        if value.startswith('"') and value.endswith('"'):
            return unquote(value[1:-1])
        if value.startswith("'") and value.endswith("'"):
            return value[1:-1]
        try:
            return int(value)
        except ValueError:
            pass
        try:
            return float(value)
        except ValueError:
            pass
        if value.lower() == "true":
            return True
        if value.lower() == "false":
            return False
        return value


def _type_name(val: Any) -> str:
    """Return a Rosh type name for a Python value."""
    if isinstance(val, bool):
        return "bool"
    if isinstance(val, int):
        return "int"
    if isinstance(val, float):
        return "float"
    if isinstance(val, str):
        return "str"
    if isinstance(val, dict):
        return "object"
    if isinstance(val, list):
        return "list"
    return type(val).__name__


def _stmt_to_dict(stmt: Statement) -> dict[str, Any]:
    """Convert a statement to an inspectable dict for look programme."""
    if isinstance(stmt, SetStatement):
        return {"type": "set", "target": stmt.target, "value": stmt.value}
    if isinstance(stmt, ForgetStatement):
        return {"type": "forget", "target": stmt.target}
    if isinstance(stmt, CreateStatement):
        d: dict[str, Any] = {"type": "create", "kind": stmt.kind, "name": stmt.name}
        if stmt.parent:
            d["parent"] = stmt.parent
        return d
    if isinstance(stmt, PrintStatement):
        return {"type": "print", "text": stmt.text}
    if isinstance(stmt, SayStatement):
        return {"type": "say", "text": stmt.text}
    if isinstance(stmt, WhenStatement):
        d = {"type": "when", "event": stmt.event}
        if stmt.args:
            d["args"] = stmt.args
        return d
    if isinstance(stmt, OnStatement):
        d = {"type": "on", "event": stmt.event, "action": stmt.action, "args": stmt.args}
        if stmt.condition:
            d["condition"] = stmt.condition
        return d
    if isinstance(stmt, SendStatement):
        d = {"type": "send", "event": stmt.event}
        if stmt.payload:
            d["payload"] = stmt.payload
        return d
    if isinstance(stmt, EventStatement):
        return {"type": "event", "name": stmt.name, "fields": stmt.payload_fields}
    if isinstance(stmt, UseStatement):
        d = {"type": "use", "widget": stmt.name}
        if stmt.alias:
            d["alias"] = stmt.alias
        if stmt.config:
            d["config"] = stmt.config
        return d
    if isinstance(stmt, GoStatement):
        return {"type": "go", "target": stmt.target}
    if isinstance(stmt, LookStatement):
        d = {"type": "look"}
        if stmt.target:
            d["target"] = stmt.target
        if stmt.into:
            d["into"] = stmt.into
        return d
    if isinstance(stmt, GetStatement):
        d = {"type": "get", "target": stmt.target}
        if stmt.into:
            d["into"] = stmt.into
        return d
    if isinstance(stmt, DestroyStatement):
        return {"type": "destroy", "name": stmt.name}
    if isinstance(stmt, SpriteStatement):
        return {"type": "sprite", "name": stmt.name, "description": stmt.description}
    if isinstance(stmt, SoundStatement):
        return {"type": "sound", "name": stmt.name, "description": stmt.description}
    if isinstance(stmt, PlayStatement):
        d = {"type": "play", "name": stmt.sound}
        if stmt.mode:
            d["mode"] = stmt.mode
        return d
    if isinstance(stmt, BackgroundStatement):
        return {"type": "background", "value": stmt.value}
    if isinstance(stmt, AfterStatement):
        d = {"type": "after", "seconds": stmt.delay, "event": stmt.event}
        if stmt.payload:
            d["payload"] = stmt.payload
        return d
    if isinstance(stmt, AnimateStatement):
        return {"type": "animate", "name": stmt.name, "sheet": stmt.sheet,
                "frames": stmt.frames, "speed": stmt.speed, "mode": stmt.mode}
    if isinstance(stmt, IfStatement):
        return {"type": "if", "condition": stmt.condition}
    if isinstance(stmt, DefineStatement):
        d = {"type": "define", "name": stmt.name}
        if stmt.params:
            d["params"] = stmt.params
        return d
    if isinstance(stmt, DoStatement):
        d = {"type": "do", "name": stmt.name}
        if stmt.args:
            d["args"] = stmt.args
        return d
    if isinstance(stmt, RepeatStatement):
        d = {"type": "repeat", "count": stmt.count}
        if stmt.var:
            d["variable"] = stmt.var
        return d
    if isinstance(stmt, AddStatement):
        return {"type": "add", "item": stmt.item, "target": stmt.target}
    if isinstance(stmt, RemoveStatement):
        return {"type": "remove", "item": stmt.item, "target": stmt.target}
    if isinstance(stmt, ForEachStatement):
        return {"type": "foreach", "var": stmt.var, "target": stmt.target}
    if isinstance(stmt, EndStatement):
        return {"type": "end"}
    if isinstance(stmt, ConnectStatement):
        d = {"type": "connect", "name": stmt.name}
        if stmt.url:
            d["url"] = stmt.url
        return d
    if isinstance(stmt, (CommentStatement, BlankStatement)):
        return {"type": "comment" if isinstance(stmt, CommentStatement) else "blank"}
    if isinstance(stmt, ExtensionCommandStatement):
        return {"type": "extension", "keyword": stmt.verb, "args": stmt.args}
    return {"type": type(stmt).__name__.lower().replace("statement", "")}


def _stmt_summary(d: dict[str, Any]) -> str:
    """One-line human-readable summary of a statement dict."""
    t = d.get("type", "")
    if t == "set":
        return f"{d['target']} → {d['value']}"
    if t == "forget":
        return f"{d['target']} → (forgotten)"
    if t == "create":
        s = f"{d['kind']} {d['name']}"
        if d.get("parent"):
            s += f" from {d['parent']}"
        return s
    if t in ("print", "say"):
        return d.get("text", "")[:40]
    if t == "when":
        s = d["event"]
        if d.get("args"):
            s += " " + " ".join(str(a) for a in d["args"])
        return s
    if t == "on":
        s = f"{d['event']} → {d['action']} {d.get('args', '')}"
        if d.get("condition"):
            s += f" if {d['condition']}"
        return s
    if t == "send":
        s = d["event"]
        if d.get("payload"):
            s += " " + str(d["payload"])
        return s
    if t == "event":
        return d["name"]
    if t == "use":
        s = d["widget"]
        if d.get("alias"):
            s += f" as {d['alias']}"
        return s
    if t == "go":
        return d.get("target", "")
    if t in ("destroy", "define", "do"):
        return d.get("name", "")
    if t in ("sprite", "sound"):
        return f"{d['name']} \"{d.get('description', '')}\""
    if t == "play":
        s = d["name"]
        if d.get("mode"):
            s += f" {d['mode']}"
        return s
    if t == "look":
        s = d.get("target", "")
        if d.get("into"):
            s = f"{s} into {d['into']}".strip()
        return s
    if t == "get":
        s = d.get("target", "")
        if d.get("into"):
            s = f"{s} into {d['into']}".strip()
        return s
    if t == "background":
        return d.get("value", "")
    if t == "after":
        return f"{d['seconds']}s → {d['event']}"
    if t == "animate":
        return f"{d['name']} sheet={d['sheet']}"
    if t == "if":
        return d.get("condition", "")
    if t == "repeat":
        s = str(d.get("count", ""))
        if d.get("variable"):
            s += f" as {d['variable']}"
        return s
    if t == "connect":
        s = d.get("name", "")
        if d.get("url"):
            s += f" {d['url']}"
        return s
    if t == "extension":
        return f"{d.get('keyword', '')} {d.get('args', '')}".strip()
    return ""


def run(programme: Programme, output: TextIO = sys.stdout) -> Runtime:
    """Convenience: execute a programme and return the runtime."""
    rt = Runtime(output=output)
    rt.run(programme)
    return rt
