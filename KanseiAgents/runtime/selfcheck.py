"""
Self-iteration for any agent (admin 2026-12-17: "agent 必須有自我迭代的能力，
也就是要做到完整才能提交給我"; the Translator first, the Lead later).

An agent does the work; it does not decide on its own that the work is done.
A task declares what "done" means as a list of checks, each run by a judge
panel or a tool -- never by the agent that did the work -- and each failure
comes back with its evidence and what to fix. The agent fixes and reviews
again, as often as it takes. Submitting is refused until the last review
passed on exactly the state being submitted.

Why this shape (doc/eval/yourtake_consensus_handoff.md, "補充"):
  * revising on feedback improves work (Self-Refine, Madaan et al. 2023;
    Reflexion, Shinn et al. 2023), but a model correcting itself without
    reliable outside feedback does not (Huang et al., ICLR 2024; Kamoi et al.,
    TACL 2024) and favours its own output (Panickssery et al. 2024): so the
    checks run outside the agent, verified with tools (CRITIC, Gou et al. 2024);
  * a checklist of yes/no items gives feedback the agent can act on (TICK,
    Cook et al. 2024);
  * lessons are written down and read in the next run (Reflexion);
  * "relax when it is too hard, without drifting far": hard constraints are
    never relaxed, soft ones step down an ordered ladder one level at a time
    (constraint hierarchies, Borning et al. 1992; partial constraint
    satisfaction, Freuder & Wallace 1992), and only when the check is stuck --
    PATIENCE fix attempts without progress (early stopping's patience,
    Prechelt 1998) or the task saying the supply is exhausted.

A task (e.g. agents/translator/reference_set.py) builds a `Task` and registers
it in TASKS by name; the common tools `self_review`, `relax_check` and
`add_lesson` (common_tools.py) then work for any agent on any task.

The record lives in the task's own state, under st["selfcheck"]:
  levels    check -> index into its ladder (0 = as planned)
  rounds    every review: when, the state's signature, each check's result
  stall     check -> {"best": score, "attempts": n}
  relaxed   every relaxation: check, from, to, deviation, why, when
  passed    the signature the last fully passing review was run on
  lessons   what failed and what fixed it, in the agent's words
"""
import json
import os
import time

PATIENCE = 3        # fix attempts without progress before a soft check may relax

TASKS = {}          # name -> "module" whose import registers it (lazy)


class Check:
    """One item of a task's definition of done.
    levels: [(name, params, deviation)] -- level 0 is the plan; each later
    one a bounded relaxation, its deviation said in words for the result
    page. hard: never relaxed. basis: what the method rests on."""

    def __init__(self, cid, title, basis, levels, hard=False, paid=False):
        self.id, self.title, self.basis = cid, title, basis
        self.levels, self.hard, self.paid = levels, hard, paid


class Task:
    """load(target) -> st; save(st); run(st, check, params) -> result dict
    {"ok": bool, "score": number (higher is better), "detail": ..., "fix": str};
    signature(st) -> str of what a review looks at; exhausted(st, check) ->
    True when the task can show the supply for that check is used up;
    editable(st) -> raises when the target may not be changed now."""

    def __init__(self, name, checks, load, save, run, signature,
                 exhausted=lambda st, check: False, editable=lambda st: None):
        self.name, self.checks = name, checks
        self.load, self.save, self.run, self.signature = load, save, run, signature
        self.exhausted, self.editable = exhausted, editable
        self.by_id = {c.id: c for c in checks}


def task(name):
    if name not in TASKS:
        raise ValueError(f"unknown task {name!r}; known: {sorted(TASKS)}")
    t = TASKS[name]
    if isinstance(t, str):                 # registered lazily by module name
        import importlib
        importlib.import_module(t)
        t = TASKS[name]
    return t


def record(st):
    return st.setdefault("selfcheck", {"levels": {}, "rounds": [], "stall": {},
                                       "relaxed": [], "passed": None, "lessons": []})


def level(st, check):
    """(index, name, params) of a check's current level."""
    i = record(st)["levels"].get(check.id, 0)
    name, params, _dev = check.levels[i]
    return i, name, params


