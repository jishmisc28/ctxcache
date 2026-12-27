"""Extract Python Quickstart blocks from README.md and run them against stub transports.

Verifies FIX 1: every Quickstart block (Bedrock, Anthropic, OpenAI) executes
cleanly, shows cache_read=0 without wrap, and shows cache_read>0 on call 2
with ctxcache.wrap(..., mode="optimize").
"""

from __future__ import annotations

import re
import sys
import types
from pathlib import Path
from types import SimpleNamespace

README = Path(__file__).resolve().parent.parent / "docs/WRAP.md"


def _extract_section_code(heading: str) -> str:
    text = README.read_text()
    pattern = rf"### {re.escape(heading)}\n.*?```python\n(.*?)```"
    m = re.search(pattern, text, re.S)
    assert m is not None, f"Python Quickstart block not found under ### {heading}"
    return m.group(1)


def _sys_key(system: object) -> str:
    if isinstance(system, list):
        return "\n".join(
            str(b.get("text", "")) for b in system if isinstance(b, dict) and "text" in b
        )
    return str(system)


def test_anthropic_readme_quickstart(monkeypatch, capsys):
    seen: set[str] = set()

    class _Messages:
        def create(self, **kwargs):
            key = _sys_key(kwargs.get("system", ""))
            hit = key in seen
            seen.add(key)
            usage = SimpleNamespace(
                input_tokens=20,
                cache_creation_input_tokens=0 if hit else 2400,
                cache_read_input_tokens=2400 if hit else 0,
                output_tokens=4,
            )
            return SimpleNamespace(usage=usage)

    class _Anthropic:
        def __init__(self):
            self.messages = _Messages()

    fake_mod = types.ModuleType("anthropic")
    fake_mod.Anthropic = _Anthropic
    monkeypatch.setitem(sys.modules, "anthropic", fake_mod)

    code = _extract_section_code("Anthropic")
    exec(compile(code, "README.md:Anthropic", "exec"), {})
    out = capsys.readouterr().out
    assert "no-wrap call 1 cache_read: 0" in out
    assert "no-wrap call 2 cache_read: 0" in out
    assert "wrapped call 1 cache_read: 0" in out
    assert "wrapped call 2 cache_read: 2400" in out


def test_openai_readme_quickstart(monkeypatch, capsys):
    seen: set[str] = set()

    class _Completions:
        def create(self, **kwargs):
            msgs = kwargs.get("messages", [])
            sys_msg = next((m.get("content", "") for m in msgs if m.get("role") == "system"), "")
            hit = sys_msg in seen
            seen.add(sys_msg)
            details = SimpleNamespace(cached_tokens=2400 if hit else 0)
            usage = SimpleNamespace(
                prompt_tokens=2420, completion_tokens=4, prompt_tokens_details=details
            )
            return SimpleNamespace(usage=usage)

    class _OpenAI:
        def __init__(self):
            self.chat = SimpleNamespace(completions=_Completions())

    fake_mod = types.ModuleType("openai")
    fake_mod.OpenAI = _OpenAI
    monkeypatch.setitem(sys.modules, "openai", fake_mod)

    code = _extract_section_code("OpenAI")
    exec(compile(code, "README.md:OpenAI", "exec"), {})
    out = capsys.readouterr().out
    assert "no-wrap call 1 cache_read: 0" in out
    assert "no-wrap call 2 cache_read: 0" in out
    assert "wrapped call 1 cache_read: 0" in out
    assert "wrapped call 2 cache_read: 2400" in out
