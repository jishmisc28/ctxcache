# Test report, 0.5.0

Run on 2026-12-27, Linux x86-64, 4 cores.

| Check | Result |
|---|---|
| All tests from source, Python 3.13 | 500 passed, 3 skipped |
| The same tests against the built wheel, Python 3.10, 3.11, 3.12, 3.14 | 500 passed, 3 skipped, each |
| New-user test from the wheel, Python 3.10 and 3.14 | 10 of 10 steps |
| Conformance suite tests | 14 passed |
| Published benchmark tables rebuilt from receipts | Match |
| Links, commands and numbers in the new README, guide and timestamp page | Checked by tests/test_docs.py |
| 20 real agents, 29 setups, two runs each | Same result both times. Gemini CLI differs on a cold disk |
| Three agent environments built from the lock files in an empty folder | Built, and gave the same results |
| `mypy --strict`, `ruff` on `src` and `tests` | Clean |
| Live provider tests | **Not run.** They need keys |

## Defects found while testing this version, all fixed

| Found by | Defect |
|---|---|
| Rerunning the benchmark | A new "small losses do not fail" rule hid history edits: 23 of 28 defects in place of 28 |
| The same rerun | One edited word turned a long old message into "new text", so its waste showed as zero |
| The same rerun | The benchmark adapter crashed on a cause it did not know |
| Independent labels | Changes of thinking, effort, or tool choice were not modelled for Claude |
| Blind healthy set | A new conversation that starts with another tool was a false alarm |
| Full suite | A new module hid the public function `ctxcache.session()` |
| An AI agent playing a new user, with the documents only | `verify` called a correctly moved clock "content changed", because `time: 2026-12-27T03:57:12` was only half recognised |
| The same | With `--max-waste`, CI passed when the script no longer fitted the agent |
| The same | The advice for moving a clock, followed to the letter, left the cache broken |

---

# Earlier report, 0.6.0

Run on 2026-12-25 at commit `c01e235`, Linux x86-64, 4 cores.

| Check | Result |
|---|---|
| Unit, regression, property, SDK, and command-line tests, from source, Python 3.13 | 453 passed, 2 skipped |
| The same tests against the built wheel, Python 3.10, 3.11, 3.12, 3.14 | 453 passed, 2 skipped, each |
| New-user test from the wheel (`scripts/wheel_test.sh`), Python 3.10 and 3.14 | 10 of 10 steps |
| Conformance suite tests, installed from a clean clone | 14 passed |
| Published tables rebuilt from receipts | 3 of 3 match |
| `mypy --strict`, `ruff` | Clean |
| Live provider tests | **Not run.** 4 tests need keys |

**The 2 skipped tests** are Bedrock `converse_stream` in the local server, which is not supported yet, and one TypeScript streaming variant that the Python SDK covers.

## The original false alarm

| | 0.4.6 | 0.6.0 |
|---|---|---|
| Healthy benchmark cases called broken | 10 of 17 | 0 of 17 |
| Same, on held-out cases, first run | 4 of 5 | 1 of 5, fixed since |
| `ctxcache check` on independent questions | Exit 1, `history_rewritten` | Exit 0 |

Permanent tests: `tests/test_stranger_shapes.py` checks the result and the exit code for each healthy and broken shape, in every mode.

## Defects found while testing this version, all fixed

| Found by | Defect |
|---|---|
| Main corpus | An added tool looked like a different agent (PCC-027). Unread writes were missed (PCC-046) |
| Held-out corpus | Two prompt variants in turn were called broken (PCC-114) |
| New-user test from the wheel | The source package included local tool environments and could not be built |
| New-user test from the wheel | `verify` called two runs of an app with a clock unsafe |
| Writing the README | One clock was reported as two problems |
| Tests under load | The benchmark runner could blame the next case for a crashed adapter. The latency test measured other programs |
| Rereading provider docs | GPT-6.2 puts `instructions` after the input |

## Not tested

