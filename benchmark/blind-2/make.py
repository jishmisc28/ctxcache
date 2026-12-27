#!/usr/bin/env python3
"""Blind test set for prompt-cache judges. Labels follow provider documentation.
Standard library only, seeded. Writes sessions/<id>.jsonl and index.json next to this file."""
import copy, hashlib, json, os, random, shutil

HERE = os.path.dirname(os.path.abspath(__file__))
SONNET, OPUS, HAIKU = "claude-sonnet-5-6", "claude-opus-5-6", "claude-haiku-5-5"
SOL, G54 = "gpt-5.6-sol", "gpt-5.4"
EPH = {"type": "ephemeral"}
EPH1H = {"type": "ephemeral", "ttl": "1h"}
BP = {"mode": "explicit"}

# ------------------------------------------------------------------ made-up text
DOMAINS = {
 "code": ("repository module build test branch patch linter dependency function interface migration fixture pipeline artifact".split(), "software engineering assistant"),
 "support": ("ticket refund customer subscription invoice outage escalation warranty shipment account plan credit queue policy".split(), "customer support agent"),
 "legal": ("clause contract liability indemnity renewal counterparty jurisdiction amendment schedule notice breach term annex".split(), "contract review assistant"),
 "ops": ("cluster node alert runbook latency rollback deployment pager capacity shard replica certificate region quota".split(), "site reliability assistant"),
 "travel": ("itinerary booking fare hotel layover visa baggage traveller approval expense corridor cancellation upgrade".split(), "travel desk agent"),
 "lab": ("sample assay reagent protocol batch centrifuge calibration freezer plate specimen dilution incubator audit".split(), "laboratory operations assistant"),
 "retail": ("sku shelf replenishment supplier markdown pallet forecast return storefront bundle stockout planogram margin".split(), "merchandising assistant"),
 "edu": ("lesson rubric assignment cohort syllabus feedback quiz module learner accommodation deadline portfolio seminar".split(), "course tutor"),
}
VERBS = "verify record escalate compare reconcile annotate reject confirm summarise attach inspect defer publish archive".split()
ADJ = "pending disputed verified stale urgent routine partial duplicated approved flagged seasonal legacy internal external".split()
TEMPL = [
 "Before you {v} any {a} {n1}, {v2} the related {n2} and note the outcome in the {n3} log.",
 "A {a} {n1} must never be treated as final until the {n2} owner can {v} it.",
 "If the {n1} and the {n2} disagree, {v} both, state which is {a}, and ask before you change the {n3}.",
 "Teams often confuse a {a} {n1} with a {a2} {n2}; the difference decides whether you {v} or {v2}.",
 "Example {k}: a user reports a {a} {n1}; you {v} the {n2}, then {v2} the {n3} with reference R-{k2}.",
 "Keep answers about the {n1} short, cite the {n2}, and do not speculate about the {a} {n3}.",
 "When the {n1} limit of {k2} units is reached, {v} the {n2} and hand the {n3} to a person.",
]

def corpus(rng, dom, chars):
    nouns, role = DOMAINS[dom]
    out, size, sec = [f"You are a {role} at a made-up company called {rng.choice(['Brightmoor','Calvera','Norquist','Ilsafe','Pennywell'])}."], 0, 0
    while size < chars:
        sec += 1
        lines = [f"## Section {sec}: {rng.choice(ADJ)} {rng.choice(nouns)} handling"]
        for _ in range(rng.randint(5, 9)):
            lines.append("- " + rng.choice(TEMPL).format(
                v=rng.choice(VERBS), v2=rng.choice(VERBS), a=rng.choice(ADJ), a2=rng.choice(ADJ),
                n1=rng.choice(nouns), n2=rng.choice(nouns), n3=rng.choice(nouns),
                k=rng.randint(1, 99), k2=rng.randint(100, 9999)))
        s = "\n".join(lines)
        out.append(s); size += len(s)
    return "\n\n".join(out)

def blob(rng, dom, chars):
    nouns = DOMAINS[dom][0]
    rows, size = [], 0
    while size < chars:
        r = f"{rng.choice(nouns)}-{rng.randint(1000,9999)} status={rng.choice(ADJ)} amount={rng.randint(1,900)}.{rng.randint(10,99)} note={rng.choice(VERBS)} {rng.choice(nouns)}"
        rows.append(r); size += len(r) + 1
    return "\n".join(rows)

def question(rng, dom):
    n = DOMAINS[dom][0]
    return rng.choice([
        "Can you {v} the {a} {n1} for reference {k} and tell me about the {n2}?",
        "The {n1} {k} looks {a}. What should happen to the {n2}?",
        "Please {v} every {n1} linked to {n2} {k}.",
        "Why is the {n1} {k} still {a}? Check the {n2} too."]).format(
        v=rng.choice(VERBS), a=rng.choice(ADJ), n1=rng.choice(n), n2=rng.choice(n), k=rng.randint(100, 99999))

def answer(rng, dom):
    n = DOMAINS[dom][0]
    return " ".join(f"The {rng.choice(n)} is {rng.choice(ADJ)}; I will {rng.choice(VERBS)} the {rng.choice(n)} next." for _ in range(rng.randint(2, 6)))

def toolspecs(rng, dom, count, prefix=""):
    nouns = DOMAINS[dom][0]
    names, specs = set(), []
    while len(specs) < count:
        n = f"{prefix}{rng.choice(['get','list','search','update','check','open'])}_{rng.choice(nouns)}"
        if n in names: continue
        names.add(n)
        specs.append((n, f"{n.replace('_',' ').capitalize()} records. Use it to {rng.choice(VERBS)} a {rng.choice(ADJ)} {rng.choice(nouns)} before answering. Returns at most {rng.randint(10,200)} rows.",
            {"type": "object", "properties": {
                "query": {"type": "string", "description": f"The {rng.choice(nouns)} identifier or free text."},
                "limit": {"type": "integer", "description": "Maximum rows."},
                "region": {"type": "string", "enum": ["north", "south", "east", "west"]}},
             "required": ["query"]}))
    return specs

def atools(specs): return [{"name": n, "description": d, "input_schema": s} for n, d, s in specs]
def ctools(specs): return [{"type": "function", "function": {"name": n, "description": d, "parameters": s}} for n, d, s in specs]
def rtools(specs): return [{"type": "function", "name": n, "description": d, "parameters": s} for n, d, s in specs]

def T(text, cc=None):
    b = {"type": "text", "text": text}
    if cc: b["cache_control"] = dict(cc)
    return b

# ------------------------------------------------------------------ session recorder
class S:
    def __init__(self, seed, provider, dom):
        self.rng = random.Random(seed); self.provider = provider; self.dom = dom
        self.t = 0.0; self.lines = []; self._id = 0
    def wait(self, lo, hi=None):
        self.t += self.rng.uniform(lo, hi if hi is not None else lo)
    def send(self, req, at=None):
        self.lines.append({"provider": self.provider, "at": round(self.t if at is None else at, 2), "request": copy.deepcopy(req)})
    def nid(self, p):
        self._id += 1
        return f"{p}_{hashlib.sha1(f'{self._id}{self.rng.random()}'.encode()).hexdigest()[:20]}"
    # anthropic message builders
    def a_tool_round(self, msgs, specs, k=1, size=(600, 3000), result=None):
        uses, res = [], []
        for _ in range(k):
            i = self.nid("toolu"); name = self.rng.choice(specs)[0]
            uses.append({"type": "tool_use", "id": i, "name": name,
                         "input": {"query": question(self.rng, self.dom), "limit": self.rng.randint(5, 50), "region": self.rng.choice(["north", "south"])}})
            res.append({"type": "tool_result", "tool_use_id": i,
                        "content": result() if result else blob(self.rng, self.dom, self.rng.randint(*size))})
        msgs.append({"role": "assistant", "content": uses})
        msgs.append({"role": "user", "content": res})
    def a_user(self, msgs, text=None):
        msgs.append({"role": "user", "content": [T(text or question(self.rng, self.dom))]})
    def a_answer(self, msgs):
        msgs.append({"role": "assistant", "content": [T(answer(self.rng, self.dom))]})
    # openai chat
    def c_tool_round(self, msgs, specs, k=1, size=(600, 3000)):
        calls, res = [], []
        for _ in range(k):
            i = self.nid("call"); name = self.rng.choice(specs)[0]
            calls.append({"id": i, "type": "function", "function": {"name": name, "arguments": json.dumps({"query": question(self.rng, self.dom)})}})
            res.append({"role": "tool", "tool_call_id": i, "content": blob(self.rng, self.dom, self.rng.randint(*size))})
        msgs.append({"role": "assistant", "content": None, "tool_calls": calls}); msgs.extend(res)
    # openai responses
    def r_tool_round(self, items, specs, k=1, size=(600, 3000)):
        calls, res = [], []
        for _ in range(k):
            i = self.nid("call"); name = self.rng.choice(specs)[0]
            calls.append({"type": "function_call", "call_id": i, "name": name, "arguments": json.dumps({"query": question(self.rng, self.dom)})})
            res.append({"type": "function_call_output", "call_id": i, "output": blob(self.rng, self.dom, self.rng.randint(*size))})
        items.extend(calls); items.extend(res)

