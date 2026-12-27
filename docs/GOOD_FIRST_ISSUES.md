# Good first issues

Real gaps in the code today. Each can be turned into an issue as it stands.

| # | Task | Where | Done when | Size |
|---|---|---|---|---|
| 1 | Model Nova's limit of 20,000 cached tokens | `lab/provider_model.py`, rule `maximum_tokens` in `capabilities.toml` | A 30,000-token Nova prompt reads at most 20,000, with a test | Small |
| 2 | Model OpenAI's `ttl: "12h"` lifetime and its 2.5 times write price | `lab/provider_model.py`, `cost.py` | Two calls an hour apart hit with `12h` and miss with `30m` | Small |
| 3 | Bedrock `converse_stream` in the local server | `recorder.py` | The skipped test in `test_usertest.py` runs and passes | Medium |
| 4 | A Bedrock app in the TypeScript tests | `tests/apps/node/app.ts` | The JavaScript SDK's Converse call is judged | Small |
| 5 | Warn when a clock has only minutes or a date, since a short test run cannot see it change | `diagnosis.py` | A note, not a failure, with a healthy-case test | Small |
| 6 | Fill the `avoidable tokens` column in `ctxcache report` | `cli.py` | A broken session shows a number on each miss | Small |
| 7 | A test for Windows and macOS in CI | `.github/workflows/ci.yml` | Green, or the failures filed | Small |
| 8 | Ten benchmark cases from real public bugs | `conformance/` | Reviewed and merged with no change to a tool | Small each |
| 9 | Batch API requests as an input to `ctxcache test` | `usertest.py` | An Anthropic batch file is judged, with a note that hits are best effort | Medium |
