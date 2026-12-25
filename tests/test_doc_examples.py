"""Run the Rosh examples in LANGUAGE.md and README.md.

Blocks are read from the pages themselves, so an edited example is the one
tested. Every ```rosh block is parsed and compiled; the tests below then add the
setup a fragment needs, send the events it waits for, and check the end state.

Notes, not asserted because the pages and conformance cases don't settle them:

- `get player` and bare `look` show nothing from a file or `rosh -c` (the REPL
  shows them). LANGUAGE.md says "query and print"; conformance case `get` says
  what get and look display is the surface's job.
- Compiled JS refuses LANGUAGE.md's `for each` after `get all into items`
  ("'items' is not a list"); the Look section calls capture "terminal/REPL-first".
- `after 3 send timeout` does nothing in the terminal; the page doesn't say
  which targets wait.
"""

from __future__ import annotations

import io
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from rosh_lang.__main__ import main
from rosh_lang.core.parser import ParseError, parse_file, parse_string
from rosh_lang.core.runtime import Runtime
from rosh_lang.media.asset_registry import get_bundled_manifest_path, load_bundled_registry
from rosh_lang.targets._js_codegen import compile_programme
from rosh_lang.targets._js_runtime import JS_RUNTIME

ROOT = Path(__file__).resolve().parents[1]
LIBRARY = ROOT / "src" / "rosh_lang" / "library"
PAGES = {name: (ROOT / name).read_text(encoding="utf-8")
         for name in ("LANGUAGE.md", "README.md")}
BLOCKS = [
    (name, text[: match.start()].count("\n") + 2, match.group(1))
    for name, text in PAGES.items()
    for match in re.finditer(r"^```rosh\n(.*?)^```$", text, re.M | re.S)
]
SYNTAX_TEMPLATE = "use <widget> [key value ...]\n"
SPACE = [("keydown", {"key": " "})]
FRAMES = [("update", {"dt": 0.016})] * 3
HIT = [("collision", {"a": "bullet.b0", "b": "enemy"})]


def block(page: str, marker: str) -> str:
    """The one ```rosh block on a page that contains marker."""
    found = [src for name, _, src in BLOCKS if name == page and marker in src]
    assert len(found) == 1, f"{page}: {len(found)} blocks contain {marker!r}"
    return found[0]


def lang(marker: str) -> str:
    return block("LANGUAGE.md", marker)


def readme(marker: str) -> str:
    return block("README.md", marker)


def py(source: str, events=()):
    output = io.StringIO()
    runtime = Runtime(output=output)
    runtime.run(parse_string(source))
    for event, payload in events:
        runtime.send(event, **payload)
    return runtime, output.getvalue()


