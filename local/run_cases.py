"""Check every engine that runs Rosh in the game against the same cases, and against each other.

    python3 run_cases.py        # JS (node); GDScript too if godot is on PATH or ROSH_GODOT is set

Cases: the core cases (../conformance/cases.json) for the statements a local room has, and the
cases beside this file. Each engine only runs them and reports what happened; this file judges.
"""
import json
import math
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
RULES = HERE.parent / "english" / "rules.json"
GODOT_PROJECT = HERE.parent.parent / "rosh-godot"
ACTIONS_SPEC = HERE.parent / "src" / "rosh_lang" / "core" / "actions.json"
# Each engine carries the parts of actions.json it needs on one line: `ACTIONS = {...}`.
ENGINE_FILES = {"js": HERE / "local.mjs", "gdscript": GODOT_PROJECT / "addons" / "rosh" / "rosh_local.gd"}
# What a local room doesn't have yet (P-061 step 2): cases using these are left out, and counted.
NOT_YET = ["if ", "repeat", "when ", "on ", "define", "do ", "send ", "add ", "remove ", "for each", "else",
           "event ", "create scene", "background", "go ", "use ", "connect", "sprite", "sound", "animate", "after "]
NOT_YET_ANYWHERE = ["[", "count of", "=="]


def not_yet(code):
    for line in code.split("\n"):
        line = line.strip() + " "
        if any(line.startswith(w) for w in NOT_YET) or any(w in line for w in NOT_YET_ANYWHERE):
            return True
    return False


def load_cases():
    core = json.loads((HERE.parent / "conformance" / "cases.json").read_text())["cases"]
    covered = [c for c in core if not not_yet(c["code"])]
    local = json.loads((HERE / "cases.json").read_text())["cases"]
    return covered + local, len(core) - len(covered), len(covered), len(local)


def run_js(path):
    out = subprocess.run(["node", str(HERE / "local.mjs"), "--dump", path, str(RULES)],
                         capture_output=True, text=True, timeout=60)
    if out.returncode:
        raise SystemExit(out.stderr)
    return json.loads(out.stdout)


def run_godot(godot, path):
    result = path + ".godot.json"
    run = subprocess.run([godot, "--headless", "--path", str(GODOT_PROJECT), "-s", "res://tests/local_dump.gd",
                          "--", path, result], capture_output=True, text=True, timeout=120)
    if not os.path.exists(result):
        raise SystemExit(f"Godot wrote no results:\n{run.stdout[-1500:]}\n{run.stderr[-1500:]}")
    return json.loads(pathlib.Path(result).read_text())


def value_at(r, key):
    if "." in key:
        thing, prop = key.split(".", 1)
        if thing == "room" and thing not in r["objects"]:
            return (r.get("room") or {}).get(prop)   # the room's own facts
        return (r["objects"].get(thing) or {}).get(prop)
    return r["vars"].get(key)


def equal(a, b):
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        return math.isclose(a, b, rel_tol=1e-12, abs_tol=1e-12)
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(equal(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(equal(x, y) for x, y in zip(a, b))
    return a == b


def judge(case, r):
    e = case["expect"]
    if e.get("refused") and r["ok"]:
        return "accepted, should be refused"
    if not e.get("refused") and not r["ok"]:
        return "refused: " + r["error"]
    if "exists" in e and e["exists"] not in r["objects"]:
        return f"{e['exists']} should exist"
    if "absent" in e and e["absent"] in r["objects"]:
        return f"{e['absent']} should be gone"
    if "output" in e and e["output"] not in r["said"]:
        return f"should say {e['output']!r}, said {r['said']}"
    if "said" in e and r["said"] != e["said"]:
        return f"said {r['said']}, want {e['said']}"
    if "created" in e and sorted(r["created"] or []) != sorted(e["created"]):
        return f"created {r['created']}, want {e['created']}"
    for key, want in e.get("state", {}).items():
        got = value_at(r, key)
        # Refused: what did run must be as the case says; a value never made is fine, since a line
        # that can't be read stops everything before it runs (as rosh_lang does, and as
        # rosh-dev/tools/conformance/matrix.py judges it).
        if e.get("refused") and got is None:
            continue
        if not equal(got, want):
            return f"{key} is {got!r}, want {want!r}"
    if "problems" in e and len(r["problems"] or []) != e["problems"]:
        return f"{len(r['problems'] or [])} lines refused, want {e['problems']}: {r['problems']}"
    if "first_problem_line" in e and not (r["problems"] or [""])[0].startswith(f"line {e['first_problem_line']}:"):
        return f"first refused line named as {r['problems'][:1]}"
    if e.get("roundtrip") and r["roundtrip"] is not True:
        return "saved and run again, the room came back different"
    return ""


def actions_differ():
    """Each engine's copy of the action table, if it isn't the one in actions.json."""
    spec = json.loads(ACTIONS_SPEC.read_text())
    want = {"actions": {k: v.get("group", "play") for k, v in spec["actions"].items()},
            "reserved": spec["reserved"], "custom_name_pattern": spec["custom_name_pattern"]}
    bad = []
    for name, path in ENGINE_FILES.items():
        m = re.search(r"^(?:const|var) ACTIONS(?: :=| =) (\{.*\});?$", path.read_text(), re.M)
        if not m or json.loads(m.group(1)) != want:
            bad.append(name)
            print(f"  {name}: its ACTIONS line in {path.name} doesn't match actions.json")
    return bad


def main():
    cases, skipped, core_n, local_n = load_cases()
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "cases.json")
        pathlib.Path(path).write_text(json.dumps(cases))
        engines = {"js": run_js(path)} if shutil.which("node") else {}
        godot = os.environ.get("ROSH_GODOT") or shutil.which("godot")
        if godot:
            engines["gdscript"] = run_godot(godot, path)
    bad = len(actions_differ())
    for name, results in engines.items():
        fails = [(c["id"], judge(c, results[c["id"]])) for c in cases]
        fails = [(i, why) for i, why in fails if why]
        for i, why in fails:
            print(f"  {name} FAIL {i}: {why}")
        bad += len(fails)
        print(f"{name}: {len(cases) - len(fails)}/{len(cases)} pass ({core_n} core, {local_n} local; "
              f"{skipped} core cases need blocks, lists or events: not yet)")
    if len(engines) > 1:
        a, b = list(engines)[:2]
        differ = [c["id"] for c in cases if not equal(engines[a][c["id"]], engines[b][c["id"]])]
        for i in differ:
            ra, rb = engines[a][i], engines[b][i]
            parts = [k for k in ra if not equal(ra[k], rb.get(k))]
            print(f"  {a} and {b} differ on {i}: " + "; ".join(f"{k}: {ra[k]!r} / {rb.get(k)!r}" for k in parts))
        bad += len(differ)
        if not differ:
            print(f"{a} and {b}: the same result in every case (state, output, refusals word for word)")
    if not godot:
        print("gdscript: not run (no godot on PATH; set ROSH_GODOT)")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
