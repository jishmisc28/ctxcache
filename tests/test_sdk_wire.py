"""Drive the vendors' own SDKs through ``ctxcache.wrap`` and read the HTTP body.

No network: each SDK gets a transport that records the request and answers with a
documented response shape. These tests need the SDKs and are skipped without them.
"""

from __future__ import annotations

import asyncio
import importlib
import json
from decimal import Decimal

import pytest

import ctxcache
from ctxcache.ledger import Ledger

httpx = pytest.importorskip("httpx")
LONG = "Follow the written policy for every request. " * 400
CLOCK = "Current time: 2026-01-01T09:00:00Z"

ANTHROPIC_BODY = {
    "id": "msg_1",
    "type": "message",
    "role": "assistant",
    "model": "claude-sonnet-5-6",
    "content": [{"type": "text", "text": "ok"}],
    "stop_reason": "end_turn",
    "stop_sequence": None,
    "usage": {
        "input_tokens": 5,
        "output_tokens": 2,
        "cache_read_input_tokens": 4000,
        "cache_creation_input_tokens": 0,
    },
}
CHAT_USAGE = {
    "prompt_tokens": 4005,
    "completion_tokens": 2,
    "total_tokens": 4007,
    "prompt_tokens_details": {"cached_tokens": 4000},
}
CHAT_BODY = {
    "id": "c1",
    "object": "chat.completion",
    "created": 1,
    "model": "gpt-5.5",
    "choices": [
        {"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": "ok"}}
    ],
    "usage": CHAT_USAGE,
}


def sse(events: list[tuple[str | None, dict]], done: bool = False) -> bytes:
    lines = [
        (f"event: {name}\n" if name else "") + f"data: {json.dumps(data)}\n\n"
        for name, data in events
    ]
    return ("".join(lines) + ("data: [DONE]\n\n" if done else "")).encode()


ANTHROPIC_STREAM = sse(
    [
        ("message_start", {"type": "message_start", "message": ANTHROPIC_BODY}),
        (
            "message_delta",
            {
                "type": "message_delta",
                "delta": {"stop_reason": "end_turn", "stop_sequence": None},
                "usage": {"output_tokens": 9},
            },
        ),
        ("message_stop", {"type": "message_stop"}),
    ]
)
_CHUNK = {"id": "c1", "object": "chat.completion.chunk", "created": 1, "model": "gpt-5.5"}
CHAT_STREAM = sse(
    [
        (None, {**_CHUNK, "choices": [{"index": 0, "delta": {"content": "ok"}}]}),
        (None, {**_CHUNK, "choices": [], "usage": CHAT_USAGE}),
    ],
    done=True,
)


class Wire:
    """Records request bodies and answers from a script."""

    def __init__(self, body: dict | None = None, stream: bytes = b""):
        self.http = httpx
        self.requests: list[bytes] = []
        self._body, self._stream = body, stream

    def __call__(self, request):
        self.requests.append(request.content)
        if json.loads(request.content).get("stream"):
            headers = {"content-type": "text/event-stream"}
            return self.http.Response(200, headers=headers, content=self._stream)
        return self.http.Response(200, json=self._body)

    @property
    def last(self) -> dict:
        return json.loads(self.requests[-1])


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("CTXCACHE_HOME", str(tmp_path))
    monkeypatch.setenv("CTXCACHE_TRACE_DIR", str(tmp_path))
    from ctxcache import trace

    monkeypatch.setattr(trace, "_default_recorder", None)


def rows(session: str) -> list[dict]:
    return Ledger().list_calls(session)


def anthropic_client(wire: Wire):
    sdk = pytest.importorskip("anthropic")
    try:  # Newer Anthropic SDKs use httpx2.
        wire.http = importlib.import_module("httpx2")
    except ImportError:
        wire.http = httpx
    http = wire.http.Client(transport=wire.http.MockTransport(wire))
    return sdk.Anthropic(api_key="test", http_client=http)


def openai_client(wire: Wire, asynchronous: bool = False):
    sdk = pytest.importorskip("openai")
    if asynchronous:
        http = httpx.AsyncClient(transport=httpx.MockTransport(wire))
        return sdk.AsyncOpenAI(api_key="test", http_client=http)
    http = httpx.Client(transport=httpx.MockTransport(wire))
    return sdk.OpenAI(api_key="test", http_client=http)


