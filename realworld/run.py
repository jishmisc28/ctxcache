"""Run real agents through ``ctxcache test``, with no key, and write down what happened.

    python realworld/run.py --setup               build one environment per agent (3 to 6 GB)
    python realworld/run.py                       run all of them, twice each
    python realworld/run.py aider camel --out DIR
    python realworld/run.py aider camel browser_use --patched

Every agent runs unmodified in an empty folder and an empty home, against the local
stand-in of ``ctxcache test``. The model's replies come from ``scripts/``. The commands in
those scripts run on this machine, inside the temporary folder.

A result is kept only when every run gives the same one. Prompts are not stored, because
some belong to the projects. ``--keep DIR`` saves them for your own reading.

``--patched`` runs an agent with the small source change in ``patches/``, applied in memory.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import tomllib

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))
from ctxcache import __version__  # noqa: E402

ENVS = HERE / ".envs"
QUIET = {
    "CREWAI_DISABLE_TELEMETRY": "true",
    "CREWAI_TRACING_ENABLED": "false",
    "OTEL_SDK_DISABLED": "true",
    "OPENAI_AGENTS_DISABLE_TRACING": "1",
    "ANONYMIZED_TELEMETRY": "false",
    "DISABLE_TELEMETRY": "1",
    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
    "LITELLM_LOCAL_MODEL_COST_MAP": "True",
    "MSWEA_CONFIGURED": "true",
    "MSWEA_COST_TRACKING": "ignore_errors",
}


def setup(name: str, agent: dict[str, Any]) -> None:
    kind = agent.get("env", name)
    target = ENVS / kind
    if kind == "system" or target.exists():
        return
    ENVS.mkdir(exist_ok=True)
    if kind == "node":
        shutil.copytree(HERE / "locks/node", target)
        subprocess.run(["npm", "ci", "--no-audit", "--no-fund"], cwd=target, check=True)
        return
    python = agent.get("python", "3.12")
    subprocess.run(["uv", "venv", "-q", "--python", python, str(target)], check=True)
    lock = str(HERE / "locks" / f"{name}.txt")
    install = ["uv", "pip", "install", "-q", "--python", str(target / "bin/python"), "-r", lock]
    subprocess.run(install, check=True)


def environment(name: str, agent: dict[str, Any], home: Path, cache: bool) -> dict[str, str]:
    kind = agent.get("env", name)
    bins = [str(ENVS / kind / ("node_modules/.bin" if kind == "node" else "bin"))]
    for tool in ("node", *(["claude"] if kind == "system" else [])):
        found = shutil.which(tool)
        bins += [str(Path(found).parent)] if found else []
    env = {"PATH": os.pathsep.join([*bins, "/usr/bin", "/bin"]), "HOME": str(home)}
    env.update(QUIET, LANG="C.UTF-8", TERM="dumb", APP_CACHE=str(int(cache)))
    env["PYTHONPATH"] = str(HERE / "apps")
    for passed in ("HTTPS_PROXY", "SSL_CERT_FILE", "CHROMIUM"):
        if os.environ.get(passed):
            env[passed] = os.environ[passed]
    return env


def once(name: str, agent: dict[str, Any], cache: bool, keep: Path | None, run: int,
         patched: bool = False) -> Any:  # fmt: skip
    kind = agent.get("env", name)
    python = ENVS / kind / "bin/python"
    app = HERE / "apps" / f"{agent.get('app', name)}_app.py"
    with tempfile.TemporaryDirectory(prefix="rw-", ignore_cleanup_errors=True) as tmp:
        home = Path(tmp) / "home"
        home.mkdir()
        command = [sys.executable, "-m", "ctxcache.cli", "test", "--json"]
        command += ["--script", str(HERE / "scripts" / f"{agent['script']}.json")]
        if keep:
            tag = f"{name}{'-cache' if cache else ''}-{run}"
            command += ["--save", str(keep / f"{tag}.jsonl")]
        command += ["--", str(python) if python.exists() else sys.executable, str(app)]
        env = environment(name, agent, home, cache)
        env["PYTHONPATH"] += os.pathsep + str(HERE.parent / "src")
        if patched:
            env["PYTHONPATH"] = str(HERE / "patches") + os.pathsep + env["PYTHONPATH"]
            env["APP_PATCH"] = name
        started = time.time()
        try:
            done = subprocess.run(
                command, cwd=tmp, env=env, capture_output=True, text=True, timeout=240
            )
        except subprocess.TimeoutExpired:
            return {"error": "no end after 240 seconds"}
    try:
        result = json.loads(done.stdout)
    except ValueError:
        return {"error": (done.stderr or done.stdout)[-400:]}
    result["seconds"] = round(time.time() - started, 1)
    if result.get("command_exit") or not result.get("calls"):
        result["stderr"] = done.stderr[-400:]
    return result


def outline(result: dict[str, Any]) -> Any:
    """What must be equal between runs."""
    return [
        [m["model"], m["calls"], m["verdict"], m["hits"], round(m["cost_index"] or 0)]
        + [[f["cause"], f["calls"]] for f in m["findings"]]
        for m in result.get("models", [])
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)  # fmt: skip
    parser.add_argument("names", nargs="*")
    parser.add_argument("--setup", action="store_true")
    parser.add_argument("--runs", type=int, default=2)
    parser.add_argument("--jobs", type=int, default=3)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--keep", type=Path)
    parser.add_argument("--patched", action="store_true")
    args = parser.parse_args()
    agents = tomllib.loads((HERE / "agents.toml").read_text())
    names = args.names or list(agents)
    if args.setup:
        for name in names:
            print("setting up", name, flush=True)
            setup(name, agents[name])
        return 0
    if args.keep:
        args.keep.mkdir(parents=True, exist_ok=True)
        args.keep = args.keep.resolve()
    work = [(n, c, r) for r in range(1, args.runs + 1) for n in names
            for c in ([False, True] if agents[n].get("cache") else [False])]  # fmt: skip
    with ThreadPoolExecutor(args.jobs) as pool:
        got = list(pool.map(lambda w: once(w[0], agents[w[0]], w[1], args.keep, w[2], args.patched), work))
    rows, bad = [], 0
    for name in names:
        for cache in (False, True):
            mine = [g for (n, c, _), g in zip(work, got, strict=True) if (n, c) == (name, cache)]
            if not mine:
                continue
            shapes = [outline(g) for g in mine]
            failed = next((g for g in mine if g.get("error") or not g.get("calls")), None)
            same = failed is None and all(s == shapes[0] for s in shapes)
            bad += not same
            row = {"agent": name, "version": agents[name]["version"], "caching_option": cache,
                   "runs": len(mine), "same_every_time": same, "result": mine[0]}  # fmt: skip
            if not same:
                row["all_runs"] = [failed] if failed else shapes
            rows.append(row)
            print(_line(row), flush=True)
    if args.out:
        args.out.mkdir(parents=True, exist_ok=True)
        head = {"evidence": "SIMULATED provider, real agents", "ctxcache": __version__}
        text = json.dumps({**head, "agents": rows}, indent=1, ensure_ascii=False)
        (args.out / "results.json").write_text(text + "\n", encoding="utf-8")
    return 1 if bad else 0


def _line(row: dict[str, Any]) -> str:
    label = row["agent"] + (" (caching on)" if row["caching_option"] else "")
    models = row["result"].get("models") or []
    if not row["same_every_time"] or not models:
        return f"{label:<28} NOT STABLE OR FAILED  {json.dumps(row.get('all_runs'))[:300]}"
    main_model = max(models, key=lambda m: m["calls"])
    causes = ", ".join(dict.fromkeys(f["cause"] for f in main_model["findings"])) or "-"
    cost = main_model["cost_index"]
    return (
        f"{label:<28} {main_model['verdict']:<10} {main_model['calls']:>3} calls  "
        f"hits {main_model['hits']}/{main_model['comparable']}  "
        f"cost {'?' if cost is None else round(cost):>4}  {causes}"
    )


if __name__ == "__main__":
    raise SystemExit(main())
