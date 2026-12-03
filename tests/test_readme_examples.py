"""Verify README examples stay runnable and free of retired 2024 Claude model IDs."""

from __future__ import annotations

import re
from pathlib import Path

import ctxcache
from ctxcache.testing import FakeProvider

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_readme_contains_no_retired_claude_3_5_ids() -> None:
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert "claude-3-5-sonnet" not in readme
    assert "claude-3-5-haiku" not in readme


def test_readme_wrap_example_runs_against_fake_provider() -> None:
    """Extract model ID from README Python snippet and run it through ctxcache.wrap."""
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    match = re.search(r'model="(claude-[^"]+)"', readme)
    assert match is not None, "Expected a Claude model ID in README.md"
    model_id = match.group(1)

    fake = FakeProvider(provider="anthropic", model=model_id)
    client = ctxcache.wrap(fake, mode="optimize")
    resp = client.messages.create(
        model=model_id,
        max_tokens=1024,
        system="You are a precise assistant.\nCurrent time: 2026-12-01T12:00:00Z",
        messages=[{"role": "user", "content": "Analyze system logs."}],
    )
    assert resp is not None
    assert fake.call_count == 1
