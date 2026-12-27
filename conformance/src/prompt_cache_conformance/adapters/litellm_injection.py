"""LiteLLM's cache_control_injection_points, and its cost calculator."""

import os
from importlib.metadata import version

os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"
import litellm  # noqa: E402
from _adapter import KEY, Unsupported, Wire, serve, to_chat  # noqa: E402

litellm.telemetry = False
wire = Wire()
POINTS = [{"location": "message", "role": "system"}, {"location": "message", "index": -1}]


def transform(message):
    if message["provider"] != "anthropic":
        raise Unsupported("this adapter sends Anthropic requests only")
    out = []
    for call in message["calls"]:
        request = call["request"]
        chat = to_chat(request)
        kept = {k: request[k] for k in ("temperature", "max_tokens") if k in request}
        if set(request) - {"model", "system", "messages", "tools", *kept}:
            raise Unsupported("this adapter does not pass every setting of this request")
        litellm.completion(model=f"anthropic/{request['model']}", api_base=wire.url, api_key=KEY,
                           cache_control_injection_points=[dict(p) for p in POINTS], **chat, **kept)  # fmt: skip
        out += wire.take()
    return {"requests": out}


def account(message):
    usage, provider = message["usage"], message["provider"]
    if provider == "anthropic":
        from litellm.llms.anthropic.chat.transformation import AnthropicConfig

        parsed = AnthropicConfig().calculate_usage(usage_object=usage, reasoning_content=None)
        name = message["model"]
    elif provider == "openai":
        parsed, name = litellm.Usage(**usage), message["model"]
    elif provider == "bedrock":
        from litellm.llms.bedrock.chat.converse_transformation import AmazonConverseConfig

        parsed, name = AmazonConverseConfig().transform_usage(usage), message["model"]
    else:
        from litellm.llms.vertex_ai.gemini.vertex_and_google_ai_studio_gemini import (
            VertexGeminiConfig,
        )

        wire_usage = {"promptTokenCount": usage["prompt_token_count"],
                      "cachedContentTokenCount": usage["cached_content_token_count"],
                      "candidatesTokenCount": usage["candidates_token_count"],
                      "totalTokenCount": usage["total_token_count"]}  # fmt: skip
        parsed = VertexGeminiConfig._calculate_usage({"usageMetadata": wire_usage})
        name = f"gemini/{message['model']}"
    reply = litellm.ModelResponse(model=name, usage=parsed)
    cost = litellm.completion_cost(completion_response=reply, model=name)
    return {"cost_usd": f"{cost:.12f}"}


serve({"name": "LiteLLM injection points", "version": version("litellm"),
       "limits": ["converts unmarked Anthropic requests only",
                  "configured with one point on the system message and one on the last message"]},
      transform=transform, account=account)  # fmt: skip
