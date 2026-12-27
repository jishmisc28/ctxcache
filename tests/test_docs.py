"""The documents must match the code."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from ctxcache import __version__
from ctxcache.diagnosis import CAUSES

ROOT = Path(__file__).parents[1]
PAGES = [
    p for p in [*ROOT.glob("*.md"), *(ROOT / "docs").rglob("*.md"), *(ROOT / "conformance").glob("*.md")]
    if "strategy" not in p.parts
]  # fmt: skip


@pytest.mark.parametrize("page", PAGES, ids=lambda p: str(p.relative_to(ROOT)))
def test_links_to_files_work(page: Path) -> None:
    text = re.sub(r"```.*?```", "", page.read_text(encoding="utf-8"), flags=re.DOTALL)
    for link in re.findall(r"\]\((?!https?:|mailto:|#)([^)\s]+)\)", text):
        path, _, anchor = link.partition("#")
        target = page.parent / path
        assert target.exists(), f"{page.name}: {link}"
        if anchor and target.suffix == ".md":
            heads = re.findall(r"^#+ (.+)$", target.read_text(encoding="utf-8"), re.MULTILINE)
            slugs = {re.sub(r"[^\w\- ]", "", h.lower()).replace(" ", "-") for h in heads}
            assert anchor in slugs, f"{page.name}: {link}"


def test_readme_links_work_on_pypi() -> None:
    """PyPI shows the README without the repository, so its links must be absolute."""
    text = re.sub(r"```.*?```", "", (ROOT / "README.md").read_text(), flags=re.DOTALL)
    links = re.findall(r"\]\(([^)\s]+)\)", text)
    assert [link for link in links if not link.startswith("https://")] == []
    for link in links:
        for start in ("github.com/jishmisc28/ctxcache/blob/main/", "ctxcache/main/"):
            path = link.partition(start)[2].partition("#")[0]
            assert not path or (ROOT / path).exists(), link


@pytest.mark.parametrize(
    ("stage", "cost", "code"), [([], 123, 1), (["--no-clock"], 122, 1), (["--fixed"], 24, 0)]
)
def test_text_to_sql_example(stage: list[str], cost: int, code: int) -> None:
    pytest.importorskip("anthropic")
    here = ROOT / "examples/text-to-sql"
    command = [sys.executable, "-m", "ctxcache.cli", "test", "--script", str(here / "session.json")]
    done = subprocess.run([*command, "--", sys.executable, str(here / "agent.py"), *stage],
                          capture_output=True, text=True)  # fmt: skip
    assert done.returncode == code
    found = re.search(r"Input cost (\d+), where", done.stdout)
    assert found and abs(int(found[1]) - cost) <= 1


def test_timestamp_page_matches_its_results() -> None:
    page = (ROOT / "docs/TIMESTAMP_AT_THE_END.md").read_text()
    data = json.loads((ROOT / "experiments/append-only/results.json").read_text())["clock"]
    for habit, name in (
        ("top of system prompt", "Line 1"),
        ("newest, not kept, automatic caching", "automatic caching"),
        ("newest, not kept", "marker on it"),
        ("newest, marker before it", "marker on the block before it"),
        ("kept in history", "End of every message"),
    ):
        row = next(x for x in page.splitlines() if x.startswith("|") and name in x)
        shown = [int(n) for n in re.findall(r"\d+", row.split("|", 2)[2])]
        costs = [v["cost"] for v in data[f"claude-sonnet-5-6 | {habit}"].values()]
        assert all(abs(a - b) <= 0.51 for a, b in zip(shown, costs, strict=True)), name


def test_every_cause_is_explained() -> None:
    page = (ROOT / "docs/DIAGNOSTICS.md").read_text()
    assert [c for c in CAUSES if f"`{c}`" not in page] == []


def test_every_command_in_the_docs_exists() -> None:
    done = subprocess.run(
        [sys.executable, "-m", "ctxcache.cli", "--help"], capture_output=True, text=True, check=True
    )
    known = set(re.search(r"\{([\w,]+)\}", done.stdout)[1].split(","))  # type: ignore[index]
    for page in [ROOT / "README.md", ROOT / "docs/QUICKSTART.md", ROOT / "docs/DIAGNOSTICS.md"]:
        code = re.findall(r"```.*?```|`[^`\n]+`", page.read_text(), re.DOTALL)
        used = set(re.findall(r"(?m)(?:^|`)ctxcache ([a-z]+)", "\n".join(code)))
        assert used <= known, page.name


def test_provider_page_is_current() -> None:
    script = ROOT / "scripts/build_provider_docs.py"
    subprocess.run([sys.executable, str(script), "--check"], check=True)


def test_real_agents_page_matches_the_receipts() -> None:
    script = ROOT / "scripts/build_real_agents.py"
    subprocess.run([sys.executable, str(script), "--check"], check=True)


def test_versions_agree() -> None:
    project = re.search(r'^version = "(.+)"$', (ROOT / "pyproject.toml").read_text(), re.MULTILINE)[
        1
    ]  # type: ignore[index]
    assert project == __version__
    assert f"\nversion: {project}\n" in (ROOT / "CITATION.cff").read_text()


def _steady(text: str) -> str:
    """Which digit of the clock changes first moves the position, and the estimate by a token."""
    return re.sub(r"character \d+|about [\d,]+ tokens paid", "", text)


def test_readme_shows_what_the_command_prints() -> None:
    pytest.importorskip("anthropic")
    for name, page in (("broken", "README.md"), ("healthy", "docs/QUICKSTART.md")):
        shown = (ROOT / page).read_text()
        app = ROOT / "examples/first-test" / f"{name}.py"
        done = subprocess.run(
            [sys.executable, "-m", "ctxcache.cli", "test", "--", sys.executable, str(app)],
            capture_output=True, text=True, env=None,
        )  # fmt: skip
        for line in done.stdout.splitlines()[2:]:
            if line.strip() and "SIMULATED" not in line:
                assert _steady(line) in _steady(shown)
