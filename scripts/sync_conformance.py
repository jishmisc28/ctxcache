"""Copy the judge from ctxcache into the conformance package, which never imports ctxcache.

usage: python scripts/sync_conformance.py [--check]
"""

import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]
SOURCE = ROOT / "src/ctxcache"
TARGET = ROOT / "conformance/src/prompt_cache_conformance/judge"
FILES = {
    "integrity.py": "integrity.py",
    "lab/provider_model.py": "provider_model.py",
    "cost.py": "cost.py",
    "data/providers.toml": "data/providers.toml",
}
NOTE = "# Copied by scripts/sync_conformance.py from {}. Edit it there.\n"


def main() -> int:
    stale = []
    for source, target in FILES.items():
        text = (SOURCE / source).read_text()
        text = text.replace("ctxcache.lab.", "prompt_cache_conformance.judge.")
        text = text.replace("ctxcache.", "prompt_cache_conformance.judge.")
        text = text.replace('"ctxcache"', '"prompt_cache_conformance.judge"')
        text = NOTE.format(f"src/ctxcache/{source}") + text
        path = TARGET / target
        if path.exists() and path.read_text() == text:
            continue
        stale.append(target)
        if "--check" not in sys.argv:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
    print("changed: " + ", ".join(stale) if stale else "in step")
    return 1 if stale and "--check" in sys.argv else 0


if __name__ == "__main__":
    raise SystemExit(main())
