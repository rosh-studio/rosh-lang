"""Put Rosh into a game, and later bring it up to a newer Rosh, safely (P-067).

  rosh kit install three|godot <dir>   copy the kit in and write rosh-kit.json
  rosh kit status <dir>                exit 0 up to date, 1 kit files edited, 2 behind
  rosh kit update <dir>                replace the kit with this Rosh's

<dir> is where the kit lives in the game: three.js, the page's rosh/ folder; Godot, addons/rosh.

Releases: the kits ship inside the rosh-lang package, from 0.11.0, and carry its version. A game
takes the latest Rosh with `uvx --from rosh-lang@latest rosh kit update addons/rosh`, or a given
one with `uvx --from rosh-lang==0.11.0 rosh kit update addons/rosh`. The package's program is
`rosh`, hence `--from`.
A kit may also have starter files (three.js: rosh-layer.mjs). Those become the game's own: install
copies each one in if the game doesn't have it, and neither status nor update ever touches it.
In the Rosh monorepo, `--repo PATH [--ref REF]` builds the kit from the sources instead, as
they are now or at a git ref.

rosh-kit.json records `"source": "release"` only for a package built by the release workflow
from a version tag (it writes kits/RELEASE); a checkout or a locally built wheel records
"unreleased", whatever its version number says.

What update promises:
  - It touches only the files rosh-kit.json lists. The game's own files beside them stay.
  - It refuses, changing nothing, if any kit file was edited in the game, because an edit
    there would be lost. The change belongs in the game's own file instead.
  - It refuses, changing nothing, if the new Rosh would stop reading a save format the
    old one read: players' saves must keep loading.
  - Afterwards, run the game's rosh-check: the update isn't done until it passes.
Standard library only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

MANIFEST = "rosh-kit.json"
FORMAT = "rosh.kit/1"
KITS_JSON = "rosh-lang/kits/kits.json"
STARTER = "starter"


class Refused(Exception):
    pass


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def packaged_dir() -> Path:
    """The built kits: inside the installed wheel, or rosh-lang/kits in a checkout."""
    here = Path(__file__).resolve().parent
    for d in (here / "kits", here.parents[1] / "kits"):
        if (d / "kits.json").is_file():
            return d
    raise Refused("this rosh-lang has no kits folder")


class Packaged:
    """The kits that came with this rosh-lang: a release, or an unreleased checkout or build."""

    def __init__(self, root: Path | None = None):
        from rosh_lang import __version__
        self.root = root or packaged_dir()
        marker = self.root / "RELEASE"
        tagged = marker.is_file() and marker.read_text().strip() == f"v{__version__}"
        self.version, self.commit = __version__, "release" if tagged else "unreleased"

    def kit_files(self, kit: str) -> dict[str, bytes]:
        d = self.root / kit
        if not d.is_dir():
            names = sorted(p.name for p in self.root.iterdir() if p.is_dir())
            raise Refused(f"no kit called {kit!r} (there are: {', '.join(names)})")
        return {p.name: p.read_bytes() for p in sorted(d.iterdir()) if p.is_file()}

    def starter_files(self, kit: str) -> dict[str, bytes]:
        d = self.root / kit / STARTER
        return {p.name: p.read_bytes() for p in sorted(d.iterdir())} if d.is_dir() else {}


class Repo:
    """The kits built from the Rosh monorepo's sources, as they are now (ref None) or at a ref."""

    def __init__(self, root: Path, ref: str | None):
        self.root, self.ref = root, ref
        if ref is not None:
            self.commit = self._git("rev-parse", "--short", f"{ref}^{{commit}}").decode().strip()
        else:
            try:
                self.commit = self._git("rev-parse", "--short", "HEAD").decode().strip() + "+"
            except Refused:
                self.commit = "unknown"
        self.version = "unknown"
        for line in self.read("rosh-lang/pyproject.toml").decode().splitlines():
            if line.startswith("version"):
                self.version = line.split("=", 1)[1].strip().strip('"')
                break

    def _git(self, *args: str) -> bytes:
        r = subprocess.run(["git", "-C", str(self.root), *args], capture_output=True)
        if r.returncode:
            raise Refused(f"git {' '.join(args)}: {r.stderr.decode().strip()}")
        return r.stdout

    def read(self, path: str) -> bytes:
        if self.ref is None:
            return (self.root / path).read_bytes()
        return self._git("show", f"{self.ref}:{path}")

    def list_dir(self, path: str) -> list[str]:
        if self.ref is None:
            return sorted(p.name for p in (self.root / path).iterdir() if p.is_file())
        out = self._git("ls-tree", "--name-only", f"{self.ref}:{path}").decode().split("\n")
        return sorted(n for n in out if n)

    def kit_files(self, kit: str) -> dict[str, bytes]:
        try:
            kits = json.loads(self.read(KITS_JSON))
        except (Refused, FileNotFoundError):
            # A Rosh from before kits.json existed: today's list says which files make the kit.
            kits = json.loads((packaged_dir() / "kits.json").read_text())
        if kit not in kits["kits"]:
            raise Refused(f"no kit called {kit!r} (there are: {', '.join(sorted(kits['kits']))})")
        k = kits["kits"][kit]
        if "dir" in k:
            files = {n: self.read(f"{k['dir']}/{n}") for n in self.list_dir(k["dir"])}
        else:
            files = {n: self.read(p) for n, p in k["files"].items()}
        for name, pairs in k.get("rewrite", {}).items():
            text = files[name].decode()
            for old, new in pairs:
                if old not in text:
                    raise Refused(f"kit {kit}: {name} no longer has {old}; fix kits.json")
                text = text.replace(old, new)
            files[name] = text.encode()
        if MANIFEST in files:
            raise Refused(f"kit {kit} may not hold a file called {MANIFEST}")
        return files

    def starter_files(self, kit: str) -> dict[str, bytes]:
        try:
            k = json.loads(self.read(KITS_JSON))["kits"].get(kit, {})
        except (Refused, FileNotFoundError):   # a Rosh from before kits.json existed
            return {}
        return {n: self.read(p) for n, p in k.get("starter", {}).items()}


