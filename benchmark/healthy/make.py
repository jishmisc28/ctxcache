#!/usr/bin/env python3
"""Deterministic generator of 48 healthy prompt-cache sessions (stdlib only)."""
import base64
import copy
import json
import os
import random
import struct
import zlib

OUT = os.path.dirname(os.path.abspath(__file__))
SONNET, OPUS, HAIKU = "claude-sonnet-5-6", "claude-opus-5-6", "claude-haiku-5-5"
GPT, GEM, BED = "gpt-5.6-sol", "gemini-3.5-flash", "anthropic.claude-sonnet-5-6"
INDEX = []

# ---------------------------------------------------------------- text
DOMAINS = {
 "support": ("order shipment refund courier warehouse parcel voucher subscription invoice return label depot".split(),
             "confirm escalate log verify reissue cancel track quote".split()),
 "hr": ("leave payslip onboarding roster benefit policy manager probation allowance timesheet holiday transfer".split(),
        "approve record review remind forward check summarise update".split()),
 "code": ("module branch pipeline fixture endpoint migration handler queue schema worker config test".split(),
          "refactor lint inspect rerun document patch profile rename".split()),
 "legal": ("clause tenant landlord indemnity notice schedule deposit covenant assignment renewal arbitration premises".split(),
           "cite compare flag restate define limit waive extend".split()),
 "farm": ("paddock irrigation harvest silo seedlot drainage compost orchard trellis sprayer rainfall yield".split(),
          "measure schedule rotate inspect record prune sample calibrate".split()),
 "museum": ("exhibit loan crate gallery curator accession humidity plinth catalogue docent conservation vitrine".split(),
            "catalogue mount inspect pack insure label rotate photograph".split()),
 "travel": ("itinerary layover voucher hostel ferry permit luggage booking timetable transfer excursion deposit".split(),
            "rebook confirm compare reserve refund suggest check hold".split()),
 "lab": ("sample assay reagent centrifuge notebook aliquot freezer protocol control batch pipette incubator".split(),
         "weigh label incubate verify record discard calibrate repeat".split()),
}

def prose(seed, domain, tokens):
    r = random.Random("%s|%s" % (seed, domain))
    nouns, verbs = DOMAINS[domain]
    shapes = ["Always {v} the {a} before the {b} is closed.",
              "If a {a} conflicts with a {b}, {v} both and say which one applies.",
              "The {a} team will {v} any {b} older than {n} days.",
              "Never {v} a {a} without first noting the related {b}.",
              "For {a} questions, mention the {b} reference {n} and {v} it.",
              "A {a} marked {n} takes priority over an unmarked {b}."]
    out, size, section = [], 0, 1
    while size < tokens * 3.85:
        if len(out) % 9 == 0:
            out.append("\n## Section %d: %s handling\n" % (section, r.choice(nouns)))
            section += 1
        s = r.choice(shapes).format(a=r.choice(nouns), b=r.choice(nouns), v=r.choice(verbs), n=r.randint(2, 97))
        out.append(s)
        size += len(s) + 1
    return " ".join(out)

def q(seed, domain, i):
    r = random.Random("q|%s|%d" % (seed, i))
    nouns, verbs = DOMAINS[domain]
    return r.choice(["How do I {v} the {a} for reference {n}?", "Can you {v} {a} {n}? The {b} looks wrong.",
                     "What does the guidance say about a {a} and a {b}? (case {n})",
                     "Please {v} the {b} linked to {a} {n}."]).format(
        v=r.choice(verbs), a=r.choice(nouns), b=r.choice(nouns), n=r.randint(100, 999))

def ans(seed, domain, i, tokens=90):
    return "Answer %d. " % i + prose("a|%s|%d" % (seed, i), domain, tokens).replace("\n## ", " ").replace("\n", " ")

def png(seed, w=32, h=32):
    r = random.Random("png|%s" % seed)
    raw = b"".join(b"\x00" + bytes(r.randrange(256) for _ in range(w * 3)) for _ in range(h))
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    return base64.b64encode(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                            + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b"")).decode()

def tool_specs(seed, domain, n=5):
    r = random.Random("t|%s" % seed)
    nouns, verbs = DOMAINS[domain]
    out, seen = [], set()
    while len(out) < n:
        v, a = r.choice(verbs), r.choice(nouns)
        name = "%s_%s" % (v, a)
        if name in seen:
            continue
        seen.add(name)
        out.append((name, "%s the %s record. %s" % (v.title(), a, prose(name, domain, 70).replace("\n", " ")),
                    {"type": "object", "properties": {"id": {"type": "string", "description": "Record identifier"},
                     "note": {"type": "string", "description": "Optional free-text note"}}, "required": ["id"]}))
    return out

def a_tools(specs):
    return [{"name": n, "description": d, "input_schema": s} for n, d, s in specs]

# ---------------------------------------------------------------- session
class S:
    def __init__(self, sid, provider, description, trick, why, hits, start=1000.0):
        self.sid, self.provider, self.t, self.calls = sid, provider, start, []
        INDEX.append({"id": sid, "description": description, "trick": trick, "why_healthy": why, "expected_hits": hits})

    def call(self, model, request, gap=25.0, took=3.0):
        if self.calls:
            self.t = self.calls[-1]["ready"] + gap
        self.calls.append({"provider": self.provider, "model": model, "at": round(self.t, 1),
                           "ready": round(self.t + took, 1), "request": copy.deepcopy(request)})

    def save(self):
        with open(os.path.join(OUT, "sessions", self.sid + ".jsonl"), "w") as f:
            for c in self.calls:
                f.write(json.dumps(c, separators=(",", ":")) + "\n")

EPH = {"type": "ephemeral"}
H1 = {"type": "ephemeral", "ttl": "1h"}

def T(text, cc=None):
    b = {"type": "text", "text": text}
    if cc:
        b["cache_control"] = dict(cc)
    return b

