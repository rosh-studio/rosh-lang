"""Build rosh-lang/kits/<kit>/ from the Rosh monorepo's sources (rosh-lang/kits/kits.json).

The built kits are committed and ship inside the rosh-lang package, so a released rosh-lang
carries the exact Rosh files a game installs. Run this after changing any source a kit names.

  python3 rosh-lang/tools/sync_kits.py           # rebuild
  python3 rosh-lang/tools/sync_kits.py --check   # exit 1 if a built kit differs from its sources
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "rosh-lang" / "src"))
from rosh_lang.kit import STARTER, Repo  # noqa: E402

KITS = ROOT / "rosh-lang" / "kits"


def drift() -> list[str]:
    src, out = Repo(ROOT, None), []
    for kit in json.loads((KITS / "kits.json").read_text())["kits"]:
        want = src.kit_files(kit)
        d = KITS / kit
        have = {p.name: p.read_bytes() for p in d.iterdir() if p.is_file()} if d.is_dir() else {}
        out += [f"{kit}/{n}" for n in sorted(set(want) | set(have)) if want.get(n) != have.get(n)]
        want, d = src.starter_files(kit), d / STARTER
        have = {p.name: p.read_bytes() for p in d.iterdir()} if d.is_dir() else {}
        out += [f"{kit}/{STARTER}/{n}" for n in sorted(set(want) | set(have))
                if want.get(n) != have.get(n)]
    return out


def main() -> int:
    if "--check" in sys.argv:
        bad = drift()
        if bad:
            print("built kits differ from their sources (run rosh-lang/tools/sync_kits.py):")
            print("\n".join(f"  {b}" for b in bad))
            return 1
        print("built kits match their sources")
        return 0
    src = Repo(ROOT, None)
    for kit in json.loads((KITS / "kits.json").read_text())["kits"]:
        want, d = src.kit_files(kit), KITS / kit
        d.mkdir(exist_ok=True)
        for p in d.iterdir():
            if p.is_file() and p.name not in want:
                p.unlink()
        for n, b in want.items():
            (d / n).write_bytes(b)
        starters = src.starter_files(kit)
        for n, b in starters.items():
            (d / STARTER).mkdir(exist_ok=True)
            (d / STARTER / n).write_bytes(b)
        print(f"{kit}: {len(want)} files, {len(starters)} starter")
    return 0


if __name__ == "__main__":
    sys.exit(main())
