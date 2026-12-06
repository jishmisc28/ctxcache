"""Tests for ctxcache doctor static AST scanner."""

from __future__ import annotations

import json
from pathlib import Path

from ctxcache.cli import main
from ctxcache.doctor import scan_path, scan_source


def test_doctor_flags_clock_in_system_prompt() -> None:
    code = """
from datetime import datetime

def call_llm(client):
    return client.messages.create(
        model="claude-sonnet-4-5",
        system=f"You are helpful. Current time: {datetime.now().isoformat()}",
        messages=[{"role": "user", "content": "hi"}],
    )
"""
    findings = scan_source(code, "agent.py")
    assert len(findings) == 1
    assert findings[0].rule == "volatile_in_system_prompt"


def test_doctor_flags_volatile_in_system_message_dict_and_var() -> None:
    code = """
import time
import uuid

system_prompt = f"Session {uuid.uuid4()}"
msgs = [{"role": "system", "content": f"ts={time.time()}"}]
"""
    findings = scan_source(code, "msgs.py")
    rules = [f.rule for f in findings]
    assert rules == ["volatile_in_system_prompt", "volatile_in_system_prompt"]


def test_doctor_flags_unstable_tool_order() -> None:
    code = """
import random

tools = {"search", "calc"}
random.shuffle(tools)
client.messages.create(model="claude-sonnet-4-5", tools={t for t in tools}, messages=[])
"""
    findings = scan_source(code, "tools.py")
    rules = [f.rule for f in findings]
    assert rules.count("unstable_tool_order") == 3


def test_doctor_flags_unsorted_json_dumps_and_allows_sorted() -> None:
    code = """
import json

bad = json.dumps({"b": 1, "a": 2})
good = json.dumps({"b": 1, "a": 2}, sort_keys=True)
"""
    findings = scan_source(code, "ser.py")
    assert len(findings) == 1
    assert findings[0].rule == "unsorted_json_dumps"
    assert findings[0].line == 4


def test_doctor_cli_exit_codes_and_json(tmp_path: Path, capsys: object) -> None:
    clean_file = tmp_path / "clean.py"
    clean_file.write_text(
        'import json\nX = json.dumps({"a": 1}, sort_keys=True)\n',
        encoding="utf-8",
    )
    assert main(["doctor", str(clean_file)]) == 0

    bad_file = tmp_path / "bad.py"
    bad_file.write_text(
        "import json\nfrom datetime import datetime\n"
        'system_prompt = f"Now: {datetime.now()}"\n'
        'X = json.dumps({"a": 1})\n',
        encoding="utf-8",
    )
    rc = main(["doctor", str(bad_file), "--json"])
    assert rc == 1
    assert main(["doctor", str(bad_file), "--no-fail"]) == 0

    files_scanned, findings = scan_path(tmp_path)
    assert files_scanned == 2
    assert len(findings) == 2
    assert json.loads(json.dumps([f.to_dict() for f in findings]))