def reads(files: dict[str, bytes]) -> list[str]:
    """The save formats this kit reads, from its own save.json."""
    if "save.json" not in files:
        return []
    d = json.loads(files["save.json"])
    return sorted({d["format"], *d.get("also_reads", [])})


def manifest(kit: str, src, files: dict[str, bytes]) -> dict:
    return {
        "format": FORMAT,
        "about": "Written by `rosh kit`. The files listed here are Rosh's: don't edit them in "
                 "the game; take a newer Rosh with `uvx --from rosh-lang@latest rosh kit update "
                 "<this folder>` (kits need rosh-lang 0.11.0 or later).",
        "kit": kit,
        "rosh_lang": src.version,
        "source": src.commit,
        "reads": reads(files),
        "files": {n: sha(b) for n, b in sorted(files.items())},
    }


def load_manifest(dest: Path) -> dict:
    p = dest / MANIFEST
    if not p.is_file():
        raise Refused(f"{dest} has no {MANIFEST}: put Rosh in with `rosh kit install` first")
    m = json.loads(p.read_text())
    if m.get("format") != FORMAT:
        raise Refused(f"{p} is not a {FORMAT} manifest")
    return m


def edited(dest: Path, m: dict) -> list[str]:
    """Kit files in the game that differ from what was installed (or are gone)."""
    out = []
    for name, want in m["files"].items():
        p = dest / name
        if not p.is_file():
            out.append(f"{name} (missing)")
        elif sha(p.read_bytes()) != want:
            out.append(name)
    return out


def plan(old: dict[str, str], new: dict[str, bytes]) -> tuple[list[str], list[str], list[str]]:
    changed = sorted(n for n in new if n in old and old[n] != sha(new[n]))
    added = sorted(n for n in new if n not in old)
    removed = sorted(n for n in old if n not in new)
    return changed, added, removed


def write_all(dest: Path, files: dict[str, bytes], remove: list[str], m: dict) -> None:
    """Stage every file first, then move them in, then the manifest last."""
    dest.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=".rosh-kit-", dir=dest))
    try:
        for name, data in files.items():
            (stage / name).write_bytes(data)
        for name in files:
            os.replace(stage / name, dest / name)
        for name in remove:
            (dest / name).unlink(missing_ok=True)
        (stage / MANIFEST).write_text(json.dumps(m, indent=2) + "\n")
        os.replace(stage / MANIFEST, dest / MANIFEST)
    finally:
        shutil.rmtree(stage, ignore_errors=True)


