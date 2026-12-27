"""Scripted replies from the local stand-in, in every wire format."""

from __future__ import annotations

import json
import subprocess
import sys
import urllib.request
from pathlib import Path
from typing import Any

import pytest

from ctxcache.fingerprint import fingerprint_content
from ctxcache.lab.provider_model import render
from ctxcache.recorder import RecordingServer, Step, read_script

TOOL = {"name": "look", "input_schema": {"type": "object", "properties": {}}}
FUNCTION = {"type": "function", "function": {"name": "look", "parameters": {}}}
FORMATS: dict[str, tuple[str, dict[str, Any]]] = {
    "anthropic": ("/v1/messages", {"model": "claude-sonnet-5-6", "tools": [TOOL],
                                   "messages": [{"role": "user", "content": "hi"}]}),
    "chat": ("/v1/chat/completions", {"model": "gpt-5.6-sol", "tools": [FUNCTION],
                                      "messages": [{"role": "user", "content": "hi"}]}),
    "responses": ("/v1/responses", {"model": "gpt-5.6-sol", "input": "hi",
                                    "tools": [{"type": "function", "name": "look"}]}),
    "gemini": ("/v1beta/models/gemini-3.5-flash:generateContent",
               {"contents": [{"role": "user", "parts": [{"text": "hi"}]}],
                "tools": [{"functionDeclarations": [{"name": "look"}]}]}),
    "bedrock": ("/model/anthropic.claude-sonnet-5-6/converse",
                {"messages": [{"role": "user", "content": [{"text": "hi"}]}],
                 "toolConfig": {"tools": [{"toolSpec": {"name": "look",
                                                         "inputSchema": {"json": {}}}}]}}),
}  # fmt: skip


