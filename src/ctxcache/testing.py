"""FakeProvider and test mock harness for CtxCache prompt caching."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

from ctxcache.cost import min_prefix_tokens
from ctxcache.lab.provider_model import CacheResult, ProviderCacheModel


@dataclass
class TextBlock:
    text: str
    type: str = "text"


@dataclass
class AnthropicUsage:
    input_tokens: int
    output_tokens: int
    cache_read_input_tokens: int = 0
    cache_creation_input_tokens: int = 0


@dataclass
class AnthropicResponse:
    id: str
    content: list[TextBlock]
    usage: AnthropicUsage
    type: str = "message"
    role: str = "assistant"


@dataclass
class OpenAIMessage:
    content: str
    role: str = "assistant"


@dataclass
class OpenAIChoice:
    message: OpenAIMessage
    index: int = 0


@dataclass
class OpenAIUsage:
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    prompt_tokens_details: dict[str, int]


@dataclass
class OpenAIResponse:
    id: str
    choices: list[OpenAIChoice]
    usage: OpenAIUsage


@dataclass
class GeminiPart:
    text: str


@dataclass
class GeminiContent:
    parts: list[GeminiPart]


@dataclass
class GeminiCandidate:
    content: GeminiContent


@dataclass
class GeminiUsageMetadata:
    prompt_token_count: int
    candidates_token_count: int
    cached_content_token_count: int
    total_token_count: int


@dataclass
class GeminiResponse:
    text: str
    candidates: list[GeminiCandidate]
    usage_metadata: GeminiUsageMetadata


@dataclass
class _Predicted:
    predicted_read: int
    predicted_write: int
    predicted_uncached: int
    total_input: int


class RuleSimulator:
    """The lab's provider rules behind the small interface the endpoints use.

    A request with no cache marker gets no hit where the provider needs a marker.
    The simulator used before 0.6.0 reported a hit there, so a test could pass on a
    setup that never caches in production.
    """

    _DEFAULTS = {
        "anthropic": "claude-sonnet-4-5",
        "openai": "gpt-4o",
        "gemini": "gemini-2.5-flash",
    }

    def __init__(self, provider: str, model: str):
        self.provider = provider
        # A model that is not in the price table gets its provider's default rules.
        known = min_prefix_tokens(provider, model) is not None
        self.model = model if known else self._DEFAULTS.get(provider, model)
        self.reset()

    def reset(self) -> None:
        self._models: dict[str, ProviderCacheModel] = {}

    def predict(self, request: dict[str, Any], ts: float) -> _Predicted:
        name = str(request.get("model") or self.model)
        if name not in self._models:
            known = min_prefix_tokens(self.provider, name) is not None
            self._models[name] = ProviderCacheModel(self.provider, name if known else self.model)
        cache = self._models[name]
        result: CacheResult = cache.call(request, ts)
        return _Predicted(
            result.read, result.write_5m + result.write_1h, result.uncached, result.total
        )


class FakeMessagesEndpoint:
    """Mock for Anthropic client.messages endpoint."""

    def __init__(self, provider_parent: FakeProvider):
        self._parent = provider_parent

    def create(self, **kwargs: Any) -> AnthropicResponse:
        ts = kwargs.get("ts", time.time())

        self._parent.call_count += 1
        sim_res = self._parent.simulator.predict(kwargs, ts)

        out_tokens = 50
        usage = AnthropicUsage(
            input_tokens=sim_res.predicted_uncached,
            output_tokens=out_tokens,
            cache_read_input_tokens=sim_res.predicted_read,
            cache_creation_input_tokens=sim_res.predicted_write,
        )

        return AnthropicResponse(
            id=f"fake-anthropic-msg-{self._parent.call_count}",
            content=[TextBlock(text="Fake simulated response from Anthropic model.")],
            usage=usage,
        )


class FakeCompletionsEndpoint:
    """Mock for OpenAI client.chat.completions endpoint."""

    def __init__(self, provider_parent: FakeProvider):
        self._parent = provider_parent

    def create(self, **kwargs: Any) -> OpenAIResponse:
        ts = kwargs.get("ts", time.time())

        self._parent.call_count += 1
        sim_res = self._parent.simulator.predict(kwargs, ts)

        out_tokens = 45
        usage = OpenAIUsage(
            prompt_tokens=sim_res.total_input,
            completion_tokens=out_tokens,
            total_tokens=sim_res.total_input + out_tokens,
            prompt_tokens_details={"cached_tokens": sim_res.predicted_read},
        )

        return OpenAIResponse(
            id=f"fake-openai-chatcmpl-{self._parent.call_count}",
            choices=[
                OpenAIChoice(
                    message=OpenAIMessage(content="Fake simulated response from OpenAI model.")
                )
            ],
            usage=usage,
        )


class FakeChatEndpoint:
    def __init__(self, provider_parent: FakeProvider):
        self.completions = FakeCompletionsEndpoint(provider_parent)


class FakeModelsEndpoint:
    """Mock for Google GenAI client.models endpoint."""

    def __init__(self, provider_parent: FakeProvider):
        self._parent = provider_parent

    def generate_content(self, **kwargs: Any) -> GeminiResponse:
        ts = kwargs.get("ts", time.time())

        self._parent.call_count += 1
        sim_res = self._parent.simulator.predict(kwargs, ts)

        out_tokens = 60
        usage = GeminiUsageMetadata(
            prompt_token_count=sim_res.total_input,
            candidates_token_count=out_tokens,
            cached_content_token_count=sim_res.predicted_read,
            total_token_count=sim_res.total_input + out_tokens,
        )

        resp_text = "Fake simulated response from Gemini model."
        return GeminiResponse(
            text=resp_text,
            candidates=[GeminiCandidate(content=GeminiContent(parts=[GeminiPart(text=resp_text)]))],
            usage_metadata=usage,
        )


class FakeProvider:
    """Mock provider executing calls through the cache simulator without network requests.

    Supports:
    - Anthropic: client.messages.create()
    - OpenAI: client.chat.completions.create()
    - Google Gemini: client.models.generate_content()
    """

    def __init__(self, provider: str = "gemini", model: str | None = None):
        self.provider = provider
        if model is None:
            if provider == "gemini":
                model = "gemini-2.5-flash"
            elif provider == "openai":
                model = "gpt-4o"
            else:
                model = "claude-sonnet-4-5"
        self.model = model
        self.simulator = RuleSimulator(provider, model)
        self.call_count = 0

        # Endpoints
        self.messages = FakeMessagesEndpoint(self)
        self.chat = FakeChatEndpoint(self)
        self.models = FakeModelsEndpoint(self)

    def reset(self) -> None:
        self.call_count = 0
        self.simulator.reset()