def js(source: str, events=(), target: str = "web", wait_ms: int = 0) -> dict:
    """Run compiled JavaScript in node. Sounds are recorded, not played."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is required for compiled example tests")
    compiled = compile_programme(parse_string(source), target=target)
    sends = "".join(
        f"rosh.send({json.dumps(event)}, {json.dumps(payload)});\n"
        for event, payload in events
    )
    script = r'''
const output = {textContent: "", style: {}};
const canvas = {querySelectorAll() { return []; }, addEventListener() {}};
const document = {
  getElementById(id) { return id === "output" ? output : canvas; },
  addEventListener() {}
};
''' + JS_RUNTIME + r'''
const played = [];
rosh.playAudio = function(name, mode) { played.push([name, mode]); };
let error = null;
try {
rosh.runWithBudget(function() {
''' + compiled.init_code + "\n" + compiled.handler_code + r'''
});
rosh.send("start", {});
''' + sends + r'''
} catch (e) { error = e.message; }
setTimeout(function() {
  console.log(JSON.stringify({state: rosh.state, output: output.textContent, error, played}));
  process.exit(0);
}, ''' + str(wait_ms) + ");\n"
    done = subprocess.run(
        [node], input=script, text=True, capture_output=True, check=True, timeout=30
    )
    return json.loads(done.stdout.strip().split("\n")[-1])


# ── Every block parses and compiles ────────────────────────────


@pytest.mark.parametrize(
    "source",
    [pytest.param(source, id=f"{page}:{line}")
     for page, line, source in BLOCKS if source != SYNTAX_TEMPLATE],
)
def test_every_example_parses_and_compiles(source):
    programme = parse_string(source)
    for target in ("web", "phaser", "threejs"):
        compile_programme(programme, target=target)


def test_both_pages_have_examples():
    assert {page for page, _, _ in BLOCKS} == {"LANGUAGE.md", "README.md"}
    assert sum(src == SYNTAX_TEMPLATE for _, _, src in BLOCKS) == 1


# ── LANGUAGE.md: statements ────────────────────────────────────


def test_output_example_interpolates():
    _, output = py("use score\nset score.value to 7\n" + lang("# print text; {variable} interpolation"))
    assert output == "Hello, world!\nScore: 7\n\nhello\n"


def test_create_example():
    state = py(lang("create number score            #"))[0].state
    assert state == {"player": {}, "score": 0, "name": "", "items": []}


def test_set_and_get_example_in_order():
    source = lang("set x to clamp x 0.02 0.8")
    setup = ('create object player\nset score to 3\ncreate list visitors\n'
             'add "Ada" to visitors\nadd "Bo" to visitors\n')
    runtime, _ = py(setup + source)
    assert runtime.state["player"]["x"] == 1.5
    assert 0.1 <= runtime.state["x"] <= 0.8
    assert runtime.state["saved"] == 3
    assert [item["key"] for item in runtime.state["items"]] == [
        "player", "score", "visitors", "x", "saved"]
    assert runtime.state["n"] == 2


def test_look_example_captures():
    runtime, _ = py("create object player\n" + lang("look player into info"))
    assert [item["key"] for item in runtime.state["info"]] == ["player"]
    assert [item["type"] for item in runtime.state["stmts"]] == ["create", "look", "look", "look"]


def test_destroy_example_removes_the_object():
    runtime, _ = py("create object enemy\n" + lang("destroy enemy"))
    assert "enemy" not in runtime.state


def test_connect_example_is_accepted():
    py(lang("connect server wss://"))  # no state or output is promised


@pytest.mark.parametrize("engine", ["python", "javascript"])
def test_user_event_example_adds_the_payload(engine):
    source = "use score\n" + lang("event scored value")
    if engine == "python":
        state = py(source)[0].state
    else:
        result = js(source)
        assert result["error"] is None
        state = result["state"]
    assert state["score"]["value"] == 10


def test_send_after_when_is_needed():
    _, output = py('event ping\nsend ping\nwhen ping\nprint "got"\nend')
    assert output == ""


def test_send_with_a_bare_value_is_refused_with_its_line():
    # conformance case send-positional
    with pytest.raises(ParseError, match=r":1: send can't tell what '10' is"):
        parse_string("send scored 10")


def test_page_describes_a_bare_send_value_correctly():
    assert "send can't tell what '10' is" in PAGES["LANGUAGE.md"]


def test_delayed_event_fires_in_compiled_javascript():
    source = lang("after 3 send timeout").replace("after 3 ", "after 0.05 ")
    source = ('set hits to 0\nset got to 0\non timeout set hits to 1\n'
              'when scored\nset got to value\nend\n' + source.replace("after 0.5 ", "after 0.05 "))
    result = js(source, wait_ms=500)
    assert result["error"] is None
    assert (result["state"]["hits"], result["state"]["got"]) == (1, 5)


def test_conditional_listeners_example():
    source = ('use score\nset score.value to 150\nsound laser "laser shoot"\n'
              'set ups to 0\nwhen level_up\nset ups to ups + 1\nend\n'
              + lang('on keydown when key == " " play laser\non update'))
    events = SPACE + FRAMES[:1]
    runtime, _ = py(source, events)
    assert runtime.state["ups"] == 1
    result = js(source, events)
    assert result["error"] is None
    assert result["state"]["ups"] == 1
    assert result["played"] == [["laser", "once"]]


def test_collision_wildcard_example():
    found = [src for page, _, src in BLOCKS
             if page == "LANGUAGE.md" and src.startswith("when collision bullet.* enemy")]
    assert len(found) == 1
    source = "use score\n" + found[0]
    assert py(source, HIT)[0].state["score"]["value"] == 1
    result = js(source, HIT)
    assert result["error"] is None
    assert result["state"]["score"]["value"] == 1


@pytest.mark.parametrize("score, said", [(60, "win!"), (10, "close!"), (3, "keep going")])
def test_if_else_example(score, said):
    source = f"set score to {score}\n" + lang('print "win!"')
    assert py(source)[1] == said + "\n"
    assert js(source)["output"].strip() == said


def test_repeat_example():
    source = lang("repeat 3 as i            #")
    expected = ["hello"] * 5 + ["Round 1", "Round 2", "Round 3"]
    assert py(source)[1].split("\n")[:-1] == expected
    assert js(source)["output"].strip().split("\n") == expected


def test_for_each_example_prints_captured_keys():
    _, output = py("create object lamp\ncreate object desk\n" + lang("for each item in items"))
    assert {"lamp", "desk"} <= set(output.split())


@pytest.mark.parametrize("engine", ["python", "javascript"])
def test_language_key_hold_example_moves_the_player(engine):
    source = ("create object player\nset player.x to 0.5\nset _keys.ArrowLeft to 1\n"
              + lang("if _keys.ArrowLeft"))
    if engine == "python":
        state = py(source, FRAMES[:1])[0].state
    else:
        result = js(source, FRAMES[:1])
        assert result["error"] is None
        state = result["state"]
    assert state["player"]["x"] == pytest.approx(0.49)


@pytest.mark.parametrize("events", [(), SPACE], ids=["do", "keydown"])
def test_function_example(events):
    source = ("create object player\nset player.x to 0.3\nset player.y to 0.9\n"
              "create object bullet\n" + lang("define fire_bullet"))
    if events:
        source = source.replace("do fire_bullet                          # call it\n", "")
    for state in (py(source, events)[0].state, js(source, events)["state"]):
        assert state["bullet"] == {"_x": 0.3, "_y": 0.9, "_fire": 1}


# ── LANGUAGE.md: scenes ────────────────────────────────────────


def test_scene_example_starts_on_the_title():
    runtime, output = py(lang("go corridor"))
    assert runtime.state["_scene"] == "title"
    assert output == "Press space to start\n"


@pytest.mark.parametrize("engine", ["python", "javascript"])
@pytest.mark.parametrize("marker, destination", [
    ('go corridor', "corridor"), ('use title-screen title "My Game"', "game"),
], ids=["scenes", "navigation"])
@pytest.mark.parametrize("keys, moves", [
    ([" "], True), ([" ", " ", "a"], True), (["a"], False),
], ids=["space", "space-again", "other-key"])
def test_keypress_changes_scene(engine, marker, destination, keys, moves):
    source = lang(marker)
    events = [("keydown", {"key": key}) for key in keys]
    if engine == "python":
        state = py(source, events)[0].state
    else:
        result = js(source, events)
        assert result["error"] is None
        state = result["state"]
    assert state["_scene"] == (destination if moves else "title")


# ── LANGUAGE.md: media and assets ──────────────────────────────


def test_background_example():
    assert py(lang('background "#1a1a2e"'))[0].state["_background"] == "#1a1a2e"


@pytest.mark.parametrize("marker, expected", [
    ('sprite ship "blue spaceship"',
     {"ship": "blue spaceship", "gem": "red crystal", "enemy": "green alien"}),
    ('sprite ship "https://',
     {"ship": "https://example.com/ship.png", "coin": "https://cdn.jsdelivr.net/..."}),
], ids=["procedural", "url"])
def test_sprite_examples(marker, expected):
    state = py(lang(marker))[0].state
    assert {name: state[name]["sprite"] for name in expected} == expected


def test_animation_example_runs():
    source = "create object player\n" + lang('animate player sheet')
    py(source)
    assert js(source)["error"] is None


def test_sound_example_plays_loops_and_stops():
    source = lang('sound laser "laser shoot"    #')
    py(source)
    result = js(source)
    assert result["error"] is None
    assert result["played"] == [["laser", "once"], ["laser", "loop"], ["laser", "stop"]]


@pytest.mark.parametrize("name, shape, color", [
    ("stone", "box", "grey"),
    ("display_case", "box", "lightblue"),
    ("torch", "cylinder", "orange"),
])
def test_asset_example_fallbacks(name, shape, color):
    runtime, _ = py(lang("registry finds stone.json"))
    assert name in runtime.state
    asset = load_bundled_registry().find(name).asset
    assert asset.id == name
    assert asset.representation("threejs")["fallback_shape"] == shape
    assert asset.defaults["color"] == color


@pytest.mark.parametrize("phrase, asset_id", [
    ("ancient carved stone", "stone"), ("pictish stone", "stone"),
    ("stone", "stone"), ("carving", "carved_relief"),
])
def test_asset_name_claims(phrase, asset_id):
    assert load_bundled_registry().find(phrase).asset.id == asset_id


def _listed_manifests() -> tuple[int, set[str]]:
    section = re.search(
        r"### Bundled manifests \((\d+)\)\n(.*?)\n---", PAGES["LANGUAGE.md"], re.S)
    return int(section.group(1)), set(re.findall(r"`(\w+)`", section.group(2)))


def _bundled_manifests() -> set[str]:
    return {path.stem for path in get_bundled_manifest_path().glob("*.json")}


def test_listed_manifests_are_bundled():
    assert _listed_manifests()[1] <= _bundled_manifests()


def test_bundled_manifest_list_is_complete():
    bundled = _bundled_manifests()
    assert _listed_manifests() == (len(bundled), bundled)


def test_torch_manifest_sample_has_the_files_shape():
    # The sample is shorter than torch.json, and its tags, text, model and scale
    # differ. The page offers it as a manifest's shape, so those values are a note.
    sample = json.loads(re.search(r"```json\n(.*?)```", PAGES["LANGUAGE.md"], re.S).group(1))
    real = json.loads((get_bundled_manifest_path() / "torch.json").read_text())
    assert set(sample) <= set(real)
    assert set(sample["representations"]) <= set(real["representations"])
    assert sample["defaults"].items() <= real["defaults"].items()


# ── LANGUAGE.md: widgets ───────────────────────────────────────


def test_widget_usage_example_applies_its_settings():
    source = lang('use score label "Points"')
    runtime, _ = py(source)
    state = runtime.state
    assert state["score"]["display"]["label"].startswith("Points")
    assert (state["score"]["display"]["x"], state["score"]["display"]["y"]) == (0.01, 0.01)
    assert state["lives"]["count"] == 5
    assert state["timer"]["seconds"] == 90
    assert state["player"]["speed"] == 0.04
    assert (state["bullet"]["_pool_count"], state["bullet"]["_pool_vy"]) == (5, -0.6)
    assert (state["hazard"]["_pool_count"], state["hazard"]["_spawn_rate"]) == (8, 2)
    assert js(source, FRAMES)["error"] is None


def _table(page: str, heading: str) -> dict[str, list[str]]:
    section = PAGES[page].split(heading)[1].split("\n---")[0]
    rows = {}
    for line in section.split("\n"):
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        match = re.fullmatch(r"`([\w-]+)`", cells[0])
        if match and match.group(1) not in rows:
            rows[match.group(1)] = cells[1:]
    return rows


LANGUAGE_WIDGETS = _table("LANGUAGE.md", "### Full widget reference")
README_WIDGETS = _table("README.md", "### Available Widgets (22)")


def _factory_config(widget: str) -> dict[str, str]:
    """A factory's declared settings, read by loading it as `use` does."""
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        f"doc_widget_{widget.replace('-', '_')}", LIBRARY / f"{widget}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.METADATA["config"]


