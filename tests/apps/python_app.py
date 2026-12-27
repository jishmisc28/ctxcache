"""An ordinary application. It knows nothing about ctxcache.

usage: python_app.py API SHAPE [stream]
"""

import sys
import time

API, SHAPE = sys.argv[1], sys.argv[2]
STREAM = "stream" in sys.argv[3:]
POLICY = "Follow the written refund policy for every request. " * 600


def system(i: int) -> str:
    if SHAPE == "clock":
        return f"Current time: {time.strftime('%Y-%m-%dT%H:%M:%S')}\n{POLICY}"
    if SHAPE == "user":
        return f"You are helping {['Asha', 'Ben', 'Chen'][i]}.\n{POLICY}"
    return POLICY


def anthropic_call(i: int) -> None:
    import anthropic

    request = {
        "model": "claude-sonnet-5-6",
        "max_tokens": 64,
        "system": [
            {"type": "text", "text": system(i), "cache_control": {"type": "ephemeral"}},
        ],
        "messages": [{"role": "user", "content": f"Question {i}"}],
    }
    client = anthropic.Anthropic()
    if STREAM:
        with client.messages.stream(**request) as stream:
            message = stream.get_final_message()
    else:
        message = client.messages.create(**request)
    assert message.content[0].text.startswith("SIMULATED")


def chat_call(i: int) -> None:
    import openai

    messages = [
        {"role": "system", "content": system(i)},
        {"role": "user", "content": f"Question {i}"},
    ]
    client = openai.OpenAI()
    reply = client.chat.completions.create(model="gpt-5.5", messages=messages, stream=STREAM)
    if STREAM:
        text = "".join(c.choices[0].delta.content or "" for c in reply if c.choices)
    else:
        text = reply.choices[0].message.content
    assert text.startswith("SIMULATED")


def responses_call(i: int) -> None:
    import openai

    client = openai.OpenAI()
    request = {"model": "gpt-5.5", "instructions": system(i), "input": f"Question {i}"}
    if STREAM:
        with client.responses.stream(**request) as stream:
            text = stream.get_final_response().output_text
    else:
        text = client.responses.create(**request).output_text
    assert text.startswith("SIMULATED")


def gemini_call(i: int) -> None:
    from google import genai

    client = genai.Client()
    request = {
        "model": "gemini-2.5-flash",
        "contents": f"Question {i}",
        "config": {"system_instruction": system(i)},
    }
    if STREAM:
        text = "".join(c.text or "" for c in client.models.generate_content_stream(**request))
    else:
        text = client.models.generate_content(**request).text
    assert text.startswith("SIMULATED")


def bedrock_call(i: int) -> None:
    import boto3

    client = boto3.client("bedrock-runtime")
    reply = client.converse(
        modelId="amazon.nova-pro-v1:0",
        system=[{"text": system(i)}, {"cachePoint": {"type": "default"}}],
        messages=[{"role": "user", "content": [{"text": f"Question {i}"}]}],
    )
    assert reply["output"]["message"]["content"][0]["text"].startswith("SIMULATED")


CALLS = {
    "anthropic": anthropic_call,
    "chat": chat_call,
    "responses": responses_call,
    "gemini": gemini_call,
    "bedrock": bedrock_call,
}
for number in range(1 if SHAPE == "once" else 3):
    CALLS[API](number)
