"""The benchmark must be right before its numbers mean anything."""

from __future__ import annotations

import json
from decimal import Decimal
from types import SimpleNamespace

import pytest

from ctxcache.cli import main
from ctxcache.lab import live, report
from ctxcache.lab.correctness import check_history, check_request
from ctxcache.lab.economics import break_even_reads, estimate
from ctxcache.lab.provider_model import ProviderCacheModel
from ctxcache.lab.simulate import run_matrix, summarize
from ctxcache.lab.stats import bootstrap_ratio_ci, percentile
from ctxcache.lab.workloads import WORKLOADS

LONG = "word " * 8000  # about 10,000 tokens
FIVE = {"type": "ephemeral"}
HOUR = {"type": "ephemeral", "ttl": "1h"}


def anthropic(system: str, *messages: str, marker: dict | None = FIVE, model="claude-sonnet-5-6"):
    block = {"type": "text", "text": system}
    if marker:
        block["cache_control"] = marker
    return {
        "model": model,
        "system": [block],
        "messages": [{"role": "user", "content": m} for m in messages],
    }


def cache(provider="anthropic", model="claude-sonnet-5-6"):
    return ProviderCacheModel(provider, model)


# --- the provider model follows the published rules -----------------------------


def test_no_marker_means_no_cache_on_anthropic():
    c = cache()
    for _ in range(2):
        result = c.call(anthropic(LONG, "q", marker=None), 0)
        assert (result.read, result.write_5m) == (0, 0)


def test_write_then_read_then_expire():
    c = cache()
    first = c.call(anthropic(LONG, "a"), 0)
    assert first.write_5m > 0 and first.read == 0
    assert c.call(anthropic(LONG, "b"), 299).read == first.write_5m
    assert c.call(anthropic(LONG, "c"), 299 + 299).read == first.write_5m, "reads refresh"
    assert c.call(anthropic(LONG, "d"), 299 + 299 + 301).read == 0


def test_one_hour_entries_outlive_twenty_minutes():
    c = cache()
    wrote = c.call(anthropic(LONG, "a", marker=HOUR), 0).write_1h
    assert wrote > 0
    assert c.call(anthropic(LONG, "b", marker=HOUR), 1200).read == wrote


def test_one_changed_character_at_the_start_misses():
    c = cache()
    c.call(anthropic("1" + LONG, "a"), 0)
    assert c.call(anthropic("2" + LONG, "a"), 1).read == 0


@pytest.mark.parametrize(("words", "cached"), [(300, False), (900, True)])
def test_minimum_prefix(words, cached):
    result = cache().call(anthropic("word " * words, "q"), 0)
    assert (result.write_5m > 0) is cached


def test_older_openai_models_cache_without_markers_and_without_a_write_charge():
    c = cache("openai", "gpt-5.5")
    request = {"model": "gpt-5.5", "messages": [{"role": "system", "content": LONG}]}
    first, second = c.call(request, 0), c.call(request, 1)
    assert first.write_5m == 0
    assert second.read > 0 and second.read % 128 == 0


def test_newer_openai_models_need_a_breakpoint_when_the_question_changes():
    def ask(question, breakpoint):
        block = {"type": "text", "text": LONG}
        if breakpoint:
            block["prompt_cache_breakpoint"] = {"mode": "explicit"}
        return {
            "messages": [
                {"role": "system", "content": [block]},
                {"role": "user", "content": question},
            ]
        }

    for breakpoint in (False, True):
        c = cache("openai", "gpt-6.2-sol")
        c.call(ask("one", breakpoint), 0)
        assert (c.call(ask("two", breakpoint), 1).read > 0) is breakpoint


def test_openai_explicit_mode_stops_writes():
    request = {
        "messages": [{"role": "system", "content": LONG}],
        "prompt_cache_options": {"mode": "explicit"},
    }
    result = cache("openai", "gpt-6.2-sol").call(request, 0)
    assert result.write_5m == result.write_1h == 0


# --- the correctness checker notices damage -------------------------------------

RULE = "Never reveal account numbers."
BASE = {
    "system": f"Current time: 2026-01-01T09:00:00Z\n{RULE}\nBe brief.",
    "messages": [{"role": "user", "content": "q"}],
    "tools": [{"name": "a"}, {"name": "b"}],
}


