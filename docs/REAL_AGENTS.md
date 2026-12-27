# What the caches of 20 real agents waste

We ran 20 open-source agents and frameworks through `ctxcache test` on 2026-12-27, OpenHands in two versions. Each was unmodified, pinned to a version, and had no API key. Claude Code ran too, as an extra, because its source is closed. Two runs of every agent gave the same result, with [one exception](#the-one-that-hides) that we found later.

**No agent had a clock that changed between calls in its system prompt.** What we found instead:

| Cause | Where | What happens |
|---|---|---|
| Caching is off unless you ask | Agno, LangChain, LlamaIndex, Pydantic AI, Strands, CAMEL, Aider, Open Interpreter | On Claude the default sends no cache marker, so every call pays full price. In five of the eight, turning on the documented option fixed it |
| The option is on and does nothing | Aider 0.86.2 | Markers also need a flag in a model list. It is set for Sonnet 4 and missing for every newer Claude model we tried, from Sonnet 4.5 to 5.6. Nothing tells the user ([`base_coder.py:426`](https://github.com/Aider-AI/aider/blob/v0.86.2/aider/coders/base_coder.py#L426)) |
| Caching is on, except for new models | OpenHands application 1.11.0 | It pins an SDK whose model list ends before the Claude 5 models. The current SDK, 1.73.1, has fixed this |
| History is sent in the wrong order | CAMEL 0.2.90 | After two tool calls in a row, the final answer is placed before the second call (`camel/models/base_model.py:539-578`). The model also reads a wrong history |
| Skills are listed in the order the disk returns them | Gemini CLI 0.74.1 | After `--resume` the skill tool and the system prompt can name the same skills in another order. Most of the cache is then lost |
| Old messages are edited | Aider, Gemini CLI 0.74.1 | Aider adds a reminder to the newest message and takes it out on the next turn. Gemini CLI rebuilds its first message on `--resume` with a fresh directory listing |
| One code path builds another system prompt | browser-use 1.0.12 | The final judge call resends the whole run "so the provider reads it from its prompt cache". It goes through a helper that leaves out the first block of the system prompt, so nothing is read |
| Pauses, and sub-agents started together | deepagents, long session | Entries expire in a 25-minute break. Four sub-agents that start at once each pay for the same prompt |

One more bug is not about caching. With pydantic 2.14, LlamaIndex 0.14.26 drops the conversation memory between two runs and only logs a warning. The independent reader found it, and ctxcache did not: to a cache check, a lost history looks like a new conversation.

## Results

SIMULATED from the providers' published rules. No caching is 100. Waste is the part of the cost that could have been avoided. The runs are short, 6 to 10 calls, so the numbers show whether caching works and not what a day of your traffic costs.

<!-- results:start -->
| Agent | Version | Calls | Input cost | Waste | What the test found | Cost with the tested fix |
|---|---|---:|---:|---:|---|---:|
| agno | agno 3.3.6 | 7 | 100 | 81 | asks for no caching | 23 |
| agno, caching option on | agno 3.3.6 | 7 | 28 | 6 | asks for no caching | 23 |
| aider | aider-chat 0.86.2 | 6 | 100 | 43 | asks for no caching, rewrites its history | 65 |
| aider, caching option on | aider-chat 0.86.2 | 6 | 100 | 43 | asks for no caching, rewrites its history | 65 |
| autogen | autogen-agentchat 0.7.5 | 7 | 27 | 0 | nothing |  |
| browser_use | browser-use 1.0.12 | 7 | 76 | 34 | asks for no caching, changes its system prompt, sends the conversation again under another prompt |  |
| camel | camel-ai 0.2.90 | 7 | 100 | 81 | asks for no caching, rewrites its history | 24 |
| camel, caching option on | camel-ai 0.2.90 | 7 | 24 | 1 | rewrites its history |  |
| codex | @openai/codex 0.180.0 | 10 | 22 | 0 | nothing |  |
| crewai | crewai 1.15.55 | 7 | 25 | 0 | nothing |  |
| deepagents | deepagents 0.7.57 | 7 | 23 | 0 | nothing |  |
| gemini_cli | @google/gemini-cli 0.74.1 | 10 | 20 | 0 | rewrites its history |  |
| adk | google-adk 2.17.1 | 7 | 100 | 0 | too short to cache |  |
| langchain | langchain, langgraph 1.3.6 | 7 | 100 | 81 | asks for no caching | 23 |
| langchain, caching option on | langchain, langgraph 1.3.6 | 7 | 23 | 0 | nothing |  |
| llamaindex | llama-index 0.14.26 | 7 | 100 | 80 | asks for no caching | 24 |
| mini_swe_agent | mini-swe-agent 3.1.0 | 8 | 24 | 0 | nothing |  |
| open_interpreter | open-interpreter 0.4.3 | 7 | 100 | 57 | asks for no caching | 47 |
| openai_agents | openai-agents 0.30.0 | 7 | 27 | 0 | nothing |  |
| opencode | opencode-ai 1.19.6 | 10 | 17 | 0 | nothing |  |
| openhands | openhands-sdk 1.73.1 | 10 | 18 | 0 | nothing |  |
| openhands_pypi | openhands-ai 1.11.0 | 10 | 100 | 85 | asks for no caching | 18 |
| pydantic_ai | pydantic-ai 2.84.0 | 7 | 100 | 81 | asks for no caching | 23 |
| pydantic_ai, caching option on | pydantic-ai 2.84.0 | 7 | 23 | 0 | nothing |  |
| smolagents | smolagents 1.26.2 | 7 | 27 | 0 | nothing |  |
| strands | strands-agents 1.71.0 | 7 | 100 | 81 | asks for no caching | 23 |
| strands, caching option on | strands-agents 1.71.0 | 7 | 23 | 0 | nothing |  |
| claude_code | Claude Code 2.1.358 | 10 | 17 | 0 | nothing |  |
| long_session | deepagents 0.7.57 | 68 | 21 | 8 | asks for no caching, entry expired in a pause, sub-agents start together | 18 |
<!-- results:end -->

- **Framework apps** share one made-up support handbook of 3,000 tokens, three tools, and three questions. **Coding agents** fix a small made-up project.
- **Agents differ in the model they were given,** so do not rank them by cost. AutoGen and smolagents ran on a GPT model because their defaults send Claude Sonnet 5.6 a setting it refuses.
- **CAMEL and Open Interpreter need older libraries.** The versions are in `realworld/locks`.
- **The model's answers come from a script.** Errors an agent makes only after a surprising answer do not show up. The last browser-use call and the summary calls of the long session may look different with a real model.

## Do the fixes work on the agent itself?

The last column above is a prediction from the recorded requests. We then changed the agents and ran them again. SIMULATED.

| Agent | Change | Before | Predicted | Agent rerun |
|---|---|---:|---:|---:|
| Agno | Its own caching option | 100 | 23 | 28 |
| CAMEL | Its own caching option | 100 | 24 | 24 |
| LangChain, Pydantic AI, Strands | Their own caching option | 100 | 23 | 23 |
| OpenHands | The newer SDK | 100 | 18 | 18 |
| Aider | [One line](../realworld/patches/aider.toml), so that its option works on newer models | 100 | 65 | 70 |
| browser-use | [One line](../realworld/patches/browser_use.toml), so that the judge sends the same system prompt | 76 | no prediction | 55 |
| CAMEL, option on | [One word](../realworld/patches/camel.toml), so that history keeps its order | 24 | no prediction | 23 |

Agno and Aider land higher than predicted, because their own code places fewer markers than our tested fix.

`ctxcache verify` calls the three patched agents "content changed", and it is right to: CAMEL's history is in another order, browser-use's judge gets a system block it lacked, and Aider lists the files in the chat in an order that can change each time it starts, patched or not. We compared the text of the requests ourselves and found no other difference, apart from the name of browser-use's temporary folder. The OpenHands row also compares two releases, not one change.

### The one that hides

Gemini CLI looked fine in every calm run. The first run on a freshly installed copy did not. With the disk cache emptied before each start, the skill order changed in 5 of 6 runs. The input cost was 26 in place of 20, and it grows with the length of the conversation. A user who resumes a session the next day starts cold too.

The search result is used as it comes, unsorted. With `.sort()` added in a copy, it did not happen in 6 of 6 cold runs. The table above shows the calm runs.

## Does someone else see the same?

A separate reader labelled all 29 recordings from the requests, the agents' source, and the providers' documentation, without seeing any ctxcache output or code. The reader is an AI agent of the same model family as the author, so this is a check on the tool and not outside validation.

<!-- comparison:start -->
Same causes in 23 of 29 sessions.

| Session | The test says | The independent reader says | |
|---|---|---|---|
| agno | asks for no caching | asks for no caching | same |
| agno-cache | asks for no caching | asks for no caching | same |
| aider | asks for no caching, rewrites its history | asks for no caching, rewrites its history | same |
| aider-cache | asks for no caching, rewrites its history | asks for no caching, rewrites its history | same |
| autogen | nothing | nothing | same |
| browser_use | asks for no caching, changes its system prompt, sends the conversation again under another prompt | changes its system prompt, sends the conversation again under another prompt | differs |
| camel | asks for no caching, rewrites its history | asks for no caching, rewrites its history | same |
| camel-cache | rewrites its history | rewrites its history | same |
| codex | nothing | nothing | same |
| crewai | nothing | nothing | same |
| deepagents | nothing | nothing | same |
| gemini_cli | rewrites its history | rewrites its history | same |
| adk | too short to cache | nothing | differs |
| langchain | asks for no caching | asks for no caching | same |
| langchain-cache | nothing | nothing | same |
| llamaindex | asks for no caching | asks for no caching, rewrites its history | differs |
| mini_swe_agent | nothing | nothing | same |
| open_interpreter | asks for no caching | asks for no caching, too short to cache | differs |
| openai_agents | nothing | nothing | same |
| opencode | nothing | nothing | same |
| openhands | nothing | other | differs |
| openhands_pypi | asks for no caching | asks for no caching | same |
| pydantic_ai | asks for no caching | asks for no caching | same |
| pydantic_ai-cache | nothing | nothing | same |
| smolagents | nothing | nothing | same |
| strands | asks for no caching | asks for no caching | same |
| strands-cache | nothing | nothing | same |
| claude_code | nothing | nothing | same |
| long_session | asks for no caching, entry expired in a pause, sub-agents start together | entry expired in a pause, rewrites its history, sends the conversation again under another prompt, sub-agents start together | differs |
<!-- comparison:end -->

We settled the differences from the code:

| Session | Who was right |
|---|---|
| browser_use | The reader. ctxcache adds a small, true, but secondary cause |
| adk | Open. The reader's documents did not give Gemini's minimum, and ours for this model is unverified |
| llamaindex | The reader. The history is lost, and ctxcache cannot tell that from a new conversation |
| open_interpreter | Both. The first two calls are too short, and the test does not mention it |
| openhands | ctxcache. The `thinking` field disappears after call 1, but thinking is on by default for this model, so nothing changes |
| long_session | The reader lists more. The two summary calls cost less than 1 point each |

The reader also pointed at a rule that ctxcache did not know: on Claude, thinking, effort, tool choice, and images are part of the prompt. It does now.

## Does a real cache agree?

We replayed the same 282 calls on a local llama.cpp server, which reports how many tokens it took from its cache. LOCAL: a small model with random weights, because reuse depends on the tokens and not on what the model knows.

In 240 of 253 repeat calls, the share it reused was within 5 points of the prediction. In 7 of the other 13, the server had dropped an older prompt that a provider would keep. The last 6 differ by part of a block. Our token estimate was within 1% of the real count for this tokenizer.

This shows that prefixes called reusable are reused, and that those called broken are lost. It says nothing about any provider's markers, lifetimes, or prices. **No live provider call was made for this page.**

## False alarms

| Blind set, scored once | Defects found | False alarms |
|---|---:|---:|
| 48 healthy sessions, first run | none in the set | 1 |
| 30 healthy and 30 defective, first run, default | 22 of 30 | 0 |
| The same run with `--max-waste 10`, as we advise for CI | 25 of 30 | 1 |

Two agents wrote the sets from the providers' documentation, without access to the ctxcache code. They come from the same model family as the author, so this is not outside validation.

**Missed in the second set:** OpenAI's short cache lifetime on an older model, changed reasoning effort on OpenAI, a conversation that switches models, a summary written again on each turn, and a random `prompt_cache_key`. ctxcache now warns about three of them, and does not count them, because no document says what they cost. The other two are open.

After these runs we changed the code, so neither set is blind any more. [First set](../benchmark/healthy) · [Second set](../benchmark/blind-2) · [Score it](../benchmark/blind.py)

## Not run

| Project | Why |
|---|---|
| gpt-researcher 0.17.0 | Needs an embedding model and web search before its first prompt |
| Cline 3.0.77 | The npm package has no command to start |
| AutoGPT, Khoj, Open WebUI, Kilo Code | Servers or editor extensions. Not tried |

## Repeat it

```bash
python realworld/run.py --setup          # one environment per agent, 3 to 6 GB
python realworld/run.py --out results    # a few minutes on 4 cores
python realworld/run.py aider camel browser_use --patched
python scripts/build_real_agents.py --check
```

[One unedited recording](demo/real-agent.cast): install, run a Pydantic AI agent, fix it, run it again. Play it with `asciinema play`.

The scripts make the agents run real commands, in a temporary folder. Use a machine you do not mind that on. Full requests are not published, because some prompts belong to the projects. `--keep DIR` saves them for you.