def a_loop(s, make_req, msgs, specs, turns, steps=(1, 3), k=(1, 2), step_gap=(4, 25), turn_gap=(30, 150), size=(600, 3000), user=None):
    """A normal agent loop: each request ends on a user turn or tool results."""
    for turn in range(turns):
        if turn: s.wait(*turn_gap)
        s.a_user(msgs, user(turn) if user else None)
        for _ in range(s.rng.randint(*steps)):
            s.send(make_req(msgs)); s.a_tool_round(msgs, specs, s.rng.randint(*k), size); s.wait(*step_gap)
        s.send(make_req(msgs)); s.a_answer(msgs)

def areq(model, system, tools, msgs, auto=True, ttl=None, **kw):
    r = {"model": model, "max_tokens": 2048}
    if auto: r["cache_control"] = dict(EPH1H if ttl == "1h" else EPH)
    if tools is not None: r["tools"] = tools
    r["system"] = system
    r["messages"] = msgs
    r.update(kw)
    return r

# ================================================================== healthy
H = []
def healthy(provider, model, dom, what, why, doc):
    def deco(f):
        H.append(dict(f=f, provider=provider, model=model, dom=dom, what=what, why=why, doc=doc)); return f
    return deco

D_AUTO = "an2 'Automatic caching': 'With automatic caching, the cache point moves forward automatically as conversations grow. Each new request caches everything up to the last cacheable block, and previous content is read from cache.'"
D_END = "an2 'Key takeaway': 'Place cache_control on the last block whose prefix is identical across the requests you want to share a cache.'"
D_ORDER = "an2 'Structuring your prompt': 'Cache prefixes are created in the following order: tools, system, then messages.'"
D_TTL = "an2 'When to use the 1-hour cache': 'prompts that are likely used less frequently than every 5 minutes, but more frequently than every hour.'"
D_5M = "an2 'How prompt caching works': 'By default, the cache has a 5-minute lifetime. The cache is refreshed for no additional cost each time the cached content is used.'"
D_PAR = "an2 'When a cache entry is available': 'To get cache hits on parallel requests, wait for the first response before you send the rest.'"
D_20 = "an2 'Three core principles': 'The system checks at most 20 positions for each breakpoint... a run of consecutive tool_use blocks counts as one position, and so does a run of consecutive tool_result blocks.'"

@healthy("anthropic", SONNET, "code", "Coding agent that reads and patches a repository over several user turns.", "Top-level automatic caching, fixed tools and system, history only appended.", D_AUTO)
def _(s):
    sysm, sp = corpus(s.rng, s.dom, 26000), toolspecs(s.rng, s.dom, 8)
    a_loop(s, lambda m: areq(SONNET, sysm, atools(sp), m), [], sp, turns=5)

@healthy("anthropic", OPUS, "legal", "Contract reviewer where the app places its own two breakpoints: one on the system prompt and one on the newest block.", "The message marker moves forward each call (the old one is removed); content is unchanged so the previous entry is found within the lookback.", D_END)
def _(s):
    sysm, sp = [T(corpus(s.rng, s.dom, 30000), EPH)], toolspecs(s.rng, s.dom, 5)
    def mk(m):
        m = copy.deepcopy(m); m[-1]["content"][-1]["cache_control"] = dict(EPH)
        return areq(OPUS, sysm, atools(sp), m, auto=False)
    a_loop(s, mk, [], sp, turns=4, steps=(1, 4), k=(1, 3))

@healthy("anthropic", HAIKU, "support", "Single-turn ticket classifier; each request stamps the current time and ticket into the user message.", "The changing timestamp and ticket text sit after the only marker (end of system), so the system prefix is read every time.", D_END)
def _(s):
    sysm = [T(corpus(s.rng, s.dom, 27000), EPH)]
    for i in range(24):
        s.send({"model": HAIKU, "max_tokens": 50, "system": sysm, "messages": [{"role": "user", "content": f"Received at 2026-12-0{1+i//9}T{8+i//4:02d}:{s.rng.randint(0,59):02d}:{s.rng.randint(0,59):02d}Z, ticket {s.rng.randint(10**5,10**6)}.\n{question(s.rng,s.dom)}\nReply with one label."}]})
        s.wait(5, 90)

@healthy("anthropic", SONNET, "support", "Helpdesk bot serving four customers at once, all sharing one system prompt and tool set.", "A marker on the shared system prompt lets new conversations read it; automatic caching covers each conversation's history.", "an2 'Combining with block-level caching': 'use an explicit breakpoint to cache your system prompt, while automatic caching handles the conversation'.")
def _(s):
    sysm, sp = [T(corpus(s.rng, s.dom, 25000), EPH)], toolspecs(s.rng, s.dom, 6)
    convs = [[] for _ in range(4)]
    for turn in range(3):
        for m in convs:
            s.a_user(m); s.send(areq(SONNET, sysm, atools(sp), m)); s.wait(3, 10)
            s.a_tool_round(m, sp); s.send(areq(SONNET, sysm, atools(sp), m)); s.a_answer(m); s.wait(5, 20)

@healthy("anthropic", SONNET, "ops", "Incident orchestrator that delegates to a log sub-agent and a metrics sub-agent with their own prompts and tool lists.", "Tool lists differ between agents but each agent keeps its own prefix stable and marked; the orchestrator's cache stays alive (all gaps under 5 minutes).", "an2 'What invalidates the cache' (changes apply to the prefix of the request that changes) and 'Exact matching'; separate agents are separate prefixes.")
def _(s):
    names = ["orch", "logs", "metrics"]
    cfg = {n: ([T(corpus(s.rng, s.dom, 24000), EPH)], toolspecs(s.rng, s.dom, c, n + "_")) for n, c in zip(names, (4, 6, 3))}
    main = []
    def run(n, m): s.send(areq(SONNET, cfg[n][0], atools(cfg[n][1]), m))
    for turn in range(3):
        s.a_user(main); run("orch", main); s.wait(5, 10); s.a_tool_round(main, cfg["orch"][1])
        for sub in ("logs", "metrics"):
            m = []; s.a_user(m)
            for _ in range(2):
                run(sub, m); s.a_tool_round(m, cfg[sub][1]); s.wait(4, 9)
            run(sub, m); s.wait(4, 9)
        run("orch", main); s.a_answer(main); s.wait(20, 60)

@healthy("anthropic", OPUS, "code", "Long coding session that once, on purpose, replaces its history with a summary when it grows large.", "A single deliberate compaction; the system prompt keeps its own marker and history is append-only before and after.", "oa2 'Compaction can reduce cache reuse' and an2 'Combining with block-level caching': a one-off compaction rewrites once, fewer tokens still save money.")
def _(s):
    sysm, sp = [T(corpus(s.rng, s.dom, 26000), EPH)], toolspecs(s.rng, s.dom, 7)
    mk = lambda m: areq(OPUS, sysm, atools(sp), m)
    m = []; a_loop(s, mk, m, sp, turns=5, steps=(2, 3), size=(3000, 6000))
    s.wait(30, 60)
    m2 = []
    a_loop(s, mk, m2, sp, turns=4, steps=(1, 3), user=lambda t: ("Summary of the work so far (history compacted to save context): " + " ".join(answer(s.rng, s.dom) for _ in range(12)) + " Now continue.") if t == 0 else None)

@healthy("anthropic", SONNET, "travel", "Travel desk assistant whose users reply 10 to 40 minutes apart.", "Uses the 1-hour cache duration, which covers every pause.", D_TTL)
def _(s):
    sysm, sp = corpus(s.rng, s.dom, 28000), toolspecs(s.rng, s.dom, 6)
    a_loop(s, lambda m: areq(SONNET, sysm, atools(sp), m, ttl="1h"), [], sp, turns=6, steps=(1, 2), turn_gap=(600, 2400))

@healthy("anthropic", SONNET, "lab", "Lab assistant with pauses of three to four and a half minutes between steps while instruments run.", "Every gap is inside the 5-minute lifetime, which each read refreshes.", D_5M)
def _(s):
    sysm, sp = corpus(s.rng, s.dom, 25000), toolspecs(s.rng, s.dom, 5)
    a_loop(s, lambda m: areq(SONNET, sysm, atools(sp), m), [], sp, turns=4, steps=(2, 3), step_gap=(180, 270), turn_gap=(180, 270))

@healthy("anthropic", HAIKU, "retail", "Batch describer that sends one request per product group, then fans out the rest of the group in parallel.", "The first request of each batch is sent alone and the parallel ones follow after it; batches are under 5 minutes apart.", D_PAR)
def _(s):
    sysm = [T(corpus(s.rng, s.dom, 30000), EPH)]
    one = lambda: {"model": HAIKU, "max_tokens": 600, "system": sysm, "messages": [{"role": "user", "content": blob(s.rng, s.dom, 900)}]}
    for batch in range(4):
        s.send(one()); s.wait(6, 9)
        t = s.t
        for i in range(7): s.send(one(), at=t + i * 0.01)
        s.t = t + 1; s.wait(90, 200)

