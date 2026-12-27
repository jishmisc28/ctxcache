# Concepts

**Prompt cache.** The provider keeps its work on the start of a prompt for a few minutes. If the next prompt starts with exactly the same text, that part is cheaper and faster. The model still runs and writes a new answer.

**Prefix.** The start of the prompt, in this order: tools, system prompt, messages. The first difference ends the match. A clock on line 1 of the system prompt spoils everything after it.

**Marker.** Claude, Amazon Nova, and GPT-5.6 in explicit mode cache only up to a point you mark. Without a marker, Claude and Nova cache nothing that you are billed less for.

**Write and read.** Storing a prefix is a write, and reusing it is a read. On Claude a write costs 25% more than normal input and a read about 90% less. Writes that nobody reads make caching *more* expensive than no caching.

**Minimum.** Prompts under a certain length are not cached, and no error is given. It is 512 to 4,096 tokens, depending on the model.

**Lifetime.** Five minutes on Claude, renewed at each read. At least 30 minutes on GPT-5.6 and later.

**Expected miss.** The first call, a different agent, a short prompt, or an expired entry. Not a defect.

**Cost index.** Input cost of a run, where no caching is 100. 125 means you pay a quarter more than with no caching at all.

## Three other things called "cache"

| | What is reused | Is the model called? |
|---|---|---|
| Response cache | A stored answer to the same request | No |
| Semantic cache, such as GPTCache | A stored answer to a *similar* request | No |
| GPU KV cache, as in vLLM, SGLang, LMCache | Attention state on servers you run | Yes |
| **Provider prompt cache** | The provider's work on your prefix | Yes |

ctxcache is only about the last one.

## Evidence labels

| Label | Meaning |
|---|---|
| LIVE | A provider reported it for a real call, and the receipt is in this repository |
| SIMULATED | Computed from published rules and prices. Not a bill |
| LOCAL | Measured on one machine, with no provider |