def test_widget_tables_list_the_bundled_widgets():
    bundled = {p.stem for p in LIBRARY.iterdir()
               if p.suffix in (".py", ".rosh") and p.stem != "__init__"}
    assert len(bundled) == 22
    assert set(README_WIDGETS) == bundled
    assert set(LANGUAGE_WIDGETS) == bundled


def _same(documented: str, actual: str) -> bool:
    documented = {"true": "1", "false": "0"}.get(documented, documented)
    documented, actual = documented.strip('"').rstrip(":"), actual.rstrip(":")
    try:
        return float(documented) == float(actual)
    except ValueError:
        return documented == actual


@pytest.mark.parametrize("widget", [
    name for name, cells in LANGUAGE_WIDGETS.items()
    if (LIBRARY / f"{name}.py").exists() and "=" in cells[1]
])
def test_language_page_widget_defaults(widget):
    actual = _factory_config(widget)
    documented = re.findall(r'(\w+)=("[^"]*"|[\w.-]+)', LANGUAGE_WIDGETS[widget][1])
    wrong = {k: (v, actual.get(k)) for k, v in documented
             if k not in actual or not _same(v, actual[k])}
    assert not wrong


def _key_params(page: str, table: dict, column: int):
    return [
        pytest.param(page, name, cells[column], id=f"{page}:{name}")
        for name, cells in table.items()
        if (LIBRARY / f"{name}.py").exists() and cells[column].startswith("`")
    ]


