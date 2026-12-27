# Contributing to the suite

## Add a case

1. Copy the closest file in `src/prompt_cache_conformance/corpus/v1/`.
2. Use the next free ID. Keep to two to six calls.
3. Write synthetic text. **Never paste a real prompt.** `{{policy:24000}}` expands to 24,000 characters of filler, and `{{policy:24000:name}}` to a different filler.
4. Set `health`, `expected_causes`, `evidence`, and `rationale`. If you are not sure, use `judgement`.
5. Run `pcc validate your_folder`, which also checks the label against the provider model.
6. Open a pull request with the case only. Do not include results or changes to a tool.

Causes: `changing_text`, `tool_order`, `tool_serialization`, `tool_set`, `history_edit`, `missing_marker`, `misplaced_marker`, `invalid_marker`.

## Add a tool

An adapter is a program that reads one JSON object per line and answers with one per line. The protocol is at the top of `adapters/_adapter.py`, and it can be written in any language.

```python
from _adapter import Unsupported, serve

def detect(message):
    if message["provider"] != "anthropic":
        raise Unsupported("Anthropic only")
    problem = my_tool.check([c["request"] for c in message["calls"]])
    return {"verdict": "fail" if problem else "pass", "causes": MAP.get(problem, [])}

serve({"name": "my tool", "version": my_tool.__version__, "limits": ["what it cannot do"]}, detect=detect)
```

Add it to `systems.toml` and run `pcc run --systems systems.toml --only "my tool" --out /tmp/out`.

- Use the tool the way its docs describe, with default settings. Add a second entry for other settings.
- State every limit in `limits`. It is printed with the results.
- If you maintain the tool, say so in the pull request. That is welcome.

## Receipts

`receipts.jsonl` is the record. Everything else is built from it.

| Row `type` | Holds |
|---|---|
| `run` | Versions, corpus hash, price sources, the command |
| `result` | One tool on one case: versions, limits, status, verdict or integrity level, simulated cost, a hash of the output |
| `excluded` | A tool that did not start, and why |
| `end` | Finish time |
| `live_*` | Rows from `pcc live`, in a separate file |

Receipts never hold prompts or keys.
