"""Tables from receipts. Every number here can be rebuilt with ``pcc report``."""

from __future__ import annotations

import csv
import html
import io
import json
import statistics
from collections import Counter
from pathlib import Path
from typing import Any

from prompt_cache_conformance import corpus

Row = dict[str, Any]


def read(path: str | Path) -> list[Row]:
    with open(path, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def _systems(rows: list[Row], track: str) -> list[str]:
    seen: dict[str, None] = {}
    for r in rows:
        if r["type"] == "result" and r["track"] == track:
            seen.setdefault(r["system"])
    return list(seen)


def _of(rows: list[Row], system: str, track: str) -> list[Row]:
    return [
        r for r in rows if r["type"] == "result" and r["system"] == system and r["track"] == track
    ]


def _percent(part: int, whole: int) -> str:
    return f"{100 * part / whole:.0f}% ({part}/{whole})" if whole else "-"


def _table(head: list[str], body: list[list[Any]]) -> str:
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    lines += ["| " + " | ".join(str(c) for c in row) + " |" for row in body]
    return "\n".join(lines)


def confusion(rows: list[Row], health: dict[str, str]) -> Counter[str]:
    counts: Counter[str] = Counter()
    for r in rows:
        label = health.get(r["case"], "judgement")
        if label == "judgement":
            counts["not scored"] += 1
        elif r["status"] != "ok":
            counts[r["status"]] += 1
        elif r["verdict"] == "unknown":
            counts["unknown"] += 1
        else:
            bad = label == "defective"
            fail = r["verdict"] == "fail"
            counts[{(1, 1): "TP", (1, 0): "FN", (0, 1): "FP", (0, 0): "TN"}[(bad, fail)]] += 1
    return counts


def detection(rows: list[Row], track: str, health: dict[str, str]) -> str:
    head = ["System", "Real defects found", "False alarms on healthy", "Precision", "Right cause named",
            "TP", "FN", "FP", "TN", "Unknown", "Unsupported", "Error"]  # fmt: skip
    body = []
    for system in _systems(rows, track):
        mine = _of(rows, system, track)
        c = confusion(mine, health)
        named = [
            r
            for r in mine
            if r["status"] == "ok"
            and health.get(r["case"]) == "defective"
            and r["verdict"] == "fail"
        ]
        body.append([
            system, _percent(c["TP"], c["TP"] + c["FN"]), _percent(c["FP"], c["FP"] + c["TN"]),
            _percent(c["TP"], c["TP"] + c["FP"]), _percent(sum(bool(r["cause_right"]) for r in named), len(named)),
            c["TP"], c["FN"], c["FP"], c["TN"], c["unknown"], c["unsupported"], c["error"],
        ])  # fmt: skip
    return _table(head, body)


LEVELS = ("identical", "annotation", "normalised", "review", "unknown", "unsafe")


def integrity(rows: list[Row], track: str) -> str:
    head = ["System", "Cases run", "**Content lost or changed**", "Text moved (review)", "Unknown field",
            "Reordered only", "Cache settings only", "Unchanged", "Unsupported", "Error"]  # fmt: skip
    body = []
    for system in _systems(rows, track):
        if system.startswith("hand fix"):
            continue  # A person decided those edits. The judge grades tools.
        mine = _of(rows, system, track)
        c = Counter(r["integrity"] for r in mine if r["status"] == "ok")
        s = Counter(r["status"] for r in mine)
        body.append([system, s["ok"], f"**{c['unsafe']}**", c["review"], c["unknown"], c["normalised"],
                     c["annotation"], c["identical"], s["unsupported"], s["error"]])  # fmt: skip
    return _table(head, body)


def _priced(row: Row) -> tuple[float, float] | None:
    if row["status"] != "ok" or "simulated" not in row:
        return None
    before, after = (
        row["simulated"]["before"]["cost_index"],
        row["simulated"]["after"]["cost_index"],
    )
    return None if before is None or after is None else (before, after)


def economics(rows: list[Row], track: str) -> str:
    head = ["System", "Cases priced", "Cost before", "Cost after", "Cheaper", "Same", "Dearer",
            "Made a request the provider refuses", "Repaired a refused request"]  # fmt: skip
    body = []
    for system in _systems(rows, track):
        mine = _of(rows, system, track)
        pairs = [p for p in map(_priced, mine) if p]
        sim = [r["simulated"] for r in mine if r["status"] == "ok" and "simulated" in r]
        broke = sum(s["after"]["rejected"] > s["before"]["rejected"] for s in sim)
        mended = sum(s["after"]["rejected"] < s["before"]["rejected"] for s in sim)
        if not pairs:
            continue
        body.append([
            system, len(pairs), f"{statistics.mean(p[0] for p in pairs):.0f}",
            f"{statistics.mean(p[1] for p in pairs):.0f}", sum(b - a > 1 for b, a in pairs),
            sum(abs(b - a) <= 1 for b, a in pairs), sum(a - b > 1 for b, a in pairs), broke, mended,
        ])  # fmt: skip
    return _table(head, body)


def common(rows: list[Row], track: str) -> str:
    """The same cases for every system, so the averages can be compared."""
    systems = [s for s in _systems(rows, track) if not s.startswith("hand fix")]
    priced = {s: {r["case"]: p for r in _of(rows, s, track) if (p := _priced(r))} for s in systems}
    shared = sorted(set.intersection(*(set(v) for v in priced.values()))) if priced else []
    if not shared:
        return "No case was priced for every system."
    body = [
        [s, f"{statistics.mean(priced[s][c][1] for c in shared):.0f}"]
        for s in systems
    ]  # fmt: skip
    return f"{len(shared)} cases: {', '.join(shared)}\n\n" + _table(["System", "Cost after"], body)


def accounting(rows: list[Row]) -> str:
    items = [a["id"] for a in corpus.load_accounting()]
    body = []
    for system in _systems(rows, "account"):
        mine = {r["case"]: r for r in _of(rows, system, "account")}
        cells = []
        for item in items:
            r = mine.get(item)
            cells.append(
                "-"
                if r is None
                else ("right" if r.get("right") else "WRONG")
                if r["status"] == "ok"
                else r["status"]
            )
        body.append([system, *cells])
    return _table(["System", *items], body)


def agents(rows: list[Row], health: dict[str, str]) -> str:
    items = [
        a["id"] for a in json.loads((Path(corpus.__file__).parent / "agents-v1.json").read_text())
    ]
    body = []
    for system in _systems(rows, "agent"):
        mine = {r["case"]: r for r in _of(rows, system, "agent")}
        cells = []
        for item in items:
            r = mine[item]
            cell = r["verdict"] if r["status"] == "ok" else r["status"]
            if r.get("tool_ran"):
                cell += ", tool ran"
            cells.append(cell)
        body.append([system, *cells])
    return _table(["System", *items], body)


def overhead(rows: list[Row]) -> str:
    body = []
    for track in ("detect", "transform", "add"):
        for system in _systems(rows, track):
            mine = _of(rows, system, track)
            times = [
                r["elapsed_ms"] for r in mine if r["status"] == "ok" and r["elapsed_ms"] is not None
            ]
            if not times:
                continue
            every = [r for r in rows if r["type"] == "result" and r["system"] == system]
            memory = next((r["peak_memory_mb"] for r in every if r.get("peak_memory_mb")), "-")
            body.append(
                [system, track, f"{statistics.median(times):.0f}", f"{max(times):.0f}", memory]
            )
    return _table(["System", "Track", "Median ms per case", "Slowest ms", "Adapter peak MB"], body)


def every_case(rows: list[Row], cases: list[Row], track: str) -> str:
    systems = _systems(rows, track)
    index = {
        (r["system"], r["case"]): r for r in rows if r["type"] == "result" and r["track"] == track
    }
    body = []
    for case in cases:
        cells = []
        for system in systems:
            r = index.get((system, case["id"]))
            if r is None:
                cells.append("")
            elif r["status"] != "ok":
                cells.append(r["status"])
            elif track == "detect":
                causes = ", ".join(r["causes"]).replace("_", " ")
                cells.append(r["verdict"] + (f": {causes}" if causes else ""))
            else:
                p = _priced(r)
                cells.append(r["integrity"] + (f", {p[0]:.0f} to {p[1]:.0f}" if p else ", refused"))
        body.append([case["id"], case["title"], case["health"], *cells])
    return _table(["Case", "Title", "Label", *systems], body)


def _labels(rows: list[Row], cases: list[Row]) -> list[Row]:
    ran = {r["case"] for r in rows if r["type"] == "result"}
    return [c for c in cases if c["id"] in ran]


def scorecard(rows: list[Row], cases: list[Row]) -> str:
    run = next(r for r in rows if r["type"] == "run")
    agents_list = json.loads((Path(corpus.__file__).parent / "agents-v1.json").read_text())
    health = {c["id"]: c["health"] for c in [*cases, *agents_list]}
    labels = Counter(c["health"] for c in cases)
    versions = {
        r["system"]: f"{r['tool']} {r['tool_version']}" for r in rows if r["type"] == "result"
    }
    limits = {r["system"]: r["limits"] for r in rows if r["type"] == "result" and r["limits"]}
    excluded = [f"- {r['system']}: {r['reason']}" for r in rows if r["type"] == "excluded"]
    parts = [
        "# Scorecard",
        f"Benchmark {run['benchmark_version']}, corpus {run['corpus']} (`{run['corpus_sha256']}`), "
        f"run {run['started']}. {labels['defective']} defective, {labels['healthy']} healthy, "
        f"{labels['judgement']} reported but not scored.",
        "No model was called. Costs are SIMULATED from the providers' published rules and prices, "
        "as an index where sending the case with no caching costs 100. There is no overall score.",
        "**Conflict of interest:** the authors of this benchmark also write ctxcache. "
        + (
            "ctxcache was developed with these cases in view, so its result here is not evidence of "
            "how it does on unseen ones. See the held-out run and GOVERNANCE.md."
            if run["corpus"].startswith("v")
            else "These cases were written after the ctxcache code was committed, and the first run "
            "is the one reported. The authors still chose the cases. See GOVERNANCE.md."
        ),
    ]
    if _systems(rows, "detect"):
        parts += [
            "## 1. Does it find real defects, and leave healthy prompts alone?",
            detection(rows, "detect", health),
            'A tool that answers "not enough calls to judge" is counted as unknown, not as wrong.',
        ]
    if _systems(rows, "add"):
        parts += [
            "## 2. Adding caching to an application that has none",
            "The Anthropic cases with every cache marker removed. This is the job the frameworks' caching options do.",
            "**Is the request still the same?**",
            integrity(rows, "add"),
            "**What does it cost? (SIMULATED)**",
            economics(rows, "add"),
            "Averages above cover different numbers of cases. This table covers only the cases that every system could run.",
            common(rows, "add"),
        ]
    if _systems(rows, "transform"):
        parts += [
            "## 3. Rewriting the requests as recorded",
            "Every case, with whatever markers it already has. Most need a change that only the author can make, so small average gains are expected.",
            "**Is the request still the same?**",
            integrity(rows, "transform"),
            "**What does it cost? (SIMULATED)**",
            economics(rows, "transform"),
            '"Hand fix" is what a person would write for the cases that have an obvious fix. It shows what is possible.',
        ]
    if _systems(rows, "account"):
        parts += ["## 4. Does it price a real usage record correctly?", accounting(rows)]
    if _systems(rows, "agent"):
        titles = "\n".join(f"- {a['id']}: {a['title']} ({a['health']})" for a in agents_list)
        parts += ["## 5. Unmodified applications", agents(rows, health), titles]
    parts += [
        "## 6. Time and memory",
        overhead(rows),
        "Several systems ran at once on one machine. Read these as rough sizes.",
    ]
    parts += [
        "## Systems",
        "\n".join(
            f"- {s}: {v}" + (f". Limits: {'; '.join(limits[s])}" if s in limits else "")
            for s, v in versions.items()
        ),
    ]
    if excluded:
        parts += ["## Could not run", "\n".join(excluded)]
    for track, name in (
        ("detect", "Every detection result"),
        ("add", "Adding caching: every result, with cost before and after"),
        ("transform", "Rewriting: every result, with cost before and after"),
    ):
        if _systems(rows, track):
            parts += [f"## {name}", every_case(rows, _labels(rows, cases), track)]
    return "\n\n".join(parts) + "\n"


def as_csv(rows: list[Row]) -> str:
    fields = ["track", "system", "tool_version", "case", "status", "verdict", "causes", "cause_right",
              "integrity", "cost_before", "cost_after", "expected_usd", "cost_usd", "right", "tool_ran",
              "elapsed_ms", "evidence", "reason"]  # fmt: skip
    out = io.StringIO()
    writer = csv.DictWriter(out, fields, extrasaction="ignore", lineterminator="\n")
    writer.writeheader()
    for r in rows:
        if r["type"] != "result":
            continue
        p = _priced(r) or ("", "")
        writer.writerow(
            {**r, "causes": " ".join(r.get("causes", [])), "cost_before": p[0], "cost_after": p[1]}
        )
    return out.getvalue()


def as_html(markdown: str) -> str:
    """A plain page: headings, paragraphs, and tables."""
    out = ["<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'>",
           "<title>Prompt cache conformance scorecard</title>",
           "<style>body{font:16px/1.5 system-ui;max-width:75rem;margin:2rem auto;padding:0 1rem}"
           "table{border-collapse:collapse;display:block;overflow-x:auto;font-size:14px}"
           "td,th{border:1px solid #bbb;padding:.3rem .6rem;text-align:left}"
           "@media(prefers-color-scheme:dark){body{background:#161616;color:#eee}}</style>"]  # fmt: skip
    for block in markdown.strip().split("\n\n"):
        lines = block.split("\n")
        if block.startswith("#"):
            level = len(block) - len(block.lstrip("#"))
            out.append(f"<h{level}>{_inline(block.lstrip('# '))}</h{level}>")
        elif block.startswith("|"):
            cells = [[_inline(c.strip()) for c in line.strip("|").split("|")] for line in lines]
            out.append("<table><tr>" + "".join(f"<th>{c}</th>" for c in cells[0]) + "</tr>")
            out += ["<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in cells[2:]]
            out.append("</table>")
        elif block.startswith("- "):
            out.append(
                "<ul>" + "".join(f"<li>{_inline(line[2:])}</li>" for line in lines) + "</ul>"
            )
        else:
            out.append(f"<p>{_inline(block)}</p>")
    return "\n".join(out) + "\n"


def _inline(text: str) -> str:
    pieces = html.escape(text).split("**")
    return "".join(f"<strong>{p}</strong>" if i % 2 else p for i, p in enumerate(pieces)).replace(
        "`", ""
    )


def write(rows: list[Row], folder: Path, check: bool = False) -> int:
    run = next(r for r in rows if r["type"] == "run")
    name = run["corpus"]
    source = None if name.startswith("v") else corpus.HERE / name
    if source is not None and not source.is_dir():
        source = folder / "cases"  # a contributor's own cases travel with the receipts
    cases = corpus.load(source, raw=True)
    if not cases:
        raise ValueError(f"the cases for {name} must be in {source}")
    text = scorecard(rows, cases)
    files = {"scorecard.md": text, "scorecard.html": as_html(text), "results.csv": as_csv(rows)}
    changed = []
    for name, value in files.items():
        path = folder / name
        if check:
            if not path.exists() or path.read_text(encoding="utf-8") != value:
                changed.append(name)
        else:
            path.write_text(value, encoding="utf-8")
    if check:
        print(
            "differs from the receipts: " + ", ".join(changed)
            if changed
            else "tables match the receipts"
        )
    return 1 if changed else 0
