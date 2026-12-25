"""The save format (core/save.json, P-067 draft): every implementation gives every
case in save.cases.json exactly, and a play build in each engine applies a save to
the game's own objects, all or nothing.

Python always runs; JavaScript when `node` is on PATH; Godot when `godot` is.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from rosh_lang.core import save as S

CORE = Path(S.__file__).parent
REPO = CORE.parents[3]
CASES = json.loads((CORE / "save.cases.json").read_text(encoding="utf-8"))
JS = CORE.parents[2] / "conformance" / "save-js"
GODOT_DIR = REPO / "rosh-godot"


@pytest.mark.parametrize("case", CASES["cases"], ids=[c["id"] for c in CASES["cases"]])
def test_python_reads_every_case(case):
    assert S.load(S.SPEC, CASES["adopted"][case["adopted"]], case["save"]) == case["expect"]


@pytest.mark.parametrize("case", CASES["makes"], ids=[c["id"] for c in CASES["makes"]])
def test_python_makes_every_case(case):
    adopted = CASES["adopted"][case["adopted"]]
    made = S.make(S.SPEC, adopted, case["shipped"], case["current"], case.get("record"))
    assert {"things": made["save"]["things"], "left_out": made["left_out"]} == case["expect"]
    assert "refused" not in S.load(S.SPEC, adopted, made["save"]), "a made save always loads"


def test_nothing_in_the_spec_is_unchecked():
    assert set(S.SPEC["core"]) == {"x", "y", "z", "turn", "size", "color", "visible", "label"}
    assert {r["type"] for r in S.SPEC["core"].values()} <= set(S.SPEC["types"])


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_javascript_agrees():
    out = subprocess.run(["node", "run.mjs"], cwd=JS, capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stdout + out.stderr


@pytest.mark.skipif(not shutil.which("node") or not (REPO / "rosh-portal").is_dir(), reason="node or portal missing")
def test_threejs_play_build():
    out = subprocess.run(["node", "play-three.test.mjs"], cwd=JS, capture_output=True, text=True, timeout=60)
    assert "SAVE PLAY THREE PASS" in out.stdout, out.stdout + out.stderr


@pytest.mark.skipif(not shutil.which("node") or not (REPO / "rosh-portal").is_dir(), reason="node or portal missing")
def test_threejs_rosh_check():
    """rosh-check for three.js: passes a well roshified game, fails an unset property, a missing
    thing, an adapter that changes things before refusing, and one that drops a change."""
    out = subprocess.run(["node", "check-three.test.mjs"], cwd=JS, capture_output=True, text=True, timeout=60)
    assert "CHECK THREE PASS" in out.stdout, out.stdout + out.stderr


def test_godot_copy_of_the_spec_is_current():
    copy = GODOT_DIR / "addons" / "rosh" / "save.json"
    if not copy.exists():
        pytest.skip("rosh-godot not here")
    assert json.loads(copy.read_text()) == S.SPEC, "cp rosh-lang/src/rosh_lang/core/save.json rosh-godot/addons/rosh/"


def test_godot_save_reader_stands_alone():
    """A data-driven game ships rosh_save.gd + rosh_resources.gd without the node adapter;
    GDScript compiles a script's whole dependency chain, so naming RoshWorld broke the
    reader there (Worlds Upon The Wind, 12 Dec)."""
    addon = GODOT_DIR / "addons" / "rosh"
    if not addon.exists():
        pytest.skip("rosh-godot not here")
    for name in ("rosh_save.gd", "rosh_resources.gd"):
        code = "\n".join(l.split("#")[0] for l in (addon / name).read_text().splitlines())
        assert "RoshWorld" not in code, f"{name} must not depend on the node adapter"


def _godot(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["godot", "--headless", "--path", str(GODOT_DIR), *args],
                          capture_output=True, text=True, timeout=180)


@pytest.mark.skipif(not shutil.which("godot") or not GODOT_DIR.is_dir(), reason="godot not installed")
def test_gdscript_agrees():
    _godot("--import")
    out = _godot("-s", "res://tests/save_cases.gd", "--", str(CORE / "save.cases.json"))
    line = next(l for l in out.stdout.splitlines() if l.startswith("CASES "))
    got = json.loads(line[len("CASES "):])
    wrong = {c["id"]: got.get(c["id"]) for c in CASES["cases"] if got.get(c["id"]) != c["expect"]}
    wrong.update({"make:" + m["id"]: got.get("make:" + m["id"]) for m in CASES["makes"]
                  if got.get("make:" + m["id"]) != m["expect"]})
    assert not wrong


@pytest.mark.skipif(not shutil.which("godot") or not GODOT_DIR.is_dir(), reason="godot not installed")
def test_godot_play_build():
    _godot("--import")
    out = _godot("-s", "res://tests/save_play.gd")
    assert "SAVE PLAY PASS" in out.stdout, out.stdout[-2000:]


@pytest.mark.skipif(not shutil.which("godot") or not GODOT_DIR.is_dir(), reason="godot not installed")
def test_godot_make_then_play():
    """English typed in make mode, saved; a fresh play build with no console looks the same."""
    _godot("--import")
    out = _godot("-s", "res://tests/make_then_play.gd")
    assert "MAKE THEN PLAY PASS" in out.stdout, out.stdout[-2000:]


@pytest.mark.skipif(not shutil.which("godot") or not GODOT_DIR.is_dir(), reason="godot not installed")
def test_godot_resources_play():
    """A data-driven game (cards, shaped like Worlds Upon The Wind): resources amended by a save."""
    _godot("--import")
    out = _godot("-s", "res://tests/resources_play.gd")
    assert "RESOURCES PLAY PASS" in out.stdout, out.stdout[-2000:]


@pytest.mark.skipif(not shutil.which("godot") or not GODOT_DIR.is_dir(), reason="godot not installed")
def test_godot_rosh_check_on_the_card_fixture():
    """rosh-check (the toolkit's level 1 check) passes the fixture: bad saves refused and
    nothing changed, a good save read back and shown in the card's own text. It also guards
    the adapter holding what it changed: without that, Godot freed the card and the change
    was lost."""
    _godot("--import")
    out = _godot("-s", "res://addons/rosh/rosh_check.gd", "--", "res://tests/fixtures/cards/kit.json")
    assert "ROSH CHECK LEVEL 1 PASS" in out.stdout, out.stdout[-2000:]
    assert out.returncode == 0


@pytest.mark.skipif(not shutil.which("godot") or not GODOT_DIR.is_dir(), reason="godot not installed")
def test_godot_rosh_check_on_placed_nodes():
    """rosh-check for node-kind games passes the village fixture. It also guards against a
    node the game ships hidden being shown by any save: that was the case until 13 Dec."""
    _godot("--import")
    out = _godot("-s", "res://addons/rosh/rosh_check.gd", "--", "res://tests/fixtures/village/kit.json")
    assert "ROSH CHECK LEVEL 1 PASS" in out.stdout, out.stdout[-2000:]
    assert out.returncode == 0
