# Contributing

The most useful thing you can send is **a prompt pattern that ctxcache judges wrongly**.

## Set up

```bash
git clone https://github.com/jishmisc28/ctxcache && cd ctxcache
./scripts/setup.sh                 # environment, checks, tests
make check                         # before every pull request
```

No test needs a key or the network, except those marked `contract`, which are off by default.

## What to send

| | Where | Good first step |
|---|---|---|
| A wrong result | [Bug form](.github/ISSUE_TEMPLATE/wrong-result.yml) | Rebuild it with made-up text. Never paste a real prompt |
| A benchmark case | [`conformance/CONTRIBUTING.md`](conformance/CONTRIBUTING.md#add-a-case) | Copy the closest case |
| A tool for the benchmark | [Same page](conformance/CONTRIBUTING.md#add-a-tool) | An adapter is about 40 lines |
| A provider rule or price | `src/ctxcache/data/` | One row, with a link to the provider and the date you read it. Then run `python scripts/build_provider_docs.py` |
| Code | Below | [Good first issues](docs/GOOD_FIRST_ISSUES.md) |

## Rules for code

1. A bug fix comes with a test that fails without it.
2. A change that rewrites a request needs a row in [MODES.md](docs/MODES.md) and a pass from the integrity judge.
3. After editing the judge, prices, or provider model, run `python scripts/sync_conformance.py`.
4. A number in the docs needs a row in [CLAIMS.md](docs/CLAIMS.md): LIVE, SIMULATED, or LOCAL, with its source.
5. Never quote a simulated saving as a real one.
6. No new runtime dependency.
7. Say so if a tool wrote part of your change, and read it yourself first.

## Not planned

A proxy, a hosted service, response or semantic caching, and GPU cache work.

Security problems go through [SECURITY.md](SECURITY.md). By contributing you agree to the Apache-2.0 licence.
