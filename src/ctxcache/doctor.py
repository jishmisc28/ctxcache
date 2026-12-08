"""Static AST scanner for prompt-cache anti-patterns in Python agent codebases."""

from __future__ import annotations

import ast
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

SKIP_DIRS = frozenset(
    {
        ".git",
        ".venv",
        "venv",
        "env",
        "node_modules",
        "__pycache__",
        "dist",
        "build",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        ".tox",
        ".eggs",
    }
)

VOLATILE_CALL_NAMES = frozenset(
    {
        "now",
        "utcnow",
        "today",
        "time",
        "strftime",
        "ctime",
        "uuid4",
        "uuid1",
        "monotonic",
    }
)

_TIME_DIRECTIVES = ("%H", "%I", "%M", "%S", "%f", "%X", "%c", "%s", "%T", "%r", "%p")


@dataclass(frozen=True)
class Finding:
    file: str
    line: int
    rule: str
    message: str
    fix: str
    severity: str = "high"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _call_name(node: ast.Call) -> str:
    if isinstance(node.func, ast.Name):
        return node.func.id
    if isinstance(node.func, ast.Attribute):
        return node.func.attr
    return ""


def _full_call_name(node: ast.Call) -> str:
    parts: list[str] = []
    curr: ast.AST = node.func
    while isinstance(curr, ast.Attribute):
        parts.append(curr.attr)
        curr = curr.value
    if isinstance(curr, ast.Name):
        parts.append(curr.id)
    return ".".join(reversed(parts))


def _is_date_only_call(node: ast.Call, name: str, full: str) -> bool:
    """Return True when a volatile call changes at most once per day (date-only)."""
    if name == "today":
        return True
    if (
        name == "strftime"
        and node.args
        and isinstance(node.args[0], ast.Constant)
        and isinstance(node.args[0].value, str)
    ):
        fmt = node.args[0].value
        return not any(tok in fmt for tok in _TIME_DIRECTIVES)
    return False


def _contains_volatile_call(node: ast.AST) -> tuple[str, str] | None:
    """Return (call_name, severity) where severity is 'low' for date-only and 'high' for per-call."""
    best: tuple[str, str] | None = None
    for child in ast.walk(node):
        if isinstance(child, ast.Call):
            name = _call_name(child)
            full = _full_call_name(child)
            if name in VOLATILE_CALL_NAMES and (
                any(prefix in full for prefix in ("datetime", "date", "time", "uuid"))
                or name in ("utcnow", "uuid4", "uuid1")
            ):
                sev = "low" if _is_date_only_call(child, name, full) else "high"
                if sev == "high":
                    return (full, "high")
                best = (full, "low")
    return best


def _is_unstable_tool_expr(node: ast.AST) -> str | None:
    if isinstance(node, (ast.Set, ast.SetComp)):
        return "set literal or comprehension"
    if isinstance(node, ast.Call):
        full = _full_call_name(node)
        if full == "set":
            return "set() call"
        if full in ("list",) and node.args and isinstance(node.args[0], (ast.Set, ast.SetComp)):
            return "list(set) without deterministic ordering"
    return None


def _is_system_role_dict(node: ast.Dict) -> ast.AST | None:
    role_is_system = False
    content_val: ast.AST | None = None
    for k, v in zip(node.keys, node.values, strict=False):
        if isinstance(k, ast.Constant) and k.value == "role":
            if isinstance(v, ast.Constant) and v.value == "system":
                role_is_system = True
        elif isinstance(k, ast.Constant) and k.value == "content":
            content_val = v
    return content_val if role_is_system else None


def _references_name(node: ast.AST, var_name: str) -> bool:
    return any(isinstance(n, ast.Name) and n.id == var_name for n in ast.walk(node))