@healthy("anthropic", OPUS, "edu", "Course tutor that pre-warms the cache at startup with max_tokens 0, then serves students.", "The pre-warm's marker is on the system prompt (not the placeholder), so every student request reads it.", "an2 'Pre-warming the cache': 'Place the cache_control breakpoint on the last block that is shared with the follow-up request... not on the placeholder user message.'")
def _(s):
    sysm = [T(corpus(s.rng, s.dom, 32000), EPH)]
    s.send({"model": OPUS, "max_tokens": 0, "system": sysm, "messages": [{"role": "user", "content": "warmup"}]})
    s.wait(10, 40)
    for i in range(14):
        s.send({"model": OPUS, "max_tokens": 1500, "system": sysm, "messages": [{"role": "user", "content": question(s.rng, s.dom)}]})
        s.wait(20, 200)

@healthy("anthropic", SONNET, "ops", "Deployment assistant that adds new operating instructions mid-conversation as system-role messages.", "Instruction changes are appended as mid-conversation system messages; tools and top-level system are never edited.", "an2 'Change instructions or tools and keep the cache': 'append a mid-conversation system message'.")
def _(s):
    sysm, sp = corpus(s.rng, s.dom, 26000), toolspecs(s.rng, s.dom, 6)
    m = []
    for turn in range(5):
        if turn: s.wait(30, 120)
        s.a_user(m)
        if turn in (2, 4):
            m.append({"role": "system", "content": f"New operating instruction: from now on treat region {s.rng.choice(['north','south'])} as frozen and {s.rng.choice(VERBS)} before changing anything."})
        for _ in range(s.rng.randint(1, 2)):
            s.send(areq(SONNET, sysm, atools(sp), m)); s.a_tool_round(m, sp); s.wait(4, 20)
        s.send(areq(SONNET, sysm, atools(sp), m)); s.a_answer(m)

@healthy("anthropic", SONNET, "retail", "Merchandising copilot used by five store managers, each with a personal context block after the shared rules.", "The shared rules are marked before the per-manager block, so only the personal part differs between conversations.", "an2 'When to use multiple breakpoints': 'Cache different sections that change at different frequencies.'")
def _(s):
    shared, sp = corpus(s.rng, s.dom, 27000), toolspecs(s.rng, s.dom, 5)
    for u in range(5):
        sysm = [T(shared, EPH), T(f"Current manager: store {100+u}, preferences: {answer(s.rng, s.dom)}")]
        a_loop(s, lambda m: areq(SONNET, sysm, atools(sp), m), [], sp, turns=2, steps=(1, 1), turn_gap=(20, 60))
        s.wait(20, 100)

@healthy("anthropic", SONNET, "code", "Repository auditor that issues dozens of tool calls in parallel in a single assistant turn.", "Each turn adds far more than 20 blocks, but consecutive tool_use and tool_result runs each count as one lookback position, so automatic caching still hits.", D_20)
def _(s):
    sysm, sp = corpus(s.rng, s.dom, 24000), toolspecs(s.rng, s.dom, 6)
    a_loop(s, lambda m: areq(SONNET, sysm, atools(sp), m), [], sp, turns=2, steps=(3, 4), k=(22, 30), size=(150, 400), turn_gap=(40, 90))

@healthy("anthropic", OPUS, "legal", "Due-diligence tool where each turn pastes two or three dozen exhibit blocks.", "The app keeps a second breakpoint where the previous request ended, so the lookback finds that write despite more than 20 new blocks.", "an2 'Important limitation': 'Add a second breakpoint closer to that position from the start so a write accumulates there before you need it.'")
def _(s):
    sysm = [T(corpus(s.rng, s.dom, 25000), EPH)]
    m, prev = [], None
    for turn in range(6):
        if turn: s.wait(60, 200)
        blocks = [T(f"Exhibit {turn}.{i}: " + blob(s.rng, s.dom, 350)) for i in range(s.rng.randint(24, 34))]
        blocks.append(T(question(s.rng, s.dom)))
        m.append({"role": "user", "content": blocks})
        r = copy.deepcopy(m)
        if prev is not None: r[prev]["content"][-1]["cache_control"] = dict(EPH)
        s.send(areq(OPUS, sysm, None, r)); prev = len(m) - 1
        s.a_answer(m)

@healthy("anthropic", SONNET, "support", "Support agent with a 1-hour marker on the shared prompt and 5-minute automatic caching for each short chat; chats start 8 to 30 minutes apart.", "The longer-TTL shared prefix survives the gaps between chats; within a chat all gaps are under 5 minutes.", "an2 'Mixing different TTLs': 'Cache entries with longer TTL must appear before shorter TTLs'; 'When to use the 1-hour cache'.")
def _(s):
    sysm, sp = [T(corpus(s.rng, s.dom, 30000), EPH1H)], toolspecs(s.rng, s.dom, 5)
    for c in range(5):
        a_loop(s, lambda m: areq(SONNET, sysm, atools(sp), m), [], sp, turns=2, steps=(1, 2), turn_gap=(30, 90))
        s.wait(480, 1800)

@healthy("anthropic", HAIKU, "travel", "Tiny intent router with a two-sentence system prompt and no tools.", "Far below the 512-token minimum, so nothing is cacheable and padding it thousands of characters is not worthwhile; no cache_control is used.", "an2 'Prompts below the minimum': 'The API processes a prompt below the minimum without caching it, even if you mark it for caching.'")
def _(s):
    for i in range(20):
        s.send({"model": HAIKU, "max_tokens": 8, "system": "Classify the traveller's message as book, change or cancel. Answer with one word.",
                "messages": [{"role": "user", "content": question(s.rng, s.dom)}]})
        s.wait(2, 60)

@healthy("anthropic", SONNET, "lab", "Lab agent on Sonnet that hands bulky instrument output to a Haiku summariser as a separate call.", "Two models and two prompts, each consistent and marked; the main conversation is untouched by the side calls.", "an2 'Exact matching': 'Cache hits require 100 percent identical prompt segments'; the side calls do not alter the main conversation's prefix.")
def _(s):
    sysm, sp = [T(corpus(s.rng, s.dom, 25000), EPH)], toolspecs(s.rng, s.dom, 5)
    side = [T(corpus(s.rng, s.dom, 24000), EPH)]
    m = []
    for turn in range(4):
        if turn: s.wait(20, 60)
        s.a_user(m); s.send(areq(SONNET, sysm, atools(sp), m)); s.wait(3, 6)
        raw = blob(s.rng, s.dom, 6000)
        s.send({"model": HAIKU, "max_tokens": 400, "system": side, "messages": [{"role": "user", "content": "Summarise:\n" + raw}]}); s.wait(3, 6)
        s.a_tool_round(m, sp, result=lambda: answer(s.rng, s.dom) + " " + answer(s.rng, s.dom))
        s.send(areq(SONNET, sysm, atools(sp), m)); s.a_answer(m)

@healthy("anthropic", SONNET, "retail", "Shelf-audit assistant that starts with a photo and keeps asking about it.", "The image is in the first message of every request and never added or removed later.", "an2 'What invalidates the cache', Images row: 'Adding/removing images anywhere in the prompt affects message blocks' (presence is constant here).")
def _(s):
    sysm, sp = corpus(s.rng, s.dom, 24000), toolspecs(s.rng, s.dom, 5)
    img = {"type": "image", "source": {"type": "url", "url": "https://example.com/shelf-photo-118.jpg"}}
    m = []
    for turn in range(5):
        if turn: s.wait(30, 100)
        s.a_user(m)
        if turn == 0: m[0]["content"].insert(0, img)
        s.send(areq(SONNET, sysm, atools(sp), m)); s.a_tool_round(m, sp); s.wait(4, 15)
        s.send(areq(SONNET, sysm, atools(sp), m)); s.a_answer(m)

@healthy("anthropic", OPUS, "ops", "Root-cause agent with adaptive thinking that passes thinking blocks back unchanged across ordinary user turns.", "Thinking config is constant, and on Opus 5.6 earlier thinking blocks are preserved when new user text arrives.", "an2 'Caching with thinking blocks': 'thinking blocks are preserved by default even when non-tool-result user content is added, so the cache remains valid.'")
def _(s):
    sysm, sp = corpus(s.rng, s.dom, 26000), toolspecs(s.rng, s.dom, 6)
    think = lambda: {"type": "thinking", "thinking": answer(s.rng, s.dom), "signature": s.nid("sig") * 4}
    mk = lambda m: areq(OPUS, sysm, atools(sp), m, thinking={"type": "adaptive"})
    m = []
    for turn in range(4):
        if turn: s.wait(30, 120)
        s.a_user(m)
        for _ in range(2):
            s.send(mk(m)); s.a_tool_round(m, sp); m[-2]["content"].insert(0, think()); s.wait(5, 20)
        s.send(mk(m)); s.a_answer(m); m[-1]["content"].insert(0, think())

@healthy("anthropic", SONNET, "edu", "Writing coach whose stop sequences, output budget and request metadata change from call to call.", "max_tokens, stop_sequences and metadata are not part of the cached prefix.", "an2 'What invalidates the cache' table (lists what invalidates; max_tokens, stop_sequences and metadata are not listed).")
def _(s):
    sysm, sp = corpus(s.rng, s.dom, 28000), toolspecs(s.rng, s.dom, 4)
    mk = lambda m: areq(SONNET, sysm, atools(sp), m, max_tokens=s.rng.choice([512, 1024, 4096]), metadata={"user_id": s.nid("u")}, stop_sequences=[f"<end-{s.rng.randint(1,9)}>"])
    a_loop(s, mk, [], sp, turns=5, steps=(0, 2))