@pytest.mark.parametrize("page, widget, cell", [
    *_key_params("LANGUAGE.md", LANGUAGE_WIDGETS, 0),
    *_key_params("README.md", README_WIDGETS, 1),
])
def test_listed_widget_settings_exist(page, widget, cell):
    listed = set(cell.strip("`").split())
    assert listed - set(_factory_config(widget)) == set()


@pytest.mark.parametrize("widget, cell, plain_x, spaced_x", [
    ("grid", "cell_0_1", 0.15, 0.45), ("enemy-grid", "e0_1", 0.22, 0.5),
])
def test_grid_spacing_moves_the_cells(widget, cell, plain_x, spaced_x):
    source = f"use {widget} rows 1 cols 2"
    for settings, x in (("", plain_x), (" spacing 0.4", spaced_x)):
        for state in (py(source + settings)[0].state, js(source + settings)["state"]):
            assert state[widget][cell]["x"] == pytest.approx(x)


@pytest.mark.parametrize("start, end", [(0, 0.1), (1, 0.7)], ids=["left", "right"])
def test_widget_usage_example_clamps_the_player(start, end):
    found = [line for line in lang('use score label "Points"').split("\n")
             if line.startswith("use player ")]
    assert len(found) == 1
    source = f"{found[0]}\nset player.x to {start}\n"
    for state in (py(source, FRAMES)[0].state, js(source, FRAMES)["state"]):
        assert state["player"]["x"] == pytest.approx(end)


