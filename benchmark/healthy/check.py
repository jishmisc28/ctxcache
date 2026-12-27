#!/usr/bin/env python3
"""Simple cache simulator following the published rules; prints per-session reuse."""
import collections
import json
import os

D = os.path.dirname(os.path.abspath(__file__))

def strip(o):
    if isinstance(o, dict):
        return {k: strip(v) for k, v in o.items() if k not in ("cache_control", "prompt_cache_breakpoint")}
    if isinstance(o, list):
        return [strip(v) for v in o]
    return o
J = lambda o: json.dumps(strip(o), sort_keys=True)

def parse(c):
    """-> blocks [(text, kind)], markers [(index, ttl)], eligible message ends"""
    p, r = c["provider"], c["request"]
    B, marks, ends = [], [], []
    def add(o, kind="x", cc=None):
        B.append((J(o), kind))
        if cc:
            marks.append((len(B) - 1, cc.get("ttl", "5m")))
    if p == "anthropic":
        for t in r.get("tools", []):
            add(t, cc=t.get("cache_control"))
        sysv = r.get("system", [])
        for b in ([{"type": "text", "text": sysv}] if isinstance(sysv, str) else sysv):
            add(b, cc=b.get("cache_control"))
        extra = J([r.get("thinking"), r.get("tool_choice"), r.get("output_config")])
        for m in r["messages"]:
            cont = m["content"]
            for b in ([{"type": "text", "text": cont}] if isinstance(cont, str) else cont):
                add([m["role"], b, extra], b["type"], b.get("cache_control"))
        if r.get("cache_control") and (not marks or marks[-1][0] != len(B) - 1):
            marks.append((len(B) - 1, r["cache_control"].get("ttl", "5m")))
    elif p == "bedrock":
        def walk(items, role):
            for b in items:
                if "cachePoint" in b:
                    marks.append((len(B) - 1, b["cachePoint"].get("ttl", "5m")))
                else:
                    add([role, b], "tool_use" if "toolUse" in b else "tool_result" if "toolResult" in b else "x")
        walk(r.get("toolConfig", {}).get("tools", []), "tool")
        walk(r.get("system", []), "system")
        for m in r["messages"]:
            walk(m["content"], m["role"])
    elif p == "openai":
        for t in r.get("tools", []):
            add(t)
        add([r.get("response_format"), r.get("reasoning"), r.get("text", {})])
        msgs = r.get("messages") or r["input"]
        initial = True
        for k, m in enumerate(msgs):
            cont = m.get("content")
            if isinstance(cont, list):
                for b in cont:
                    add([m.get("role"), b])
                    if "prompt_cache_breakpoint" in b:
                        marks.append((len(B) - 1, "exp"))
            else:
                add(m)
            role = m.get("role")
            dev = role in ("developer", "system")
            nxt = msgs[k + 1] if k + 1 < len(msgs) else {}
            tool_end = (role == "tool" and nxt.get("role") != "tool") or (m.get("type") == "function_call_output" and nxt.get("type") != "function_call_output")
            if role == "user" or tool_end or (initial and dev and nxt.get("role") not in ("developer", "system")):
                ends.append(len(B) - 1)
            initial = initial and dev
        if r.get("prompt_cache_options", {}).get("mode") != "explicit" and ends:
            marks.append((ends[-1], "imp"))
    else:
        for t in r.get("tools", []):
            add(t)
        add(r.get("systemInstruction", {}))
        for m in r["contents"]:
            for b in m["parts"]:
                add([m["role"], b])
        marks.append((len(B) - 1, "imp"))
    return B, marks, ends

def tok(B, n):
    return int(sum(len(b[0]) for b in B[:n]) / 3.85)

def key(c, B, i):
    return (c["model"], hash(tuple(b[0] for b in B[:i + 1])))

def positions(B, i, grouped):
    out, n = [], 0
    while i >= 0 and n < 20:
        out.append(i)
        kind = B[i][1]
        i -= 1
        if grouped and kind in ("tool_use", "tool_result"):
            while i >= 0 and B[i][1] == kind:
                out.append(i); i -= 1
        n += 1
    return out

idx = {e["id"]: e for e in json.load(open(os.path.join(D, "index.json")))}
problems = []
for sid, e in sorted(idx.items()):
    calls = [json.loads(l) for l in open(os.path.join(D, "sessions", sid + ".jsonl"))]
    cache, row, last_ready = {}, [], 0
    assert 3 <= len(calls) <= 40
    for c in calls:
        assert c["at"] >= last_ready, sid
        last_ready = c["ready"]
        p = c["provider"]
        B, marks, ends = parse(c)
        mn = {"anthropic": 512, "bedrock": 1024, "openai": 1024, "gemini": 4096}[p]
        best = 0
        def alive(k):
            return k in cache and c["at"] <= cache[k][0]
        if p in ("anthropic", "bedrock"):
            ttls = [t for _, t in marks]
            assert len(marks) <= 4, (sid, marks)
            assert ttls == sorted(ttls, key=lambda t: t != "1h"), (sid, ttls)
            for i, t in marks:
                for j in positions(B, i, p == "anthropic"):
                    if alive(key(c, B, j)):
                        best = max(best, j + 1); break
            writes = [(i, 3600 if t == "1h" else 300) for i, t in marks if tok(B, i + 1) >= mn]
            if marks and tok(B, len(B)) >= 3000 and tok(B, marks[-1][0] + 1) < mn:
                problems.append((sid, "marked prefix under minimum"))
            if not marks and tok(B, len(B)) >= mn:
                problems.append((sid, "no marker on cacheable prompt %d" % tok(B, len(B))))
        else:
            if p == "openai":
                looks = [i for i, _ in marks]
                if c["request"].get("prompt_cache_options", {}).get("mode") != "explicit":
                    looks += ends[-21:]
                writes = [(i, 1800) for i, _ in marks if tok(B, i + 1) >= mn]
            else:
                looks = range(len(B))
                writes = [(i, 600) for i in range(len(B)) if tok(B, i + 1) >= mn]
            for j in looks:
                if alive(key(c, B, j)):
                    best = max(best, j + 1)
        if best:
            k = key(c, B, best - 1)
            cache[k] = (max(cache[k][0], c["ready"] + cache[k][1]), cache[k][1])
        for i, ttl in writes:
            k = key(c, B, i)
            if not (k in cache and cache[k][0] >= c["ready"] + ttl):
                cache[k] = (c["ready"] + ttl, ttl)
        row.append((round(100 * tok(B, best) / max(1, tok(B, len(B)))), tok(B, best), tok(B, len(B))))
    hits = sum(1 for r in row[1:] if r[1])
    frac = hits / (len(row) - 1)
    got = "none" if hits == 0 else "most" if frac >= 0.6 else "some"
    if got != e["expected_hits"]:
        problems.append((sid, "expected %s got %s" % (e["expected_hits"], got)))
    print(sid, calls[0]["provider"], len(row), "max_tok=%d" % max(r[2] for r in row), " ".join(str(r[0]) for r in row))
print("count", collections.Counter(json.loads(open(os.path.join(D, "sessions", s + ".jsonl")).readline())["provider"] for s in idx), len(idx))
print("problems", sorted(set(problems)))
