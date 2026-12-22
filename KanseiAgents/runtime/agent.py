"""
Run an agent: Claude in a loop with the agent's own tools, live in a user's
session (admin decision, 2026-10-30: the agents run while the user uses the
UI; the Python under agents/ is their tools, never a fixed sequence).

    import agent as A
    A.run("lead", "Event: the user picked 'classic'.", sid)

One run = one `claude -p` process (the Claude Pro login, see llm.py) whose
only MCP server is `mcp_server.py <agent>`: it sees its agent.md and the
catalogue of its skills, calls its tools, reads what they measured and decides
the next step until nothing is left to do now. Every run's transcript is kept
in data/agent_runs/ for the admin.

A SESSION is one user of the UI. Its state (data/sessions/<sid>.json) is what
the tools read and write; its event log (<sid>.events.jsonl) is what the UI
reads back, one JSON line each:
  user   what the user did (the UI's events)
  job    a background job an agent started has ended
  say    a message the agent wrote for the user
  ui     a screen the agent opened (poll, features, images, ...)
  trace  a tool call and its result -- the admin's view only
  status working / idle
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time

_r = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _r)
import paths as P  # noqa: E402
import skills  # noqa: E402

# Agents answer a user who is waiting: the faster model by default.
MODEL = os.environ.get("KANSEI_AGENT_MODEL", "sonnet")
TIMEOUT_S = 900
MCP_SERVER = os.path.join(_r, "mcp_server.py")
_SID = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
_LOCK = threading.Lock()


# ── a session's state and event log ────────────────────────────────────
def check_sid(sid):
    if not sid or not _SID.match(sid):
        raise ValueError(f"bad session id {sid!r}")
    return sid


def _file(sid, ext):
    return os.path.join(P.SESSIONS, check_sid(sid) + ext)


def state(sid):
    try:
        with open(_file(sid, ".json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def update(sid, **kw):
    with _LOCK:
        st = state(sid)
        st.update(kw)
        os.makedirs(P.SESSIONS, exist_ok=True)
        tmp = _file(sid, ".json.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(st, f, indent=1, ensure_ascii=False)
        os.replace(tmp, _file(sid, ".json"))
        return st


def emit(sid, kind, **data):
    os.makedirs(P.SESSIONS, exist_ok=True)
    line = json.dumps({"t": time.strftime("%H:%M:%S"), "kind": kind, **data},
                      ensure_ascii=False, default=str)
    with _LOCK, open(_file(sid, ".events.jsonl"), "a", encoding="utf-8") as f:
        f.write(line + "\n")


def report(sid, **event):
    """Tell the session's Lead something it must act on (admin, 2026-11-03:
    "visual 發現圖用不了，要通報給 lead agent"): written to REPORTS, handed to
    the Lead by the server's watcher (ui/server.py) as an `agent_report`."""
    os.makedirs(P.REPORTS, exist_ok=True)
    fn = os.path.join(P.REPORTS, f"{sid}_{time.time_ns()}.json")
    with open(fn + ".tmp", "w", encoding="utf-8") as f:
        json.dump({"sid": sid, **event}, f, ensure_ascii=False, default=str)
    os.replace(fn + ".tmp", fn)
    emit(sid, "trace", agent=event.get("source", ""), report=event)


def events(sid, after=0, kinds=None):
    """Events after line `after` (0-based count already read), with their index."""
    try:
        with open(_file(sid, ".events.jsonl"), encoding="utf-8") as f:
            lines = f.readlines()
    except OSError:
        return [], 0
    out = []
    for i, ln in enumerate(lines[after:], after):
        try:
            e = json.loads(ln)
        except ValueError:
            continue
        if kinds is None or e.get("kind") in kinds:
            out.append({"i": i, **e})
    return out, len(lines)


