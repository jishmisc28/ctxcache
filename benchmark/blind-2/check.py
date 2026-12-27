#!/usr/bin/env python3
import collections, json, os
HERE = os.path.dirname(os.path.abspath(__file__))
idx = json.load(open(os.path.join(HERE, "index.json")))
errs = []
def chk(c, m):
    if not c: errs.append(m)
ids = [e["id"] for e in idx]
want = [f"{p}{i:02d}" for p in "hd" for i in range(1, 31)]
chk(ids == want, "index ids")
chk(sorted(os.listdir(os.path.join(HERE, "sessions"))) == sorted(i + ".jsonl" for i in want), "session files")
models = {"anthropic": {"claude-sonnet-5-6", "claude-opus-5-6", "claude-haiku-5-5"}, "openai": {"gpt-5.6-sol", "gpt-5.4"}}
def markers(o, key):
    if isinstance(o, dict): return (key in o) + sum(markers(v, key) for v in o.values())
    if isinstance(o, list): return sum(markers(v, key) for v in o)
    return 0
short = []
for e in idx:
    sid = e["id"]
    lines = [json.loads(l) for l in open(os.path.join(HERE, "sessions", sid + ".jsonl"))]
    chk(4 <= len(lines) <= 40 and len(lines) == e["calls"], f"{sid} call count {len(lines)}")
    chk(e["healthy"] == (sid[0] == "h"), sid + " healthy flag")
    chk(e["healthy"] == (e["class"] is None) == (e["first_bad_call"] is None), sid + " class/first_bad")
    if not e["healthy"]: chk(1 <= e["first_bad_call"] <= len(lines), sid + " first_bad range")
    prev = -1
    for n, l in enumerate(lines):
        r = l["request"]; p = l["provider"]
        chk(set(l) == {"provider", "at", "request"} and p == e["provider"], f"{sid}:{n} keys")
        chk(r["model"] in models[p], f"{sid}:{n} model")
        chk(l["at"] >= prev, f"{sid}:{n} time order")
        # equal times only for deliberately simultaneous requests
        chk(l["at"] > prev or e["class"] == "parallel-cold-start", f"{sid}:{n} time not increasing")
        prev = l["at"]
        sys_tools = len(json.dumps(r.get("system", r.get("instructions", "")))) + len(json.dumps(r.get("tools", [])))
        for m in r.get("messages", r.get("input", [])):
            if m.get("role") in ("developer", "system"): sys_tools += len(json.dumps(m))
        if sys_tools < 24000 and n == 0: short.append(sid)
        if p == "anthropic":
            chk("max_tokens" in r, f"{sid}:{n} max_tokens")
            chk(markers(r, "cache_control") <= 4, f"{sid}:{n} >4 cache_control")
            pending, seen = set(), set()
            for m in r["messages"]:
                c = m["content"] if isinstance(m["content"], list) else []
                if pending:
                    got = {b["tool_use_id"] for b in c if b["type"] == "tool_result"}
                    chk(m["role"] == "user" and got == pending, f"{sid}:{n} tool_result mismatch"); pending = set()
                else:
                    chk(not any(b["type"] == "tool_result" for b in c), f"{sid}:{n} orphan tool_result")
                for b in c:
                    if b["type"] == "tool_use":
                        chk(m["role"] == "assistant" and b["id"] not in seen, f"{sid}:{n} tool_use"); pending.add(b["id"]); seen.add(b["id"])
            chk(not pending, f"{sid}:{n} unanswered tool_use")
            chk(r["messages"][-1]["role"] in ("user", "system"), f"{sid}:{n} last role")
        else:
            chk(markers(r, "prompt_cache_breakpoint") <= 4 or r["model"] != "gpt-5.6-sol" or markers(r, "prompt_cache_breakpoint") <= 50, f"{sid}:{n} breakpoints")
            calls, outs = [], []
            for m in r.get("messages", r.get("input", [])):
                calls += [c["id"] for c in m.get("tool_calls") or []]
                if m.get("role") == "tool": outs.append(m["tool_call_id"])
                if m.get("type") == "function_call": calls.append(m["call_id"])
                if m.get("type") == "function_call_output": outs.append(m["call_id"])
            chk(sorted(calls) == sorted(outs), f"{sid}:{n} openai tool pairing")
h = sum(e["healthy"] for e in idx)
chk(h == 30 and len(idx) - h == 30, "30/30")
print("providers:", dict(collections.Counter((e["healthy"], e["provider"]) for e in idx)))
print("models:", dict(collections.Counter(e["model"] for e in idx)))
print("defect classes:", len({e["class"] for e in idx if e["class"]}))
print("first-call system+tools under 24k chars:", short)
print("ERRORS:", len(errs)); print("\n".join(errs[:30]))
