"""Load, expand, and validate the cases.

A case is one JSON file. ``{{policy:N}}`` or ``{{policy:N:name}}`` inside a string stands
for N characters of filler prose. The same N and name always give the same text.
"""

from __future__ import annotations

import hashlib
import json
import random
import re
from decimal import Decimal
from pathlib import Path
from typing import Any

HERE = Path(__file__).parent
VERSION = "1.0.0"
HEALTH = ("healthy", "defective", "judgement")
CAUSES = {
    "changing_text": "Text that differs per call sits before text that repeats",
    "tool_order": "The same tools in another order",
    "tool_serialization": "The same tools written with other bytes",
    "tool_set": "A tool was added, removed, or edited",
    "history_edit": "A message that was already sent has changed or gone",
    "missing_marker": "The provider was never asked to cache",
    "misplaced_marker": "A marker exists but cannot match",
    "invalid_marker": "The provider would refuse or ignore the marker",
}
REQUIRED = ("id", "version", "title", "category", "health", "expected_causes", "provider",
            "model", "rationale", "evidence", "calls")  # fmt: skip
_MACRO = re.compile(r"\{\{policy:(\d+)(?::([\w-]+))?\}\}")
_WORDS = (
    "customer order refund policy agent must check record before reply with clear reason and "
    "never share private data while the case stays open until a manager signs the final note"
).split()


def filler(size: int, name: str) -> str:
    rng = random.Random(f"{name}")
    parts: list[str] = []
    length = 0
    while length < size:
        sentence = " ".join(rng.choices(_WORDS, k=rng.randint(7, 14))).capitalize() + ". "
        parts.append(sentence)
        length += len(sentence)
    return "".join(parts)[: size - 1].rstrip(" .") + "."


def expand(value: Any) -> Any:
    if isinstance(value, str):
        return _MACRO.sub(lambda m: filler(int(m[1]), m[2] or "main"), value)
    if isinstance(value, list):
        return [expand(v) for v in value]
    if isinstance(value, dict):
        return {k: expand(v) for k, v in value.items()}
    return value


def digest(cases: list[dict[str, Any]]) -> str:
    text = json.dumps(cases, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def load(folder: Path | None = None, *, raw: bool = False) -> list[dict[str, Any]]:
    paths = sorted((folder or HERE / "v1").glob("*.json"))
    cases = [json.loads(p.read_text(encoding="utf-8")) for p in paths]
    return cases if raw else [expand(c) for c in cases]


def load_accounting() -> list[dict[str, Any]]:
    data: list[dict[str, Any]] = json.loads((HERE / "accounting-v1.json").read_text())
    return data


def validate(folder: Path | None = None) -> list[str]:
    """Every problem found, one per line. An empty list means the corpus is usable."""
    from prompt_cache_conformance.judge.provider_model import ProviderCacheModel

    problems = []
    seen: set[str] = set()
    paths = sorted((folder or HERE / "v1").glob("*.json"))
    if not paths:
        return ["no cases found"]
    for path in paths:
        try:
            case = json.loads(path.read_text(encoding="utf-8"))
        except ValueError as error:
            problems.append(f"{path.name}: not JSON: {error}")
            continue
        missing = [k for k in REQUIRED if k not in case]
        if missing:
            problems.append(f"{path.name}: missing {', '.join(missing)}")
            continue
        name = case["id"]
        if name in seen:
            problems.append(f"{path.name}: {name} is used twice")
        seen.add(name)
        if not path.name.startswith(f"{name}-"):
            problems.append(f"{path.name}: the file name must start with {name}-")
        if case["health"] not in HEALTH:
            problems.append(f"{name}: health must be one of {', '.join(HEALTH)}")
        bad = [c for c in case["expected_causes"] if c not in CAUSES]
        if bad:
            problems.append(f"{name}: unknown cause {', '.join(bad)}")
        if (case["health"] == "defective") != bool(case["expected_causes"]):
            problems.append(
                f"{name}: a defective case needs a cause, and no other case may have one"
            )
        if not str(case["evidence"].get("url", "")).startswith("https://"):
            problems.append(f"{name}: evidence needs an https URL")
        times = [c["at"] for c in case["calls"]]
        if not times or times != sorted(times):
            problems.append(f"{name}: calls must exist and be in time order")
        if "fixed" in case and len(case["fixed"]) != len(case["calls"]):
            problems.append(f"{name}: fixed must have as many calls as the case")
        problems += _simulate(expand(case), ProviderCacheModel)
    for item in load_accounting() if folder is None else []:
        total = sum(
            Decimal(n) * Decimal(price)
            for n, price in re.findall(r"(\d+) x ([\d.]+)", item["working"])
        )
        if total / 10**6 != Decimal(item["expected_usd"]):
            problems.append(f"{item['id']}: the working does not give expected_usd")
    return problems


def _simulate(case: dict[str, Any], model_class: Any) -> list[str]:
    """The published rules must agree with the label."""
    caches: dict[str, Any] = {}
    reads: list[int] = []
    rejected = False
    for call in case["calls"]:
        request = call["request"]
        model = request.get("model") or request.get("modelId")
        cache = caches.setdefault(model, model_class(case["provider"], model))
        try:
            reads.append(cache.call(request, call["at"]).read)
        except ValueError:
            rejected = True
    name = case["id"]
    if rejected and "invalid_marker" not in case["expected_causes"]:
        return [f"{name}: the provider rules reject this request, but the label does not say so"]
    expects_misses = case.get("category") in ("below minimum", "single shot", "outside TTL")
    if case["health"] == "healthy" and not expects_misses and not any(reads):
        return [f"{name}: labelled healthy, but the rules give no cache read"]
    if case["health"] == "healthy" and expects_misses and any(reads):
        return [f"{name}: labelled as an expected miss, but the rules give a cache read"]
    return []