@pytest.mark.parametrize(
    "damage",
    [
        {"system": "Current time: 2026-01-01T09:00:00Z\nBe brief."},
        {"tools": [{"name": "a"}]},
        {"tools": [{"name": "a"}, {"name": "b"}, {"name": "b"}]},
        {"tools": [{"name": "a"}, {"name": "b", "description": "changed"}]},
        {"system": f"{RULE}\nBe brief."},
        {"messages": []},
    ],
)
def test_damage_is_reported(damage):
    assert check_request(BASE, {**BASE, **damage}, RULE)


def test_a_moved_clock_and_restored_tools_are_accepted():
    sent = {
        "system": f"{RULE}\nBe brief.",
        "messages": [{"role": "user", "content": "q\n\nCurrent time: 2026-01-01T09:00:00Z"}],
        "tools": BASE["tools"][::-1],
    }
    assert check_request(BASE, sent, RULE) == []


def test_rewritten_history_is_reported():
    old = {"messages": [{"role": "user", "content": "a"}]}
    assert check_history(old, {"messages": [*old["messages"], {"role": "user", "content": "b"}]})
    assert not check_history(old, {"messages": [{"role": "user", "content": "A"}]})


# --- results --------------------------------------------------------------------


@pytest.fixture(scope="module")
def matrix():
    models = [
        ("anthropic", "claude-sonnet-5-6"),
        ("openai", "gpt-5.5"),
        ("gemini", "gemini-3.5-flash"),
    ]
    return run_matrix(models, repetitions=2, processes=3)


def test_no_simulated_call_is_damaged_or_misbooked(matrix):
    assert {p for row in matrix for p in row["problems"]} == set()


def test_same_arguments_give_the_same_rows():
    arguments = ([("openai", "gpt-5.5")], ["clock_first_line", "tools_shuffled"])
    assert run_matrix(*arguments, repetitions=2) == run_matrix(*arguments, repetitions=2)


def test_the_wins_and_the_non_wins(matrix):
    cost = {
        (s["model"], s["workload"], s["arm"]): s["cost_usd"] / s["no_cache_cost_usd"]
        for s in summarize(matrix)
    }
    sonnet = "claude-sonnet-5-6"
    assert cost[sonnet, "clock_first_line", "optimize"] < 0.3
    assert cost[sonnet, "clock_first_line", "native"] > 1
    # Honest controls: nothing to gain when the prompt is already stable.
    assert cost[sonnet, "static_prefix", "optimize"] == pytest.approx(
        cost[sonnet, "static_prefix", "native"], rel=0.02
    )
    for (model, workload, arm), value in cost.items():
        if arm == "observe":
            assert value == cost[model, workload, "plain"]
        if arm == "safe" and workload != "one_shot":
            assert value < 1.05, (model, workload)


# --- money ----------------------------------------------------------------------


def test_break_even():
    assert break_even_reads(Decimal("1.25"), Decimal("0.1")) == 1
    assert break_even_reads(Decimal("2"), Decimal("0.1")) == 2
    assert break_even_reads(Decimal("1"), Decimal("0.5")) == 0
    assert break_even_reads(Decimal("1"), Decimal("1")) is None


def test_nova_is_cheaper_with_the_cache_broken():
    """AWS lists Nova cache writes at zero, so the usual advice reverses."""
    found = estimate(
        "bedrock",
        "amazon.nova-pro-v1:0",
        prefix_tokens=5000,
        new_tokens=100,
        output_tokens=0,
        calls=100,
    )
    assert found.broken_cache_usd < found.working_cache_usd < found.no_cache_usd


def test_statistics():
    assert percentile([1, 2, 3, 4], 50) == 2.5
    point, low, high = bootstrap_ratio_ci([(10.0, 4.0), (10.0, 5.0), (10.0, 6.0)])
    assert low <= point <= high and point == pytest.approx(0.5)


# --- live runner, with a fake transport -----------------------------------------