def post(server: RecordingServer, path: str, body: dict[str, Any]) -> str:
    request = urllib.request.Request(  # noqa: S310
        server.url + path, json.dumps(body).encode(), {"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(request, timeout=10) as reply:  # noqa: S310
        return str(reply.read().decode())


def serve(*steps: Step) -> RecordingServer:
    return RecordingServer(first_reply_delay=0, reply_time=0, script=list(steps))


@pytest.mark.parametrize("streaming", [False, True])
@pytest.mark.parametrize("name", FORMATS)
def test_several_tool_calls_in_one_reply(name: str, streaming: bool) -> None:
    path, body = FORMATS[name]
    if streaming:
        if name == "bedrock":
            pytest.skip("Bedrock streams in a binary format that is not served")
        path = path.replace(":generateContent", ":streamGenerateContent")
        body = body if name == "gemini" else {**body, "stream": True}
    with serve(Step(tool="look", args=[{"n": 11}, {"n": 22}])) as server:
        reply = post(server, path, body).replace("\\", "").replace(" ", "")
    assert '"n":11' in reply and '"n":22' in reply
    if name != "gemini":  # Gemini matches calls by name, the others by ID.
        assert "_1_0" in reply and "_1_1" in reply


def test_steps_wait_for_their_tool_and_text() -> None:
    path, body = FORMATS["anthropic"]
    with serve(Step(text="later", when="second"), Step(tool="absent"), Step(text="now")) as server:
        assert "now" in post(server, path, body)
        assert server.steps_left == 2
        again = {**body, "messages": [{"role": "user", "content": "second"}]}
        assert "later" in post(server, path, again)


def test_a_pause_moves_the_cache_clock_and_not_the_test() -> None:
    path, body = FORMATS["anthropic"]
    with serve(Step(text="a"), Step(text="b", pause=3600)) as server:
        post(server, path, body)
        post(server, path, body)
        first, second = server.recording.calls
    assert 3600 <= second.at - first.at < 3610


def test_responses_history_held_by_the_provider_is_put_back() -> None:
    path, body = FORMATS["responses"]
    with serve(Step(tool="look", args={})) as server:
        reply = json.loads(post(server, path, body))
        result = {"type": "function_call_output", "call_id": "call_test_1", "output": "ok"}
        post(server, path, {**body, "previous_response_id": reply["id"], "input": [result]})
        items = server.recording.calls[1].request["input"]
    assert [i.get("type", "message") for i in items] == [
        "message", "function_call", "function_call_output",
    ]  # fmt: skip


def test_custom_and_namespaced_tools() -> None:
    path, body = FORMATS["responses"]
    tools = [{"type": "namespace", "name": "files",
              "tools": [{"type": "custom", "name": "patch"}]}]  # fmt: skip
    with serve(Step(tool="patch", args={"input": "*** Begin"})) as server:
        (item,) = json.loads(post(server, path, {**body, "tools": tools}))["output"]
    assert (item["type"], item["input"], item["namespace"]) == (
        "custom_tool_call", "*** Begin", "files",
    )  # fmt: skip


def test_a_bad_script_is_refused(tmp_path: Path) -> None:
    script = tmp_path / "s.json"
    script.write_text('[{"tol": "look"}]')
    with pytest.raises(ValueError, match="step 1: unknown field tol"):
        read_script(str(script))


def test_a_tool_result_as_text_or_as_a_list_is_one_message() -> None:
    def message(content: Any) -> dict[str, Any]:
        result = {"type": "tool_result", "tool_use_id": "t1", "content": content}
        return {"role": "user", "content": [result]}

    texts = [message("done"), message([{"type": "text", "text": "done"}])]
    assert fingerprint_content(texts[0]) == fingerprint_content(texts[1])
    a, b = (render("anthropic", {"model": "m", "messages": [m]}) for m in texts)
    assert [x.text for x in a] == [x.text for x in b]


def test_openai_tool_calls_in_the_history_are_counted() -> None:
    call = {"id": "c", "type": "function", "function": {"name": "look", "arguments": "x" * 400}}
    history = [{"role": "assistant", "content": None, "tool_calls": [call]}]
    blocks = render("openai", {"model": "gpt-5.6-sol", "messages": history})
    assert sum(len(b.text) for b in blocks) > 400


def test_max_waste_fails_the_check(tmp_path: Path) -> None:
    system = "Rule. " * 3000
    lines = [
        json.dumps({"at": n * 1000, "request": {
            "model": "claude-sonnet-5-6",
            "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            "messages": [{"role": "user", "content": f"Question {n}"}]}})
        for n in range(4)
    ]  # fmt: skip
    log = tmp_path / "log.jsonl"
    log.write_text("\n".join(lines))
    base = [sys.executable, "-m", "ctxcache.cli", "test", str(log)]
    assert subprocess.run(base, capture_output=True).returncode == 0  # expired, so expected
    strict = subprocess.run([*base, "--max-waste", "10"], capture_output=True, text=True)
    assert strict.returncode == 1 and "TOO MUCH WASTE" in strict.stdout


def test_unused_steps_say_why() -> None:
    """A renamed tool leaves a shorter session, which would pass a CI check unnoticed."""
    path, body = FORMATS["anthropic"]
    with serve(Step(tool="lok"), Step(text="one"), Step(text="never")) as server:
        post(server, path, body)
        assert server.steps_unused == [
            "step 1: the agent offers no tool named lok",
            "step 3: no request matched it, or the agent stopped earlier",
        ]


@pytest.mark.parametrize(("limit", "code"), [([], 3), (["--max-waste", "50"], 1)])
def test_a_script_that_no_longer_fits_fails_in_ci(
    limit: list[str], code: int, tmp_path: Path
) -> None:
    script = tmp_path / "s.json"
    script.write_text(json.dumps([{"tool": "renamed"}, {"text": "done"}]))
    app = tmp_path / "app.py"
    app.write_text(
        "import json,os,urllib.request as u\n"
        f"b={FORMATS['anthropic'][1]!r}\n"
        "r=u.Request(os.environ['ANTHROPIC_BASE_URL']+'/v1/messages',json.dumps(b).encode(),"
        "{'Content-Type':'application/json'})\nu.urlopen(r).read()\n"
    )
    command = [sys.executable, "-m", "ctxcache.cli", "test", "--script", str(script), *limit]
    done = subprocess.run([*command, "--", sys.executable, str(app)],
                          capture_output=True, text=True, timeout=60)  # fmt: skip
    assert done.returncode == code
    assert "the agent offers no tool named renamed" in done.stdout
