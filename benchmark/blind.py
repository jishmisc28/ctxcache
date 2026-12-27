"""Score ctxcache on a folder of labelled sessions: python benchmark/blind.py FOLDER OUT.json

"Found" means that ``ctxcache test`` fails, by default or with ``--max-waste 10``.
"""

import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from ctxcache import __version__
from ctxcache.diagnosis import diagnose
from ctxcache.usertest import read_requests


def one(job: tuple[str, dict]) -> dict:
    folder, row = job
    reports = diagnose(read_requests(f"{folder}/sessions/{row['id']}.jsonl"))
    waste = max(100 * r.waste / r.cost_index if r.cost_index else 0.0 for r in reports)
    default = any(r.verdict == "broken" for r in reports)
    return {
        "id": row["id"], "healthy": row["healthy"], "class": row["class"],
        "fails": default, "fails_with_max_waste_10": default or waste > 10,
        "waste_percent": round(waste, 1),
        "findings": sorted({f.cause for r in reports for f in r.findings if not f.minor}),
        "parts": {p.reason: round(p.cost, 1) for r in reports for p in r.parts
                  if p.avoidable and p.cost >= 1},
    }  # fmt: skip


def main() -> None:
    folder, out = sys.argv[1:]
    index = json.loads(Path(folder, "index.json").read_text())
    with ProcessPoolExecutor(3) as pool:
        rows = list(pool.map(one, [(folder, r) for r in index]))
    for key in ("fails", "fails_with_max_waste_10"):
        sick = [r[key] for r in rows if not r["healthy"]]
        well = [r[key] for r in rows if r["healthy"]]
        print(f"{key}: found {sum(sick)} of {len(sick)}, false alarms {sum(well)} of {len(well)}")
    for r in rows:
        if r["fails_with_max_waste_10"] == r["healthy"] or r["fails"] == r["healthy"]:
            print(r["id"], r["class"], r["waste_percent"], r["findings"], r["parts"])
    Path(out).write_text(json.dumps({"ctxcache": __version__, "rows": rows}, indent=1) + "\n")


if __name__ == "__main__":
    main()