def install(kit: str, dest: Path, src) -> list[str]:
    if (dest / MANIFEST).exists():
        raise Refused(f"{dest} already has Rosh ({MANIFEST}): use `rosh kit update`")
    files = src.kit_files(kit)
    clash = sorted(n for n in files if (dest / n).exists() and (dest / n).read_bytes() != files[n])
    if clash:
        raise Refused("these files are already there and aren't this Rosh's, so nothing was "
                      "changed. Move them out of the way (the game's own code belongs outside "
                      "the kit):\n  " + "\n  ".join(clash))
    m = manifest(kit, src, files)
    write_all(dest, files, [], m)
    starters = {n: b for n, b in src.starter_files(kit).items() if not (dest / n).exists()}
    for name, data in starters.items():
        (dest / name).write_bytes(data)
    lines = [f"installed Rosh {m['rosh_lang']} ({m['source']}), kit {kit}: {len(files)} files",
             f"reads saves: {', '.join(m['reads']) or 'none'}"]
    if starters:
        lines.append(f"yours to edit: {', '.join(str(dest / n) for n in starters)}")
    if "README.md" in files:
        lines.append(f"next: read {dest / 'README.md'}")
    return lines


def status(dest: Path, src) -> tuple[int, list[str]]:
    m = load_manifest(dest)
    lines = [f"kit {m['kit']}: Rosh {m['rosh_lang']} ({m['source']})"]
    ed = edited(dest, m)
    if ed:
        lines.append("edited in the game (update will refuse until these are put back):")
        lines += [f"  {n}" for n in ed]
    changed, added, removed = plan(m["files"], src.kit_files(m["kit"]))
    if not (changed or added or removed):
        lines.append(f"same files as Rosh {src.version} ({src.commit})")
        return (1 if ed else 0), lines
    lines.append(f"differs from Rosh {src.version} ({src.commit}): {len(changed)} changed, "
                 f"{len(added)} new, {len(removed)} gone")
    return (1 if ed else 2), lines


def update(dest: Path, src) -> list[str]:
    m = load_manifest(dest)
    ed = edited(dest, m)
    if ed:
        raise Refused("nothing was changed: these kit files were edited in the game, and an "
                      "update would lose the edits. Move the change into the game's own file "
                      "(or ask for it in Rosh), put the file back, and run update again:\n  "
                      + "\n  ".join(ed))
    new = src.kit_files(m["kit"])
    lost = sorted(set(m.get("reads", [])) - set(reads(new)))
    if lost:
        raise Refused("nothing was changed: the new Rosh no longer reads saves in "
                      + ", ".join(lost) + ", and players may have them")
    changed, added, removed = plan(m["files"], new)
    nm = manifest(m["kit"], src, new)
    if not (changed or added or removed):
        if (nm["source"], nm["rosh_lang"]) != (m["source"], m["rosh_lang"]):
            write_all(dest, {}, [], nm)
        return [f"already up to date: Rosh {nm['rosh_lang']} ({nm['source']})"]
    write_all(dest, {n: new[n] for n in changed + added}, removed, nm)
    lines = [f"updated kit {m['kit']}: Rosh {m['rosh_lang']} ({m['source']}) -> "
             f"{nm['rosh_lang']} ({nm['source']})"]
    for label, names in (("changed", changed), ("new", added), ("gone", removed)):
        if names:
            lines.append(f"  {label}: {', '.join(names)}")
    lines.append("now run the game's rosh-check: the update isn't done until it passes")
    return lines


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="rosh kit", description=__doc__.split("\n")[0])
    ap.add_argument("--repo", type=Path, help="build the kit from this Rosh monorepo instead")
    ap.add_argument("--ref", help="with --repo: a git commit, branch or tag")
    sub = ap.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("install")
    i.add_argument("kit")
    i.add_argument("dest", type=Path)
    for c in ("status", "update"):
        sub.add_parser(c).add_argument("dest", type=Path)
    a = ap.parse_args(argv)
    try:
        if a.ref and not a.repo:
            raise Refused("--ref needs --repo")
        src = Repo(a.repo.resolve(), a.ref) if a.repo else Packaged()
        if a.cmd == "install":
            print("\n".join(install(a.kit, a.dest, src)))
            return 0
        if a.cmd == "status":
            code, lines = status(a.dest, src)
            print("\n".join(lines))
            return code
        print("\n".join(update(a.dest, src)))
        return 0
    except Refused as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
