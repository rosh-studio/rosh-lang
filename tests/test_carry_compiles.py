"""`carry` and `if carrying` outside a shared room: every engine says the same.

Found by the doc review (7 Dec 2026): `if carrying key` ran in the terminal but
`--target web`, `phaser` and `threejs` died with a Python traceback about
collision filtering, and `carry key` compiled to nothing at all. Outside a shared
room there is no one to carry for: the terminal says so and takes `if carrying`
as false; a compiled page now does the same.
"""

from __future__ import annotations

import io
import json
import shutil
import subprocess
import warnings

import pytest

from rosh_lang.core.parser import parse_string
from rosh_lang.core.runtime import Runtime
from rosh_lang.targets._js_codegen import compile_programme
from rosh_lang.targets._js_runtime import JS_RUNTIME
from rosh_lang.targets.scratch import build_scratch_project

NOTICE = "There is no one to carry for outside a shared room."
SOURCE = """create object door
event go
when go
  carry key
  if carrying key
    print "has it"
  else
    print "not yet"
  end
  if not carrying key
    print "without"
  end
end
send go
"""
EXPECTED = [NOTICE, NOTICE, "not yet", NOTICE]


def terminal_lines(source: str) -> list[str]:
    output = io.StringIO()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        Runtime(output=output).run(parse_string(source))
    return [line for line in output.getvalue().splitlines() if line]


def js_lines(source: str, target: str) -> list[str]:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is required to run compiled code")
    compiled = compile_programme(parse_string(source), target=target)
    script = r'''
const output = {textContent: "", style: {}};
const canvas = {querySelectorAll() { return []; }, addEventListener() {}};
const document = {
  getElementById(id) { return id === "output" ? output : canvas; },
  addEventListener() {}
};
''' + JS_RUNTIME + r'''
let error = null;
try {
rosh.runWithBudget(function() {
''' + compiled.init_code + "\n" + compiled.handler_code + r'''
});
rosh.send("start", {});
} catch (e) { error = e.message; }
console.log(JSON.stringify({output: output.textContent, error}));
'''
    done = subprocess.run([node], input=script, text=True, capture_output=True, check=True, timeout=30)
    result = json.loads(done.stdout.strip().split("\n")[-1])
    assert result["error"] is None, result["error"]
    return [line for line in result["output"].splitlines() if line]


def test_the_terminal_says_there_is_no_one_to_carry_for():
    assert terminal_lines(SOURCE) == EXPECTED


@pytest.mark.parametrize("target", ["web", "phaser", "threejs"])
def test_a_compiled_page_says_the_same(target):
    assert js_lines(SOURCE, target) == EXPECTED


def test_scratch_export_does_not_crash():
    build_scratch_project(parse_string(SOURCE))
