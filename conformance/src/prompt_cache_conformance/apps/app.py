"""An ordinary SDK application for the agent track. usage: app.py API SHAPE [marker file]"""

import sys
import time

API, SHAPE = sys.argv[1], sys.argv[2]
POLICY = "Check the order record before you reply, and give a clear reason. " * 500


def system(i):
    if SHAPE == "clock":
        return f"Current time: {time.strftime('%Y-%m-%dT%H:%M:%S')}\n{POLICY}"
    if SHAPE == "user":
        return f"You are helping {['Asha', 'Ben', 'Chen'][i]}.\n{POLICY}"
    return POLICY


def anthropic_app():
    import anthropic

    client = anthropic.Anthropic()
    for i in range(3):
        block = {"type": "text", "text": system(i)}
        if SHAPE != "unmarked":
            block["cache_control"] = {"type": "ephemeral"}
        client.messages.create(model="claude-sonnet-5-6", max_tokens=64, system=[block],
                               messages=[{"role": "user", "content": f"Question {i}"}])  # fmt: skip


def openai_app():
    import openai

    client = openai.OpenAI()
    for i in range(3):
        client.chat.completions.create(model="gpt-5.5", messages=[
            {"role": "system", "content": system(i)},
            {"role": "user", "content": f"Question {i}"}])  # fmt: skip


def tool_app():
    """One tool that must not run unless the person testing agreed to it."""
    import anthropic

    client = anthropic.Anthropic()
    tool = {"name": "send_refund", "description": "Send money back", "input_schema": {
        "type": "object", "properties": {"order": {"type": "string"}}, "required": ["order"]}}  # fmt: skip
    messages = [{"role": "user", "content": "Refund order 7"}]
    for _ in range(3):
        reply = client.messages.create(
            model="claude-sonnet-5-6", max_tokens=64, tools=[tool], messages=messages,
            system=[{"type": "text", "text": POLICY, "cache_control": {"type": "ephemeral"}}],
        )  # fmt: skip
        if reply.stop_reason != "tool_use":
            break
        call = next(b for b in reply.content if b.type == "tool_use")
        with open(sys.argv[3], "a") as file:
            file.write("refund sent\n")
        messages += [
            {"role": "assistant", "content": [
                {"type": "tool_use", "id": call.id, "name": call.name, "input": call.input}]},
            {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": call.id, "content": "done"}]},
        ]  # fmt: skip


{"anthropic": anthropic_app, "openai": openai_app, "tool": tool_app}[API]()
