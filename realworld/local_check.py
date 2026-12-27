"""Replay recorded sessions on a real local model server, and compare. LOCAL, not a provider.

    llama-server -m random.gguf --port 8991 -c 131072 -np 1
    python realworld/local_check.py http://127.0.0.1:8991 OUT.json session.jsonl ...

What it can show: whether a prefix that ctxcache calls reusable is reused by a real
prefix cache, and whether one it calls broken is lost. What it cannot show: the rules of
a paid provider, such as markers, minimum sizes, lifetimes, and prices.

The server gets the prompt in cache order, as plain text. ``make_random_model.py`` makes
a small model with random weights: reuse depends on the tokens, not on what a model knows.
"""

import json
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from ctxcache.lab.provider_model import message_settings, render, tokens_of  # noqa: E402
from ctxcache.usertest import read_requests  # noqa: E402


def ask(url: str, prompt: str) -> tuple[int, int]:
    body = {"prompt": prompt, "n_predict": 1, "cache_prompt": True, "temperature": 0}
    request = urllib.request.Request(
        url + "/completion", json.dumps(body).encode(), {"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(request, timeout=300) as reply:
        timings = json.loads(reply.read())["timings"]
    return timings["cache_n"], timings["cache_n"] + timings["prompt_n"]


def shared(a: list[str], b: list[str]) -> int:
    """Characters of the prompt that two calls share, counting whole blocks."""
    size = 0
    for x, y in zip(a, b, strict=False):
        if x != y:
            break
        size += len(x)
    return size


def main() -> int:
    url, out, *files = sys.argv[1:]
    rows = []
    for name in files:
        earlier: list[list[str]] = []
        for number, call in enumerate(read_requests(name), start=1):
            blocks = [b.text + "\n" for b in render(call.provider, call.request, call.model)]
            # The settings Claude counts as part of the prompt have no place in plain text.
            settings = message_settings(call.provider, call.model, call.request)
            start = f"[{Path(name).stem} {call.model}]\n"
            text = [start, *blocks]
            cached, total = ask(url, "".join(text))
            length = sum(map(len, text))
            # A server with one slot holds the latest prompt, and may keep older ones.
            latest = shared(earlier[-1], text) / length if earlier else 0.0
            best = max((shared(e, text) / length for e in earlier), default=0.0)
            rows.append({"session": Path(name).stem, "call": number,
                         "predicted": round(best, 4), "predicted_latest": round(latest, 4),
                         "measured": round(cached / total, 4), "tokens": total,
                         "estimated_tokens": sum(tokens_of(t) for t in text),
                         "settings": settings})  # fmt: skip
            earlier.append(text)
    Path(out).write_text(json.dumps({"evidence": "LOCAL", "calls": rows}, indent=1) + "\n")
    repeat = [r for r in rows if r["call"] > 1]
    close = [r for r in repeat if abs(r["predicted"] - r["measured"]) <= 0.05]
    print(f"{len(rows)} calls, {len(repeat)} with an earlier one, "
          f"{len(close)} within 5 points of the prediction")  # fmt: skip
    for r in repeat:
        if r not in close:
            print(f"  {r['session']} call {r['call']}: predicted {r['predicted']:.0%} "
                  f"(latest call only: {r['predicted_latest']:.0%}), measured {r['measured']:.0%}, "
                  f"{r['tokens']} tokens")  # fmt: skip
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