def U(*blocks):
    return {"role": "user", "content": [T(b) if isinstance(b, str) else b for b in blocks]}

def A(*blocks):
    return {"role": "assistant", "content": [T(b) if isinstance(b, str) else b for b in blocks]}

def tail(messages, cc=EPH):
    m = copy.deepcopy(messages)
    m[-1]["content"][-1]["cache_control"] = dict(cc)
    return m

def base(model, system=None, tools=None, messages=None, max_tokens=1024, **kw):
    r = {"model": model, "max_tokens": max_tokens}
    if tools:
        r["tools"] = tools
    if system is not None:
        r["system"] = system
    r.update(kw)
    r["messages"] = messages
    return r

def tu(i, name, ident):
    return {"type": "tool_use", "id": "toolu_%s" % i, "name": name, "input": {"id": ident}}

def tr(i, text, as_list):
    return {"type": "tool_result", "tool_use_id": "toolu_%s" % i, "content": [T(text)] if as_list else text}

def chat_auto(s, sid, model, domain, system, n, tools=None, mk=None, gap=None, **kw):
    """append-only chat with top-level automatic caching"""
    h = []
    for i in range(n):
        h.append(U(mk(i) if mk else q(sid, domain, i)))
        extra = {k: (v(i) if callable(v) else v) for k, v in kw.items()}
        s.call(model, base(model, [T(system)], tools, h, cache_control=EPH, **extra),
               gap=(gap(i) if gap else 30.0))
        h.append(A(ans(sid, domain, i)))

