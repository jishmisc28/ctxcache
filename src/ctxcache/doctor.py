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


@dataclass(frozen=True)
class Finding:
    file: str
    line: int
    rule: str
    message: str
    fix: str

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


def _contains_volatile_call(node: ast.AST) -> str | None:
    for child in ast.walk(node):
        if isinstance(child, ast.Call):
            name = _call_name(child)
            full = _full_call_name(child)
            if name in VOLATILE_CALL_NAMES and (
                any(
                    prefix in full
                    for prefix in ("datetime", "date", "time", "uuid")
                )
                or name in ("utcnow", "uuid4", "uuid1")
            ):
                return full
    return None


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


def scan_source(source: str, filename: str = "<string>") -> list[Finding]:
    """Scan Python source text for three prompt-cache break patterns."""
    try:
        tree = ast.parse(source, filename=filename)
    except SyntaxError:
        return []

    findings: list[Finding] = []
    seen: set[tuple[int, str]] = set()

    def record(line: int, rule: str, message: str, fix: str) -> None:
        key = (line, rule)
        if key not in seen:
            seen.add(key)
            findings.append(
                Finding(file=filename, line=line, rule=rule, message=message, fix=fix)
            )

    for node in ast.walk(tree):
        # 1. Volatile clock / UUID in system prompt
        if isinstance(node, ast.Call):
            for kw in node.keywords:
                if kw.arg in ("system", "system_instruction"):
                    vol = _contains_volatile_call(kw.value)
                    if vol:
                        record(
                            kw.value.lineno,
                            "volatile_in_system_prompt",
                            f"Volatile call `{vol}()` inside `{kw.arg}=` breaks prefix caching every turn.",
                            "Move the timestamp/UUID onto the user turn, or wrap the client with ctxcache.wrap(client, mode='optimize').",
                        )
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
                    )

        # Check {"role": "system", "content": ...} dicts
        elif isinstance(node, ast.Dict):
            content_node = _is_system_role_dict(node)
            if content_node is not None:
                vol = _contains_volatile_call(content_node)
                if vol:
                    record(
                        content_node.lineno,
                        "volatile_in_system_prompt",
                        f"Volatile call `{vol}()` inside system message content breaks prefix caching every turn.",
                        "Move the timestamp/UUID onto the user turn, or wrap the client with ctxcache.wrap(client, mode='optimize').",
                    )

        # Check system_prompt = f"...{datetime.now()}..." assignments
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    lname = target.id.lower()
                    if "system_prompt" in lname or "sys_prompt" in lname:
                        vol = _contains_volatile_call(node.value)
                        if vol:
                            record(
                                node.lineno,
                                "volatile_in_system_prompt",
                                f"Volatile call `{vol}()` assigned to `{target.id}` breaks prefix caching every turn.",
                                "Keep system prompts static and put per-turn timestamps on the user message.",
                            )
                    elif lname == "tools" or lname.endswith("_tools"):
                        unstable = _is_unstable_tool_expr(node.value)
                        if unstable:
                            record(
                                node.lineno,
                                "unstable_tool_order",
                                f"`{target.id}` built from {unstable} can reorder tools across runs.",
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
