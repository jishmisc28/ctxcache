# What existing prompt-cache tools can and cannot do

Written 2026-12-27 from the code and from running each tool. **Measured** means run by us in a sandbox with no network, an empty HOME and no keys. **Claimed** means the project says so and we did not check it. "Not seen" means we did not find it in the README, CLI or source; it is not proof of absence.

The scripts and raw output of this study are not in this repository. An AI agent ran it, without access to the ctxcache source.

## Read this before quoting anything

- The recordings hold requests, start times and end times. **They hold no provider usage.** Tools that classify from usage could not show their main strength on them, and we did not invent usage for them.
- The ten sessions are one recording each. They show what a tool reports on that file, not an accuracy rate.
- Our adapters guess which calls belong to one conversation (`adapters/convert.py`). An error there would hurt the tools that need a conversation id.
- To see idle expiry, lookback, parallel starts and compaction at all, we wrote six small synthetic cases with one known defect each (`adapters/probes.py`). Two usage-based tools got **hand-written usage** for those cases, following Anthropic's documented rules. That tests the classifier, not a provider.
- Undecided: whether string content and a one-element text list are the same to Anthropic's cache. Tools disagree (camel-cache user messages, mini_swe_agent tool results). We did not test it live.
- No provider call was made, so no claim of real savings here is ours.

## 1. Comparison

Y = yes, P = partly, - = not seen.

| | cachelint | cachebreak | CacheSentry | cachebust | cache-invariants | HOpt | cachonomics | Prefixwise | CacheLens | prefixlens |
|---|---|---|---|---|---|---|---|---|---|---|
| Version, commit | 0.3.0a1, 7223ad5 | 0.1.0, b03ef08 | 0.3.0, 7497619 | 0.1.0, 4b98f9e | 0.1.1, 5e9e736 | 0.1.0, c9306f7 | 0.1.0, 68ea5bb | 0.19.0 (PyPI) | 0.0.1 (PyPI) | 0.1.0 (PyPI) |
| Last commit or release | 2026-11-18 | 2026-12-23 | 2026-06-29 | 2026-10-14 | 2026-11-17 | 2026-12-13 | 2026-12-27 | 2026-12-17 | 2026-12-08 | 2026-09-17 |
| Licence | Apache-2.0 | MIT | MIT in pyproject, no licence file | MIT | MIT | Apache-2.0 | MIT | MIT | MIT | MIT |
| Language | Python | JavaScript | Python | Python | JavaScript | Python, Go, TypeScript | Python | Python | Python | Python |
| Size (measured) | 5,229 source lines | 578 source lines | 7,180 package lines | 5 .py files | 38 KB repo | 156 .py files | 21 .py files | ~1.5 MB package | ~250 KB package | ~61 KB package |
| Input | request bodies; optional usage | request bodies | traces, OTel, LiteLLM | request bodies, prompt files | source code; hashed call rows | a repository; captured bodies | agent logs, usage CSV | live traffic, bodies, logs | chat records | token ids |
| Needs provider usage | no | no | no; optional | no | no | no; paid replay adds it | **yes** | no for request causes; yes for expiry, parallel starts and $ | no | no |
| Providers | Anthropic, OpenAI Chat | Anthropic, OpenAI Chat and Responses | OpenAI style, vLLM | {tools, system, messages} | any (hashes) | Anthropic, OpenAI Chat and Responses | Claude Code, Codex, CSV | Anthropic, OpenAI, Gemini (provisional), vLLM and others | vLLM model | vLLM model |
| Finds causes | Y | Y | Y | Y | P: names what changed | Y | P: 4 classes from usage | Y: 19 causes | Y | P: block position |
| Ranks by cost | - (by count) | - | P: lost tokens | P: optional price | - | Y with paid replay | Y: $ per break | Y: $ | Y: tokens; `--price` | P: hit rate by tenant |
| Idle expiry | - | - (says so) | - | - | - | - in the offline check | Y | Y | P: eviction only | P: eviction only |
| 20-block lookback | - | Y | - | - | - | Y | - | Y | - (vLLM) | - (vLLM) |
| Parallel starts | - | - (says so) | - | - | - | - in the offline check | - | Y | - | - |
| Compaction | - | - | - | - | P: history shrank | P: shown as a break | Y: named | Y: named, with payback | - | - |
| Suggests a fix | P: fixed text | Y: also marker place | Y: fixed text | P | - | Y: writes a patch | P: tips | Y | Y: restructured prompt | - |
| Tests a fix | - | - | P: before/after benchmark | - | - | **Y**: reproduction, second agent, paid replay | - | **Y**: proven list, live replay | **Y**: simulation, then vLLM | P: checks simulation against vLLM |
| Checks content or behaviour is kept | - | - | - (asks for human review) | - | - | Y: request pair difference and review | - | P: only meaning-preserving rewrites; task success in its own study | **Y**: output agreement ≥ 0.95 | - |
| CI mode | Y | Y | Y (also SARIF, Action) | Y | Y | - | Y | Y | Y | P: `validate` exit code |
| Runs an unmodified agent | - | - | P: LiteLLM callback | - | - | Y | reads its logs after the run | Y: `run --`, `check --` | - | - |
| Live evidence (**claimed**) | not seen | not seen | one OpenAI run: 2816 / 0 / 2816 cached tokens | not seen | 1 real bug, 2 false alarms in 4 repos | live lookback check; demo figures are simulated and say so | not seen | tool order fix 99.9% (Anthropic) and 97.5% (vLLM) of predicted savings; marker fix cost −85.6% | has a vLLM replay; synthetic score 1.000, which it calls circular | has a vLLM check |

