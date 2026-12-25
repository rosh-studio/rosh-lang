"""`set big box to 1`: the box of big, or a thing called big_box? (Roger, 2 Dec)

The room decides when only one reading fits. When both fit, or neither does,
the line is read as the box of big, as it always was, and the output says so;
a strict runtime refuses instead.
"""

import io

import pytest

from rosh_lang.core.model import RoshValueError
from rosh_lang.core.parser import parse_string
from rosh_lang.runtime import Runtime

HINT = "write big.box or big_box"


def run(code, strict=False):
    out = io.StringIO()
    runtime = Runtime(output=out)
    runtime.strict = strict
    runtime.run(parse_string(code))
    return runtime.state, out.getvalue()


def test_a_thing_with_that_property_decides_quietly():
    state, said = run("create box player\nset player health to 75")
    assert state["player"]["health"] == 75
    assert said == ""


def test_a_thing_with_the_joined_name_decides_quietly():
    state, said = run("set big_box to 3\nset big box to 1")
    assert state["big_box"] == 1 and "big" not in state
    assert said == ""


def test_neither_is_read_as_before_and_said():
    state, said = run("set big box to 1")
    assert state["big"]["box"] == 1
    assert HINT in said


def test_both_is_read_as_before_and_said():
    state, said = run("create box big\nset big_box to 3\nset big box to 1")
    assert state["big"]["box"] == 1 and state["big_box"] == 3
    assert HINT in said and "there is also a thing called big_box" in said


@pytest.mark.parametrize("code", ["set big box to 1", "create box big\nset big_box to 3\nset big box to 1"])
def test_a_strict_runtime_refuses_to_guess(code):
    with pytest.raises(RoshValueError, match="strict.*Write big.box or big_box"):
        run(code, strict=True)


def test_strict_still_takes_a_line_only_one_way_fits():
    state, _ = run("create box big\nset big box to 1", strict=True)
    assert state["big"]["box"] == 1


# ── The compiled JavaScript reads it the same way ─────────────────────────

def run_js(code, strict=False):
    import json
    import shutil
    import subprocess

    from rosh_lang.targets._js_codegen import compile_programme
    from rosh_lang.targets._js_runtime import JS_RUNTIME

    node = shutil.which("node")
    if node is None:
        pytest.skip("node is required for compiled semantics tests")
    compiled = compile_programme(parse_string(code))
    script = (
        'const output = {textContent: "", style: {}};\n'
        "const canvas = {querySelectorAll() { return []; }, addEventListener() {}};\n"
        'const document = {getElementById(id) { return id === "output" ? output : canvas; },'
        " addEventListener() {}};\n"
        + JS_RUNTIME
        + f"\nrosh.strict = {'true' if strict else 'false'};\nlet error = null;\n"
        + "try { rosh.runWithBudget(function() {\n" + compiled.init_code + "\n"
        + compiled.handler_code + "\n}); } catch (e) { error = e.message; }\n"
        + "console.log(JSON.stringify({state: rosh.state, output: output.textContent, error}));\n"
    )
    result = subprocess.run([node], input=script, text=True, capture_output=True, check=True)
    return json.loads(result.stdout)


def test_js_a_thing_with_that_property_decides_quietly():
    result = run_js("create box player\nset player health to 75")
    assert result["state"]["player"]["health"] == 75
    assert "big.box" not in result["output"] and "Read" not in result["output"]


def test_js_a_thing_with_the_joined_name_decides_quietly():
    result = run_js("set big_box to 3\nset big box to 1")
    assert result["state"]["big_box"] == 1 and "big" not in result["state"]
    assert "Read" not in result["output"]


def test_js_neither_is_read_as_before_and_said():
    result = run_js("set big box to 1")
    assert result["error"] is None
    assert result["state"]["big"]["box"] == 1
    assert HINT in result["output"]


def test_js_both_is_read_as_before_and_said():
    result = run_js("create box big\nset big_box to 3\nset big box to 1")
    assert result["state"]["big"]["box"] == 1 and result["state"]["big_box"] == 3
    assert HINT in result["output"] and "there is also a thing called big_box" in result["output"]


@pytest.mark.parametrize("code", ["set big box to 1", "create box big\nset big_box to 3\nset big box to 1"])
def test_js_a_strict_runtime_refuses_to_guess(code):
    result = run_js(code, strict=True)
    assert "strict" in result["error"] and "Write big.box or big_box" in result["error"]
    assert "line " in result["error"]
    assert "box" not in result["state"].get("big", {})


def test_js_strict_still_takes_a_line_only_one_way_fits():
    result = run_js("create box big\nset big box to 1", strict=True)
    assert result["error"] is None
    assert result["state"]["big"]["box"] == 1
