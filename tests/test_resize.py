"""resize.json: the words for asking a thing to change size, read the same by every implementation.

Python (rosh_lang/core/resize.py) and JavaScript (conformance/resize-js/resize.js)
give exactly the cases in resize.cases.json, and agree on random sentences
built from the spec's own words (9 Dec 2026).
"""
import json
import random
import shutil
import subprocess
from pathlib import Path

import pytest

from rosh_lang.core import resize

CORE = Path(resize.__file__).parent
CASES = json.loads((CORE / "resize.cases.json").read_text(encoding="utf-8"))
JS = Path(__file__).resolve().parents[1] / "conformance" / "resize-js"
NODE = shutil.which("node")


def test_the_spec_says_what_it_is():
    assert resize.SPEC["format"] == CASES["spec"] == "rosh.resize/1"


@pytest.mark.parametrize("case", CASES["reads"], ids=[c["said"] or "(empty)" for c in CASES["reads"]])
def test_read(case):
    assert resize.read(resize.SPEC, case["said"]) == case["expect"]


@pytest.mark.parametrize("case", CASES["factors"], ids=[c["phrase"] or "(empty)" for c in CASES["factors"]])
def test_factor(case):
    assert resize.factor(resize.SPEC, case["phrase"]) == case["expect"]


def test_every_degree_has_both_directions_and_every_factor_is_above_zero():
    spec = resize.SPEC
    assert all(set(d) == {"grow", "shrink"} and min(d.values()) > 0 for d in spec["degrees"].values())
    assert all(a["direction"] in ("grow", "shrink") and a["factor"] > 0 for a in spec["acts"].values())
    assert not set(spec["grow"]) & set(spec["shrink"])


@pytest.mark.skipif(not NODE, reason="node isn't installed")
def test_javascript_passes_every_case():
    done = subprocess.run([NODE, str(JS / "run.mjs")], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stdout[-2000:] + done.stderr[-2000:]


def _random_sentence(rng):
    spec = resize.SPEC
    pool = (spec["verbs"] + list(spec["acts"]) + spec["articles"] + spec["grow"] + spec["shrink"]
            + list(spec["degrees"]) + spec["times"] + list(spec["multipliers"]) + list(spec["number_words"])
            + spec["the_size"] + [spec["as"], "cat", "big", "red", "pine tree", "3", "0.5", "-1", "and", "it",
                                  "create", "BIGGER", "cat!", "?"])
    return " ".join(rng.choice(pool) for _ in range(rng.randint(0, 7)))


@pytest.mark.skipif(not NODE, reason="node isn't installed")
def test_javascript_and_python_agree_at_random(tmp_path):
    rng = random.Random(1066)
    said = [_random_sentence(rng) for _ in range(3000)]
    said += [c["said"] for c in CASES["reads"]]
    path = tmp_path / "said.json"
    path.write_text(json.dumps(said), encoding="utf-8")
    done = subprocess.run([NODE, str(JS / "diff.mjs"), str(path)], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr[-2000:]
    found = 0
    for text, js in zip(said, json.loads(done.stdout), strict=True):
        py = resize.read(resize.SPEC, text)
        assert py == js, text
        found += py is not None
    assert found > 200, "too few random sentences read as resizes to prove much"