Not run, because they need accounts, paid calls or a GPU: HOpt's full `scan` and `watch`, Prefixwise's live replay, CacheLens `verify`, CacheSentry's benchmark, prefixlens `validate`.

### The projects' own tests (measured)

cachelint 371 passed. CacheSentry 270 passed, 3 skipped. cachebust 11 passed. cachonomics 81 passed. cachebreak 26 of 26. cache-invariants 24 of 24. HOpt: quickstart and six selected test files passed; the full suite did not finish in our 2 minute limit, with no failure up to there. Prefixwise: `demo` passed. CacheLens and prefixlens: no tests in the wheel; the commands ran.

## 2. Results: tool x recorded session (measured)

"Call n" counts from 1. Percentages are each tool's own estimate and are not comparable between columns. NS = input not supported.

| Session | Prefixwise `check --strict` | cachebreak | HOpt `check_sequence` | cache-invariants `audit` | cachebust | cachelint `diagnose` | CacheSentry (chat template) | CacheLens | prefixlens | cachonomics |
|---|---|---|---|---|---|---|---|---|---|---|
| agno | FAIL: no marker, 6 calls | BROKEN: no marker, says where to add one | 0 breaks | 0 | 84.8%, none | coverage limited | 100% stable | 84.4%, none | 84.6% | NS |
| aider | FAIL: history edit at calls 4, 5, 6; missing marker | BROKEN: shows the removed text; no markers | 5 breaks | 3 (messages 6, 12, 14) | 47.2%, 5 breaks | unclassified drift (messages[6], system) | 67.3%, 4,677 tokens lost, no cause named | 50.3%, message 7 has two versions | 50.5% | NS |
| browser_use | FAIL: system edit at call 6 (strict only) | BROKEN: images appear at call 4, system changed at 6, call 7 is another prompt | 2 breaks, 3 unread writes | system changed at 6 | 40.1%, 2 breaks | coverage limited | 80.0%, call 6 loses 7,661 tokens | 34.4%, none | 34.9% | NS |
| camel | FAIL: no marker; history edit at 4 | BROKEN: no marker; message 3 rewritten | 1 break | 1 (message 3) | 1 break | coverage limited | 99.2%, call 4 loses 158 tokens | 83.6%, message 4 has two versions | 83.9% | NS |
| camel-cache | FAIL: history edit at 4 (strict only) | BROKEN only at 4 | 4 breaks (3 are string or list form) | 4 (3 are string or list form) | 6 breaks (5 are marker or form) | coverage limited | 99.2%, call 4 loses 158 tokens | 83.6%, message 4 has two versions | 83.9% | NS |
| codex | PASS | OK | 0 breaks | 0 | NS: prints 0 tokens | NS: "messages must be an array" | 100% stable | 89.1% | 89.2% | NS |
| deepagents | PASS | OK | 0 breaks | 0 | 85.2%, none | coverage limited | 100% stable | 85.0%, none | 85.1% | NS |
| gemini_cli | `check`: NS. `serve` with our local stub: history edit at 6, called expected | NS | NS | message 0 changed at 6 | NS: prints 0 tokens | NS | 99.3%, call 6 loses 745 tokens | 88.7%, message 1 has two versions | 88.8% | NS |
| long_session (68 calls) | FAIL: history edit at 65; its report also names tool list changes at 33 and 64 | whole log: 53 OK, 14 BROKEN where conversations mix; split: 0 broken | whole: 22 breaks; split: 0 | 0 | whole: 88.3%, 22 breaks; split: none | mostly coverage limited; tools[7] and tool list changes | 100% stable within conversations | 92.0%, several notes | 92.2% | NS |
| mini_swe_agent | FAIL: tool result rewritten, 6 calls | OK, but shows the string or list difference and the shorter read | 6 breaks, 6 unread writes | 6 | 81.8%, 7 breaks | coverage limited | 96.6%, 303 tokens lost | 80.0%, messages 3 to 11 have two versions | 80.4% | NS |

