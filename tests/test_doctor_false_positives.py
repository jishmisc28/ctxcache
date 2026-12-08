"""Regression tests for B-026 Item 3: doctor false-positive prevention."""

from __future__ import annotations

from ctxcache.doctor import scan_source


def test_agno_calendar_membership_sets_must_not_flag() -> None:
    """Sets used only in membership checks (agno calendar.py pattern) must not flag unstable_tool_order."""
    src = """
class GoogleCalendarTools:
    def register(self):
        write_tools = {"create_event", "update_event", "delete_event"}
        read_tools = {"list_events", "get_event"}
        if any(t in self.functions for t in write_tools):
            self.scopes.append("write")
        if any(t in self.functions for t in read_tools):
            self.scopes.append("read")
"""
    findings = [f for f in scan_source(src, "calendar.py") if f.rule == "unstable_tool_order"]
    assert findings == []


def test_openai_agents_run_scoped_tools_filter_must_not_flag() -> None:
    """Set used only to filter an ordered tool list (openai-agents tool_execution.py) must not flag."""
    src = """
def select_tools(all_tools, scoped):
    run_scoped_tools = {t.name for t in scoped}
    ordered = [t for t in all_tools if t.name in run_scoped_tools]
    client.responses.create(model="gpt-5", tools=[t for t in all_tools if t.name in run_scoped_tools])
    return ordered
"""
    findings = [f for f in scan_source(src, "tool_execution.py") if f.rule == "unstable_tool_order"]
    assert findings == []


def test_anthropic_quickstarts_date_only_strftime_is_low_severity() -> None:
    """Date-only strftime in SYSTEM_PROMPT (anthropic-quickstarts loop.py) must report low severity, not high."""
    src = """
from datetime import datetime
SYSTEM_PROMPT = f"Today is {datetime.today().strftime('%A, %B %-d, %Y')}."
"""
    findings = [f for f in scan_source(src, "loop.py") if f.rule == "volatile_in_system_prompt"]
    assert len(findings) == 1
    assert findings[0].severity == "low"
    assert "one cache miss per day" in findings[0].message


def test_time_level_volatile_and_direct_set_tools_still_flag_high() -> None:
    """True bugs (per-call timestamp in system prompt and set passed as tools=) must still flag high."""
    src = """
from datetime import datetime
SYSTEM_PROMPT = f"Current time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
tool_set = {"search", "calc"}
client.messages.create(model="claude", tools=list(tool_set))
"""
    findings = scan_source(src, "agent.py")
    by_rule = {f.rule: f for f in findings}
    assert by_rule["volatile_in_system_prompt"].severity == "high"
    assert by_rule["unstable_tool_order"].severity == "high"
