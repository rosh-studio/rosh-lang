"""rosh-check level 2, both readers: the JS reader (conformance/save-js/save.js) must give the
same answer as the Python reference for every generated make-equals-play input.

The inputs are the ones test_save_make_equals_play.py builds from the spec and the adopted
list (good values, bad values, properties a thing does not adopt). Python computes its
answers, node computes the JS answers on the same inputs in one run, and any difference is a
failure that names the input. Skipped when node is not installed.
"""
from __future__ import annotations

import json
import math
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

from rosh_lang.core import save as S
from test_save_make_equals_play import _bad_values, _good_values, _props, _shipped

JS = Path(__file__).resolve().parents[1] / "conformance" / "save-js" / "agree.mjs"
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


def _enc(v):
    """JSON cannot hold inf or nan: send them as {"$num": ...} (agree.mjs revives them)."""
    if isinstance(v, float) and not math.isfinite(v):
        return {"$num": "Infinity" if v > 0 else "-Infinity" if v < 0 else "NaN"}
    if isinstance(v, dict):
        return {k: _enc(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_enc(x) for x in v]
    return v


def _operations():
    ops = []
    for p in _props():
        adopted, thing, prop, rule = p.values
        shipped = _shipped(adopted, thing, prop, rule)
        for value in _good_values(rule) + _bad_values(rule):
            current = {thing: {prop: value}}
            ops.append((f"{p.id} make {value!r}", {"kind": "make", "adopted": adopted, "shipped": shipped, "current": current}))
            written = {"format": S.SPEC["format"], "game": adopted["game"], "game_version": adopted["version"],
                       "things": {thing: {prop: value}}}
            ops.append((f"{p.id} load {value!r}", {"kind": "load", "adopted": adopted, "save": written}))
        others = [o for o in S.SPEC["core"] if o not in adopted["things"][thing]]
        for other in others:
            ops.append((f"{p.id} unadopted {other}", {"kind": "make", "adopted": adopted, "shipped": {thing: {}}, "current": {thing: {other: 1}}}))
    return ops


def _python(op):
    if op["kind"] == "make":
        return S.make(S.SPEC, op["adopted"], op["shipped"], op["current"])
    return S.load(S.SPEC, op["adopted"], op["save"])


def _roundtrip(x):
    return json.loads(json.dumps(x, allow_nan=False))


def test_js_reader_agrees_with_python_on_every_generated_input():
    ops = _operations()
    assert len(ops) > 200, "the generator found too few inputs to mean anything"
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "ops.json"
        path.write_text(json.dumps([_enc(op) for _, op in ops]), encoding="utf-8")
        run = subprocess.run(["node", str(JS), str(path)], capture_output=True, text=True, timeout=120)
    assert run.returncode == 0, run.stderr
    js = json.loads(run.stdout)
    assert len(js) == len(ops)
    differ = []
    for (label, op), got in zip(ops, js):
        want = _roundtrip(_python(op))
        if want != got:
            differ.append(f"{label}\n   python: {want}\n   js:     {got}")
    assert not differ, f"{len(differ)} of {len(ops)} differ:\n" + "\n".join(differ[:10])