def _set_var_sent_as_tools(tree: ast.AST, var_name: str) -> bool:
    """Return True only if var_name is passed as tools= or iterated into a list sent as tools."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            for kw in node.keywords:
                if kw.arg == "tools" and _references_name(kw.value, var_name):
                    # Exclude membership filter like tools=[t for t in all_tools if t.name in var_name]
                    if isinstance(kw.value, ast.ListComp):
                        iter_matches = any(
                            isinstance(gen.iter, ast.Name) and gen.iter.id == var_name
                            for gen in kw.value.generators
                        )
                        if iter_matches:
                            return True
                    else:
                        return True
    return False


def scan_source(source: str, filename: str = "<string>") -> list[Finding]:
    """Scan Python source text for prompt-cache break patterns."""
    try:
        tree = ast.parse(source, filename=filename)
    except SyntaxError:
        return []

    findings: list[Finding] = []
    seen: set[tuple[int, str]] = set()

    def record(line: int, rule: str, message: str, fix: str, severity: str = "high") -> None:
        key = (line, rule)
        if key not in seen:
            seen.add(key)
            findings.append(
                Finding(
                    file=filename, line=line, rule=rule, message=message, fix=fix, severity=severity
                )
            )

    def record_volatile(line: int, vol: str, sev: str, target_desc: str) -> None:
        if sev == "low":
            record(
                line,
                "volatile_in_system_prompt",
                f"Date-only call `{vol}()` in {target_desc} causes at most one cache miss per day (low impact).",
                "Acceptable if daily invalidation is intended; move to user turn if you need cross-midnight hits.",
                severity="low",
            )
        else:
            record(
                line,
                "volatile_in_system_prompt",
                f"Volatile call `{vol}()` in {target_desc} breaks prefix caching every call.",
                "Move the timestamp/UUID onto the user turn, or wrap the client with ctxcache.wrap(client, mode='optimize').",
                severity="high",
            )

    # First pass: collect variables assigned from set literals / set()
    set_tool_vars: dict[str, tuple[int, str]] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            unstable = _is_unstable_tool_expr(node.value)
            if unstable:
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        set_tool_vars[target.id] = (node.lineno, unstable)

    for node in ast.walk(tree):
        # 1. Volatile clock / UUID in system prompt & unstable tools= keyword
        if isinstance(node, ast.Call):
            for kw in node.keywords:
                if kw.arg in ("system", "system_instruction"):
                    vol_info = _contains_volatile_call(kw.value)
                    if vol_info:
                        record_volatile(kw.value.lineno, vol_info[0], vol_info[1], f"`{kw.arg}=`")
                elif kw.arg == "tools":
                    unstable = _is_unstable_tool_expr(kw.value)
                    if unstable:
                        record(
                            kw.value.lineno,
                            "unstable_tool_order",
                            f"Tool list built from {unstable} can reorder across runs and invalidate the prefix.",
                            "Use a fixed list order or wrap the client with ctxcache.wrap(client, mode='safe').",
                        )

            # Check random.shuffle(tools...)
            full = _full_call_name(node)
            if full.endswith("shuffle") and node.args:
                arg = node.args[0]
                if isinstance(arg, ast.Name) and "tool" in arg.id.lower():
                    record(
                        node.lineno,
                        "unstable_tool_order",
                        f"`{full}({arg.id})` shuffles tool order and invalidates exact-prefix caches.",
                        "Keep tool order fixed across turns, or wrap with ctxcache.wrap(client, mode='safe').",
                    )

            # 3. json.dumps without sort_keys=True
            if full == "json.dumps":
                has_sort_keys_true = False
                for kw in node.keywords:
                    if kw.arg == "sort_keys":
                        if isinstance(kw.value, ast.Constant) and kw.value.value is True:
                            has_sort_keys_true = True
                if not has_sort_keys_true:
                    record(
                        node.lineno,
                        "unsorted_json_dumps",
                        "`json.dumps(...)` called without `sort_keys=True`; dict key order drift can break prefix caches.",
                        "Pass `sort_keys=True` when serializing dicts into prompts or tool schemas.",
                        severity="low",
                    )

        # Check {"role": "system", "content": ...} dicts
        elif isinstance(node, ast.Dict):
            content_node = _is_system_role_dict(node)
            if content_node is not None:
                vol_info = _contains_volatile_call(content_node)
                if vol_info:
                    record_volatile(
                        getattr(content_node, "lineno", node.lineno),
                        vol_info[0],
                        vol_info[1],
                        "system message content",
                    )

        # Check system_prompt = f"...{datetime.now()}..." assignments
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    lname = target.id.lower()
                    if "system_prompt" in lname or "sys_prompt" in lname:
                        vol_info = _contains_volatile_call(node.value)
                        if vol_info:
                            record_volatile(node.lineno, vol_info[0], vol_info[1], f"`{target.id}`")

    # Only flag set-backed tool variables if they are actually passed into tools=
    for var_name, (lineno, unstable) in set_tool_vars.items():
        if _set_var_sent_as_tools(tree, var_name):
            record(
                lineno,
                "unstable_tool_order",
                f"`{var_name}` built from {unstable} is passed into `tools=` and can reorder across runs.",
                "Store tools in a fixed list order or wrap the client with ctxcache.wrap(client, mode='safe').",
            )

    findings.sort(key=lambda f: (f.line, f.rule))
    return findings


def scan_path(target: Path) -> tuple[int, list[Finding]]:
    """Scan a single Python file or recursively scan a directory.

    Returns (files_scanned, findings).
    """
    if target.is_file():
        if target.suffix != ".py":
            return 0, []
        text = target.read_text(encoding="utf-8", errors="ignore")
        return 1, scan_source(text, str(target))

    files_scanned = 0
    all_findings: list[Finding] = []
    for path in sorted(target.rglob("*.py")):
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        files_scanned += 1
        text = path.read_text(encoding="utf-8", errors="ignore")
        rel = str(path.relative_to(target)) if path.is_relative_to(target) else str(path)
        all_findings.extend(scan_source(text, rel))
    return files_scanned, all_findings
