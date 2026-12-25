"""Check every engine against cases.json: the same sentence must give the same Rosh in each.

    python3 run_cases.py            # Python; JS if node is installed; GDScript if godot is (or ROSH_GODOT)
    python3 run_cases.py --server http://127.0.0.1:5001   # also: does the server accept each answer?

Each engine answers through the same door: given cases.json, print {case id: answer} as JSON.
"""
import json
import os
import pathlib
import shutil
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from engine import Rules  # noqa: E402


def answers_python(cases):
    base = json.loads((HERE / "rules.json").read_text())
    out = {}
    for case in cases["cases"]:
        extra = []
        if case.get("game"):
            extra = json.loads((HERE / cases["games"][case["game"]]).read_text())["rules"]
        out[case["id"]] = Rules(base, extra).translate(case["say"], case.get("room", cases["room"]))
    return out


def answers_js():
    run = subprocess.run(["node", str(HERE / "engine.mjs"), "--cases", str(HERE / "cases.json")],
                         capture_output=True, text=True, timeout=60)
    if run.returncode:
        raise SystemExit(run.stderr)
    return json.loads(run.stdout)


def answers_godot(godot):
    """The GDScript engine (rosh-godot/addons/rosh/rosh_rules.gd), if Godot is installed."""
    project = HERE.parent.parent / "rosh-godot"
    run = subprocess.run([godot, "--headless", "--path", str(project), "-s", "res://tests/english_cases.gd",
                          "--", str(HERE / "cases.json")], capture_output=True, text=True, timeout=120)
    line = next((ln for ln in reversed(run.stdout.splitlines()) if ln.startswith("{")), None)
    if line is None:
        raise SystemExit(f"Godot gave no answers:\n{run.stdout[-2000:]}\n{run.stderr[-2000:]}")
    return json.loads(line)


def check(name, cases, answers):
    bad = 0
    for case in cases["cases"]:
        got = answers.get(case["id"], {})
        want = case["expect"]
        ok = ("refuse" in got) if want == "refuse" else (got.get("rosh") == want)
        if not ok:
            bad += 1
            print(f"  {name} FAIL {case['id']}: {case['say']!r} -> {got}, want {want}")
    print(f"{name}: {len(cases['cases']) - bad}/{len(cases['cases'])} cases pass")
    return bad


def server_accepts(base_url, cases, answers):
    """Run each answer in a fresh try room holding the case's room: the server must accept every line."""
    import asyncio
    import urllib.error
    import urllib.request
    import websockets

    def seed(room):
        lines = []
        for name, record in room.items():
            lines.append(f"create object {name}")
            for k, v in (record or {}).items():
                v = f'"{v}"' if isinstance(v, str) and " " in v else v
                lines.append(f"set {name}.{k} to {v}")
        return "\n".join(lines) or "# empty"

    async def one(case):
        body = json.dumps({"code": seed(case.get("room", cases["room"]))}).encode()
        req = urllib.request.Request(base_url + "/world/try", data=body, headers={"Content-Type": "application/json"})
        for attempt in range(4):  # twenty try rooms a minute
            try:
                token = json.load(urllib.request.urlopen(req))["room"]
                break
            except urllib.error.HTTPError as error:
                if error.code != 429 or attempt == 3:
                    raise
                await asyncio.sleep(61)
        ws_url = base_url.replace("http", "ws", 1) + f"/ws/world/space-try-{token}"
        async with websockets.connect(ws_url, origin=base_url) as ws:
            await ws.recv()
            for i, line in enumerate(answers[case["id"]]["rosh"]):
                await ws.send(json.dumps({"type": "ROSH_COMMAND", "request_id": str(i), "command": line}))
                while True:
                    m = json.loads(await asyncio.wait_for(ws.recv(), 8))
                    if m.get("request_id") == str(i):
                        if m["type"] != "CONFIRMED_ROSH":
                            return f"{line!r}: {m.get('message')}"
                        break
        return None

    bad = 0
    for case in cases["cases"]:
        if case["expect"] == "refuse" or answers[case["id"]].get("rule") == "rosh":  # core Rosh: cases.json checks it
            continue
        problem = asyncio.run(one(case))
        if problem:
            bad += 1
            print(f"  server REFUSED {case['id']}: {problem}")
    print(f"server: {'every answer accepted' if not bad else f'{bad} answers refused'}")
    return bad


def main():
    cases = json.loads((HERE / "cases.json").read_text())
    py = answers_python(cases)
    bad = check("python", cases, py)
    if shutil.which("node") and (HERE / "engine.mjs").exists():
        js = answers_js()
        bad += check("js", cases, js)
        differ = [k for k in py if py[k] != js.get(k)]
        if differ:
            bad += len(differ)
            print(f"  python and js answer differently: {differ}")
    godot = os.environ.get("ROSH_GODOT") or shutil.which("godot")
    if godot:
        gd = answers_godot(godot)
        bad += check("gdscript", cases, gd)
        differ = [k for k in py if py[k] != gd.get(k)]
        if differ:
            bad += len(differ)
            print(f"  python and gdscript answer differently: {differ}")
    else:
        print("gdscript: not run (no godot on PATH; set ROSH_GODOT to its path)")
    if "--server" in sys.argv:
        url = sys.argv[sys.argv.index("--server") + 1].rstrip("/")
        bad += server_accepts(url, cases, py)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