# ── one run ────────────────────────────────────────────────────────────
RUNTIME = """# You are live

You are the {agent} agent of Kansei Studio, running NOW, while an end user
uses the app. You act only through your tools; there is no other code behind
you that will do the work if you do not. Each time you are called you get what
just happened; do what it needs, then end your turn -- you will be called again
on the next event.

- Load a skill (`load_skill`) before doing the job it describes; follow it.
- Tool results are measurements and facts. Never contradict, round away or
  invent one. When a tool fails, read the error and decide: retry differently,
  tell the user, or ask the admin.
- Spending and anything that changes what every user sees follows the
  cost-and-consent rules; a tool refuses what needs the admin, and
  `request_approval` is how you ask.
- Be quick: the user is waiting. Do the first visible thing first.
- Your final text is a short note for the admin's log, not for the user.
"""


def system_prompt(agent):
    md = open(os.path.join(P.AGENTS, agent, "agent.md"), encoding="utf-8").read()
    return (RUNTIME.format(agent=agent.capitalize()) + "\n" + md
            + "\n\n## Your skills (load one with `load_skill` before doing its job)\n"
            + skills.prompt_block(agent))


def _cwd():
    # outside the project, so the project's CLAUDE.md (written for the admin's
    # chat with Claude Code) never reaches an agent
    d = os.path.join(tempfile.gettempdir(), "kansei_agent_cwd")
    os.makedirs(d, exist_ok=True)
    return d


def _short(x, n=300):
    s = x if isinstance(x, str) else json.dumps(x, ensure_ascii=False, default=str)
    return s if len(s) <= n else s[:n] + "…"


CLI_WAIT_S = 90        # Claude Code updates itself: the CLI is gone for a few
                       # seconds (2026-11-06 11:27:07-09 a design request fell
                       # in that gap and both the Lead and Mesh failed)


def claude_exe(wait=CLI_WAIT_S):
    """The `claude` CLI, waiting up to `wait` seconds for it to come back."""
    end = time.time() + wait
    while True:
        exe = shutil.which("claude")
        if exe or time.time() > end:
            return exe
        time.sleep(3)


class RunTimedOut(RuntimeError):
    """The run passed TIMEOUT_S and was stopped. Its tools saved what they
    did, so a background job may simply start the next run (2026-12-17)."""


class _NotStarted(RuntimeError):
    """The CLI exited before it said anything: it was not there to run."""


def run(agent, task, sid, model=None):
    """One agent run on `task` in session `sid`; returns its final note. A
    CLI that did not start (mid-update) is waited for and tried once more."""
    for attempt in (1, 2):
        exe = claude_exe()
        if not exe:
            raise RuntimeError("the `claude` CLI is not on PATH")
        try:
            return _run_once(agent, task, sid, model, exe)
        except (_NotStarted, FileNotFoundError) as e:   # gone between which() and start
            if attempt == 2:
                raise RuntimeError(f"{agent} run failed: {e}") from None
            emit(sid, "trace", agent=agent, note="the claude CLI did not start "
                 f"({_short(str(e), 160)}); trying again in 20 s")
            time.sleep(20)


