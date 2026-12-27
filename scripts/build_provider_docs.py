"""Write docs/PROVIDERS.md from the data files. ``--check`` fails if it is out of date."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ctxcache.capabilities import model_facts, rules  # noqa: E402
from ctxcache.cost import load_providers_toml  # noqa: E402

HEAD = """# Provider rules

Built by `python scripts/build_provider_docs.py` from `src/ctxcache/data/capabilities.toml` and `providers.toml`. Edit those, not this page. `ctxcache providers` prints the same rules.

| Confidence | Meaning |
|---|---|
| documented | Read in the provider's own docs on the date shown |
| measured | Also seen in this project's live receipts |
| assumed | Not documented. The simulator needs a value, so it uses this one |

A model that is not in the table is reported as unknown. ctxcache does not guess from a model's name.
"""


def build() -> str:
    lines = [HEAD]
    table = load_providers_toml()["providers"]
    for provider in ("anthropic", "openai", "gemini", "bedrock"):
        info = table[provider]
        lines += [f"## {info['name']}", "", "| Topic | Value | Detail | Confidence | Checked |", "|---|---|---|---|---|"]
        for r in rules(provider):
            topic = r["topic"].replace("_", " ")
            lines.append(f"| {topic} | {r['value']} | {r['detail']} | {r['confidence']} | [{r['checked']}]({r['source']}) |")
        lines += ["", f"Prices from [{info['source_url'].split('/')[2]}]({info['source_url']}), read {info['source_date']} unless the data file says otherwise. Read and write are multiples of the input price.", "",
                  "| Model | Minimum tokens | Input, USD per million | Read | Write |", "|---|---:|---:|---:|---:|"]
        for model in sorted(info.get("models", {})):
            f = model_facts(provider, model)
            assert f is not None
            lines.append(f"| `{model}` | {f['minimum_tokens']:,} | {float(f['input_usd_per_million']):g} | {float(f['read_multiplier']):g} | {float(f['write_multiplier']):g} |")
        lines.append("")
    return "\n".join(lines)


if __name__ == "__main__":
    path, text = ROOT / "docs" / "PROVIDERS.md", build()
    if "--check" in sys.argv:
        raise SystemExit(0 if path.read_text() == text else "docs/PROVIDERS.md is out of date")
    path.write_text(text)