# ── LANGUAGE.md: complete programmes ───────────────────────────


def test_hello_programme():
    hello = 'print "Hello, world!"\n'
    assert ("LANGUAGE.md", hello) in [(page, src) for page, _, src in BLOCKS]
    assert py(hello)[1] == "Hello, world!\n"
    assert js(hello)["output"].strip() == "Hello, world!"


def test_click_counter_counts():
    source = lang("set count.value to 0")
    click = [("click", {"x": 0.5, "y": 0.5})] * 2
    assert py(source, click)[0].state["count"]["value"] == 2
    assert js(source, click)["state"]["count"]["value"] == 2


@pytest.mark.parametrize("engine", ["python", "javascript"])
def test_minimal_game_shoots_scores_and_ends(engine):
    source = lang('print "Game over — Score: {score.value}"')
    events = SPACE + HIT + [("game_over", {})]
    if engine == "python":
        runtime, output = py(source, events)
        state = runtime.state
    else:
        result = js(source, events)
        assert result["error"] is None
        assert result["played"] == [["laser", "once"]]
        state, output = result["state"], result["output"]
    assert state["score"]["value"] == 1
    assert state["bullet"]["_fire"] == 1
    assert state["bullet"]["_x"] == state["player"]["x"]
    assert "Game over — Score: 1" in output


ZERO_LIVES = ('use lives count 1\nset over to 0\nwhen game_over\nset over to 1\nend\n'
              'when collision rock player\nset lives.count to lives.count - 1\nend\n')
ROCK = [("collision", {"a": "rock", "b": "player"})] + FRAMES


@pytest.mark.parametrize("engine", ["python", "javascript"])
@pytest.mark.parametrize("count, check, left, over", [
    (1, True, 0, 1), (2, True, 1, 0), (1, False, 0, 0),
], ids=["at-zero", "lives-left", "no-check"])
def test_game_over_fires_on_check_lives_at_zero(engine, count, check, left, over):
    source = ZERO_LIVES.replace("count 1", f"count {count}")
    if check:
        source = source.replace("lives.count - 1\n", "lives.count - 1\nsend check-lives\n")
    if engine == "python":
        state = py(source, ROCK)[0].state
    else:
        result = js(source, ROCK)
        assert result["error"] is None
        state = result["state"]
    assert (state["lives"]["count"], state["over"]) == (left, over)


@pytest.mark.parametrize("engine", ["python", "javascript"])
def test_spinning_shapes_spin(engine):
    source = lang("on update set cube.ry")
    if engine == "python":
        state = py(source, FRAMES)[0].state
    else:
        result = js(source, FRAMES, target="threejs")
        assert result["error"] is None
        state = result["state"]
    assert state["cube"]["ry"] == pytest.approx(0.06)
    assert state["sphere"]["ry"] == pytest.approx(0.09)


def test_museum_programme():
    source = lang('print "Welcome to the museum."')
    runtime, output = py(source)
    assert output == "Welcome to the museum.\n"
    assert runtime.state["exhibit_label"]["label"] == "Rhynie Brooch, 6th c."
    result = js(source, target="threejs")
    assert result["error"] is None
    assert result["state"]["brooch"]["y"] == 1.5


def test_looping_timer_programme_reacts_to_timer_done():
    source = lang("when timer_done")
    events = [("timer_done", {"name": "timer"})]
    runtime, output = py(source, events)
    assert runtime.state["warning"]["visible"] == 1
    assert output == "Time is up!\n"
    result = js(source, events)
    assert result["state"]["warning"]["visible"] == 1
    assert "Time is up!" in result["output"]


