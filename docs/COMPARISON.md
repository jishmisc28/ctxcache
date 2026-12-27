# How ctxcache compares

This page explains the kinds of cache. For the closest tools see [COMPETITIVE_ANALYSIS.md](COMPETITIVE_ANALYSIS.md), and for results [BENCHMARK.md](BENCHMARK.md).

Read 2026-12-24 from each project's own pages. Numbers in quotes are the projects' claims. We have not reproduced them, and they cannot be compared with each other, because each measures a different thing.

## Four kinds of cache

| Layer | What is reused | Is the model still called? | Who runs it | Examples |
|---|---|---|---|---|
| Response cache | A finished answer, for the same or a similar question | No | You | GPTCache, vCache |
| Provider prompt cache | The provider's work on the start of the prompt | Yes | The provider | Anthropic, OpenAI, Gemini, Bedrock |
| Prompt layout and measurement | Nothing itself. It helps the layer above hit | Yes | You, in the client | ctxcache, prefixwise, LangChain's Anthropic middleware, LiteLLM's marker injection |
| Inference engine cache | Attention state on your GPUs | Yes | You, if you host the model | vLLM, SGLang, LMCache |

These layers stack. A response cache can sit in front of ctxcache, and a stable prompt also helps a self-hosted engine.

## Response caches

**[GPTCache](https://github.com/zilliztech/GPTCache)** returns stored answers for similar questions. A hit costs almost nothing, but it can be the wrong answer. Its README says "you may encounter false positives during cache hits and false negatives during cache misses". It is a good fit for repeated public questions, and a poor one for agents whose answer depends on current state.

**[vCache](https://github.com/vcache-project/vCache)** ([paper](https://arxiv.org/abs/2502.03771)) lets you set the highest error rate you accept. The paper reports "up to 12.5x higher cache hit and 26x lower error rates" than its baselines.

ctxcache never returns a stored answer, so it cannot save as much on repeated questions. It also cannot serve a stale or mismatched one.

## The same layer as ctxcache

**[prefixwise](https://github.com/tejachavali/prefixwise)** is the closest project. It names one cause for each miss with its cost, and it has a proxy, an in-process wrapper, a LiteLLM callback, and a CI gate. That is wider reach than ctxcache has. Its README reports agreement with Anthropic's own miss reason in "32 of 32" cases. We have since run both on the same cases: see [BENCHMARK.md](BENCHMARK.md).

**[LangChain's Anthropic middleware](https://docs.langchain.com/oss/python/integrations/middleware/anthropic)** places cache markers. If you use LangChain with a stable prompt, it is enough. Its page describes no ledger and no handling of changing text.

**[LiteLLM](https://docs.litellm.ai/docs/tutorials/prompt_caching)** can add markers for many providers from a gateway. If you already run LiteLLM and your prompts are stable, start there.

**Fixing the prompt by hand** gives the same saving as ctxcache for clocks and tool order. If you have one prompt and one team, do that.

ctxcache's own combination: it moves changing lines without rewriting instructions, holds back markers on prompts that keep changing, and books each call against the no-cache price, all in your process.

## Inference engines

**[vLLM automatic prefix caching](https://docs.vllm.ai/en/latest/features/automatic_prefix_caching.html)** reuses exact full blocks of a prefix. It speeds up reading the prompt, and "does not reduce the time of generating new tokens". **[LMCache](https://github.com/LMCache/LMCache)** keeps that state across GPU, CPU, disk, and remote storage. **[SGLang](https://arxiv.org/abs/2312.07104)** reports "up to 6.4x higher throughput" for its whole system, not for caching alone.

They need your own GPUs. ctxcache does not manage GPU memory and is not an alternative to them.

## Independent evidence on prompt caching

["Don't Break the Cache"](https://arxiv.org/abs/2601.06007) ran more than 500 agent sessions with 10,000-token system prompts. It reports 41 to 80% lower API cost and 13 to 31% faster first tokens, and found that caching everything naively can make latency worse. That matches our result that a marker on changing text costs more than no marker.
