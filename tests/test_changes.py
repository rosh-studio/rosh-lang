"""changes.json: several changes to one thing, read the same by Python and JavaScript."""
import json
import shutil
import subprocess
import time
from pathlib import Path

import pytest

from rosh_lang.core import changes

CORE = Path(changes.__file__).parent
JS = Path(__file__).resolve().parents[1] / "conformance" / "changes-js" / "changes.js"
CASES = json.loads((CORE / "changes.cases.json").read_text(encoding="utf-8"))
COLOURS = set(CASES["colours"])


@pytest.mark.parametrize("case", CASES["reads"], ids=[c["said"] or "(empty)" for c in CASES["reads"]])
def test_python_reads_each_case(case):
    assert changes.read(changes.SPEC, case["said"], COLOURS.__contains__) == case["expect"]


@pytest.mark.skipif(not shutil.which("node"), reason="node isn't installed")
def test_javascript_reads_each_case():
    script = f"""const R = require({json.dumps(str(JS))});
const spec = require({json.dumps(str(CORE / 'changes.json'))});
const cases = require({json.dumps(str(CORE / 'changes.cases.json'))});
const colour = w => cases.colours.includes(w);
process.stdout.write(JSON.stringify(cases.reads.filter(
  c => JSON.stringify(R.read(spec, c.said, colour)) !== JSON.stringify(c.expect)).map(c => c.said)));"""
    done = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr[-1000:]
    assert json.loads(done.stdout) == []


def test_long_lines_return_at_once():
    started = time.perf_counter()
    for line in ("make the pool red and" + " " * 100_000 + "big", "make the pool " + "red and " * 10_000 + "big"):
        changes.read(changes.SPEC, line, COLOURS.__contains__)
    assert time.perf_counter() - started < 2
