# Competitive analysis

Observed 2026-12-25. "Code" in the evidence column means we read the source at the version shown. "Run" means we also executed it in our benchmark. Nothing here is copied from another project.

Download counts are from pypistats.org for the last month. They count installs by machines, including CI, and are not users. GitHub stars could not be read from our environment, so none are given.

## Who solves what

| Project | Problem it solves | Main user | How you add it | Licence | Our evidence |
|---|---|---|---|---|---|
| [prefixwise](https://github.com/tejachavali/prefixwise) 0.19.0 (`1bd573d`) | Names one cause per cache miss, prices it, fixes some | Agent developers | Local proxy, wrapper, LiteLLM callback, log import, CI action | MIT | Code, run |
| [CacheLint](https://arxiv.org/abs/2610.34817) (paper) | Finds caching bugs in source code | Researchers, framework authors | Static analysis | None found on the dataset site | Paper |
| [agent-prompt-cache-bench](https://github.com/Prognosticate-X/agent-prompt-cache-bench) (`59623de`) | Unstable tool JSON | Framework authors | Call one function | MIT | Code, run |
| [Prompt-Caching-Benchmark](https://github.com/amirabbas-gash/Prompt-Caching-Benchmark) (`a2ba086`) | Measures time to first token by prompt order | Learners | Notebook | No licence file | Code, not run (needs a GPU) |
| [LiteLLM](https://github.com/BerriAI/litellm) 1.115.1 | One API for many providers. Can add markers | Platform teams | Library or gateway | MIT outside its enterprise folder | Code, run |
| [LangChain Anthropic middleware](https://github.com/langchain-ai/langchain) 1.9.3 | Adds markers in LangChain agents | LangChain users | One middleware | MIT | Code, run |
| Anthropic, OpenAI and Gemini SDKs | Call the provider | Everyone | Already there | MIT / Apache-2.0 | Run, as the base of every adapter |
| [vLLM](https://github.com/vllm-project/vllm) | Reuses attention state for equal token blocks | People who host models | Server | Apache-2.0 | Code (`kv_cache_utils.py`) |
| [SGLang](https://github.com/sgl-project/sglang) | Reuses the longest prefix through a radix tree | People who host models | Server | Apache-2.0 | Code (`radix_cache.py`) |
| [LMCache](https://github.com/LMCache/LMCache) | Moves attention state between GPU, CPU, disk, remote | People who host models | Engine plug-in | Apache-2.0 | README |

vLLM, SGLang and LMCache work inside the model server. ctxcache works on the request. They are not competitors, so they are not ranked against it. A stable prompt helps all of them.

## How they behave

| Project | Diagnosis | Automatic fixes | Safety guarantee | Providers | Downloads, last month |
|---|---|---|---|---|---:|
| prefixwise | One cause per request, with tokens and cost | Tool order and JSON form by default. Others opt-in | Only ships fixes that passed a live replay. Stores hashes | Anthropic, OpenAI, Gemini, vLLM, SGLang | 2,472 |
| CacheLint | Eight bug classes, in source | None described | Reads code only | Framework code | Not a package |
| agent-prompt-cache-bench | None | Sorts tools and schemas | None stated | Any JSON tools | Not on PyPI that we found |
| LiteLLM | None for prompts. Counts and prices usage | Markers where you ask | At most four markers | Many | 129,922,600 |
| LangChain middleware | None | Markers on system, last tool, and the message tail | Warns on other models | Anthropic | 29,088,080 |
| ctxcache 0.4.6 (public) | Causes, with false alarms on ordinary traffic | Tool order, markers, moving clocks | Observe mode sends the request unchanged | Anthropic, OpenAI, Gemini, Bedrock | 785 |

LiteLLM and LangChain downloads count the whole package, not the caching feature.

## Benchmarks and evidence

| Project | Method | How good the evidence is |
|---|---|---|
| prefixwise | Live runs with a written record for each. Compares its cause with Anthropic's own miss reason | Strong. The best in this group. Written by its author, as ours is |
| CacheLint | 120 real bugs, labelled, plus runs on projects | Strong for which bugs exist. We use the class names only, because we found no licence for the data |
| agent-prompt-cache-bench | Hashes of shuffled tool JSON | Shows bytes become equal. The cost and latency figures in its README have no provider receipt |
| Prompt-Caching-Benchmark | 30 request pairs on a T4 with vLLM | A clear, small, local latency result. Its 75.6% is time to first token. It has nothing to do with the 75.6% ctxcache once claimed for cost |
| LiteLLM, LangChain | Unit tests | They make no saving claim in the code we read |

## First use

| Project | Shortest useful path | Key needed |
|---|---|---|
| prefixwise | `prefixwise demo`, then `prefixwise import claude-code` | No |
| LangChain middleware | One line in an existing agent | Yes |
| LiteLLM | One argument | Yes |
| ctxcache 0.5.0 | `ctxcache test -- python my_app.py` | No |

prefixwise can read logs that Claude Code and Codex already wrote. For users of those tools that is easier than anything ctxcache has.

## What we learned, and what we will not copy

| From | Learn | Do not copy |
|---|---|---|
| prefixwise | A cause and a price for each miss. Saying "expected miss" out loud. Evidence next to each claim | The proxy, its cause names, its Rust core, its engine integrations. That is its product |
| CacheLint | Most bugs are silent, and a third are model-name lists | The dataset |
| LiteLLM | Being where the traffic already is | A gateway |
| LangChain | A one-line, no-decision setup | Tying the tool to one framework |
| agent-prompt-cache-bench | Reordering is a separate, testable problem | Sorting everything always. It raises no hit rate when the order was already fixed |
| vLLM, SGLang | Exact prefixes are the whole game | Anything on the GPU |

## Ten more tools, run on real agent sessions

On 2026-12-27 a separate agent read and ran ten open-source tools on the sessions in [REAL_AGENTS.md](REAL_AGENTS.md): cachelint, cachebreak, CacheSentry, cachebust, cache-invariants, HOpt, cachonomics, prefixwise, CacheLens and prefixlens. [Full results](research/RIVAL_TOOLS_2026-12-27.md)

**ctxcache is not the only tool that does any one of these things.** prefixwise handles whole sessions, cost, unmodified agents and fixes. HOpt and CacheLens can test a fix.

| If you want | Use |
|---|---|
| Live traffic watched over a proxy, with safe fixes applied | prefixwise |
| The bug found in your repository and patched by an agent | HOpt |
| Two request bodies compared, with the exact characters | cachebreak |
| The cost of cache breaks in Claude Code or Codex, from logs you already have | cachonomics |
| Proof that a new prompt gives the same answers, on vLLM | CacheLens |
| Existing traces checked in GitHub Actions, with SARIF | CacheSentry |
| A whole agent run checked before release, with no key: cost by cause, and fixes priced on your own requests | ctxcache |

## Where prefixwise is better today

- It explains its causes on live traffic, for any language, with nothing changed in the app.
- It has a live record behind its claims. ctxcache's own cache markers have never been tested on a live Anthropic call.
- It supports self-hosted engines and log import.
- On our held-out cases its default setup cost less than ctxcache's default (72 against 74, where no caching is 100), and it raised no false alarm in either run of our corpus.

## Where ctxcache 0.5.0 is different

- It finds expired entries and sub-agents that started too early **without provider usage**, so before release. The other tools that find them need usage from real calls.
- Its cost parts add up to the total, waste and unavoidable cost alike.
- A fix is priced on the requests you recorded, compared for content, and reported when it does not pay.
- `ctxcache verify` checks any tool's changes, and not only its own.
- It runs unmodified agents over five request formats, Gemini and Bedrock included. prefixwise's check had no Gemini route.
- It refuses to "fix" a prompt where a cache hit costs more than a miss (Amazon Nova).

**An open question between tools:** if a tool result is sent once as a string and later as a one-item list, does Claude's cache still match? ctxcache says yes. prefixwise and HOpt say no. Only a live call can settle it, and we have not made one.

## How widely used developer tools got adopted

| Tool | What it did | What we take from it |
|---|---|---|
| Ruff | Accepted the rules people already used, was much faster, and named real projects using it ([README](https://github.com/astral-sh/ruff)) | Fit the work people already do. Do not ask for a migration |
| uv | Took over existing commands and files (`pip`, `requirements.txt`) | Accept existing inputs: a command, a JSONL file |
| Hypothesis | Finds bugs users can reproduce, and can be added one test at a time ([docs](https://hypothesis.readthedocs.io/en/latest/endorsements.html)) | A shareable failing case is the best advert |
| pre-commit | A small, stable format that anyone can publish hooks for ([site](https://pre-commit.com/)) | A plain case format and adapter protocol others can use without us |
| pytest | Runs tests people already had, then grew through plugins | Exit codes and CI first, extensions later |

These are our readings of public pages, not a study of cause and effect.
