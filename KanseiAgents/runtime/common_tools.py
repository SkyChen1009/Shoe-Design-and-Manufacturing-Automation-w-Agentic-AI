"""
Tools every agent has, whatever its job: talk to the user, keep notes, ask
the admin, and ask another agent for help (agents/lead/agent.md: "An agent
that needs another agent's help asks it directly").

Loaded by mcp_server.py before the agent's own tools.py.
"""
import json
import os
import sys
import time

_r = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _r)
import paths as P  # noqa: E402
import agent as A  # noqa: E402
import jobs  # noqa: E402
import skills  # noqa: E402
from mcp_server import tool  # noqa: E402

SID = os.environ.get("KANSEI_SESSION", "")
ME = os.environ.get("KANSEI_AGENT", "")

# who may ask whom (agents/lead/agent.md, "Working with the other agents")
MAY_ASK = {"lead": ("translator", "trend", "mesh", "visual"),
           "translator": ("trend",),
           "mesh": ("visual",),
           "visual": ("translator",)}   # a photo whose appearance is incomplete (admin, 2026-11-04)


LOADED = set()     # skills loaded in THIS run (one MCP server per run): a tool
                   # may refuse to work before its skill is read


@tool("Load one of your skills: its full instructions. Do this before doing "
      "the job it describes.", {"name": "the skill's name"})
def load_skill(name):
    out = skills.load(ME, name)
    LOADED.add(name)
    return out


@tool("""Show the user a message in the studio assistant panel. Plain, friendly
English, one or two short sentences, about what is happening for THEM. Never
show a reading, queries, costs, tool or agent names, or anything meant for the
admin.""", {"text": "the message"})
def tell_user(text):
    A.emit(SID, "say", text=str(text)[:400], agent=ME)
    return "shown"


@tool("Keep a note for later runs in this session (they do not see this run).",
      {"text": "the note"})
def note(text):
    st = A.state(SID)
    A.update(SID, notes=(st.get("notes") or [])[-29:] + [f"{ME}: {str(text)[:300]}"])
    return "noted"


@tool("""Ask the admin to decide something you may not do yourself
(cost-and-consent): what should run, roughly what it costs, why. Nothing runs
until the admin approves.""",
      {"action": "what should run", "cost": "rough cost", "reason": "why it is needed"})
def request_approval(action, cost, reason):
    # the same open request (another user, the same root) is asked once
    try:
        with open(P.APPROVALS, encoding="utf-8") as f:
            for line in f:
                old = json.loads(line)
                if old.get("status") == "open" and old.get("action", "").strip().lower() \
                        == str(action).strip().lower():
                    return f"already asked the admin on {old['time']}; nothing has run"
    except (OSError, ValueError):
        pass
    rec = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "session": SID, "agent": ME,
           "action": action, "cost": cost, "reason": reason, "status": "open"}
    os.makedirs(os.path.dirname(P.APPROVALS), exist_ok=True)
    with open(P.APPROVALS, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    A.emit(SID, "trace", agent=ME, approval=rec)
    return "recorded for the admin; nothing has run"


def _check_ask(agent):
    if agent not in MAY_ASK.get(ME, ()):
        raise PermissionError(f"{ME} may ask only {list(MAY_ASK.get(ME, ()))}")


if ME in MAY_ASK:
    @tool("""Ask another agent to do a job and WAIT for its answer (its final
    note). Say exactly what you need: what, for which root / feature /
    reading / file, with which limits, and what it should report back. For
    work that takes minutes, use `dispatch` instead.""",
          {"agent": f"one of {list(MAY_ASK[ME])}", "task": "the job, in full"})
    def ask_agent(agent, task):
        _check_ask(agent)
        return {"agent": agent, "answer": A.run(agent, f"Asked by the {ME} agent:\n\n{task}", SID)}

    @tool("""Start another agent on a job in the background and return at once
    with its job key; `wait_job` / `job_status` give its state and, when done,
    its final note. Use for work that takes minutes.""",
          {"agent": f"one of {list(MAY_ASK[ME])}", "task": "the job, in full",
           "label?": "a short label for your own bookkeeping"})
    def dispatch(agent, task, label=""):
        _check_ask(agent)
        if agent == "mesh":
            # one design run per session (2026-11-02: the Lead, woken by an
            # unrelated job_done, dispatched Mesh again and paid twice)
            for n in sorted(os.listdir(P.JOBS)) if os.path.isdir(P.JOBS) else []:
                st = jobs.status(n[:-5]) if n.endswith(".json") else {}
                a_ = st.get("args") or {}
                if a_.get("agent") == "mesh" and a_.get("sid") == SID and st.get("state") in jobs.LIVE:
                    return {"job": st.get("key") or n[:-5], "already_running": True}
        key = f"agent_{agent}_{SID[:8]}_{int(time.time() * 1000)}"
        jobs.start("agent", key, agent=agent, sid=SID, label=label,
                   task=f"Asked by the {ME} agent:\n\n{task}")
        return {"job": key}


@tool("State of a background job (queued, running, done, error) and its result.",
      {"job": "the job key"})
def job_status(job):
    return jobs.status(os.path.basename(job))


@tool("Wait up to `seconds` (max 90) for a background job to end; returns its state then.",
      {"job": "the job key", "seconds?": ("integer", "default 60")})
def wait_job(job, seconds=60):
    end = time.time() + min(int(seconds or 60), 90)
    while True:
        st = jobs.status(os.path.basename(job))
        if st.get("state") not in jobs.LIVE or time.time() > end:
            return st
        time.sleep(3)