def review(t, st):
    """Run every check in order; the paid ones only once all free ones pass
    (no money on a set that must change anyway). Counts a fix attempt for a
    failing check only when the state changed since the last review."""
    rec = record(st)
    sig = t.signature(st)
    last_sig = rec["rounds"][-1]["signature"] if rec["rounds"] else None
    out, blocked = {}, False
    for c in t.checks:
        i, name, params = level(st, c)
        if c.paid and blocked:
            out[c.id] = {"ok": None, "skipped": "runs once the checks before it pass"}
            continue
        r = dict(t.run(st, c, params))
        r.update(level=name, hard=c.hard)
        out[c.id] = r
        if not r["ok"]:
            blocked = True
            s = rec["stall"].setdefault(c.id, {"best": None, "attempts": 0})
            score = r.get("score")
            if s["best"] is None or (score is not None and score > s["best"]):
                s["best"], s["attempts"] = score, 0
            elif sig != last_sig:
                s["attempts"] += 1
        else:
            rec["stall"].pop(c.id, None)
    passed = all(r["ok"] for r in out.values())
    rec["rounds"].append({"n": len(rec["rounds"]) + 1, "time": time.strftime("%Y-%m-%d %H:%M:%S"),
                          "signature": sig, "passed": passed,
                          "results": {k: {x: v.get(x) for x in ("ok", "level", "score", "detail")}
                                      for k, v in out.items()}})
    rec["passed"] = sig if passed else None
    failing = {k: v for k, v in out.items() if v["ok"] is False}
    return {"passed": passed, "round": len(rec["rounds"]), "results": out,
            "may_relax": [k for k in failing if may_relax(t, st, k)[0]],
            "next": ("submit" if passed else
                     "fix what failed (each result says how), then self_review again")}


def may_relax(t, st, cid):
    """(allowed, why) for stepping a check one level down."""
    c = t.by_id.get(cid)
    if not c:
        return False, f"no check {cid!r}"
    if c.hard:
        return False, f"{cid} is a hard condition: it is never relaxed"
    rec = record(st)
    i = rec["levels"].get(cid, 0)
    if i + 1 >= len(c.levels):
        return False, f"{cid} is at its last level ({c.levels[i][0]})"
    attempts = rec["stall"].get(cid, {}).get("attempts", 0)
    if attempts >= PATIENCE:
        return True, f"{attempts} fix attempts without progress"
    if t.exhausted(st, cid):
        return True, "the task shows the supply for it is used up"
    return False, (f"{cid} is not stuck yet: {attempts} of {PATIENCE} fix attempts without "
                   "progress (or the supply used up); keep fixing")


def relax(t, st, cid, reason):
    ok, why = may_relax(t, st, cid)
    if not ok:
        raise PermissionError(why)
    c = t.by_id[cid]
    rec = record(st)
    i = rec["levels"].get(cid, 0)
    rec["levels"][cid] = i + 1
    rec["stall"].pop(cid, None)
    rec["passed"] = None
    entry = {"check": cid, "from": c.levels[i][0], "to": c.levels[i + 1][0],
             "deviation": c.levels[i + 1][2], "because": why, "agent_reason": str(reason)[:300],
             "time": time.strftime("%Y-%m-%d %H:%M:%S")}
    rec["relaxed"].append(entry)
    return entry


def gate(t, st):
    """Submitting is allowed only on the exact state the last passing review saw."""
    rec = record(st)
    if not rec["passed"]:
        raise PermissionError("self_review has not passed: review, fix what fails, review again")
    if rec["passed"] != t.signature(st):
        raise PermissionError("the work changed after the last passing self_review: review again")


def add_lesson(st, text, shared_dir=None, task_name=""):
    """A lesson for later runs: in the task's state, and in a file shared by
    every target of the task (data/lessons/<task>.jsonl) so the next root or
    the next user's session starts with it."""
    entry = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "text": str(text)[:500]}
    record(st)["lessons"].append(entry)
    if shared_dir:
        os.makedirs(shared_dir, exist_ok=True)
        with open(os.path.join(shared_dir, f"{task_name}.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps(dict(entry, target=st.get("root") or st.get("id")),
                               ensure_ascii=False) + "\n")
    return entry


def shared_lessons(shared_dir, task_name, n=20):
    p = os.path.join(shared_dir, f"{task_name}.jsonl")
    if not os.path.exists(p):
        return []
    with open(p, encoding="utf-8") as f:
        rows = [json.loads(x) for x in f if x.strip()]
    return rows[-n:]


def brief(t, st):
    """For a status tool: where the self-review stands."""
    rec = record(st)
    last = rec["rounds"][-1] if rec["rounds"] else None
    return {"rounds": len(rec["rounds"]),
            "last": ({"passed": last["passed"],
                      "failing": [k for k, v in last["results"].items() if v["ok"] is False]}
                     if last else None),
            "levels": {c.id: c.levels[rec["levels"].get(c.id, 0)][0] for c in t.checks},
            "relaxed": [f"{r['check']}: {r['from']} -> {r['to']}" for r in rec["relaxed"]],
            "stall": rec["stall"], "lessons": [x["text"] for x in rec["lessons"][-5:]]}
