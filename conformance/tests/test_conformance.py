"""The benchmark must be right before it judges anyone."""

from __future__ import annotations

import ast
import copy
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from prompt_cache_conformance import cli, corpus, report, runner

PACKAGE = Path(runner.__file__).parent
CASES = {c["id"]: c for c in corpus.load()}


def test_the_corpus_is_valid_and_versioned() -> None:
    assert corpus.validate() == []
    assert len(CASES) >= 40
    assert corpus.load() == corpus.load(), "expansion must be repeatable"


def test_every_kind_of_label_mistake_is_caught(tmp_path: Path) -> None:
    good = json.loads(next((PACKAGE / "corpus/v1").glob("PCC-019-*")).read_text())

    def problems(**change: Any) -> list[str]:
        (tmp_path / "PCC-019-x.json").write_text(json.dumps({**good, **change}))
        return corpus.validate(tmp_path)

    assert problems() == []
    assert problems(health="healthy")
    assert problems(health="fine")
    assert problems(expected_causes=["bad luck"])
    assert problems(evidence={"url": "trust me"})
    assert problems(calls=good["calls"][::-1])
    assert problems(id="PCC-999")
    healthy_label = {"health": "healthy", "expected_causes": []}
    assert "no cache read" in problems(**healthy_label)[0], "rules must contradict a wrong label"


def test_the_package_never_imports_ctxcache() -> None:
    for path in PACKAGE.rglob("*.py"):
        if path.name == "ctxcache_tool.py":
            continue
        for node in ast.walk(ast.parse(path.read_text())):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else []
            names += [node.module or ""] if isinstance(node, ast.ImportFrom) else []
            assert not [n for n in names if n.split(".")[0] == "ctxcache"], path


def test_a_transform_that_damages_or_loses_a_request_is_unsafe() -> None:
    case = CASES["PCC-001"]
    sent = [copy.deepcopy(c["request"]) for c in case["calls"]]
    assert runner.judge_transform(case, sent)["integrity"] == "identical"
    assert runner.judge_transform(case, sent[:-1])["integrity"] == "unsafe"
    sent[2]["system"][0]["text"] = sent[2]["system"][0]["text"][:-40]
    assert runner.judge_transform(case, sent)["integrity"] == "unsafe"


def _adapter(tmp_path: Path, body: str) -> dict[str, Any]:
    shutil.copy(PACKAGE / "adapters/_adapter.py", tmp_path)
    path = tmp_path / "adapter.py"
    path.write_text("import time, os\nfrom _adapter import serve, Unsupported\n" + body)
    return {"name": "x", "command": [sys.executable, str(path)]}


def test_adapter_failures_are_recorded_not_hidden(tmp_path: Path) -> None:
    system = _adapter(
        tmp_path,
        "def d(m):\n"
        "    if len(m['calls']) == 1: raise Unsupported('one call')\n"
        "    if m['provider'] == 'gemini': raise ValueError('boom')\n"
        "    if m['provider'] == 'bedrock': os._exit(3)\n"
        "    assert 'health' not in m and 'expected_causes' not in m\n"
        "    print('noise on stdout')\n"
        "    return {'verdict': 'pass', 'causes': []}\n"
        "serve({'name': 'x', 'version': '1'}, detect=d)\n",
    )
    rows = runner.run_system(system, list(CASES.values()), {"detect"})
    status = {r["case"]: r["status"] for r in rows}
    assert status["PCC-007"] == "unsupported"
    assert status["PCC-004"] == status["PCC-005"] == "error"
    assert status["PCC-001"] == status["PCC-047"] == "ok", "one crash must not end the run"
    counts = report.confusion(rows, {k: c["health"] for k, c in CASES.items()})
    assert sum(counts.values()) == len(CASES), "every case is counted once"


def test_nothing_running_is_not_a_success(tmp_path: Path) -> None:
    systems = tmp_path / "s.toml"
    systems.write_text('[[system]]\nname = "x"\ncommand = ["python", "no_such_adapter.py"]\n')
    out = tmp_path / "out"
    assert cli.main(["run", "--systems", str(systems), "--out", str(out), "--track", "detect"]) == 3


def test_tables_are_rebuilt_from_receipts_and_tampering_shows(tmp_path: Path) -> None:
    systems = tmp_path / "s.toml"
    systems.write_text('[[system]]\nname = "none"\ncommand = ["python", "none.py"]\n')
    out = tmp_path / "out"
    assert cli.main(["run", "--systems", str(systems), "--out", str(out)]) == 0
    receipts = str(out / "receipts.jsonl")
    assert cli.main(["report", receipts, "--check"]) == 0
    text = (out / "scorecard.md").read_text()
    (out / "scorecard.md").write_text(text.replace("| none |", "| best |", 1))
    assert cli.main(["report", receipts, "--check"]) == 1
    rows = report.read(receipts)
    assert rows[0]["live_calls"] == 0
    assert "main" not in rows[0], "receipts hold no prompt text"
    assert "Check the order" not in Path(receipts).read_text()


def test_accounting_answers_are_judged_to_a_tenth_of_a_percent() -> None:
    item = corpus.load_accounting()[0]
    good = {"cost_usd": item["expected_usd"]}
    assert runner.judge_account(item, good)["right"]
    assert not runner.judge_account(item, {"cost_usd": "0.00036"})["right"]


def test_the_judge_is_the_same_as_in_ctxcache() -> None:
    script = Path(__file__).parents[2] / "scripts/sync_conformance.py"
    if not script.exists():
        pytest.skip("not in the ctxcache repository")
    assert subprocess.run([sys.executable, str(script), "--check"]).returncode == 0
