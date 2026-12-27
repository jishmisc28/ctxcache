"""agent-prompt-cache-bench's schema canonicalizer. usage: ... CLONE_FOLDER"""

import sys

sys.path.insert(0, sys.argv[1])
from _adapter import Unsupported, serve  # noqa: E402
from agent_prompt_cache_bench.normalizer import normalize_provider_payload  # noqa: E402


def transform(message):
    known = message["provider"] in ("anthropic", "openai", "gemini")
    if not known:
        raise Unsupported("the normalizer has no rules for this provider")
    calls = message["calls"]
    return {
        "requests": [normalize_provider_payload(c["request"], message["provider"]) for c in calls]
    }


serve({"name": "agent-prompt-cache-bench canonicalizer", "version": "commit in receipt",
       "limits": ["sorts tools and JSON keys. It adds no markers"]}, transform=transform)  # fmt: skip
