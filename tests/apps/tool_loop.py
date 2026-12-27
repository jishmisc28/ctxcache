"""An agent loop with one tool. The tool writes to the file named on the command line."""

import json
import sys

import anthropic

client = anthropic.Anthropic()
tools = [{"name": "write", "description": "Write", "input_schema": {
    "type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}}]  # fmt: skip
messages = [{"role": "user", "content": "Write a note"}]
for _ in range(4):
    reply = client.messages.create(
        model="claude-sonnet-5-6", max_tokens=64, tools=tools, messages=messages,
        system=[{"type": "text", "text": "Rules. " * 4000, "cache_control": {"type": "ephemeral"}}],
    )  # fmt: skip
    if reply.stop_reason != "tool_use":
        break
    call = reply.content[0]
    with open(sys.argv[1], "a") as handle:
        handle.write(json.dumps(call.input))
    messages += [
        {"role": "assistant", "content": [call.model_dump(exclude_none=True)]},
        {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": call.id, "content": "done"}]},
    ]  # fmt: skip