Notes that matter for fairness:

- **cachonomics needs provider usage numbers, not requests.** NS is a limit of our recordings, not a fault. It says "no requests found" and exits 1.
- Prefixwise's `check` uses a local mock. Its causes come from the request; its token and dollar figures there are synthetic. Its mock has no Gemini route, and it recognises Gemini by Google's host name, so we answered for that name inside the sandbox. No usage was reported, so the other Gemini calls are "unknown".
- Prefixwise's report on long_session also lists 16 routing misses. They come from the mock keeping one entry per session, so we do not count them. Expiry and parallel starts there need usage, which we do not have.
- cachebreak alone reported the images at call 4 of browser_use. The rule is in Anthropic's documentation; we did not test it live.
- cachelint's "coverage limited" means it will not model tool blocks and says so. That is a careful answer, not a wrong one. It compares each call with the first call, not with the previous one.
- CacheLens and prefixlens model vLLM, which has no markers. They cannot be expected to see a missing Anthropic marker.
- CacheSentry's chat template mode needs `jinja2`, which the package does not declare. We installed it. We used a Qwen tokenizer, so token counts are estimates for these models.
- The splits for long_session and aider are our guess at the conversations.

### Prefixwise's own fix on the replay (measured, mock usage)

`run --mock --optimize` removed the missing-marker findings in agno (6) and camel. It left aider, mini_swe_agent and camel's rewritten message alone: for those it gives advice only.

## 3. Synthetic cases: one known defect each (measured)

| Tool | idle 25 min | > 20 blocks | two starts at once | compaction | clock in system | tool order |
|---|---|---|---|---|---|---|
| Prefixwise (usage given) | named; weighs the 1 h cache | named | named | named; payback in turns | named | named; can apply the fix |
| cachonomics (usage given) | named; suggests the 1 h cache | "invalidated" | no break shown | named | "invalidated" | "invalidated" |
| cachebreak | not seen (documented limit) | named | not seen (documented limit) | "another conversation" | named, exact text | named |
| HOpt offline check | not seen | named | shown as a text break | shown as a text break | shown, not named | shown, not named |
| cachebust | - | - | content changed | content changed | named | named |
| cachelint | - | - | unclassified | unclassified | named | named |
| cache-invariants | - | - | - | - (our split gave it two conversations) | system changed | tools changed |
| CacheLens | - | - (vLLM) | cold start | unknown | named; simulated fix 0.2% → 12.1% | named; simulated fix |
| CacheSentry | - | - | - | - (our split) | named | loss shown, not named |
| prefixlens | - | - (vLLM) | hit rate only | hit rate only | block position | block position |

Prefixwise is the only tool of the ten that named all six. It had usage and we wrote that usage, so this shows that its rules cover these cases, not that it is right on live traffic.

## 4. Each tool at its best