ASK = {"max_tokens": 16, "messages": [{"role": "user", "content": "q"}]}


def test_observe_sends_the_same_bytes_as_the_bare_sdk():
    for make, call in (
        (
            lambda w: anthropic_client(w).messages,
            {"model": "claude-sonnet-5-6", "system": f"{CLOCK}\n{LONG}", **ASK},
        ),
        (
            lambda w: openai_client(w).chat.completions,
            {"model": "gpt-5.5", "messages": [{"role": "system", "content": LONG}]},
        ),
    ):
        body = ANTHROPIC_BODY if "max_tokens" in call else CHAT_BODY
        bare, watched = Wire(body), Wire(body)
        make(bare).create(**call)
        ctxcache.wrap(make(watched), mode="observe").create(**call)
        assert bare.requests == watched.requests


def test_anthropic_marker_reaches_the_wire():
    wire = Wire(ANTHROPIC_BODY)
    client = ctxcache.wrap(anthropic_client(wire), mode="optimize")
    client.messages.create(
        model="claude-sonnet-5-6", system=f"{CLOCK}\n{LONG}", session_id="s", **ASK
    )
    system = wire.last["system"]
    assert system == [
        {
            "type": "text",
            "text": LONG.strip(),
            "cache_control": {"type": "ephemeral", "ttl": "5m"},
        }
    ]
    assert CLOCK in wire.last["messages"][0]["content"]
    assert "session_id" not in wire.last
    assert rows("s")[0]["read_tokens"] == 4000


def test_anthropic_tool_loop_with_sdk_objects():
    """The common agent loop passes ``response.content`` straight back."""
    sdk = pytest.importorskip("anthropic")
    wire = Wire(ANTHROPIC_BODY)
    client = ctxcache.wrap(anthropic_client(wire), mode="optimize")
    call = sdk.types.ToolUseBlock(id="t1", name="look", input={"q": 1}, type="tool_use")
    first = {"role": "user", "content": "q"}
    common = {"model": "claude-sonnet-5-6", "max_tokens": 16, "session_id": "loop"}
    client.messages.create(**common, system=LONG, messages=[first])
    client.messages.create(
        **common,
        system=LONG,
        messages=[
            first,
            {"role": "assistant", "content": [call]},
            {
                "role": "user",
                "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "42"}],
            },
        ],
    )
    result = wire.last["messages"][2]["content"][0]
    assert result["content"] == "42" and result["cache_control"]["type"] == "ephemeral"
    assert wire.last["messages"][1]["content"][0]["name"] == "look"


def test_streams_keep_the_sdk_interface_and_are_counted_once():
    wire = Wire(stream=ANTHROPIC_STREAM)
    client = ctxcache.wrap(anthropic_client(wire), mode="safe")
    with client.messages.create(
        model="claude-sonnet-5-6", stream=True, session_id="a", **ASK
    ) as stream:
        assert stream.response.status_code == 200  # an SDK attribute
        assert len(list(stream)) == 3
    (row,) = rows("a")
    assert (row["read_tokens"], row["output_tokens"]) == (4000, 9)
    assert row["ts_first_token"] is not None

    wire = Wire(stream=CHAT_STREAM)
    chat = ctxcache.wrap(openai_client(wire), mode="safe").chat.completions
    stream = chat.create(model="gpt-5.5", messages=ASK["messages"], stream=True, session_id="b")
    for _ in stream:
        break
    stream.close()
    assert len(rows("b")) == 1


def test_async_calls_and_streams():
    async def run() -> None:
        wire = Wire(CHAT_BODY, CHAT_STREAM)
        chat = ctxcache.wrap(openai_client(wire, True), mode="safe").chat.completions
        await chat.create(model="gpt-5.5", messages=ASK["messages"], session_id="x")
        stream = await chat.create(
            model="gpt-5.5", messages=ASK["messages"], stream=True, session_id="x"
        )
        async with stream as events:
            assert [c async for c in events]

    asyncio.run(run())
    assert [r["read_tokens"] for r in rows("x")] == [4000, 4000]


