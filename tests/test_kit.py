"""rosh kit: install, status and update against a small fake Rosh repo in git, and the
kits as they ship in the package (P-067)."""
import json
import subprocess
from pathlib import Path

import pytest

import rosh_lang.kit as ru
from rosh_lang.__main__ import main as rosh_main

LANG = Path(__file__).resolve().parents[1]

KITS = {"format": "rosh.kits/1", "kits": {
    "web": {"files": {"save.js": "lang/save.js", "save.json": "lang/save.json",
                      "local.mjs": "lang/local/local.mjs"},
            "rewrite": {"local.mjs": [["\"../e.mjs\"", "\"./e.mjs\""]]}},
    "folder": {"dir": "addon"}}}


def git(root, *a):
    subprocess.run(["git", "-C", str(root), *a], check=True, capture_output=True)


def put(root, files, msg):
    for p, text in files.items():
        f = root / p
        if text is None:
            f.unlink()
            continue
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text)
    git(root, "add", "-A")
    git(root, "commit", "-qm", msg)
    return subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"],
                          capture_output=True, text=True).stdout.strip()


@pytest.fixture
def rosh(tmp_path):
    root = tmp_path / "rosh"
    root.mkdir()
    git(root, "init", "-q")
    git(root, "config", "user.email", "t@example.com")
    git(root, "config", "user.name", "t")
    v1 = put(root, {
        "rosh-lang/kits/kits.json": json.dumps(KITS),
        "rosh-lang/pyproject.toml": 'version = "0.1.0"\n',
        "lang/save.js": "v1",
        "lang/save.json": json.dumps({"format": "rosh.save/1"}),
        "lang/local/local.mjs": 'import "../e.mjs";',
        "addon/a.gd": "a1", "addon/b.gd": "b1",
    }, "v1")
    v2 = put(root, {
        "rosh-lang/pyproject.toml": 'version = "0.2.0"\n',
        "lang/save.js": "v2",
        "addon/b.gd": None, "addon/c.gd": "c2",
    }, "v2")
    return root, v1, v2


def run(root, *args):
    return ru.main(["--repo", str(root), *args])


def test_install_then_update_replaces_only_kit_files(rosh, tmp_path, capsys):
    root, v1, v2 = rosh
    game = tmp_path / "game" / "rosh"
    game.mkdir(parents=True)
    (game / "rosh-layer.mjs").write_text("the game's own")
    assert run(root, "--ref", v1, "install", "web", str(game)) == 0
    assert (game / "local.mjs").read_text() == 'import "./e.mjs";'
    m = json.loads((game / "rosh-kit.json").read_text())
    assert m["rosh_lang"] == "0.1.0" and m["reads"] == ["rosh.save/1"]
    assert run(root, "--ref", v2, "status", str(game)) == 2
    assert run(root, "--ref", v2, "update", str(game)) == 0
    out = capsys.readouterr().out
    assert "0.1.0" in out and "0.2.0" in out and "changed: save.js" in out
    assert (game / "save.js").read_text() == "v2"
    assert (game / "rosh-layer.mjs").read_text() == "the game's own"
    assert run(root, "--ref", v2, "status", str(game)) == 0


def test_dir_kit_adds_and_removes(rosh, tmp_path):
    root, v1, v2 = rosh
    game = tmp_path / "addons" / "rosh"
    assert run(root, "--ref", v1, "install", "folder", str(game)) == 0
    assert sorted(p.name for p in game.iterdir()) == ["a.gd", "b.gd", "rosh-kit.json"]
    assert run(root, "--ref", v2, "update", str(game)) == 0
    assert sorted(p.name for p in game.iterdir()) == ["a.gd", "c.gd", "rosh-kit.json"]


def test_edited_kit_file_refuses_and_changes_nothing(rosh, tmp_path, capsys):
    root, v1, v2 = rosh
    game = tmp_path / "g"
    run(root, "--ref", v1, "install", "web", str(game))
    (game / "save.js").write_text("v1 with a local fix")
    before = {p.name: p.read_bytes() for p in game.iterdir()}
    assert run(root, "--ref", v2, "update", str(game)) == 3
    assert "save.js" in capsys.readouterr().err
    assert {p.name: p.read_bytes() for p in game.iterdir()} == before
    assert run(root, "--ref", v2, "status", str(game)) == 1


def test_missing_kit_file_counts_as_edited(rosh, tmp_path, capsys):
    root, v1, v2 = rosh
    game = tmp_path / "g"
    run(root, "--ref", v1, "install", "web", str(game))
    (game / "save.json").unlink()
    assert run(root, "--ref", v2, "update", str(game)) == 3
    assert "save.json (missing)" in capsys.readouterr().err


def test_dropping_a_save_format_refuses(rosh, tmp_path, capsys):
    root, v1, _ = rosh
    v3 = put(root, {"lang/save.json": json.dumps({"format": "rosh.save/2"})}, "v3")
    game = tmp_path / "g"
    run(root, "--ref", v1, "install", "web", str(game))
    assert run(root, "--ref", v3, "update", str(game)) == 3
    assert "rosh.save/1" in capsys.readouterr().err
    assert (game / "save.json").read_text() == json.dumps({"format": "rosh.save/1"})
    v4 = put(root, {"lang/save.json": json.dumps(
        {"format": "rosh.save/2", "also_reads": ["rosh.save/1"]})}, "v4")
    assert run(root, "--ref", v4, "update", str(game)) == 0