**Prefixwise.** The broadest tool here, and the one to compare against first. It covers whole sessions, dollars, CI, an unmodified agent and safe automatic fixes. It stores hashes, not prompts. Its limits, in its own words: proven on scripted sessions, OpenAI diagnostics unverified, Gemini not run live. Claimed: 32 of 32 agreement with Anthropic's miss reasons; 0 false alarms on 3,622 turns; 2 to 4 ms overhead.

**HOpt.** The strongest at going from a repository to a tested patch. Agents find the cause, write the patch and reproduce it in Docker; a separate agent tests it, and a paid replay can measure the saving. Better than the others when you want the bug fixed, not only named. It needs agent accounts and Docker, and warns that agents get access to host files.

**cachebreak.** The clearest answer for two requests: exact characters, marker reach, the 20-position rule, changed settings, and where to put a marker. No noise on camel-cache. Better than most for a developer with two bodies and one question. It says it cannot see expiry or concurrency, and points to the providers' own diagnostics.

**cachonomics.** The quickest way to see what cache breaks cost in Claude Code or Codex, from logs that already exist. No proxy and no code change. It separates expired, invalidated and compacted, and ranks by dollars. It cannot say what in the prompt changed.

**CacheLens.** The best check that a fix is safe: it replays both prompts and counts a win only if the outputs agree and more tokens were cached. It labels numbers as simulated, measured or estimated. For vLLM. It says plainly that no recommendation applies to append-only agent traffic.

**CacheSentry.** The best fit for a team with existing traces: OpenTelemetry, LiteLLM, SARIF, a GitHub Action and baselines. It can compare its prediction with observed cached tokens. It named the clock but not the tool order in our cases.

**cachelint.** The most careful about privacy and about what it does not know. Reports never print prompt text. Good for regression checks in CI on Anthropic and OpenAI Chat text prompts. On agent sessions with tools it mostly reports limited coverage.

**cache-invariants.** The smallest useful idea: log hashes of system, tools and history, and later prove which message changed, for any provider. It found the changed first message in gemini_cli with no Gemini support needed. It also checks source code before a call is made; we did not run that part on the agents' source.

**cachebust.** The simplest to adopt: one small package, one percentage, `--fail-under`. It names clocks and tool order well. It compares cache markers as if they were text, so a moving marker can look like a change.

**prefixlens.** For vLLM operators who ask which tenant loses the cache and at which block. It can check its simulation against a real server. It gives positions, not causes, and needs token ids.

## 5. What a tool like CtxCache could learn

1. **Make the check honest about clocks.** Prefixwise holds the first answer for 1.1 s, so a per-second timestamp has to change inside a fast test. It also makes the agent's tool loop run against a local mock. (`prefixwise/check.py:16-26`, `prefixwise/proxy.py:2253`)
2. **Look for the state the test did not reach.** HOpt runs the agent under coverage, finds branches that change requests and never ran, adds a scenario, and confirms the branch ran. (`hopt/trace_detect.py:1-12`)
3. **Count a fix as a win only if answers still agree.** CacheLens needs both agreement and more cached tokens. (`cachelens/agreement.py:19-23`)
4. Apply a fix automatically only after a live replay reached at least half of the predicted saving; keep the rest as advice. (`prefixwise/fixes.py:34-38`)
5. Weigh compaction over later turns instead of calling every rewrite waste. (`prefixwise/compaction.py:28-31`)
6. Keep a hash chain of the history, so a log without prompts can still name the changed message. (`cache-invariants/src/fingerprint.mjs:18-29`, `src/audit.mjs:56-62`)
7. Report cache writes that nothing reads. (`hopt/prefix.py:149`)
8. Track settings that break the cache without changing the text, such as images or `tool_choice`. (`cachebreak/src/request.js:140-147`)
9. Say "not modelled" instead of guessing, as cachelint does.

**A claim to avoid:** that no existing tool handles whole sessions, dollars, unmodified agents, fixes or tested fixes. Prefixwise covers all five (we saw sessions, dollars, an unmodified command and fixes run locally; its live fix tests are its own claim), and HOpt and CacheLens each have a way to test a fix.