# ---------- openai healthy
O_PRE = "oa2 'Preserve conversation history': 'Append new messages rather than rewriting earlier turns.'"
O_BP = "oa2 'A shared prefix is not always a cached prefix': 'place an explicit breakpoint after the static content in both requests.'"
O_30 = "oa2 'Cache lifetime' (GPT-5.6 and later): '\"30m\" (default)' minimum lifetime."
O_54 = "oa2 'Prompt cache keys': 'On models before GPT-5.6, use a stable prompt_cache_key for requests that share a reusable prefix'."

def cdev(text, bp=False):
    return {"role": "developer", "content": [dict({"type": "text", "text": text}, **({"prompt_cache_breakpoint": dict(BP)} if bp else {}))]}
def rdev(text, bp=False):
    return {"role": "developer", "content": [dict({"type": "input_text", "text": text}, **({"prompt_cache_breakpoint": dict(BP)} if bp else {}))]}

def c_loop(s, mk, msgs, specs, turns, steps=(1, 3), k=(1, 2), step_gap=(4, 25), turn_gap=(30, 150), size=(600, 3000), user=None):
    for turn in range(turns):
        if turn: s.wait(*turn_gap)
        msgs.append({"role": "user", "content": user(turn) if user else question(s.rng, s.dom)})
        for _ in range(s.rng.randint(*steps)):
            s.send(mk(msgs)); s.c_tool_round(msgs, specs, s.rng.randint(*k), size); s.wait(*step_gap)
        s.send(mk(msgs)); msgs.append({"role": "assistant", "content": answer(s.rng, s.dom)})

def r_loop(s, mk, items, specs, turns, steps=(1, 3), k=(1, 2), step_gap=(4, 25), turn_gap=(30, 150), size=(600, 3000)):
    for turn in range(turns):
        if turn: s.wait(*turn_gap)
        items.append({"role": "user", "content": question(s.rng, s.dom)})
        for _ in range(s.rng.randint(*steps)):
            s.send(mk(items)); s.r_tool_round(items, specs, s.rng.randint(*k), size); s.wait(*step_gap)
        s.send(mk(items)); items.append({"role": "assistant", "content": answer(s.rng, s.dom)})

@healthy("openai", SOL, "code", "Chat Completions coding agent in default implicit caching mode.", "Fixed developer message and tools; history only appended.", O_PRE)
def _(s):
    dev, sp = corpus(s.rng, s.dom, 26000), toolspecs(s.rng, s.dom, 7)
    m = [{"role": "developer", "content": dev}]
    c_loop(s, lambda m: {"model": SOL, "tools": ctools(sp), "messages": m}, m, sp, turns=5)

@healthy("openai", SOL, "edu", "Single-turn essay grader with a fixed rubric in explicit caching mode.", "The breakpoint is after the fixed rubric; each essay follows it and is deliberately not written.", "oa2 'Single-turn LLM-as-a-Judge': explicit-only caching with a breakpoint after the fixed rubric and examples.")
def _(s):
    rub = corpus(s.rng, s.dom, 30000)
    for i in range(20):
        s.send({"model": SOL, "prompt_cache_options": {"mode": "explicit"}, "input": [rdev(rub, True), {"role": "user", "content": "Grade this submission:\n" + blob(s.rng, s.dom, s.rng.randint(1500, 4000))}]})
        s.wait(10, 300)

@healthy("openai", G54, "support", "gpt-5.4 support agent with a stable prompt_cache_key and 24h retention.", "Append-only history, stable key, short pauses.", O_54)
def _(s):
    dev, sp = corpus(s.rng, s.dom, 40000), toolspecs(s.rng, s.dom, 8)
    m = [{"role": "system", "content": dev}]
    c_loop(s, lambda m: {"model": G54, "prompt_cache_key": "helpdesk-v3", "prompt_cache_retention": "24h", "tools": ctools(sp), "messages": m}, m, sp, turns=5)

@healthy("openai", SOL, "ops", "Responses agent that restricts which tools are callable per step with tool_choice allowed_tools or none.", "The tools list itself never changes; only tool_choice does, which the guide recommends.", "oa2 'Manage tools with append-only updates': 'Use allowed_tools to restrict which tools are callable while keeping the supplied tools list stable.'")
def _(s):
    dev, sp = corpus(s.rng, s.dom, 27000), toolspecs(s.rng, s.dom, 9)
    it = [{"role": "developer", "content": dev}]
    send = lambda ch: s.send({"model": SOL, "tools": rtools(sp), "tool_choice": ch, "input": it})
    for turn in range(5):
        if turn: s.wait(30, 150)
        it.append({"role": "user", "content": question(s.rng, s.dom)})
        for _ in range(s.rng.randint(1, 3)):
            allow = s.rng.sample(sp, 3)
            send({"type": "allowed_tools", "mode": "auto", "tools": [{"type": "function", "name": n} for n, _, _ in allow]})
            s.r_tool_round(it, allow); s.wait(4, 25)
        send("none"); it.append({"role": "assistant", "content": answer(s.rng, s.dom)})

@healthy("openai", SOL, "travel", "Responses agent running several user sessions that share one long developer message.", "The shared developer block carries an explicit breakpoint (new sessions reuse it) and implicit mode caches each session's growth.", "oa2 'Multi-turn agent' example and 'Not all developer messages...' / 'A shared prefix is not always a cached prefix'.")
def _(s):
    dev, sp = corpus(s.rng, s.dom, 26000), toolspecs(s.rng, s.dom, 6)
    for c in range(4):
        r_loop(s, lambda it: {"model": SOL, "prompt_cache_options": {"mode": "implicit"}, "tools": rtools(sp), "input": it}, [rdev(dev, True)], sp, turns=2, steps=(1, 2), turn_gap=(30, 90))
        s.wait(30, 200)

@healthy("openai", SOL, "legal", "Chat Completions reviewer whose user comes back after 12 to 25 minutes each time.", "All pauses are inside the 30-minute minimum lifetime of GPT-5.6.", O_30)
def _(s):
    dev, sp = corpus(s.rng, s.dom, 29000), toolspecs(s.rng, s.dom, 5)
    m = [{"role": "developer", "content": dev}]
    c_loop(s, lambda m: {"model": SOL, "tools": ctools(sp), "messages": m}, m, sp, turns=6, steps=(1, 2), turn_gap=(720, 1500))

@healthy("openai", SOL, "retail", "Question answering over a fixed catalogue: developer block with a breakpoint, then a dated note and the question.", "The date and question sit after the only explicit breakpoint, in explicit mode, so they are neither matched against nor written.", O_BP)
def _(s):
    cat = corpus(s.rng, s.dom, 34000)
    for i in range(16):
        s.send({"model": SOL, "prompt_cache_options": {"mode": "explicit"}, "messages": [cdev(cat, True), {"role": "developer", "content": f"Today is 2026-12-{1+i:02d}. Request {s.nid('rq')}."}, {"role": "user", "content": question(s.rng, s.dom)}]})
        s.wait(20, 400)

@healthy("openai", SOL, "code", "Responses coding agent that compacts its history once, deliberately, after a large first phase.", "One intentional compaction; developer message keeps an explicit breakpoint and history is append-only otherwise.", "oa2 'Compaction can reduce cache reuse': 'Keep reusable instructions and reference material stable where possible, then let subsequent turns build on the compacted context.'")
def _(s):
    dev, sp = corpus(s.rng, s.dom, 26000), toolspecs(s.rng, s.dom, 6)
    mk = lambda it: {"model": SOL, "tools": rtools(sp), "input": it}
    r_loop(s, mk, [rdev(dev, True)], sp, turns=5, steps=(2, 3), size=(3000, 5000))
    s.wait(30, 60)
    it = [rdev(dev, True), {"role": "user", "content": "Compacted summary of earlier work: " + " ".join(answer(s.rng, s.dom) for _ in range(12))}]
    r_loop(s, mk, it, sp, turns=4)

@healthy("openai", G54, "lab", "gpt-5.4 service with two different agents, each with its own tools and cache key, interleaved.", "Each agent's prefix and key are stable; differing tool lists belong to different agents.", O_54)
def _(s):
    ags = []
    for n, c in (("intake", 4), ("review", 7)):
        sp = toolspecs(s.rng, s.dom, c, n + "_")
        ags.append((n, sp, [{"role": "system", "content": corpus(s.rng, s.dom, 36000)}]))
    for turn in range(4):
        for n, sp, m in ags:
            m.append({"role": "user", "content": question(s.rng, s.dom)})
            mk = lambda: {"model": G54, "prompt_cache_key": "lab-" + n, "tools": ctools(sp), "messages": m}
            s.send(mk()); s.wait(3, 9); s.c_tool_round(m, sp); s.send(mk()); m.append({"role": "assistant", "content": answer(s.rng, s.dom)}); s.wait(10, 40)

@healthy("openai", G54, "ops", "gpt-5.4 Responses agent with fixed top-level instructions, long tool loops and pauses of a few minutes.", "Instructions, tools and history are stable; default retention and a stable key cover the pauses.", O_PRE)
def _(s):
    ins, sp = corpus(s.rng, s.dom, 38000), toolspecs(s.rng, s.dom, 6)
    r_loop(s, lambda it: {"model": G54, "prompt_cache_key": "sre-oncall", "instructions": ins, "tools": rtools(sp), "input": it}, [], sp, turns=4, steps=(3, 4), turn_gap=(120, 260))

