# Limits

What this repository does not prove.

**Observe is checked on the kwargs object, not on wire bytes.** `tests/test_invariants.py` `test_observe_passthrough_bytes` asserts the mock client receives the same `messages` object and the same marker object. `tests/test_chat_optimize.py` `test_wrap_observe_leaves_chat_messages_unchanged` asserts the message list is equal after observe. Neither test reads the HTTP body a provider SDK would serialize later. Wire-byte coverage is T-01 and is not done.

**OpenAI and Anthropic keys are not assumed.** Live rows that exist are in `docs/BENCH.md`. Models that returned no cache field, or that were not called, are not a savings result.

**The 0.00 MAE is a fit to traces this repo generated.** `docs/REPORT.md` records that error on held-out simulator sessions. It does not forecast a production bill.

**Optimize can move text.** In optimize mode a timestamp or other volatile string can leave the system prefix and land on the user turn. Safe mode does not do that. The move is a layout change, recorded as an action, not a claim that the model saw the same bytes.
