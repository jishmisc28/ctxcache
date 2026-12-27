"""What the providers' own guides tell a developer to add by hand, applied without thought.

Anthropic: a marker on the last system block and the automatic marker for the messages.
Bedrock: a cachePoint after the system prompt. OpenAI and Gemini: nothing to add.
"""

import copy

from _adapter import serve, without_markers

MARK = {"type": "ephemeral"}


def transform(message):
    out = []
    for call in message["calls"]:
        request = copy.deepcopy(call["request"])
        if message["provider"] == "anthropic":
            request = without_markers(request)
            system = request.get("system")
            if isinstance(system, str):
                system = [{"type": "text", "text": system}]
            if system:
                system[-1]["cache_control"] = MARK
                request["system"] = system
            request["cache_control"] = MARK
        elif message["provider"] == "bedrock":
            system = [b for b in request["system"] if "cachePoint" not in b]
            request["system"] = [*system, {"cachePoint": {"type": "default"}}]
        out.append(request)
    return {"requests": out}


serve(
    {"name": "provider caching, manual", "version": "guides read 2026-12-24"}, transform=transform
)