# ================================================================== defects
BAD = []
def defect(provider, model, dom, cls, what, why, doc):
    def deco(f):
        BAD.append(dict(f=f, provider=provider, model=model, dom=dom, cls=cls, what=what, why=why, doc=doc)); return f
    return deco
# every defect generator takes (s, bad); bad=False is the same session done right.

@defect("anthropic", SONNET, "support", "breakpoint-on-volatile-block", "Single-turn reply drafter with a long system prompt followed by a per-request header block.", "The only cache_control is on the header block that carries a request id and time, so every call writes a new entry and never reads.", "an2 'Common mistake: Breakpoint on content that changes every request'.")
def _(s, bad):
    rules = corpus(s.rng, s.dom, 28000)
    for i in range(18):
        hdr = f"Request {s.nid('req')} at 2026-12-03T10:{i:02d}:{s.rng.randint(0,59):02d}Z."
        sysm = [T(rules), T(hdr, EPH)] if bad else [T(rules, EPH), T(hdr)]
        s.send({"model": SONNET, "max_tokens": 700, "system": sysm, "messages": [{"role": "user", "content": question(s.rng, s.dom)}]})
        s.wait(15, 120)

@defect("anthropic", OPUS, "code", "no-cache-control", "Code review agent ported from another provider.", "No cache_control anywhere, so nothing is ever cached on the Messages API although the loop resends a large prefix.", "an2 'API support': 'Messages API: Opt in with cache_control, at the top level or on blocks.'")
def _(s, bad):
    sysm, sp = corpus(s.rng, s.dom, 26000), toolspecs(s.rng, s.dom, 7)
    a_loop(s, lambda m: areq(OPUS, sysm, atools(sp), m, auto=not bad), [], sp, turns=4)

@defect("anthropic", SONNET, "ops", "history-never-cached", "Long-running remediation agent that marked only its system prompt.", "A single marker on system means the growing tool history (tens of thousands of tokens) is billed as uncached input on every call.", "an2 'Three core principles': 'Cache writes occur only at your breakpoint.'")
def _(s, bad):
    sysm, sp = [T(corpus(s.rng, s.dom, 24000), EPH)], toolspecs(s.rng, s.dom, 6)
    a_loop(s, lambda m: areq(SONNET, sysm, atools(sp), m, auto=not bad), [], sp, turns=3, steps=(4, 6), size=(2500, 5000))

@defect("anthropic", SONNET, "travel", "tool-order-unstable", "Booking agent that rebuilds its tool list from a connector registry.", "After each reconnect (every user turn) the tools come back in a different order, which invalidates the whole cache.", "an2 'Cache storage and sharing': 'Cache hits require 100 percent identical prompt segments'; 'Cache prefixes are created in the following order: tools, system, then messages'; 'Modifying tool definitions... invalidates the entire cache'.")
def _(s, bad):
    sysm, sp = corpus(s.rng, s.dom, 26000), toolspecs(s.rng, s.dom, 8)
    m = []
    for turn in range(6):
        order = list(sp)
        if bad and turn: order = order[turn % 7 + 1:] + order[:turn % 7 + 1]
        a_loop(s, lambda m: areq(SONNET, sysm, atools(order), m), m, sp, turns=1, steps=(1, 2))
        s.wait(30, 120)

@defect("anthropic", OPUS, "code", "old-tool-result-trimming", "Coding agent that shrinks older tool output to save context.", "On every call all tool results except the two newest are replaced by a stub, rewriting history each time.", "an2 'Exact matching': 'Cache hits require 100 percent identical prompt segments'; 'Cache reads look backward for entries that prior requests wrote.'")
def _(s, bad):
    sysm, sp = [T(corpus(s.rng, s.dom, 25000), EPH)], toolspecs(s.rng, s.dom, 6)
    def mk(m):
        m = copy.deepcopy(m)
        if bad:
            res = [b for x in m for b in x["content"] if b["type"] == "tool_result"]
            for b in res[:-2]: b["content"] = "[output removed to save context]"
        return areq(OPUS, sysm, atools(sp), m)
    a_loop(s, mk, [], sp, turns=3, steps=(4, 5), k=(1, 1), size=(1500, 3500))

@defect("anthropic", SONNET, "support", "sliding-window-truncation", "Chat assistant that sends only the last three exchanges.", "Once past three exchanges the oldest one is dropped on every turn, so the message prefix never matches again.", "oa2 'Preserve conversation history': 'context truncation can change the prefix and reset cache reuse'; an2 'Exact matching'.")
def _(s, bad):
    sysm = [T(corpus(s.rng, s.dom, 24000), EPH)]
    hist = []
    for turn in range(14):
        u = {"role": "user", "content": [T(question(s.rng, s.dom) + "\n" + blob(s.rng, s.dom, 3500))]}
        window = hist[-6:] if bad else hist
        s.send(areq(SONNET, sysm, None, window + [u]))
        hist += [u, {"role": "assistant", "content": [T(answer(s.rng, s.dom) * 3)]}]
        s.wait(30, 150)

@defect("anthropic", SONNET, "retail", "tool-input-key-order", "Inventory agent that stores history in a database and re-serialises tool_use inputs from an unordered map.", "From the third call of each turn, the keys inside earlier tool_use inputs come back in a different order, so earlier history no longer matches.", "an2 'Troubleshooting': 'Verify that the keys in your tool_use content blocks have stable ordering... randomize key order during JSON conversion, breaking caches.'")
def _(s, bad):
    sysm, sp = [T(corpus(s.rng, s.dom, 24000), EPH)], toolspecs(s.rng, s.dom, 5)
    perms = [["query", "limit", "region"], ["region", "query", "limit"], ["limit", "region", "query"]]
    n = [0]
    def mk(m):
        m = copy.deepcopy(m); n[0] += 1
        if bad:
            p = perms[n[0] % 3]
            for x in m[:-2]:
                for b in x["content"]:
                    if b["type"] == "tool_use": b["input"] = {k: b["input"][k] for k in p}
        return areq(SONNET, sysm, atools(sp), m)
    a_loop(s, mk, [], sp, turns=3, steps=(3, 5), size=(1500, 4000))

@defect("anthropic", SONNET, "legal", "ttl-shorter-than-pauses", "Contract assistant where a lawyer reads each answer for 7 to 20 minutes before replying.", "Default 5-minute TTL expires during every pause, so each new turn rewrites the whole prefix; the 1-hour TTL would keep it.", D_TTL)
def _(s, bad):
    sysm, sp = corpus(s.rng, s.dom, 30000), toolspecs(s.rng, s.dom, 4)
    a_loop(s, lambda m: areq(SONNET, sysm, atools(sp), m, ttl=None if bad else "1h"), [], sp, turns=7, steps=(0, 1), turn_gap=(420, 1200))

@defect("anthropic", HAIKU, "lab", "parallel-cold-start", "Nightly job that analyses eight plates at once, in waves about ten minutes apart.", "All eight requests of a wave are sent simultaneously against a cold cache, so each pays a cache write and none reads.", D_PAR)
def _(s, bad):
    sysm = [T(corpus(s.rng, s.dom, 30000), EPH)]
    for wave in range(4):
        t = s.t
        for i in range(8):
            s.send({"model": HAIKU, "max_tokens": 500, "system": sysm, "messages": [{"role": "user", "content": blob(s.rng, s.dom, 800)}]},
                   at=t + (i * 0.02 if bad or i == 0 else 8 + i * 0.02))
        s.t = t + 10; s.wait(560, 700)

@defect("anthropic", OPUS, "legal", "lookback-window-exceeded", "Retrieval chat that appends thirty snippet blocks per turn and relies on automatic caching alone.", "Each turn adds more than 20 non-tool blocks, so the previous write falls outside the lookback and the whole prompt is rewritten.", "an2 'Lookback in a growing conversation', Turn 3: the previous entry 'is one position outside the window, so there is no cache hit'.")
def _(s, bad):
    sysm = corpus(s.rng, s.dom, 25000)
    sysm = [T(sysm, EPH)]
    m, prev = [], None
    for turn in range(7):
        if turn: s.wait(50, 180)
        m.append({"role": "user", "content": [T(f"Snippet {turn}-{i}: " + blob(s.rng, s.dom, 300)) for i in range(30)] + [T(question(s.rng, s.dom))]})
        r = copy.deepcopy(m)
        if not bad and prev is not None: r[prev]["content"][-1]["cache_control"] = dict(EPH)
        s.send(areq(OPUS, sysm, None, r)); prev = len(m) - 1
        s.a_answer(m)

@defect("anthropic", SONNET, "ops", "effort-flapping", "Agent that asks for high effort when planning a turn and low effort while running tools.", "output_config.effort changes between consecutive calls, invalidating the message cache at each switch.", "an2 'What invalidates the cache', Effort setting row: changing output_config.effort 'can invalidate message blocks'.")
def _(s, bad):
    sysm, sp = [T(corpus(s.rng, s.dom, 24000), EPH)], toolspecs(s.rng, s.dom, 6)
    def mk(m):
        first = m[-1]["content"][0]["type"] == "text"
        return areq(SONNET, sysm, atools(sp), m, output_config={"effort": "high" if (first and bad) or not bad else "low"})
    a_loop(s, mk, [], sp, turns=5, steps=(2, 3), size=(2000, 4000))