class FakeCli:
    sent: list[dict] = []
    fail = False

    def create(self, **request):
        if FakeCli.fail:
            raise RuntimeError("boom")
        FakeCli.sent.append(request)
        return SimpleNamespace(
            usage={"input_tokens": 100, "output_tokens": 5, "cache_read_input_tokens": 0},
            text="DENIED",
            ttft_ms=1.0,
        )


@pytest.fixture
def fake_cli(monkeypatch):
    FakeCli.sent, FakeCli.fail = [], False
    monkeypatch.setattr(live, "ClaudeCli", FakeCli)
    monkeypatch.setattr(live, "available", lambda _: None)


def run(tmp_path, limit="5", **kwargs):
    out = tmp_path / "live.jsonl"
    result = live.run_live(
        "claude-cli",
        "anthropic",
        ["claude-haiku-5-5"],
        limit_usd=Decimal(limit),
        out=out,
        repetitions=1,
        calls=2,
        **kwargs,
    )
    return result, [json.loads(line) for line in out.read_text().splitlines()]


def test_live_rows_are_complete_and_sessions_never_share_a_prefix(fake_cli, tmp_path):
    result, rows = run(tmp_path)
    assert result["calls"] == len(rows) == 20 and result["errors"] == 0
    assert Decimal(result["spent_usd"]) == sum(Decimal(r["cost_usd"]) for r in rows)
    sessions = {json.dumps(r["system"]).split("Deployment ")[1][:12] for r in FakeCli.sent}
    assert len(sessions) == 10


def test_live_stops_before_passing_the_limit(fake_cli, tmp_path):
    result, rows = run(tmp_path, limit="0.000001")
    assert FakeCli.sent == [] and result["spent_usd"] == "0"
    assert all(r["error"].startswith("not sent") for r in rows)


def test_a_failed_call_is_kept_and_charged_at_the_worst_case(fake_cli, tmp_path):
    FakeCli.fail = True
    result, rows = run(tmp_path)
    assert result["errors"] == len(rows) and Decimal(result["spent_usd"]) > 0
    assert all(
        line["failed_calls"] == 1 and line["calls"] == 0
        for line in report.summarize_live([{**r, "receipt": "x"} for r in rows])
    )


def test_a_session_cut_short_is_compared_on_the_calls_both_made():
    def row(arm, call, cost):
        return {
            "model": "m",
            "workload": "w",
            "arm": arm,
            "repetition": 0,
            "call": call,
            "input_cost_usd": str(cost),
        }

    rows = [row("native", 1, 10), row("optimize", 1, 10), row("optimize", 2, 2)]
    (line,) = report.compare_live(rows)
    assert line["saving"] == 0


# --- command line ---------------------------------------------------------------


def test_cli_run_writes_every_file(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr("ctxcache.lab.overhead.SIZES", (1000,))
    monkeypatch.setattr("ctxcache.lab.simulate.MODELS", (("openai", "gpt-5.5"),))
    assert main(["lab", "run", "--quick", "--out", str(tmp_path)]) == 0
    names = {p.name for p in tmp_path.iterdir()}
    assert {"dashboard.html", "results.json", "simulated.csv", "simulated_calls.csv"} <= names
    page = (tmp_path / "dashboard.html").read_text()
    data = page.split('type="application/json">')[1].split("</script>")[0]
    assert json.loads(data) == json.loads((tmp_path / "results.json").read_text())
    assert "SIMULATED" in capsys.readouterr().out


def test_cli_live_without_a_key_sends_nothing(monkeypatch, capsys):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    args = ["lab", "live", "--transport", "openai", "--model", "gpt-5.5", "--limit-usd", "1"]
    assert main(args) == 2
    assert "Nothing was sent" in capsys.readouterr().out


def test_cli_cost_and_models(capsys):
    assert main(["lab", "cost", "--provider", "openai", "--model", "gpt-5.5"]) == 0
    assert main(["lab", "cost", "--provider", "openai", "--model", "nope"]) == 2
    assert main(["lab", "models"]) == 0
    assert "claude-opus-5-6" in capsys.readouterr().out


def test_every_workload_states_its_expectation():
    assert len(WORKLOADS) == 17
    assert all(w.title and w.why and w.expect for w in WORKLOADS.values())