def _run_once(agent, task, sid, model, exe):
    cfg = os.path.join(_cwd(), f"mcp_{agent}.json")
    with open(cfg, "w", encoding="utf-8") as f:
        json.dump({"mcpServers": {"kansei": {"command": sys.executable,
                                             "args": [MCP_SERVER, agent]}}}, f)
    # the prompt goes in a file: on Windows `claude` is a .cmd shim, and
    # cmd.exe cuts an argument at its first newline -- and every argument
    # after it (the tools were lost that way, 2026-10-30)
    sysp = os.path.join(_cwd(), f"system_{agent}.md")
    with open(sysp, "w", encoding="utf-8") as f:
        f.write(system_prompt(agent))
    cmd = [exe, "-p", "--system-prompt-file", sysp,
           "--tools", "", "--mcp-config", cfg, "--strict-mcp-config",
           "--allowedTools", "mcp__kansei", "--setting-sources", "",
           "--no-session-persistence", "--output-format", "stream-json", "--verbose",
           "--model", model or MODEL]
    # the run's deadline, so a tool can tell the agent how long it has left
    env = {**os.environ, "KANSEI_SESSION": sid, "KANSEI_AGENT": agent,
           "PYTHONIOENCODING": "utf-8", "KANSEI_RUN_DEADLINE": str(int(time.time() + TIMEOUT_S))}
    os.makedirs(os.path.join(P.AGENT_RUNS, time.strftime("%Y-%m-%d")), exist_ok=True)
    log = os.path.join(P.AGENT_RUNS, time.strftime("%Y-%m-%d"),
                       f"{time.strftime('%H%M%S')}_{agent}_{sid[:8]}.jsonl")
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, text=True, encoding="utf-8",
                         errors="replace", cwd=_cwd(), env=env)
    p.stdin.write(task)
    p.stdin.close()
    killed = []
    timer = threading.Timer(TIMEOUT_S, lambda: (killed.append(1), p.kill()))
    timer.start()
    final, err, started = "", None, False
    try:
        with open(log, "w", encoding="utf-8") as out:
            out.write(json.dumps({"agent": agent, "sid": sid, "task": task}) + "\n")
            for line in p.stdout:
                out.write(line)
                try:
                    m = json.loads(line)
                except ValueError:
                    continue
                started = True
                if m.get("type") == "assistant":
                    for c in m["message"].get("content", []):
                        if c.get("type") == "tool_use":
                            emit(sid, "trace", agent=agent,
                                 tool=c["name"].replace("mcp__kansei__", ""),
                                 input=_short(c.get("input"), 400))
                elif m.get("type") == "user":
                    for c in (m.get("message") or {}).get("content", []):
                        if isinstance(c, dict) and c.get("type") == "tool_result":
                            body = c.get("content")
                            if isinstance(body, list):
                                body = " ".join(x.get("text", "") for x in body
                                                if isinstance(x, dict))
                            emit(sid, "trace", agent=agent, result=_short(body, 400),
                                 error=bool(c.get("is_error")))
                elif m.get("type") == "result":
                    final = m.get("result") or ""
                    if m.get("is_error"):
                        err = final or m.get("subtype")
        p.wait()
    finally:
        timer.cancel()
    if p.returncode and not err:
        err = (p.stderr.read() or "")[:400] or f"exit {p.returncode}"
    import llm
    hit, resets_at = llm.usage_limit(err) if err else (False, None)
    if hit:      # the Pro usage window is spent: the caller decides whether to wait
        emit(sid, "trace", agent=agent, error=True, result=f"usage limit: {_short(err)}")
        raise llm.UsageLimit(f"{agent} run stopped by the Claude usage limit: {err}", resets_at)
    if killed:
        emit(sid, "trace", agent=agent, error=True, result=f"stopped after {TIMEOUT_S}s")
        raise RunTimedOut(f"{agent} run stopped after {TIMEOUT_S}s")
    if err and not started:
        raise _NotStarted(err)
    if err:
        emit(sid, "trace", agent=agent, error=True, result=f"run failed: {_short(err)}")
        raise RuntimeError(f"{agent} run failed: {err}")
    emit(sid, "trace", agent=agent, note=_short(final, 600))
    return final


# ── a session's inbox: events in, one agent run at a time ──────────────
class Inbox:
    """Events of one session go to `agent` in order. While a run is going,
    new events wait and are handed over together in the next run, so an agent
    never works on two things of one user at once."""

    def __init__(self, agent, brief):
        self.agent, self.brief = agent, brief     # brief(sid, events) -> task text
        self._q, self._busy, self._lock = {}, set(), threading.Lock()

    def post(self, sid, event):
        emit(sid, "job" if event.get("type") == "job_done" else "user", **event)
        with self._lock:
            self._q.setdefault(sid, []).append(event)
            if sid in self._busy:
                return
            self._busy.add(sid)
        threading.Thread(target=self._work, args=(sid,), daemon=True).start()

    def busy(self, sid):
        with self._lock:
            return sid in self._busy

    def _work(self, sid):
        while True:
            with self._lock:
                evs = self._q.pop(sid, [])
                if not evs:
                    self._busy.discard(sid)
                    emit(sid, "status", state="idle")
                    return
            emit(sid, "status", state="working", agent=self.agent)
            try:
                run(self.agent, self.brief(sid, evs), sid)
            except Exception as e:
                emit(sid, "say", text="Something went wrong on our side; "
                                      "please try that step again.", error=True)
                emit(sid, "trace", agent=self.agent, error=True,
                     result=f"{type(e).__name__}: {_short(str(e))}")