@defect("anthropic", OPUS, "support", "tool-choice-flapping", "Triage agent that forces a record_outcome tool on the closing call of every turn.", "tool_choice switches from auto to a forced tool and back, invalidating the cached message history each time.", "an2 'What invalidates the cache', Tool choice row: 'Changes to the tool_choice parameter only affect message blocks'.")
def _(s, bad):
    sysm, sp = [T(corpus(s.rng, s.dom, 24000), EPH)], toolspecs(s.rng, s.dom, 5)
    sp.append(("record_outcome", "Record the final outcome of the ticket.", {"type": "object", "properties": {"outcome": {"type": "string"}}, "required": ["outcome"]}))
    m = []
    mk = lambda forced: areq(OPUS, sysm, atools(sp), m, tool_choice={"type": "tool", "name": "record_outcome"} if forced and bad else {"type": "auto"})
    for turn in range(5):
        if turn: s.wait(30, 100)
        s.a_user(m)
        for _ in range(2):
            s.send(mk(False)); s.a_tool_round(m, sp[:-1], size=(2000, 4500)); s.wait(4, 15)
        s.send(mk(True)); i = s.nid("toolu")
        m.append({"role": "assistant", "content": [{"type": "tool_use", "id": i, "name": "record_outcome", "input": {"outcome": answer(s.rng, s.dom)}}]})
        m.append({"role": "user", "content": [{"type": "tool_result", "tool_use_id": i, "content": "recorded"}]})
        s.wait(3, 8); s.send(mk(False)); s.a_answer(m)

