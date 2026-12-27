# What the results mean

## Verdicts from `ctxcache test`

| Heading | Meaning | Exit code |
|---|---|---:|
| CACHE WORKING | Every repeat call that could read the cache did | 0 |
| Expected miss, or prompt too short | Nothing is wrong. Caching cannot help here | 0 |
| CACHE BROKEN | Something in your requests stops the cache | 1 |
| TOO MUCH WASTE | Printed below the other headings, when the waste is above `--max-waste` | 1 |
| Command failed, or the file could not be read | Nothing was judged | 2 |
| Nothing to judge | No calls, or no call that could reuse an earlier one | 3 |
| Unknown | The model is not in the price table | 4 |

With several models in one run, the worst result decides the exit code.

## Causes

| Cause | What happened | Fix by hand | Can ctxcache fix it? |
|---|---|---|---|
| `volatile_in_prefix` | A time or ID in the system prompt changes on every call | Put that line at the end of each new user message or tool result, and leave it there on later calls. Added only at send time, it [can keep the cache broken on Claude](TIMESTAMP_AT_THE_END.md) | `optimize`, if it is a line of its own |
| `system_changed` | The system prompt differs, for example by user name | Move the part that changes into the user message | No |
| `tools_reordered` | Same tools, another order | Sort the list | `safe` |
| `tool_keys_reordered` | Same tool, JSON keys in another order | Serialise with sorted keys | `safe` |
| `tools_changed` | A tool was added, removed, or edited | Send one fixed list for the conversation | No |
| `history_rewritten` | Messages already sent have changed | Only append | No |
| `settings_changed` | On Claude, thinking, effort and tool choice are part of the prompt, and one of them changed | Keep them the same for the whole conversation | No |
| `no_breakpoints` | This model needs a marker and has none | Mark the end of the stable part | `safe` |
| `marker_misplaced` | The marker sits after text that changes | Mark the end of the stable part | No, unless `optimize` can move the text that changes |
| `marker_rejected` | The provider would refuse the markers | Follow its limits | No |
| `write_never_read` | Every call pays to write, and none reads | Remove the marker, or move the repeating part first | No |
| `lookback_miss` | One turn added more than 20 blocks, so the newest marker cannot see the last entry | Keep a second marker on the last message of the previous turn | No |
| `instructions_not_cached` | GPT-6.2 and later put top-level `instructions` after the input, where they are never cached | Send them as a developer message at the start of `input` | No |

A finding marked **Minor** is shown and does not fail the check. It is worth under 1% of the input cost, or under 5% and touches at most a fifth of the repeat calls. A small loss on more calls does fail, because it grows with the session.

## Where the input cost went

Under the findings, the report splits the input cost of the whole session. No caching is 100. Each token gets one price and one reason, so the parts add up to the total. Besides the causes above, a line can say:

| Reason | What it means | Waste? | What to do |
|---|---|---|---|
| New text | Text the model had not seen before | No | |
| Sent again, at the cache price | The least that repeated text can cost | No | |
| Surcharge for writing | Writing an entry costs extra on Claude and GPT-5.6. Here a later call read it | No | |
| Entries nobody read | The same surcharge, paid for nothing. The last call always has some | Yes | |
| Below the size this model can cache | Repeated, but too short | No | |
| Entry had expired | The session paused longer than the entry lives | Yes | A one-hour lifetime, if the replay says it pays |
| Calls started side by side | An entry can be read only when the first reply has started, so parallel sub-agents each pay for the same prompt | Yes | Start one, then the rest |
| Sent again under another prompt | A summary, title, or judge call repeats the conversation with other instructions or tools | Yes | Append the question to the conversation |
| The first image | Claude caches the messages again when the first image arrives | No | |
| History was shortened | The first call after a summary pays for its new history | No | |

## Tested fixes

For the most expensive cause, the test applies a small change to the recorded requests and prices the session again. It then moves on to the next cause. It shows the change, the cost before and after, and whether the model is still given the same content. When a change does not pay, it says "Tried, and not worth it here". Some causes have no change that is safe to make blindly: a changed tool list, or a history your own code rewrites. For those you get advice, marked as not tested.

## Not defects

These used to raise a false `history_rewritten` alarm in 0.4.6 and are now permanent tests: independent questions with one system prompt, a new conversation, two conversations in turn, a sub-agent, a one-off call, a short prompt, and the first call.

## Other commands

| Command | Use |
|---|---|
| `ctxcache report --session ID` | What a wrapped app really paid, call by call |
| `ctxcache check --run CMD` | CI check for apps that use `ctxcache.testing.FakeProvider` |
| `ctxcache doctor PATH` | Scan Python source for clocks and unstable tools. It finds few bugs. Prefer `ctxcache test` |