# ---------------------------------------------------------------- Anthropic
def anthropic():
    sid = "a01"
    s = S(sid, "anthropic", "Parcel support chat; every user turn starts with the current time, which stays in history.",
          "Sees a timestamp that differs on every request.", "The clock is only in newly appended messages; earlier bytes never change.", "most")
    sys = prose(sid, "support", 3600)
    chat_auto(s, sid, SONNET, "support", sys, 8, mk=lambda i: "[now 2026-03-04T10:%02d:%02dZ] %s" % (i * 3, i * 7, q(sid, "support", i)))
    s.save()

    sid = "a02"
    s = S(sid, "anthropic", "Field-operations assistant; a live clock block follows the cache marker and is not kept in history.",
          "Sees a volatile block that disappears from the history on the next call.",
          "The marker sits on the block before the clock, so every written prefix is free of volatile text and is reread exactly.", "most")
    sys, h = prose(sid, "farm", 3500), []
    for i in range(9):
        h.append(U(q(sid, "farm", i)))
        m = tail(h)
        m[-1]["content"].append(T("Current sensor time: 06:%02d:%02d" % (i * 5, (i * 13) % 60)))
        s.call(OPUS, base(OPUS, [T(sys, EPH)], None, m), gap=40)
        h.append(A(ans(sid, "farm", i)))
    s.save()

    sid = "a03"
    s = S(sid, "anthropic", "HR helpdesk with today's date at the top of the system prompt.", "Sees a date in the system prompt.",
          "The date is identical on every call in the session.", "most")
    sys, h = "Today is Wednesday 4 March 2026.\n" + prose(sid, "hr", 4000), []
    for i in range(7):
        h.append(U(q(sid, "hr", i)))
        s.call(SONNET, base(SONNET, [T(sys, EPH)], None, tail(h)), gap=60)
        h.append(A(ans(sid, "hr", i)))
    s.save()

    sid = "a04"
    s = S(sid, "anthropic", "Travel assistant sending a fresh metadata.user_id value on every request.",
          "Treats changing metadata as a prefix change.", "metadata is not part of tools, system or messages.", "most")
    chat_auto(s, sid, HAIKU, "travel", prose(sid, "travel", 3800), 7,
              metadata=lambda i: {"user_id": "req-%08x" % (0x9e3779b1 * (i + 3) % (1 << 32))})
    s.save()

    sid = "a05"
    s = S(sid, "anthropic", "Coding agent with six tools; some tool results are strings and others block lists.",
          "Thinks mixed string/list tool_result content means history was rewritten.",
          "Each result keeps the form it was first sent in; tools keep one order.", "most")
    specs = tool_specs(sid, "code", 6)
    sys, h = prose(sid, "code", 2600), [U("Fix the failing nightly job. " + q(sid, "code", 0))]
    for i in range(10):
        s.call(SONNET, base(SONNET, [T(sys, EPH)], a_tools(specs), tail(h)), gap=1.5)
        h.append(A("Checking step %d." % i, tu("05_%d" % i, specs[i % 6][0], "J-%d" % (400 + i))))
        h.append(U(tr("05_%d" % i, prose("%s-%d" % (sid, i), "code", 260), i % 3 == 0)))
    s.save()

    sid = "a06"
    s = S(sid, "anthropic", "Lab agent that issues up to 24 parallel tool calls in one turn.",
          "Counts 48 new blocks and claims the 20-block lookback window is exceeded.",
          "On the Claude API a run of tool_use blocks and a run of tool_result blocks each count as one lookback position.", "most")
    specs = tool_specs(sid, "lab", 4)
    sys, h, k = prose(sid, "lab", 3000), [U("Audit the freezer inventory.")], 0
    for i, width in enumerate([3, 12, 24, 8, 16, 2]):
        s.call(OPUS, base(OPUS, [T(sys, EPH)], a_tools(specs), tail(h), max_tokens=4096), gap=2)
        ids = ["06_%d" % (k + j) for j in range(width)]
        k += width
        h.append(A(*[tu(x, specs[j % 4][0], "S-%s" % x) for j, x in enumerate(ids)]))
        h.append(U(*[tr(x, "Sample S-%s: volume %d uL, status ok, shelf %d." % (x, 40 + j * 3, j % 5), False) for j, x in enumerate(ids)]))
    s.save()

    sid = "a07"
    s = S(sid, "anthropic", "One help-centre bot; five visitors take turns, each with a separate conversation.",
          "Sees the messages array jump between unrelated histories.",
          "All share the marked system prompt, and each history is append-only with its own automatic breakpoint.", "most")
    sys, hs = prose(sid, "museum", 4200), {}
    for i, u in enumerate([0, 1, 2, 0, 3, 1, 4, 2, 0, 3, 4, 1, 2]):
        h = hs.setdefault(u, [])
        h.append(U(q("%s-u%d" % (sid, u), "museum", len(h))))
        s.call(SONNET, base(SONNET, [T(sys, EPH)], None, h, cache_control=EPH), gap=11)
        h.append(A(ans("%s-u%d" % (sid, u), "museum", i)))
    s.save()

    sid = "a08"
    s = S(sid, "anthropic", "One process running triage, billing and release-note agents in rotation.",
          "Compares consecutive calls and sees tools and system change every time.",
          "Each agent has its own stable prefix that stays warm in the 5-minute window.", "most")
    ag = {"triage": (HAIKU, "support", prose(sid + "t", "support", 3300), tool_specs(sid + "t", "support", 3)),
          "billing": (SONNET, "travel", prose(sid + "b", "travel", 3600), tool_specs(sid + "b", "travel", 4)),
          "notes": (OPUS, "code", prose(sid + "n", "code", 3100), None)}
    hs = {k: [] for k in ag}
    for i in range(15):
        name = ["triage", "billing", "notes"][i % 3]
        model, dom, sys, specs = ag[name]
        h = hs[name]
        h.append(U(q(sid + name, dom, i)))
        s.call(model, base(model, [T(sys, EPH)], a_tools(specs) if specs else None, tail(h)), gap=14)
        h.append(A(ans(sid + name, dom, i)))
    s.save()

    sid = "a09"
    s = S(sid, "anthropic", "Opus orchestrator delegating to Haiku sub-agents that each start a fresh conversation.",
          "Sees new short conversations and model changes between calls.",
          "Sub-agents share a marked system prompt and tools; the orchestrator history is append-only.", "most")
    osys, wsys = prose(sid + "o", "lab", 3300), prose(sid + "w", "lab", 3400)
    specs = tool_specs(sid, "lab", 3)
    dtool = [("delegate_task", "Hand a narrow task to a worker.", {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"]})]
    h = [U("Compile the weekly assay quality report.")]
    for i in range(5):
        s.call(OPUS, base(OPUS, [T(osys, EPH)], a_tools(dtool), tail(h)), gap=3)
        h.append(A(tu("09_%d" % i, "delegate_task", "task-%d" % i)))
        w = [U("Task %d: %s" % (i, q(sid + "w", "lab", i)))]
        s.call(HAIKU, base(HAIKU, [T(wsys, EPH)], a_tools(specs), tail(w), max_tokens=800), gap=1)
        w += [A(tu("09w%d" % i, specs[0][0], "B-%d" % i)), U(tr("09w%d" % i, prose("r%d" % i, "lab", 200), True))]
        s.call(HAIKU, base(HAIKU, [T(wsys, EPH)], a_tools(specs), tail(w), max_tokens=800), gap=1)
        h.append(U(tr("09_%d" % i, ans(sid, "lab", i, 150), False)))
    s.save()

    sid = "a10"
    s = S(sid, "anthropic", "Writing chat with regenerate, edit-and-resend and branch switching.",
          "Sees the history shrink or diverge and calls it a mutation.",
          "Retries and branches reuse the unchanged earlier prefix, which lookback finds; divergence is the user's action.", "most")
    sys = prose(sid, "museum", 3700)
    def go(h, gap=25):
        s.call(SONNET, base(SONNET, [T(sys, EPH)], None, h, cache_control=EPH), gap=gap)
    h = []
    for i in range(3):
        h.append(U(q(sid, "museum", i)))
        go(h)
        h.append(A(ans(sid, "museum", i)))
    go(h[:-1])                                   # regenerate last answer
    h[-1] = A(ans(sid, "museum", 20))
    h.append(U(q(sid, "museum", 3))); go(h)
    h.append(A(ans(sid, "museum", 3)))
    branch = h[:4] + [U("Actually, rewrite that for children aged eight.")]
    go(branch)
    branch += [A(ans(sid, "museum", 30)), U("Shorter, please.")]; go(branch)
    h.append(U("Back to the adult version: add an opening line.")); go(h)
    go(h, gap=8)                                 # plain retry
    s.save()

    sid = "a11"
    s = S(sid, "anthropic", "Chat where max_tokens and stop_sequences change from call to call.",
          "Treats any changed request parameter as cache breaking.", "Output limits and stop sequences are not part of the cached prefix.", "most")
    chat_auto(s, sid, SONNET, "farm", prose(sid, "farm", 3900), 8,
              max_tokens=lambda i: [256, 2048, 512, 8192, 1024, 300, 4096, 128][i],
              stop_sequences=lambda i: ["END"] if i % 2 else ["\n\n###"])
    s.save()

    sid = "a12"
    s = S(sid, "anthropic", "Condition survey: two base64 photos in the first message, then follow-up questions.",
          "Thinks large base64 blobs vary or that images break caching.",
          "The same images are replayed byte for byte from the first turn; images are never added or removed later.", "most")
    sys, h = prose(sid, "museum", 3300), []
    img = lambda k: {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": png(sid + str(k))}}
    h.append(U(img(1), img(2), "Describe the damage visible on these two crates."))
    for i in range(6):
        s.call(OPUS, base(OPUS, [T(sys, EPH)], None, tail(h)), gap=50)
        h += [A(ans(sid, "museum", i)), U(q(sid, "museum", i))]
    s.save()

    sid = "a13"
    s = S(sid, "anthropic", "Lease review over a plain-text document block with citations on.",
          "Sees a huge user block and citations and expects rewrites.",
          "Document and citation setting are constant; marker on the document plus automatic breakpoint for the dialogue.", "most")
    doc = {"type": "document", "source": {"type": "text", "media_type": "text/plain", "data": prose(sid, "legal", 9000)},
           "title": "Lease draft B", "citations": {"enabled": True}, "cache_control": EPH}
    h = [U(doc, "Summarise the tenant's duties.")]
    for i in range(6):
        s.call(SONNET, base(SONNET, [T("You review leases and cite the text.")], None, h, cache_control=EPH), gap=75)
        h += [A(ans(sid, "legal", i)), U(q(sid, "legal", i))]
    s.save()

    sid = "a14"
    s = S(sid, "anthropic", "Opus tool loop with adaptive thinking; thinking blocks are passed back unchanged, then a new user turn.",
          "Expects thinking blocks to be stripped and the cache lost when a new user message arrives.",
          "Claude Opus 5.6 preserves earlier thinking blocks; the thinking setting never changes.", "most")
    specs = tool_specs(sid, "code", 4)
    sys, h, n = prose(sid, "code", 3200), [U(q(sid, "code", 0))], 0
    for turn in range(3):
        for step in range(3):
            s.call(OPUS, base(OPUS, [T(sys, EPH)], a_tools(specs), tail(h), max_tokens=16000, thinking={"type": "adaptive"}), gap=2)
            sig = base64.b64encode(random.Random("sig%d" % n).getrandbits(1200).to_bytes(150, "big")).decode()
            think = {"type": "thinking", "thinking": ans(sid + "th", "code", n, 120), "signature": sig}
            if step < 2:
                h.append(A(think, tu("14_%d" % n, specs[n % 4][0], "P-%d" % n)))
                h.append(U(tr("14_%d" % n, prose("o%d" % n, "code", 220), False)))
            else:
                h.append(A(think, ans(sid, "code", n)))
                h.append(U(q(sid, "code", turn + 1)))
            n += 1
    s.save()

    sid = "a15"
    s = S(sid, "anthropic", "JSON-schema ticket classifier: independent one-turn calls sharing a marked system prompt.",
          "Sees every messages array completely different and no history growth.",
          "The marker is on the system prompt, and the output schema is constant; only the unmarked ticket varies.", "most")
    sys = prose(sid, "support", 3500)
    fmt = {"format": {"type": "json_schema", "schema": {"type": "object", "properties": {"queue": {"type": "string"}, "urgent": {"type": "boolean"}},
                      "required": ["queue", "urgent"], "additionalProperties": False}}}
    for i in range(20):
        s.call(HAIKU, base(HAIKU, [T(sys, EPH)], None, [U("Ticket %d: %s" % (7000 + i, q(sid, "support", i)))], max_tokens=200, output_config=fmt), gap=4, took=1.2)
    s.save()

    sid = "a16"
    s = S(sid, "anthropic", "Four-breakpoint layout: tools, system, project brief, newest message.",
          "Miscounts markers or thinks the moving fourth marker invalidates earlier ones.",
          "Exactly four markers; cache_control position changes do not change content and lookback finds the earlier write.", "most")
    specs = tool_specs(sid, "travel", 5)
    tools = a_tools(specs)
    tools[-1]["cache_control"] = EPH
    sys = prose(sid, "travel", 2000)
    h = [U(T(prose(sid + "brief", "travel", 2500), EPH), "Plan day one.")]
    for i in range(8):
        m = copy.deepcopy(h)
        if i:
            m[-1]["content"][-1]["cache_control"] = EPH
        s.call(SONNET, base(SONNET, [T(sys, EPH)], tools, m), gap=45)
        h += [A(ans(sid, "travel", i)), U(q(sid, "travel", i))]
    s.save()

    sid = "a17"
    s = S(sid, "anthropic", "Analyst who pauses 6 to 20 minutes between some questions; 1h markers on tools and system, 5m on history.",
          "Flags the history misses after pauses, or the mixed TTLs.",
          "1h entries precede 5m entries (legal order); the 1h prefix survives the pauses and only the short-lived history is rewritten.", "most")
    specs = tool_specs(sid, "farm", 4)
    tools = a_tools(specs)
    tools[-1]["cache_control"] = H1
    sys, h = prose(sid, "farm", 4500), []
    gaps = [0, 30, 45, 420, 20, 60, 1200, 35, 25]
    for i, g in enumerate(gaps):
        h.append(U(q(sid, "farm", i)))
        s.call(SONNET, base(SONNET, [T(sys, H1)], tools, h, cache_control=EPH), gap=g)
        h.append(A(ans(sid, "farm", i)))
    s.save()

    sid = "a18"
    s = S(sid, "anthropic", "Long coding chat relying only on top-level automatic cache_control.",
          "Sees no block-level markers and reports that caching is not enabled.",
          "Top-level automatic caching marks the last block and moves forward each turn.", "most")
    chat_auto(s, sid, OPUS, "code", prose(sid, "code", 3400), 18)
    s.save()

    sid = "a19"
    s = S(sid, "anthropic", "User upgrades the model from Sonnet to Opus halfway through a conversation.",
          "Reports the single full miss at the switch as a fault.", "Caches are per model; one rewrite on a deliberate switch is expected and later calls hit.", "most")
    sys, h = prose(sid, "legal", 3800), []
    for i in range(9):
        model = SONNET if i < 4 else OPUS
        h.append(U(q(sid, "legal", i)))
        s.call(model, base(model, [T(sys, EPH)], None, h, cache_control=EPH), gap=40)
        h.append(A(ans(sid, "legal", i)))
    s.save()

    sid = "a20"
    s = S(sid, "anthropic", "Agent harness that appends system-role reminders as new messages during the run.",
          "Takes reminders for an edited system prompt.",
          "Mid-conversation system messages are appended after the cached history and stay in place afterwards.", "most")
    specs = tool_specs(sid, "hr", 4)
    sys, h = prose(sid, "hr", 3300), [U("Prepare the onboarding pack for the new starter in team 7.")]
    for i in range(9):
        s.call(OPUS, base(OPUS, [T(sys, EPH)], a_tools(specs), h, cache_control=EPH), gap=2)
        h.append(A(tu("20_%d" % i, specs[i % 4][0], "E-%d" % i)))
        h.append(U(tr("20_%d" % i, prose("x%d" % i, "hr", 180), i % 2 == 0)))
        if i % 3 == 1:
            h.append({"role": "system", "content": [T("Reminder %d: the time is now 14:%02d. Keep the checklist current." % (i, i * 4))]})
    s.save()

    sid = "a21"
    s = S(sid, "anthropic", "Batch of different questions over one long contract.",
          "Sees the final message differ on every call and calls the prefix unstable.",
          "The breakpoint is on the document block; each question comes after it.", "most")
    doc = prose(sid, "legal", 12000)
    for i in range(16):
        s.call(SONNET, base(SONNET, [T("Answer only from the contract.")], None, [U(T(doc, EPH), "Q%d: %s" % (i, q(sid, "legal", i)))], max_tokens=600), gap=6)
    s.save()

    sid = "a22"
    s = S(sid, "anthropic", "Tiny unit-conversion bot with a prompt below the 512-token minimum.",
          "Reports zero cache reads and missing cache_control.", "Prompts below the model minimum cannot be cached.", "none")
    for i in range(10):
        s.call(HAIKU, base(HAIKU, "Convert units. Reply with the number and unit only.", None,
                           [{"role": "user", "content": "Convert %d miles to km." % (3 + i * 7)}], max_tokens=40), gap=20, took=0.8)
    s.save()

    sid = "a23"
    s = S(sid, "anthropic", "Two conversations; the second, newer one has an extra tool from its first call.",
          "Sees the tool list differ between calls and reports tool churn.",
          "Within each conversation the tool list never changes; a different list in a new conversation just starts its own cache.", "most")
    specs = tool_specs(sid, "museum", 5)
    sys, hs = prose(sid, "museum", 3200), {0: [], 1: []}
    for i, c in enumerate([0, 0, 0, 1, 1, 0, 1, 0, 1, 1]):
        h = hs[c]
        h.append(U(q("%s-%d" % (sid, c), "museum", i)))
        s.call(SONNET, base(SONNET, [T(sys, EPH)], a_tools(specs[:4 + c]), h, cache_control=EPH), gap=20)
        h.append(A(ans("%s-%d" % (sid, c), "museum", i)))
    s.save()

    sid = "a24"
    s = S(sid, "anthropic", "Trip planning chat resumed after a three-hour break.",
          "Reports the full miss after the break as a fault.", "Entries expire after 5 minutes of no use (1h at most); one long gap is normal.", "most")
    chat_auto(s, sid, SONNET, "travel", prose(sid, "travel", 3600), 9, gap=lambda i: 10800 if i == 4 else 35)
    s.save()

    sid = "a25"
    s = S(sid, "anthropic", "Long support session that replaces old turns with a summary once.",
          "Sees history rewritten and reports mutation.",
          "Compaction is deliberate; the marked system prompt still hits and the new history is cached and reused.", "most")
    sys, h = prose(sid, "support", 3000), []
    for i in range(12):
        h.append(U(q(sid, "support", i) + " " + prose("u%d" % i, "support", 250)))
        if i == 7:
            h = [U("Summary of the conversation so far: " + prose(sid + "sum", "support", 400)), A("Understood, continuing from the summary."), h[-1]]
        s.call(SONNET, base(SONNET, [T(sys, EPH)], None, tail(h)), gap=40)
        h.append(A(ans(sid, "support", i, 200)))
    s.save()

    sid = "a26"
    s = S(sid, "anthropic", "Chat app that also sends one-off Haiku helper prompts (title, sentiment) between turns.",
          "Sees unrelated small uncached calls between cached ones.",
          "Helpers are below the minimum and one-off; they do not disturb the main conversation's cache.", "most")
    sys, h = prose(sid, "lab", 3700), []
    for i in range(7):
        h.append(U(q(sid, "lab", i)))
        s.call(SONNET, base(SONNET, [T(sys, EPH)], None, h, cache_control=EPH), gap=30)
        h.append(A(ans(sid, "lab", i)))
        if i in (0, 3, 5):
            s.call(HAIKU, base(HAIKU, "Write a four-word title.", None, [U(q(sid, "lab", i))], max_tokens=30), gap=1, took=0.7)
    s.save()

# ---------------------------------------------------------------- OpenAI
def o_tools(specs):
    return [{"type": "function", "function": {"name": n, "description": d, "parameters": p}} for n, d, p in specs]

def r_tools(specs):
    return [{"type": "function", "name": n, "description": d, "parameters": p} for n, d, p in specs]

def M(role, content):
    return {"role": role, "content": content}

def SB(text):
    """system message ending in an explicit breakpoint (implicit mode stays on)"""
    return M("system", [{"type": "text", "text": text, "prompt_cache_breakpoint": {"mode": "explicit"}}])

def openai():
    sid = "o01"
    s = S(sid, "openai", "Chat Completions support agent with tools; metadata request_id per call, tool content as string or parts.",
          "Treats metadata IDs or mixed tool content forms as prefix changes.",
          "metadata is outside the prompt; each message is replayed as first sent.", "most")
    specs = tool_specs(sid, "support", 5)
    msgs = [M("system", prose(sid, "support", 3000)), M("user", q(sid, "support", 0))]
    for i in range(9):
        s.call(GPT, {"model": GPT, "messages": msgs, "tools": o_tools(specs), "store": True, "metadata": {"request_id": "rq_%05d" % (911 * (i + 1))}}, gap=3)
        cid = "call_01_%d" % i
        msgs.append({"role": "assistant", "content": None, "tool_calls": [{"id": cid, "type": "function", "function": {"name": specs[i % 5][0], "arguments": json.dumps({"id": "O-%d" % i})}}]})
        text = prose("t%d" % i, "support", 150)
        msgs.append({"role": "tool", "tool_call_id": cid, "content": [{"type": "text", "text": text}] if i % 2 else text})
        if i % 3 == 2:
            msgs.append(M("assistant", ans(sid, "support", i)))
            msgs.append(M("user", q(sid, "support", i)))
    s.save()

    sid = "o02"
    s = S(sid, "openai", "Shared assistant for many staff; `user` field and temperature differ per call.",
          "Sees unrelated histories, changing user ids and sampling settings.",
          "An explicit breakpoint ends the shared system message, so every user reads it; user and temperature are not in the prompt.", "most")
    sysm, hs = prose(sid, "hr", 4200), {}
    for i, u in enumerate([0, 1, 2, 3, 0, 4, 2, 5, 1, 0, 3, 6]):
        h = hs.setdefault(u, [SB(sysm)])
        h.append(M("user", q("%s-%d" % (sid, u), "hr", i)))
        s.call(GPT, {"model": GPT, "messages": h, "user": "staff-%02d" % u, "temperature": [0.2, 0.7, 1.0][i % 3]}, gap=12)
        h.append(M("assistant", ans(sid, "hr", i)))
    s.save()

    sid = "o03"
    s = S(sid, "openai", "Batch questions over one long report placed in the system message.",
          "Sees a new user message each time with no growth.",
          "An explicit breakpoint after the report writes a prefix that every later question reads.", "most")
    sysm = "Report follows.\n" + prose(sid, "farm", 11000)
    for i in range(14):
        s.call(GPT, {"model": GPT, "messages": [SB(sysm), M("user", "Question %d: %s" % (i, q(sid, "farm", i)))]}, gap=7)
    s.save()

    sid = "o04"
    s = S(sid, "openai", "Responses API agent with reasoning items, parallel function calls and their outputs.",
          "Sees reasoning items and uneven item growth as history edits.",
          "Every output item is appended unchanged; reasoning effort and tools are constant.", "most")
    specs = tool_specs(sid, "code", 5)
    inp = [M("developer", prose(sid, "code", 3300)), M("user", [{"type": "input_text", "text": q(sid, "code", 0)}])]
    k = 0
    for i, width in enumerate([1, 3, 2, 4, 1, 5, 2]):
        s.call(GPT, {"model": GPT, "input": inp, "tools": r_tools(specs), "reasoning": {"effort": "medium"}, "store": False,
                     "include": ["reasoning.encrypted_content"]}, gap=2)
        inp.append({"type": "reasoning", "id": "rs_%d" % i, "summary": [],
                    "encrypted_content": base64.b64encode(random.Random("enc%d" % i).getrandbits(2400).to_bytes(300, "big")).decode()})
        ids = ["call_04_%d" % (k + j) for j in range(width)]
        k += width
        for j, c in enumerate(ids):
            inp.append({"type": "function_call", "call_id": c, "name": specs[j % 5][0], "arguments": json.dumps({"id": c})})
        for j, c in enumerate(ids):
            out = prose(c, "code", 120)
            inp.append({"type": "function_call_output", "call_id": c, "output": [{"type": "input_text", "text": out}] if j % 2 else out})
    s.save()

    sid = "o05"
    s = S(sid, "openai", "Explicit-only Responses calls: breakpoint after the fixed rubric, then per-request time and text.",
          "Sees a different timestamped developer message on every call.",
          "The explicit breakpoint ends the stable prefix; all volatile content follows it.", "most")
    rubric = prose(sid, "museum", 3900)
    for i in range(12):
        s.call(GPT, {"model": GPT, "prompt_cache_options": {"mode": "explicit"}, "input": [
            M("developer", [{"type": "input_text", "text": rubric, "prompt_cache_breakpoint": {"mode": "explicit"}}]),
            M("developer", "Request time 11:%02d:%02d, trace %06x." % (i, i * 3, i * 7919 + 11)),
            M("user", "Grade this label: " + ans(sid, "museum", i))]}, gap=18)
    s.save()

    sid = "o06"
    s = S(sid, "openai", "Chat whose user messages each carry the current time and locale.",
          "Sees changing clock strings.", "Each timestamp is appended once and never rewritten.", "most")
    msgs = [M("system", prose(sid, "travel", 3200))]
    for i in range(10):
        msgs.append(M("user", "(local time 19:%02d, en-GB) %s" % (i * 4, q(sid, "travel", i))))
        s.call(GPT, {"model": GPT, "messages": msgs, "max_completion_tokens": 400 + 100 * (i % 4)}, gap=55)
        msgs.append(M("assistant", ans(sid, "travel", i)))
    s.save()

    sid = "o07"
    s = S(sid, "openai", "Contract triage service: each customer uploads a different document, one call each.",
          "Sees long prompts with zero reuse.", "There is no shared reusable prefix beyond a few words, so misses are unavoidable.", "none")
    for i in range(8):
        s.call(GPT, {"model": GPT, "input": [M("developer", "Triage the contract."),
                     M("user", [{"type": "input_text", "text": "Customer C%03d\n" % (i * 37 + 5) + prose("%s-doc%d" % (sid, i), "legal", 3400)}])],
                     "prompt_cache_options": {"mode": "explicit"}}, gap=90)
    s.save()

    sid = "o08"
    s = S(sid, "openai", "Structured extraction with a constant json_schema over many different emails.",
          "Flags JSON mode or the varying user input.", "Schema and system message are identical; an explicit breakpoint ends the system message.", "most")
    rf = {"type": "json_schema", "json_schema": {"name": "booking", "strict": True, "schema": {"type": "object",
          "properties": {"ref": {"type": "string"}, "party": {"type": "integer"}}, "required": ["ref", "party"], "additionalProperties": False}}}
    sysm = prose(sid, "travel", 3500)
    for i in range(18):
        s.call(GPT, {"model": GPT, "messages": [SB(sysm), M("user", "Email %d: %s" % (i, ans(sid, "travel", i)))], "response_format": rf}, gap=5)
    s.save()

    sid = "o09"
    s = S(sid, "openai", "Responses chat resumed after 50 minutes.",
          "Reports the miss after the break.", "The default 30-minute lifetime has passed; later calls hit again.", "most")
    inp = [M("developer", prose(sid, "lab", 3600))]
    for i in range(8):
        inp.append(M("user", q(sid, "lab", i)))
        s.call(GPT, {"model": GPT, "input": inp}, gap=3000 if i == 4 else 40)
        inp.append({"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": ans(sid, "lab", i)}]})
    s.save()

    sid = "o10"
    s = S(sid, "openai", "Chat that compacts older turns into a summary once.",
          "Sees earlier messages vanish and reports mutation.", "Deliberate summary; the system message still hits and the new history is reused.", "most")
    msgs = [SB(prose(sid, "farm", 3100))]
    for i in range(11):
        msgs.append(M("user", q(sid, "farm", i) + " " + prose("v%d" % i, "farm", 220)))
        if i == 6:
            msgs = [msgs[0], M("user", "Summary of earlier discussion: " + prose(sid + "s", "farm", 350)), M("assistant", "Noted."), msgs[-1]]
        s.call(GPT, {"model": GPT, "messages": msgs}, gap=45)
        msgs.append(M("assistant", ans(sid, "farm", i, 180)))
    s.save()

    sid = "o11"
    s = S(sid, "openai", "Responses chat about base64 images supplied in the first turn, verbosity fixed.",
          "Thinks base64 payloads change or are uncacheable.", "Images are replayed identically in an append-only history.", "most")
    inp = [M("developer", prose(sid, "museum", 3200)),
           M("user", [{"type": "input_image", "image_url": "data:image/png;base64," + png(sid)}, {"type": "input_text", "text": "What is in this crate photo?"}])]
    for i in range(7):
        s.call(GPT, {"model": GPT, "input": inp, "text": {"verbosity": "low"}, "max_output_tokens": 700 + i * 50}, gap=35)
        inp.append({"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": ans(sid, "museum", i)}]})
        inp.append(M("user", [{"type": "input_text", "text": q(sid, "museum", i)}]))
    s.save()

    sid = "o12"
    s = S(sid, "openai", "Chat with retries, an edited last message and a 20-minute pause.",
          "Assumes a 5-minute lifetime, or treats the edited branch as a fault.",
          "GPT-5.6 entries live at least 30 minutes; branches share the earlier message boundaries.", "most")
    sysm = M("system", prose(sid, "support", 3400))
    h = [sysm]
    def go(m, gap=30):
        s.call(GPT, {"model": GPT, "messages": m}, gap=gap)
    for i in range(3):
        h.append(M("user", q(sid, "support", i))); go(h)
        h.append(M("assistant", ans(sid, "support", i)))
    go(h[:-1], 6)
    h.append(M("user", q(sid, "support", 3))); go(h, 1200)
    h[-1] = M("user", "Sorry, I meant the second parcel, not the first."); go(h)
    h.append(M("assistant", ans(sid, "support", 4)))
    h.append(M("user", q(sid, "support", 5))); go(h)
    s.save()