def test_openai_breakpoint_reaches_the_wire():
    wire = Wire(CHAT_BODY)
    chat = ctxcache.wrap(openai_client(wire), mode="safe").chat.completions
    chat.create(
        model="gpt-6.2-sol",
        messages=[{"role": "system", "content": LONG}, {"role": "user", "content": "q"}],
    )
    block = wire.last["messages"][0]["content"][0]
    assert block["prompt_cache_breakpoint"] == {"mode": "explicit"}


def test_openai_responses_stream_usage():
    response = {
        "id": "r1",
        "object": "response",
        "created_at": 1,
        "model": "gpt-5.5",
        "status": "completed",
        "output": [],
        "parallel_tool_calls": True,
        "tool_choice": "auto",
        "tools": [],
        "usage": {
            "input_tokens": 4005,
            "input_tokens_details": {"cached_tokens": 4000, "cache_write_tokens": 0},
            "output_tokens": 2,
            "output_tokens_details": {"reasoning_tokens": 0},
            "total_tokens": 4007,
        },
    }
    event = {"type": "response.completed", "sequence_number": 1, "response": response}
    wire = Wire(stream=sse([("response.completed", event)]))
    client = ctxcache.wrap(openai_client(wire), mode="optimize")
    stream = client.responses.create(
        model="gpt-5.5", instructions=f"{CLOCK}\n{LONG}", input="q", stream=True, session_id="r"
    )
    list(stream)
    assert CLOCK not in wire.last["instructions"] and CLOCK in wire.last["input"]
    assert rows("r")[0]["read_tokens"] == 4000


def test_gemini_system_instruction():
    genai = pytest.importorskip("google.genai")
    seen: list[dict] = []

    def answer(request):
        seen.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"role": "model", "parts": [{"text": "ok"}]}}],
                "usageMetadata": {
                    "promptTokenCount": 4005,
                    "candidatesTokenCount": 2,
                    "cachedContentTokenCount": 4000,
                },
            },
        )

    http = httpx.Client(transport=httpx.MockTransport(answer))
    raw = genai.Client(api_key="test", http_options=genai.types.HttpOptions(httpx_client=http))
    for config in (
        {"system_instruction": f"{CLOCK}\n{LONG}"},
        genai.types.GenerateContentConfig(system_instruction=f"{CLOCK}\n{LONG}"),
    ):
        ctxcache.wrap(raw, mode="optimize").models.generate_content(
            model="gemini-2.5-flash", contents="q", config=config, session_id="g"
        )
        assert CLOCK not in json.dumps(seen[-1]["systemInstruction"])
        assert CLOCK in json.dumps(seen[-1]["contents"])
    assert [r["read_tokens"] for r in rows("g")] == [4000, 4000]


def test_boto3_converse_and_converse_stream():
    boto3 = pytest.importorskip("boto3")
    from botocore.stub import Stubber

    raw = boto3.client(
        "bedrock-runtime",
        region_name="us-east-1",
        aws_access_key_id="test",
        aws_secret_access_key="test",
    )
    usage = {
        "inputTokens": 5,
        "outputTokens": 2,
        "totalTokens": 4007,
        "cacheReadInputTokens": 4000,
        "cacheWriteInputTokens": 0,
    }
    reply = {
        "output": {"message": {"role": "assistant", "content": [{"text": "ok"}]}},
        "stopReason": "end_turn",
        "usage": usage,
        "metrics": {"latencyMs": 1},
    }
    body = {
        "modelId": "amazon.nova-pro-v1:0",
        "messages": [{"role": "user", "content": [{"text": "q"}]}],
    }
    system = [{"text": LONG}]
    expected = {**body, "system": [*system, {"cachePoint": {"type": "default"}}]}
    client = ctxcache.wrap(raw, mode="safe")
    with Stubber(raw) as stub:
        stub.add_response("converse", reply, expected)
        assert client.converse(**body, system=system, session_id="n")["usage"] == usage
    events = [{"messageStart": {}}, {"metadata": {"usage": usage}}]
    sent: list[dict] = []

    def stream(**kwargs):  # The stubber cannot build an event stream.
        sent.append(kwargs)
        return {"stream": iter(events)}

    client.converse_stream._target_fn = stream
    out = client.converse_stream(**body, system=system, session_id="n")
    assert list(out["stream"]) == events
    assert sent == [expected]
    assert [r["read_tokens"] for r in rows("n")] == [4000, 4000]
    assert Decimal(rows("n")[0]["cost_usd"]) == Decimal("0.00081040")