# ── README.md ──────────────────────────────────────────────────


def test_readme_control_flow_example():
    source = ('set score to 7\nset phase to "playing"\nset count to 0\nset x to 0\n'
              'create object bullet\ncreate list visitors\nsound laser "laser shoot"\n'
              + readme("# If/else/else-if"))
    runtime, output = py(source, [("click", {}), ("update", {"dt": 0.1})] + SPACE)
    assert output.split("\n")[:-1] == ["getting close!", "go!"] + [
        f"Round {i}" for i in range(1, 6)]
    assert runtime.state["count"] == 1
    assert runtime.state["x"] == pytest.approx(0.01)
    assert runtime.state["bullet"]["_fire"] == 1
    assert runtime.state["visitors"] == []


def test_readme_key_hold_example():
    source = ("create object player\nset player.x to 0.5\nset _keys.ArrowLeft to 1\n"
              + readme("when update\n  if _keys"))
    for state in (py(source, FRAMES[:1])[0].state, js(source, FRAMES[:1])["state"]):
        assert state["player"]["x"] == pytest.approx(0.48)


def test_readme_widget_settings_example():
    state = py(readme("use ball walls top-sides"))[0].state
    display = state["score"]["display"]
    assert (display["x"], display["text_color"], display["font_size"]) == (0.5, "#ffcc00", "20px")
    assert state["player"]["speed"] == 0.03
    assert (state["bullet"]["_pool_count"], state["bullet"]["_pool_vy"]) == (3, -0.5)
    assert (state["timer"]["seconds"], state["timer"]["_timer_running"]) == (30, 1)
    assert (state["hazard"]["_spawn_rate"], state["hazard"]["_pool_vy"]) == (0.8, 0.3)
    assert "ball" in state


def test_readme_native_widget_gets_its_own_config(tmp_path, monkeypatch):
    (tmp_path / "widgets").mkdir()
    (tmp_path / "widgets" / "label.rosh").write_text(readme("# widget: label"))
    monkeypatch.chdir(tmp_path)
    state = py('use label as title text "Welcome home"\nuse label as other')[0].state
    assert state["title"]["config"]["text"] == "Welcome home"
    assert state["title"]["display"] == {"label": "Welcome home", "x": 0.5}
    assert state["other"]["display"] == {"label": "Hello", "x": 0.5}


def test_readme_space_shooter_scores_a_hit():
    source = readme("# Score and player (auto-movement + clamp)")
    events = SPACE + HIT
    assert py(source, events)[0].state["score"]["value"] == 1
    result = js(source, events)
    assert result["error"] is None
    assert result["state"]["score"]["value"] == 1
    assert result["played"] == [["laser", "once"], ["hit", "once"]]


def test_readme_ai_settings_example():
    assert py(readme("set _ai.enabled"))[0].state["_ai"] == {
        "enabled": True, "provider": "anthropic", "model": "claude-sonnet-4-20250514"}


# ── README.md: command lines that run Rosh ─────────────────────


def test_readme_hello_command(tmp_path):
    path = tmp_path / "hello.rosh"
    path.write_text('print "hello world"\n')
    done = subprocess.run(
        [sys.executable, "-m", "rosh_lang", str(path)], capture_output=True, text=True,
        timeout=30, env={**os.environ, "PYTHONPATH": str(ROOT / "src")},
    )
    assert (done.returncode, done.stdout) == (0, "hello world\n")


def test_readme_inline_command():
    assert main(["-c", "create object player"]) == 0


@pytest.mark.parametrize("args, filename", [
    (["game", "my-game"], "my-game.rosh"),
    (["game", "pong"], "pong.rosh"),
    (["game"], "my-game.rosh"),
    (["hello"], "my-hello.rosh"),
    (["app"], "my-app.rosh"),
])
def test_readme_scaffold_commands(args, filename, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert main(["new", *args]) == 0
    programme = parse_file(tmp_path / filename)
    compile_programme(programme, target="phaser")


def test_readme_scaffolded_game_has_what_it_lists(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    main(["new", "game", "my-game"])
    state = py((tmp_path / "my-game.rosh").read_text())[0].state
    assert {"score", "lives", "player", "hazard", "bullet", "explosion"} <= set(state)


@pytest.mark.parametrize("args", [["library", "list"], ["library", "info", "bullet"]])
def test_readme_library_commands(args, capsys):
    main(args)
    assert "bullet" in capsys.readouterr().out