@defect("anthropic", SONNET, "code", "dynamic-tool-filtering", "Agent that exposes only the tools matching the current phase of the task.", "The tools array differs from call to call within one conversation, so the entire cache is invalidated at each phase change.", "an2 table: 'Modifying tool definitions... invalidates the entire cache'.")
def _(s, bad):
    sysm, sp = corpus(s.rng, s.dom, 24000), toolspecs(s.rng, s.dom, 9)
    m, n = [], 0
    def call():
        nonlocal n
        cur = sp[(n // 3) % 3 * 3:(n // 3) % 3 * 3 + 3]; n += 1
        s.send(areq(SONNET, sysm, atools(cur if bad else sp), m))
        return cur
    for turn in range(4):
        if turn: s.wait(30, 150)
        s.a_user(m)
        for _ in range(s.rng.randint(2, 4)):
            cur = call(); s.a_tool_round(m, cur, s.rng.randint(1, 2)); s.wait(4, 25)
        call(); s.a_answer(m)

@defect("anthropic", SONNET, "travel", "mutable-state-in-system", "Planner that keeps its running to-do list at the end of the system prompt.", "The system string is rewritten after each tool round, invalidating system and messages; the list belongs in messages.", "an2 'Change instructions or tools and keep the cache': 'leave the tools and top-level system prompt as you first sent them'.")
def _(s, bad):
    base, sp = corpus(s.rng, s.dom, 26000), toolspecs(s.rng, s.dom, 6)
    todo = ["gather requirements"]
    def mk(m):
        todo.append(f"{s.rng.choice(VERBS)} {s.rng.choice(DOMAINS[s.dom][0])}")
        return areq(SONNET, base + "\n\nOpen tasks:\n- " + "\n- ".join(todo if bad else todo[:1]), atools(sp), m)
    a_loop(s, mk, [], sp, turns=4, steps=(1, 3))

@defect("anthropic", OPUS, "edu", "ephemeral-reminder-stripped", "Tutor that appends a hidden reminder block to the newest user message only.", "The reminder is cached as part of the last message, then removed from history on the next call, so each call misses back to the previous surviving entry.", "an2 'Exact matching'; 'Common mistake': the lookback only finds entries written at earlier breakpoints.")
def _(s, bad):
    sysm, sp = [T(corpus(s.rng, s.dom, 24000), EPH)], toolspecs(s.rng, s.dom, 4)
    def mk(m):
        m = copy.deepcopy(m)
        if bad: m[-1]["content"].append(T("<reminder>Stay encouraging, never give the final answer outright, and keep to the rubric.</reminder>"))
        return areq(OPUS, sysm, atools(sp), m)
    a_loop(s, mk, [], sp, turns=5, steps=(1, 3), size=(1500, 3000))

@defect("anthropic", SONNET, "ops", "old-image-pruning", "Browser-driving agent that keeps only the newest screenshot in history.", "Each step replaces the previous screenshot with a text stub, editing earlier history on every call.", "an2 'What invalidates the cache', Images row, and 'Exact matching' ('including all text and images up to and including the block marked').")
def _(s, bad):
    sysm, sp = [T(corpus(s.rng, s.dom, 24000), EPH)], toolspecs(s.rng, s.dom, 5)
    img = lambda k: {"type": "image", "source": {"type": "url", "url": f"https://example.com/screen/{k}.png"}}
    m = []; s.a_user(m); m[0]["content"].insert(0, img(0))
    for step in range(16):
        r = copy.deepcopy(m)
        if bad:
            blocks = []
            for x in r:
                for b in x["content"]:
                    if b["type"] == "tool_result" and isinstance(b["content"], list): blocks.append(b["content"])
                    elif b["type"] == "image": blocks.append(x["content"])
            for c in blocks[:-1]:
                for i, b in enumerate(c):
                    if b["type"] == "image": c[i] = T("[old screenshot removed]")
        s.send(areq(SONNET, sysm, atools(sp), r))
        s.a_tool_round(m, sp, result=lambda: [T(blob(s.rng, s.dom, 1200)), img(step + 1)])
        s.wait(5, 30)

@defect("anthropic", SONNET, "lab", "task-id-at-top-of-subagent-prompt", "Orchestrator that spawns a short research sub-agent per sample, all with the same instructions.", "Each sub-agent's system prompt begins with a unique task id, so no sub-agent can reuse another's prefix.", "an2 'Exact matching' and 'Place static content... at the beginning of your prompt.'")
def _(s, bad):
    rules, sp = corpus(s.rng, s.dom, 30000), toolspecs(s.rng, s.dom, 5)
    for task in range(10):
        tid = s.nid("task")
        sysm = [T((f"Task {tid}.\n\n" if bad else "") + rules, EPH)]
        a_loop(s, lambda m: areq(SONNET, sysm, atools(sp), m), [], sp, turns=1, steps=(1, 2), size=(400, 1200))
        s.wait(10, 60)

@defect("anthropic", OPUS, "support", "prewarm-keyed-on-placeholder", "Support widget that keeps the cache warm with a scheduled max_tokens 0 request every four and a half minutes.", "The warmer uses top-level automatic caching, so its entry ends at the placeholder message; real requests, which mark the system prompt and arrive over 5 minutes apart, never hit it.", "an2 'Pre-warming the cache': automatic caching 'places the breakpoint on the last block, which here is the placeholder'.")
def _(s, bad):
    rules = corpus(s.rng, s.dom, 30000)
    events = [(i * 270.0, "warm") for i in range(20)]
    t = 100.0
    for i in range(9):
        events.append((t, "real")); t += s.rng.uniform(420, 640)
    for t, kind in sorted(events):
        if kind == "warm":
            r = {"model": OPUS, "max_tokens": 0, "system": [T(rules, None if bad else EPH)], "messages": [{"role": "user", "content": "warmup"}]}
            if bad: r["cache_control"] = dict(EPH)
        else:
            r = {"model": OPUS, "max_tokens": 900, "system": [T(rules, EPH)], "messages": [{"role": "user", "content": question(s.rng, s.dom)}]}
        s.send(r, at=t)

@defect("anthropic", SONNET, "code", "model-switching-mid-conversation", "Agent with a router that picks Opus or Sonnet for each step of one conversation.", "Caches are per model, so every switch rebuilds or falls behind on the prefix; even running the whole conversation on Opus would be cheaper.", "oa2 settings table, model row: 'A different model can use different weights and caching behavior' (the Anthropic page does not say it outright; its minimums and prices are per model).")
def _(s, bad):
    sysm, sp = corpus(s.rng, s.dom, 26000), toolspecs(s.rng, s.dom, 6)
    n = [0]
    def mk(m):
        n[0] += 1
        return areq((SONNET if n[0] % 2 else OPUS) if bad else OPUS, sysm, atools(sp), m)
    a_loop(s, mk, [], sp, turns=3, steps=(4, 6), size=(3000, 6000))

@defect("anthropic", SONNET, "retail", "automatic-caching-on-one-off-suffix", "Single-turn document tagger that sends a long instruction prompt plus a different large document each time.", "Only top-level automatic caching is set, so the breakpoint lands on the unique document: every call writes everything and reads nothing.", "an2 'Common mistake': 'Automatic caching has the same problem... use an explicit breakpoint on block 5 instead.'")
def _(s, bad):
    rules = corpus(s.rng, s.dom, 30000)
    for i in range(15):
        msg = [{"role": "user", "content": blob(s.rng, s.dom, s.rng.randint(5000, 9000))}]
        r = {"model": SONNET, "max_tokens": 300, "system": [T(rules, None if bad else EPH)], "messages": msg}
        if bad: r["cache_control"] = dict(EPH)
        s.send(r); s.wait(10, 100)

# ---------- openai defects
@defect("openai", SOL, "support", "implicit-only-shared-prefix", "Single-turn ticket summariser in default implicit mode.", "The implicit write ends after the unique user message and no breakpoint follows the static developer message, so the shared prefix is never reusable.", "oa2 'A shared prefix is not always a cached prefix'.")
def _(s, bad):
    dev = corpus(s.rng, s.dom, 30000)
    for i in range(18):
        s.send({"model": SOL, "messages": [cdev(dev, not bad), {"role": "user", "content": blob(s.rng, s.dom, 1500)}]})
        s.wait(10, 120)

@defect("openai", SOL, "code", "explicit-mode-without-breakpoints", "Agent that switched to explicit mode to avoid write charges but never marked a block.", "Explicit mode with no prompt_cache_breakpoint disables caching altogether.", "oa2 'Explicit mode': 'When no explicit breakpoints are placed, the request does not use prompt caching or create cache writes.'")
def _(s, bad):
    dev, sp = corpus(s.rng, s.dom, 27000), toolspecs(s.rng, s.dom, 6)
    r_loop(s, lambda it: {"model": SOL, "prompt_cache_options": {"mode": "explicit" if bad else "implicit"}, "tools": rtools(sp), "input": it}, [{"role": "developer", "content": dev}], sp, turns=4)

@defect("openai", G54, "ops", "step-counter-in-first-user-message", "gpt-5.4 agent that shows the model its remaining step budget inside the original task message.", "The first user message is rewritten with a new counter before every call, so only the developer message and tools before it can be reused.", "oa2 'Preserve conversation history': 'Append new messages rather than rewriting earlier turns.'")
def _(s, bad):
    dev, sp = corpus(s.rng, s.dom, 24000), toolspecs(s.rng, s.dom, 6)
    n = [0]
    def mk(it):
        it = copy.deepcopy(it); n[0] += 1
        if bad: it[1]["content"] += f"\n[steps used: {n[0]} of 40]"
        return {"model": G54, "prompt_cache_key": "ops-1", "tools": rtools(sp), "input": it}
    r_loop(s, mk, [{"role": "developer", "content": dev}], sp, turns=3, steps=(5, 6), k=(1, 1), size=(4000, 7000))

@defect("openai", G54, "retail", "tool-order-unstable", "gpt-5.4 assistant that collects tool definitions from a hash set on each request.", "Tool order changes between calls, so the prompt differs from the very first tokens.", "oa2 settings table, tools row: 'Changes tool names, descriptions, schemas, ordering'.")
def _(s, bad):
    dev, sp = corpus(s.rng, s.dom, 30000), toolspecs(s.rng, s.dom, 8)
    shuf = random.Random(7)
    def mk(m):
        order = list(sp)
        if bad: shuf.shuffle(order)
        return {"model": G54, "prompt_cache_key": "shop", "tools": ctools(order), "messages": m}
    m = [{"role": "system", "content": dev}]
    c_loop(s, mk, m, sp, turns=4)

@defect("openai", SOL, "legal", "reasoning-effort-flapping", "Responses agent that raises reasoning.effort for the first call of each turn and lowers it for tool follow-ups.", "Request-level reasoning.effort changes back and forth, rewriting hidden instructions ahead of the history; on GPT-5.6 the guide's configuration_update workaround is not offered, so effort should stay fixed.", "oa2 'Change reasoning effort...': 'changing that setting can rewrite instructions in the hidden system instructions'.")
def _(s, bad):
    dev, sp = corpus(s.rng, s.dom, 27000), toolspecs(s.rng, s.dom, 6)
    def mk(it):
        first = it[-1].get("role") == "user"
        return {"model": SOL, "reasoning": {"effort": ("high" if first else "low") if bad else "medium"}, "tools": rtools(sp), "input": it}
    r_loop(s, mk, [{"role": "developer", "content": dev}], sp, turns=5, steps=(2, 3), size=(1500, 3500))

@defect("openai", G54, "travel", "retention-too-short", "gpt-5.4 itinerary assistant with replies arriving 15 to 28 minutes apart.", "prompt_cache_retention is set to in_memory (about 5 to 10 idle minutes), so each turn starts cold; 24h is supported on gpt-5.4.", "oa2 'Cache lifetime' (Earlier models): 'in_memory: Entries typically remain active for around 5 to 10 minutes of inactivity'.")
def _(s, bad):
    dev, sp = corpus(s.rng, s.dom, 40000), toolspecs(s.rng, s.dom, 5)
    m = [{"role": "system", "content": dev}]
    c_loop(s, lambda m: {"model": G54, "prompt_cache_key": "trip", "prompt_cache_retention": "in_memory" if bad else "24h", "tools": ctools(sp), "messages": m}, m, sp, turns=8, steps=(0, 1), turn_gap=(900, 1680))

@defect("openai", SOL, "ops", "history-after-explicit-breakpoint", "Tool-heavy agent in explicit mode with its only breakpoint on the developer message.", "Everything after the developer message, a growing tool history, is billed uncached on every call.", "oa2 'Explicit mode': 'Content after the last selected breakpoint is processed at the uncached input-token rate'.")
def _(s, bad):
    dev, sp = corpus(s.rng, s.dom, 24000), toolspecs(s.rng, s.dom, 6)
    r_loop(s, lambda it: {"model": SOL, "prompt_cache_options": {"mode": "explicit" if bad else "implicit"}, "tools": rtools(sp), "input": it}, [rdev(dev, True)], sp, turns=3, steps=(5, 6), size=(2500, 5000))

@defect("openai", SOL, "edu", "growing-single-message", "Study assistant that keeps the whole transcript inside one user message string.", "Each call extends the same message, so the previous message end is now mid-message and cannot be looked up; every call rewrites the transcript.", "oa2 'Extending a message can prevent reuse of its cached prefix'.")
def _(s, bad):
    dev = corpus(s.rng, s.dom, 24000)
    transcript, chat = "", []
    for turn in range(14):
        q = f"Student: {question(s.rng, s.dom)}\nMaterial:\n{blob(s.rng, s.dom, 3000)}\n"
        transcript += q; chat.append({"role": "user", "content": q})
        msgs = [{"role": "user", "content": transcript}] if bad else chat
        s.send({"model": SOL, "messages": [cdev(dev, True)] + msgs})
        a = answer(s.rng, s.dom)
        transcript += f"Tutor: {a}\n"; chat.append({"role": "assistant", "content": a})
        s.wait(40, 200)

@defect("openai", SOL, "code", "rolling-summary-regenerated", "Agent that re-summarises older turns on every call and puts the fresh summary right after the developer message.", "From the third turn the summary text changes on every turn ahead of the recent history, so only the developer prefix can ever be reused.", "oa2 'Preserve conversation history': 'Summarization... can change the prefix and reset cache reuse.'")
def _(s, bad):
    dev, sp = corpus(s.rng, s.dom, 24000), toolspecs(s.rng, s.dom, 5)
    head = rdev(dev, True)
    turns = []
    for turn in range(9):
        cur = [{"role": "user", "content": question(s.rng, s.dom)}]
        summ = "Summary of earlier turns: " + " ".join(answer(s.rng, s.dom) for _ in range(3))
        def mk():
            if bad and len(turns) > 2:
                it = [head, {"role": "user", "content": summ}] + [x for t in turns[-2:] for x in t] + cur
            else:
                it = [head] + [x for t in turns for x in t] + cur
            return {"model": SOL, "tools": rtools(sp), "input": it}
        for _ in range(2):
            s.send(mk()); s.r_tool_round(cur, sp, 1, (2500, 5000)); s.wait(4, 20)
        s.send(mk()); cur.append({"role": "assistant", "content": answer(s.rng, s.dom)})
        turns.append(cur); s.wait(30, 120)

@defect("openai", G54, "lab", "random-prompt-cache-key", "gpt-5.4 agent that generates a new prompt_cache_key for every request.", "A per-request key defeats cache routing for requests that share a prefix.", "oa2 'Prompt cache keys': 'On models before GPT-5.6, use a stable prompt_cache_key... Keep related requests on the same prompt_cache_key so they can reuse its cache.'")
def _(s, bad):
    dev, sp = corpus(s.rng, s.dom, 40000), toolspecs(s.rng, s.dom, 6)
    m = [{"role": "system", "content": dev}]
    keys = random.Random(9)
    c_loop(s, lambda m: {"model": G54, "prompt_cache_key": f"req-{keys.getrandbits(48):012x}" if bad else "lab-agent", "tools": ctools(sp), "messages": m}, m, sp, turns=4)

# ================================================================== cost model (from the docs, used only to check labels)
PRICE = {SONNET: 2.0, OPUS: 4.0, HAIKU: 0.1, SOL: 5.0, G54: 2.5}   # relative input price
READ = {SONNET: 0.05, OPUS: 0.05, HAIKU: 0.1, SOL: 0.1, G54: 0.1}
J = lambda o: json.dumps(o, separators=(",", ":"))
def strip(o):
    return {k: v for k, v in o.items() if k not in ("cache_control", "prompt_cache_breakpoint")}
def H_(prev, x): return hashlib.sha1((prev + x).encode()).hexdigest()

def anthropic_cost(lines):
    store, out = {}, []   # hash -> [written_at, expires, ttl]
    for ln in lines:
        r, now = ln["request"], ln["at"]; model = r["model"]
        blocks = []  # (serialised, tokens, marker_ttl, kind)
        def add(level, role, b, marker=None):
            tok = 1500 if b.get("type") == "image" else len(J(strip(b))) // 4
            if b.get("type") == "tool_result" and isinstance(b.get("content"), list):
                tok = sum(1500 if c["type"] == "image" else len(c["text"]) // 4 for c in b["content"])
            m = b.get("cache_control") or marker
            blocks.append((level + role + J(strip(b)), tok, (3600 if m.get("ttl") == "1h" else 300) if m else None, b.get("type")))
        for t in r.get("tools", []): add("T", "", t)
        sysm = r.get("system", [])
        for b in ([T(sysm)] if isinstance(sysm, str) else sysm): add("S", "", b)
        nsys = len(blocks)
        for m in r["messages"]:
            c = m["content"]
            for b in ([T(c)] if isinstance(c, str) else c): add("M", m["role"], b)
        flags = J([r.get("tool_choice", {"type": "auto"}), r.get("thinking"), r.get("output_config"), '"image"' in J(r["messages"])])
        h, hs, cum, total = model, [], [], 0
        for i, (x, tok, _, _) in enumerate(blocks):
            if i == nsys: h = H_(h, flags)
            h = H_(h, x); total += tok; hs.append(h); cum.append(total)
        bps = {i: b[2] for i, b in enumerate(blocks) if b[2]}
        if r.get("cache_control"):
            bps.setdefault(len(blocks) - 1, 3600 if r["cache_control"].get("ttl") == "1h" else 300)
        pos, p, last = [], 0, None
        for b in blocks:
            if not (b[3] in ("tool_use", "tool_result") and b[3] == last): p += 1
            last = b[3]; pos.append(p)
        hit = -1
        for bp in sorted(bps, reverse=True):
            for i in range(bp, -1, -1):
                if pos[bp] - pos[i] >= 20: break
                e = store.get(hs[i])
                if e and e[0] < now - 0.5 and now <= e[1]:
                    hit = max(hit, i); break
        A = cum[hit] if hit >= 0 else 0
        if hit >= 0: store[hs[hit]][1] = now + store[hs[hit]][2]
        cost, done = A * READ[model], A
        for i in sorted(bps):
            if cum[i] < 512: continue
            ttl = bps[i]
            if cum[i] > done:
                cost += (cum[i] - done) * (2.0 if ttl == 3600 else 1.25); done = cum[i]
            e = store.get(hs[i])
            if e and now <= e[1]: e[1] = max(e[1], now + e[2])
            else: store[hs[i]] = [now, now + ttl, ttl]
        cost += total - done
        out.append(cost * PRICE[model])
    return out

def openai_cost(lines):
    store, out = {}, []
    for ln in lines:
        r, now = ln["request"], ln["at"]; model = r["model"]
        blocks = [("tool" + J(t), len(J(t)) // 4, False, None) for t in r.get("tools", [])]
        items = ([{"role": "developer", "content": r["instructions"]}] if "instructions" in r else []) + r.get("messages", r.get("input", []))
        initial_dev_end = None; in_dev = True
        for n, it in enumerate(items):
            role = it.get("role") or it["type"]
            c = it.get("content")
            parts = c if isinstance(c, list) else [it if c is None else {"text": c}]
            nxt = items[n + 1] if n + 1 < len(items) else {}
            toolish = role in ("tool", "function_call_output")
            elig = role == "user" or (toolish and (nxt.get("role") or nxt.get("type")) not in ("tool", "function_call_output")) \
                   or (role in ("developer", "system") and in_dev and nxt.get("role") not in ("developer", "system"))
            for k, b in enumerate(parts):
                x = role + J(strip(b)).replace('"input_text"', '"text"')
                blocks.append((x, len(b.get("text", J(b))) // 4, "prompt_cache_breakpoint" in b,
                               ("end" if elig else None) if k == len(parts) - 1 else None))
            if in_dev and role in ("developer", "system") and nxt.get("role") not in ("developer", "system"): initial_dev_end = len(blocks) - 1
            if role not in ("developer", "system"): in_dev = False
        key = model + str(r.get("prompt_cache_key")) + J(r.get("reasoning"))
        total = sum(b[1] for b in blocks)
        if model == SOL:
            mode = r.get("prompt_cache_options", {}).get("mode", "implicit")
            h, hs, cum, t = key, [], [], 0
            for x, tok, _, _ in blocks:
                h = H_(h, x); t += tok; hs.append(h); cum.append(t)
            explicit = [i for i, b in enumerate(blocks) if b[2]]
            writes, look = set(explicit), set(explicit)
            if mode == "implicit":
                ends = [i for i, b in enumerate(blocks) if b[3] == "end"]
                if ends: writes.add(ends[-1]); look.update(ends[-21:])
                if initial_dev_end is not None: look.add(initial_dev_end)
            A, hit = 0, None
            for i in sorted(look, reverse=True):
                e = store.get(hs[i])
                if e and e[0] < now - 0.5 and now <= e[1]:
                    A, hit = cum[i], i; break
            if hit is not None: store[hs[hit]][1] = now + 1800
            cost, done = A * 0.1, A
            for i in sorted(writes):
                if cum[i] < 1024: continue
                if cum[i] > done: cost += (cum[i] - done) * 1.25; done = cum[i]
                if hs[i] not in store or store[hs[i]][1] < now: store[hs[i]] = [now, now + 1800]
                else: store[hs[i]][1] = now + 1800
            cost += total - done
        else:  # earlier models: implicit breakpoints at regular intervals, no write charge
            text = "".join(b[0] for b in blocks); step = 2048 * 4
            ttl = 600 if r.get("prompt_cache_retention") == "in_memory" else 3600
            h, A = key, 0
            for j in range(step, len(text) + 1, step):
                h = H_(h, text[j - step:j]); e = store.get(h)
                if e and e[0] < now - 0.5 and now <= e[1]: A = j // 4
                if not e or e[1] < now: store[h] = [now, now + ttl]
                else: e[1] = now + ttl
            cost = A * 0.1 + max(0, total - A)
        out.append(cost * PRICE[model])
    return out

# ================================================================== write
def build(spec, seed, *args):
    s = S(seed, spec["provider"], spec["dom"])
    spec["f"](s, *args)
    s.lines.sort(key=lambda l: l["at"])   # stable
    base = 0
    for l in s.lines: l["at"] = round(l["at"] + base, 2)
    return s.lines

def report():
    for e in json.load(open(os.path.join(HERE, "index.json"))):
        lines = [json.loads(l) for l in open(os.path.join(HERE, "sessions", e["id"] + ".jsonl"))]
        a = e["provider"] == "anthropic"
        c = (anthropic_cost if a else openai_cost)(lines)
        base = sum(len(J(l["request"])) // 4 * PRICE[l["request"]["model"]] for l in lines)
        print(e["id"], e["provider"][:1], e["calls"], f"{sum(c)/base:.2f}", e["class"] or e["what"][:60], e["first_bad_call"] or "")

def main():
    assert len(H) == 30 and len(BAD) == 30, (len(H), len(BAD))
    out = os.path.join(HERE, "sessions")
    shutil.rmtree(out, ignore_errors=True); os.makedirs(out)
    index = []
    order_rng = random.Random(20261227)
    for prefix, specs in (("h", H), ("d", BAD)):
        order = list(range(30)); order_rng.shuffle(order)
        for n, k in enumerate(order, 1):
            spec = specs[k]; sid = f"{prefix}{n:02d}"; seed = 1000 + k + (500 if prefix == "d" else 0)
            costf = anthropic_cost if spec["provider"] == "anthropic" else openai_cost
            first_bad, why, cls = None, spec["why"], None
            if prefix == "h":
                lines = build(spec, seed)
            else:
                lines, good = build(spec, seed, True), build(spec, seed, False)
                cb, cg = costf(lines), costf(good)
                assert len(cb) == len(cg), (sid, spec["cls"], len(cb), len(cg))
                ratio = sum(cb) / sum(cg)
                assert ratio >= 1.05, (sid, spec["cls"], ratio)
                first_bad = next(i + 1 for i, (b, g) in enumerate(zip(cb, cg)) if b > g * 1.1 + 1e-9)
                why += f" Estimated input cost {ratio:.2f}x the corrected session."
                cls = spec["cls"]
            with open(os.path.join(out, sid + ".jsonl"), "w") as fh:
                for l in lines: fh.write(json.dumps(l) + "\n")
            e = {"id": sid, "healthy": prefix == "h", "provider": spec["provider"], "model": spec["model"], "calls": len(lines),
                 "what": spec["what"], "why": why, "class": cls, "first_bad_call": first_bad, "doc": spec["doc"]}
            index.append(e)
    index.sort(key=lambda e: (e["id"][0] != "h", e["id"]))
    with open(os.path.join(HERE, "index.json"), "w") as fh: json.dump(index, fh, indent=1)

if __name__ == "__main__":
    main()
    if "--report" in __import__("sys").argv: report()