Everything in [LIMITS.md](LIMITS.md).

---

# Earliest report, first draft of 0.5.0

Run on 2026-12-24, Linux x86-64, Python 3.13, with openai 3.76.1, anthropic 2.25.0, google-genai 3.12.0, boto3 1.45.8.

| Check | Result |
|---|---|
| Unit, regression, and property tests | 268 passed. 4 live-contract tests were not run, because they need provider keys |
| `mypy --strict` | No issues in 64 files |
| `ruff check`, `ruff format --check` | Clean |
| Simulated calls checked for correctness | 106,960, with 0 problems |
| Live calls against the simulator's hit or miss | 235 of 235 agree |

0.4.6 had 139 passing tests. Three of those were changed, because they encoded something that is now different:

- `test_fake_provider_anthropic_caching` expected the prompt to be counted twice.
- `test_3_expected_5m_ttl_expiry_reports_ttl_expired` replaced the wrapper's clock in a way that no longer applies. It checks the same behaviour.
- `test_hand_recompute_every_priced_model` gained the 29 new prices.

## Defects in 0.4.6, reproduced before they were fixed

| Defect | Effect | Test |
|---|---|---|
| `safe` dropped or duplicated tools without a name | Model gets the wrong tools | `test_unnamed_tools_are_neither_dropped_nor_duplicated` |
| `optimize` moved instructions that mention a branch, commit, or date | A rule loses system authority | `test_instructions_stay_in_the_system_prompt` |
| A rule on the same line as a clock moved with it | Same | `test_a_rule_on_the_same_line_as_the_clock_stays` |
| Fingerprints ignored the middle of long messages | Rewrites went unnoticed | `test_messages_that_differ_only_in_the_middle_have_different_fingerprints` |
| Added text blocks had no `type` | Anthropic rejects the call | `test_added_blocks_match_the_shape_around_them` |
| `ctxcache.session()` ignored, `volatile()` text dropped | Text never reached the model | `test_session_block_names_the_session`, `test_volatile_notes_reach_the_model` |
| `with ... stream=True` failed | SDK feature broken | `test_streams_keep_the_sdk_interface_and_are_counted_once` |
| OpenAI tool order, developer role, and Responses instructions not handled | No saving | `test_tool_order_is_restored_in_every_tool_shape`, `test_openai_developer_role_and_responses_instructions` |
| Anthropic conversation history never marked | Small saving in agents | `test_growing_conversation_is_marked_from_the_second_call` |
| Unread cache writes shown as zero savings | Losses hidden | `test_a_cache_write_nobody_reads_is_reported_as_a_loss` |
| `str(datetime)` clocks not detected | No saving | `test_per_call_lines_are_moved` |

## Defects found by this benchmark in our own new code

| Found by | Defect | Test |
|---|---|---|
| Review | A repeated question got an old time | `test_a_repeated_question_gets_the_current_time` |
| Full simulation, 170 calls | History changed when an application moved its own cache marker | `test_history_is_stable_when_the_caller_moves_its_own_marker` |
| Review | A fixed date in the prompt stopped caching | `test_a_fixed_date_does_not_stop_caching` |
| Property test | A user message was added after an assistant prefill | `test_unusual_requests_still_reach_the_provider` |
| Property test, from a clean copy | An old clock value was repeated when the newest message was a tool result or a prefill. 0.4.6 did this by design (D-18) | `test_a_tool_loop_gets_the_current_time_and_keeps_its_history`, `test_a_changed_value_is_sent_even_when_it_costs_a_miss` |
| Review | Savings were compared between sessions of different lengths | `test_a_session_cut_short_is_compared_on_the_calls_both_made` |

## Not tested

- ctxcache's own markers against a live Anthropic or OpenAI endpoint.
- Real LangChain, LangGraph, OpenAI Agents SDK, or Pydantic AI applications.
- Several processes sharing one ledger under heavy load. Six threads were tested.
- Windows and macOS.