# ---------------------------------------------------------------- Gemini
def GU(*parts):
    return {"role": "user", "parts": [{"text": p} if isinstance(p, str) else p for p in parts]}

def GM(*parts):
    return {"role": "model", "parts": [{"text": p} if isinstance(p, str) else p for p in parts]}

def SI(text):
    return {"parts": [{"text": text}]}

def gemini():
    sid = "g01"
    s = S(sid, "gemini", "Function-calling agent with fixed declarations.", "Sees functionCall/functionResponse parts as irregular history.",
          "Implicit caching matches the unchanged leading content; history is append-only.", "most")
    specs = tool_specs(sid, "lab", 4)
    tools = [{"functionDeclarations": [{"name": n, "description": d, "parameters": p} for n, d, p in specs]}]
    c = [GU("Check today's incubator batches.")]
    for i in range(8):
        s.call(GEM, {"systemInstruction": SI(prose(sid, "lab", 5200)), "tools": tools, "contents": c}, gap=3)
        name = specs[i % 4][0]
        c.append(GM({"functionCall": {"name": name, "args": {"id": "I-%d" % i}}}))
        c.append(GU({"functionResponse": {"name": name, "response": {"result": prose("g%d" % i, "lab", 140)}}}))
    s.save()

    sid = "g02"
    s = S(sid, "gemini", "Different questions over one long manual in the first part.", "Sees a different final part every call.",
          "The manual is the leading content; the question comes after it.", "most")
    doc = prose(sid, "farm", 11000)
    for i in range(12):
        s.call(GEM, {"contents": [GU(doc, "Question: " + q(sid, "farm", i))]}, gap=9)
    s.save()

    sid = "g03"
    s = S(sid, "gemini", "Several users share one system instruction.", "Sees unrelated histories alternate.",
          "systemInstruction is identical for everyone.", "most")
    sys, hs = prose(sid, "travel", 6000), {}
    for i, u in enumerate([0, 1, 2, 0, 1, 3, 2, 0, 3, 1]):
        h = hs.setdefault(u, [])
        h.append(GU(q("%s-%d" % (sid, u), "travel", i)))
        s.call(GEM, {"systemInstruction": SI(sys), "contents": h}, gap=10)
        h.append(GM(ans(sid, "travel", i)))
    s.save()

    sid = "g04"
    s = S(sid, "gemini", "Chat with a clock in each new message and changing generationConfig and labels.",
          "Flags clock strings, temperature or request labels.", "Sampling settings and labels are not prompt content; history is append-only.", "most")
    sys, c = prose(sid, "hr", 5500), []
    for i in range(9):
        c.append(GU("[%02d:%02d] %s" % (9 + i // 3, i * 6, q(sid, "hr", i))))
        s.call(GEM, {"systemInstruction": SI(sys), "contents": c, "generationConfig": {"temperature": [0.1, 0.9, 0.4][i % 3], "maxOutputTokens": 512 + 64 * i},
                     "labels": {"request": "r%d" % (100 + i)}}, gap=30)
        c.append(GM(ans(sid, "hr", i)))
    s.save()

    sid = "g05"
    s = S(sid, "gemini", "Very short greeting-card line writer.", "Reports zero cached tokens.",
          "The prompts are far below the minimum cacheable size.", "none")
    for i in range(9):
        s.call(GEM, {"systemInstruction": SI("Write one cheerful line."), "contents": [GU("Occasion %d: a new %s" % (i, DOMAINS["travel"][0][i]))]}, gap=15, took=1)
    s.save()

    sid = "g06"
    s = S(sid, "gemini", "Two agents alternate: a JSON-mode router and a long-form writer.", "Sees system instruction flip every call.",
          "Each agent's own prefix is stable and reused.", "most")
    r_sys, w_sys, h = prose(sid + "r", "support", 5000), prose(sid + "w", "museum", 5000), []
    for i in range(7):
        s.call(GEM, {"systemInstruction": SI(r_sys), "contents": [GU(q(sid, "support", i))],
                     "generationConfig": {"responseMimeType": "application/json"}}, gap=8)
        h.append(GU(q(sid + "w", "museum", i)))
        s.call(GEM, {"systemInstruction": SI(w_sys), "contents": h}, gap=2)
        h.append(GM(ans(sid + "w", "museum", i)))
    s.save()

# ---------------------------------------------------------------- Bedrock
CP = {"cachePoint": {"type": "default"}}

def BM(role, *blocks):
    return {"role": role, "content": [{"text": b} if isinstance(b, str) else b for b in blocks]}

def bedrock():
    sid = "b01"
    s = S(sid, "bedrock", "Converse chat with a cachePoint after the system text and a moving one after the newest message.",
          "Thinks the moving cachePoint block changes history.", "cachePoint only marks a boundary; earlier content is unchanged and re-read by lookback.", "most")
    sys, h = prose(sid, "legal", 3600), []
    for i in range(8):
        h.append(BM("user", q(sid, "legal", i)))
        m = copy.deepcopy(h)
        m[-1]["content"].append(CP)
        s.call(BED, {"modelId": BED, "system": [{"text": sys}, CP], "messages": m, "inferenceConfig": {"maxTokens": 900}}, gap=35)
        h.append(BM("assistant", ans(sid, "legal", i)))
    s.save()

    sid = "b02"
    s = S(sid, "bedrock", "Converse tool loop with cachePoint in toolConfig; results as json or text.",
          "Sees json and text tool results and an extra cachePoint entry in tools.",
          "Tool list is fixed; each result keeps its original form.", "most")
    specs = tool_specs(sid, "support", 4)
    tc = {"tools": [{"toolSpec": {"name": n, "description": d, "inputSchema": {"json": p}}} for n, d, p in specs] + [CP]}
    sys, h = prose(sid, "support", 3000), [BM("user", "Trace the delayed order for reference 5512.")]
    for i in range(9):
        m = copy.deepcopy(h)
        m[-1]["content"].append(CP)
        s.call(BED, {"modelId": BED, "system": [{"text": sys}, CP], "toolConfig": tc, "messages": m}, gap=2)
        tid = "tooluse_b2_%d" % i
        h.append(BM("assistant", {"toolUse": {"toolUseId": tid, "name": specs[i % 4][0], "input": {"id": "5512-%d" % i}}}))
        text = prose("b%d" % i, "support", 160)
        h.append(BM("user", {"toolResult": {"toolUseId": tid, "content": [{"json": {"detail": text}}] if i % 2 else [{"text": text}]}}))
    s.save()

    sid = "b03"
    s = S(sid, "bedrock", "Batch questions over one document; requestMetadata differs per call.",
          "Flags per-request metadata or changing question.", "requestMetadata is not prompt content; cachePoint follows the shared document.", "most")
    doc = prose(sid, "museum", 8000)
    for i in range(12):
        s.call(BED, {"modelId": BED, "system": [{"text": "Answer from the loan agreement."}],
                     "messages": [BM("user", doc, CP, "Q%d: %s" % (i, q(sid, "museum", i)))],
                     "requestMetadata": {"requestId": "br-%04d" % (i * 73 + 1)}}, gap=6)
    s.save()

    sid = "b04"
    s = S(sid, "bedrock", "Converse chat with 1h cachePoint on system, 5m on history and a 25-minute pause.",
          "Reports the history miss after the pause or the mixed TTLs.",
          "1h precedes 5m; the system prefix survives the pause.", "most")
    sys, h = prose(sid, "farm", 4200), []
    for i in range(8):
        h.append(BM("user", q(sid, "farm", i)))
        m = copy.deepcopy(h)
        m[-1]["content"].append(CP)
        s.call(BED, {"modelId": BED, "system": [{"text": sys}, {"cachePoint": {"type": "default", "ttl": "1h"}}], "messages": m,
                     "inferenceConfig": {"maxTokens": 500 + i * 20}}, gap=1500 if i == 4 else 40)
        h.append(BM("assistant", ans(sid, "farm", i)))
    s.save()

if __name__ == "__main__":
    os.makedirs(os.path.join(OUT, "sessions"), exist_ok=True)
    anthropic(); openai(); gemini(); bedrock()
    with open(os.path.join(OUT, "index.json"), "w") as f:
        json.dump(INDEX, f, indent=1)
