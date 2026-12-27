# prompt-cache-conformance

Cases and a runner that ask three questions of any prompt-caching tool:

1. Does it find real cache defects, and leave healthy prompts alone?
2. Is the request still the same after the tool touched it?
3. What does the result cost, by the provider's published rules?

**Conflict of interest:** the authors also write ctxcache, one of the tools tested. See [GOVERNANCE.md](GOVERNANCE.md).

```bash
pip install -e .            # not on PyPI yet
pcc list                    # the cases
pcc validate                # check them
./setup_tools.sh            # install the tools at the tested versions, into .tools/
pcc run --systems systems.toml --out results/mine
pcc report results/2026-12-25-v1/receipts.jsonl --check   # rebuild the published tables
```

`pcc run` uses no network and no key. ctxcache is not a dependency. `systems.toml` lists the tools to test.

| Path | Contents | Reuse it alone? |
|---|---|---|
| `src/prompt_cache_conformance/corpus/` | Cases, as plain JSON | Yes. Needs no code of ours |
| `src/prompt_cache_conformance/adapters/` | One small program per tool | Yes |
| `src/prompt_cache_conformance/judge/` | Integrity check and provider rules | Copied from ctxcache by script |
| `results/` | Raw receipts, and tables made from them | |

## Tracks

| Track | Question | Label |
|---|---|---|
| `detect` | Does the tool find the defect? | LOCAL |
| `transform` | It gets the request as recorded. What comes out? | SIMULATED cost |
| `add` | It gets the request without any markers | SIMULATED cost |
| `account` | Does it price a real usage record correctly? | LOCAL |
| `agent` | It gets an unmodified app and a local mock | LOCAL |
| `pcc live` | Does the provider do what our rules predict? | LIVE. **Never run against a provider yet** |

`pcc live` costs money, so it needs `--limit-usd` and `--yes`, and writes to its own file:

```bash
pcc live --case PCC-001 --case PCC-019 --limit-usd 1 --out live.jsonl --yes
```

It has been tested only against a local stand-in, whose receipts say LOCAL.

[Methodology](METHODOLOGY.md) · [Add a case](CONTRIBUTING.md#add-a-case) · [Add a tool](CONTRIBUTING.md#add-a-tool)
