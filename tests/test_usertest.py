"""``ctxcache test`` on applications that were not written for it."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

APPS = Path(__file__).parent / "apps"
NODE = APPS / "node"
SRC = str(Path(__file__).parents[1] / "src")
POLICY = "Follow the written refund policy for every request. " * 600
SECRET = "sk-real-secret-value"


def ctxcache(*args: str, cwd: Path | None = None) -> tuple[int, dict[str, Any], str]:
    env = {**os.environ, "PYTHONPATH": SRC, "ANTHROPIC_API_KEY": SECRET, "OPENAI_API_KEY": SECRET}
    done = subprocess.run(
        [sys.executable, "-m", "ctxcache.cli", *args],
        capture_output=True, text=True, env=env, cwd=cwd, timeout=60,
    )  # fmt: skip
    data = json.loads(done.stdout) if "--json" in args and done.stdout else {}
    return done.returncode, data, done.stdout + done.stderr


def run_app(*args: str, options: tuple[str, ...] = ()) -> tuple[int, dict[str, Any], str]:
    return ctxcache(
        "test", "--json", *options, "--", sys.executable, str(APPS / args[0]), *args[1:]
    )


def body(system: Any, question: str = "q", **extra: Any) -> dict[str, Any]:
    marked = [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}]
    messages = [{"role": "user", "content": question}]
    return {"model": "claude-sonnet-5-6", "system": marked, "messages": messages, **extra}


def write(path: Path, rows: list[Any]) -> str:
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    return str(path)


SDK = {"anthropic": "anthropic", "chat": "openai", "responses": "openai",
       "gemini": "google.genai", "bedrock": "boto3"}  # fmt: skip


@pytest.mark.parametrize("stream", ["", "stream"])
@pytest.mark.parametrize("api", SDK)
def test_an_unmodified_python_app(api: str, stream: str) -> None:
    pytest.importorskip(SDK[api])
    if api == "bedrock" and stream:
        pytest.skip("converse_stream uses a binary event format that is not served")
    code, data, text = run_app("python_app.py", api, "stable", stream)
    assert code == 0, text
    assert data["models"][0]["verdict"] == "working"
    code, data, text = run_app("python_app.py", api, "clock", stream)
    assert code == 1, text
    (finding,) = data["models"][0]["findings"]
    assert finding["cause"] == "volatile_in_prefix"
    assert finding["where"].startswith("system prompt, line 1")
    assert SECRET not in text


@pytest.mark.parametrize("api", ["anthropic", "openai", "gemini"])
@pytest.mark.parametrize("stream", ["", "stream"])
def test_an_unmodified_typescript_app(api: str, stream: str) -> None:
    if shutil.which("node") is None or not (NODE / "node_modules").exists():
        pytest.skip("run `npm install` in tests/apps/node")
    if api == "gemini" and stream:
        pytest.skip("covered by the Python SDK")
    command = ["node", "--experimental-strip-types", str(NODE / "app.ts"), api]
    code, data, text = ctxcache("test", "--json", "--", *command, "stable", stream)
    assert (code, data["models"][0]["verdict"]) == (0, "working"), text
    code, data, text = ctxcache("test", "--json", "--", *command, "clock", stream)
    assert code == 1, text
    assert data["models"][0]["findings"][0]["cause"] == "volatile_in_prefix"


def test_a_user_name_gets_its_own_cause_and_no_false_promise() -> None:
    code, data, _ = run_app("python_app.py", "anthropic", "user")
    model = data["models"][0]
    assert code == 1
    assert [f["cause"] for f in model["findings"]] == ["system_changed"]
    assert model["fix"] is None, "ctxcache cannot fix this and must not say it can"


def test_the_fix_is_tried_and_checked() -> None:
    _, data, _ = run_app("python_app.py", "anthropic", "clock")
    model = data["models"][0]
    assert model["evidence"] == "SIMULATED"
    assert model["fix"]["mode"] == "optimize"
    assert model["fix"]["cost_index"] < 60 < model["cost_index"]
    assert model["fix"]["content"] == "review", "moved text must never be called identical"


def test_one_call_is_not_a_pass_and_runs_make_it_judgeable() -> None:
    assert run_app("python_app.py", "anthropic", "once")[0] == 3
    code, data, _ = run_app("python_app.py", "anthropic", "once", options=("--runs", "2"))
    assert (code, data["calls"]) == (0, 2)


def test_tools_run_only_when_asked(tmp_path: Path) -> None:
    pytest.importorskip("anthropic")
    marker = tmp_path / "written"
    assert run_app("tool_loop.py", str(marker))[0] == 3
    assert not marker.exists(), "a tool ran without permission"
    code, data, _ = run_app("tool_loop.py", str(marker), options=("--call-tools",))
    assert (code, data["calls"]) == (0, 2)
    assert json.loads(marker.read_text()) == {"text": "x"}


def test_no_calls_and_a_failing_command_are_not_a_pass(tmp_path: Path) -> None:
    assert ctxcache("test", "--", sys.executable, "-c", "pass")[0] == 3
    assert ctxcache("test", "--", sys.executable, "-c", "raise SystemExit(7)")[0] == 2
    assert ctxcache("test", "--", "no-such-command-here")[0] == 2
    assert ctxcache("test", str(tmp_path / "missing.jsonl"))[0] == 2
    assert ctxcache("test")[0] == 2


CASES: dict[str, tuple[list[Any], int, str, list[str]]] = {
    "healthy": ([body(POLICY, f"q{i}") for i in range(3)], 0, "working", []),
    "too short": ([body("Be brief.", f"q{i}") for i in range(3)], 0, "too_short", []),
    "one call": ([body(POLICY)], 3, "not_enough", []),
    "no marker": ([{**body(POLICY), "system": POLICY}] * 2, 1, "broken", ["no_breakpoints"]),
    "bad marker": (
        [{**body(POLICY), "system": [{"type": "text", "text": POLICY,
                                      "cache_control": {"type": "persistent"}}]}] * 2,
        1, "broken", ["marker_rejected"],
    ),
    "expired": (
        [{"at": 0, "request": body(POLICY)}, {"at": 4000, "request": body(POLICY)}],
        0, "expected_miss", [],
    ),
    "new model": ([{**body(POLICY), "model": "claude-next-9"}] * 2, 4, "unknown", []),
    "tool added": (
        [body(POLICY, tools=[{"name": n} for n in names]) for names in ("a", "ab")],
        1, "broken", ["tools_changed"],
    ),
    "late instructions": (
        [{"model": "gpt-6.2-sol", "instructions": POLICY,
          "input": [{"role": "user", "content": f"q{i}"}]} for i in range(3)],
        1, "broken", ["instructions_not_cached"],
    ),
    "instructions before GPT-6.2": (
        [{"model": "gpt-6.1-sol", "instructions": POLICY,
          "input": [{"role": "user", "content": f"q{k}"} for k in range(i + 1)]} for i in range(3)],
        0, "working", [],
    ),
    "two variants in turn": (
        [body(f"Answer in {('English', 'French')[i % 2]}. {POLICY}", f"q{i}") for i in range(6)],
        0, "working", [],
    ),
    "two users, two calls each": (
        [body(f"You help {('Asha', 'Ben')[i // 2]}. {POLICY}", f"q{i}") for i in range(4)],
        1, "broken", ["system_changed"],
    ),
    "never read": (
        [body(f"{n * 20000}{POLICY}", "q") for n in ("ab ", "cd ", "ef ")],
        1, "broken", ["write_never_read"],
    ),
    "two agents": (
        [body(p * 900, f"q{i}") for i in range(2) for p in ("Write code. ", "Judge the case. ")],
        0, "working", [],
    ),
}  # fmt: skip


@pytest.mark.parametrize("name", CASES)
def test_recorded_requests(name: str, tmp_path: Path) -> None:
    rows, want_code, verdict, causes = CASES[name]
    code, data, text = ctxcache("test", "--json", write(tmp_path / "r.jsonl", rows))
    model = data["models"][0]
    assert (code, model["verdict"]) == (want_code, verdict), text
    assert [f["cause"] for f in model["findings"]] == causes


def test_a_bad_file_names_the_line(tmp_path: Path) -> None:
    path = tmp_path / "r.jsonl"
    path.write_text(json.dumps(body(POLICY)) + "\n{oops\n")
    code, _, text = ctxcache("test", str(path))
    assert code == 2 and "line 2" in text


def test_a_request_building_function(tmp_path: Path) -> None:
    (tmp_path / "prompts.py").write_text(
        "import datetime\n"
        "def build():\n"
        f"    system = f'It is {{datetime.datetime.now().isoformat()}}. ' + {POLICY!r}\n"
        "    return {'model': 'gpt-5.5', 'messages': [{'role': 'system', 'content': system},"
        " {'role': 'user', 'content': 'q'}]}\n"
    )
    code, data, text = ctxcache("test", "--json", "prompts:build", cwd=tmp_path)
    assert code == 1, text
    assert data["models"][0]["findings"][0]["cause"] == "volatile_in_prefix"


def test_prompts_are_shown_and_saved_only_on_request(tmp_path: Path) -> None:
    rows = [body(f"Patient {name}\n{POLICY}") for name in ("Zorblatt", "Quimby")]
    path = write(tmp_path / "r.jsonl", rows)
    for extra in ((), ("--json",)):
        out = ctxcache("test", path, *extra, cwd=tmp_path)[2]
        assert "Zorblatt" not in out and "Quimby" not in out and "refund policy" not in out
    assert os.listdir(tmp_path) == ["r.jsonl"], "nothing may be written by default"
    assert "Quimby" in ctxcache("test", path, "--show-text")[2]
    ctxcache("test", path, "--save", str(tmp_path / "saved.jsonl"))
    assert "Quimby" in (tmp_path / "saved.jsonl").read_text()


@pytest.mark.parametrize(
    "change,code,level",
    [
        (lambda r: r, 0, "identical"),
        (lambda r: {**r, "system": POLICY}, 0, "annotation"),
        (lambda r: {**r, "system": POLICY.replace("refund", "return", 1)}, 1, "unsafe"),
        (lambda r: {**r, "brand_new_field": True}, 4, "unknown"),
    ],
)
def test_verify(change: Any, code: int, level: str, tmp_path: Path) -> None:
    before = [body(POLICY, f"q{i}") for i in range(2)]
    a = write(tmp_path / "a.jsonl", before)
    b = write(tmp_path / "b.jsonl", [change(r) for r in before])
    got, data, _ = ctxcache("verify", "--json", a, b)
    assert (got, data["level"]) == (code, level)
    assert ctxcache("verify", a, b)[0] == code


def test_verify_notices_a_lost_request(tmp_path: Path) -> None:
    a = write(tmp_path / "a.jsonl", [body(POLICY)] * 2)
    b = write(tmp_path / "b.jsonl", [body(POLICY)])
    assert ctxcache("verify", a, b)[0] == 1


def test_one_clock_is_reported_once(tmp_path: Path) -> None:
    """Successive clocks first differ at different digits. It is still one problem."""
    times = ("2026-12-25 10:00:01.120", "2026-12-25 10:00:01.450", "2026-12-25 10:00:02.460")
    rows = [body(f"Time: {t}\n{POLICY}") for t in times]
    code, out, _ = ctxcache("test", "--json", write(tmp_path / "r.jsonl", rows))
    findings = out["models"][0]["findings"]
    assert code == 1
    assert [(f["cause"], f["calls"]) for f in findings] == [("volatile_in_prefix", [2, 3])]


@pytest.mark.parametrize(
    ("after", "code", "values_differ"),
    [
        (f"Time: 2026-12-25 10:09:59.250097\n{POLICY}", 4, True),  # the second run's own clock
        (f"Time: 2026-12-25 10:09:59\n{POLICY}"[:-900], 1, False),  # and lost text
        (POLICY, 1, False),  # the clock itself is gone
    ],
)
def test_verify_with_a_running_clock(
    after: str, code: int, values_differ: bool, tmp_path: Path
) -> None:
    old = write(tmp_path / "a.jsonl", [body(f"Time: 2026-12-25 10:00:01.141950\n{POLICY}")])
    new = write(tmp_path / "b.jsonl", [body(after)])
    got, out, _ = ctxcache("verify", "--json", old, new)
    assert (got, out["values_differ"]) == (code, values_differ)


def test_verify_accepts_a_clock_moved_to_every_message(tmp_path: Path) -> None:
    """The advised fix, with the ISO time that Python prints. Two runs, two clocks."""

    def turn(number: int, moved: bool, day: str) -> dict[str, Any]:
        clock = [f"Current time: {day}T03:0{i}:12.18743{i}" for i in range(number + 1)]
        messages: list[dict[str, Any]] = []
        for i in range(number + 1):
            content = [{"type": "text", "text": f"question {i}"}]
            if moved:
                content.append({"type": "text", "text": clock[i]})
            messages += [
                {"role": "user", "content": content},
                {"role": "assistant", "content": "ok"},
            ]
        system = POLICY if moved else f"{clock[-1]}\n{POLICY}"
        return {"model": "claude-sonnet-5-6", "system": system, "messages": messages[:-1]}

    a = write(tmp_path / "a.jsonl", [turn(n, False, "2026-12-27") for n in range(3)])
    b = write(tmp_path / "b.jsonl", [turn(n, True, "2026-12-28") for n in range(3)])
    code, out, _ = ctxcache("verify", "--json", a, b)
    assert (code, out["level"], out["values_differ"]) == (4, "review", True)
