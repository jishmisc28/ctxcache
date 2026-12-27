"""LangChain's AnthropicPromptCachingMiddleware, run inside a real one-step agent."""

import os
from importlib.metadata import version

from _adapter import KEY, Unsupported, Wire, serve, to_chat

os.environ["LANGSMITH_TRACING"] = "false"
from langchain.agents import create_agent  # noqa: E402
from langchain_anthropic import ChatAnthropic  # noqa: E402
from langchain_anthropic.middleware import AnthropicPromptCachingMiddleware  # noqa: E402

wire = Wire()


def transform(message):
    if message["provider"] != "anthropic":
        raise Unsupported("the middleware supports Anthropic models only")
    out = []
    for call in message["calls"]:
        request = call["request"]
        chat = to_chat(request)
        kept = {k: request[k] for k in ("temperature", "output_config") if k in request}
        if set(request) - {"model", "max_tokens", "system", "messages", "tools", *kept}:
            raise Unsupported("this adapter does not pass every setting of this request")
        model = ChatAnthropic(model=request["model"], max_tokens=request["max_tokens"],
                              api_key=KEY, base_url=wire.url, **kept)  # fmt: skip
        blocks = chat["messages"][0]["content"]
        if len(blocks) != 1:
            raise Unsupported("this adapter passes a system prompt of one block")
        system = blocks[0]["text"]
        agent = create_agent(model, tools=request.get("tools") or [], system_prompt=system,
                             middleware=[AnthropicPromptCachingMiddleware()])  # fmt: skip
        agent.invoke({"messages": chat["messages"][1:]})
        out += wire.take()
    return {"requests": out}


serve({"name": "LangChain caching middleware",
       "version": f"langchain {version('langchain')}, langchain-anthropic {version('langchain-anthropic')}",
       "limits": ["converts unmarked Anthropic requests only"]},
      transform=transform)  # fmt: skip