def test_install_refuses_over_other_files_with_kit_names(rosh, tmp_path, capsys):
    root, v1, _ = rosh
    game = tmp_path / "g"
    game.mkdir()
    (game / "save.js").write_text("hand-copied, older")
    assert run(root, "--ref", v1, "install", "web", str(game)) == 3
    assert "save.js" in capsys.readouterr().err
    assert sorted(p.name for p in game.iterdir()) == ["save.js"]
    assert run(root, "--ref", v1, "install", "web", str(game / "x")) == 0
    assert run(root, "--ref", v1, "install", "web", str(game / "x")) == 3  # already there


def test_packaged_kits_install_and_are_up_to_date(tmp_path, capsys):
    """What a released rosh-lang installs: every kit, through the `rosh` command."""
    for kit in ("three", "godot"):
        game = tmp_path / kit
        assert rosh_main(["kit", "install", kit, str(game)]) == 0
        m = json.loads((game / "rosh-kit.json").read_text())
        assert m["reads"] == ["rosh.save/1"]
        assert rosh_main(["kit", "status", str(game)]) == 0
        assert rosh_main(["kit", "update", str(game)]) == 0
    assert "already up to date" in capsys.readouterr().out


def test_only_a_marked_release_build_is_recorded_as_a_release(tmp_path):
    """A kit from a checkout or a locally built wheel must not say it came from a release."""
    import shutil
    kits = tmp_path / "kits"
    shutil.copytree(ru.packaged_dir(), kits, ignore=shutil.ignore_patterns("RELEASE"))

    def recorded(name):
        ru.install("three", tmp_path / name, ru.Packaged(kits))
        return json.loads((tmp_path / name / "rosh-kit.json").read_text())["source"]

    assert recorded("local") == "unreleased"
    (kits / "RELEASE").write_text("v0.0.1\n")  # a marker left from another version
    assert recorded("stale") == "unreleased"
    (kits / "RELEASE").write_text(f"v{ru.Packaged(kits).version}\n")
    assert recorded("tagged") == "release"
    # The marker is written by the release workflow, on a version tag only.
    ci = (LANG / ".github" / "workflows" / "ci.yml").read_text()
    step = ci[:ci.index("> kits/RELEASE")].rsplit("- name:", 1)[1]
    assert "if: startsWith(github.ref, 'refs/tags/v')" in step
    assert ci.index("> kits/RELEASE") < ci.index("uv build")


def test_uvx_commands_name_the_program_the_package_provides():
    """`uvx rosh-lang ...` fails: the package's only command is `rosh`."""
    import re
    assert '\nrosh = "rosh_lang.__main__:main"' in (LANG / "pyproject.toml").read_text()
    toolkit = LANG.parent / "rosh-dev" / "toolkit"  # not in the public rosh-lang repo
    docs = [Path(ru.__file__), *sorted(toolkit.glob("ROSHIFY.md")),
            *sorted(toolkit.glob("skills/roshify/**/*.md"))]
    texts = {str(p): p.read_text() for p in docs}
    texts["manifest"] = ru.manifest("web", ru.Packaged(), {})["about"]
    for where, text in texts.items():
        for cmd in re.findall(r"uvx [^`\n]*?\bkit\b", text):
            assert re.fullmatch(r"uvx --from rosh-lang(@latest|==[\d.]+) rosh kit", cmd), (where, cmd)
    assert "uvx --from rosh-lang" in texts["manifest"]


def test_ref_needs_repo(capsys):
    assert rosh_main(["kit", "--ref", "HEAD", "status", "x"]) == 3


@pytest.mark.skipif(not (LANG.parent / "rosh-godot").is_dir(),
                    reason="needs the Rosh monorepo, where the kits' sources live")
def test_built_kits_match_their_sources():
    """rosh-lang/kits/<kit>/ is what ships; it must be today's sources (tools/sync_kits.py)."""
    import subprocess
    import sys
    r = subprocess.run([sys.executable, str(LANG / "tools" / "sync_kits.py"), "--check"],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout


def test_starter_is_the_games_own_file(rosh, tmp_path, capsys):
    root, _, _ = rosh
    kits = json.loads(json.dumps(KITS))
    kits["kits"]["web"]["starter"] = {"mine.mjs": "lang/mine.mjs"}
    v3 = put(root, {"rosh-lang/kits/kits.json": json.dumps(kits), "lang/mine.mjs": "s1"}, "v3")
    v4 = put(root, {"lang/mine.mjs": "s2", "lang/save.js": "v4"}, "v4")
    game = tmp_path / "g"
    assert run(root, "--ref", v3, "install", "web", str(game)) == 0
    assert "yours to edit" in capsys.readouterr().out
    assert (game / "mine.mjs").read_text() == "s1"
    assert "mine.mjs" not in json.loads((game / "rosh-kit.json").read_text())["files"]
    (game / "mine.mjs").write_text("edited")
    assert run(root, "--ref", v3, "status", str(game)) == 0   # an edit there isn't a kit edit
    assert run(root, "--ref", v4, "update", str(game)) == 0
    assert (game / "mine.mjs").read_text() == "edited" and (game / "save.js").read_text() == "v4"


def test_install_keeps_a_starter_the_game_already_has(rosh, tmp_path):
    root, _, _ = rosh
    kits = json.loads(json.dumps(KITS))
    kits["kits"]["web"]["starter"] = {"mine.mjs": "lang/mine.mjs"}
    v3 = put(root, {"rosh-lang/kits/kits.json": json.dumps(kits), "lang/mine.mjs": "s1"}, "v3")
    game = tmp_path / "g"
    game.mkdir()
    (game / "mine.mjs").write_text("already here")
    assert run(root, "--ref", v3, "install", "web", str(game)) == 0
    assert (game / "mine.mjs").read_text() == "already here"


def test_the_packaged_three_kit_has_its_readme_and_starter():
    src = ru.Packaged()
    assert "README.md" in src.kit_files("three")
    assert list(src.starter_files("three")) == ["rosh-layer.mjs"]
