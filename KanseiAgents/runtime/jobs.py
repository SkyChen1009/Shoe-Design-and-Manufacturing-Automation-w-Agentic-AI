"""
Background work an agent starts and then watches.

An agent's job or a poll-set build takes minutes, longer than one agent turn, so the
agent's tool starts it here and returns at once; the agent then waits on it
with `wait_job` / `job_status` and decides what to do with the
result. Each job runs in its own process and records its state in
`data/sessions/jobs/<key>.json`, so it outlives the agent run that started it
and two agents asking for the same work share one job.

    key = jobs.start("agent", key, agent="translator", sid=sid, task="...")
    jobs.status(key)   # {"state": "queued" | "running" | "done" | "error", ...}

Kinds: "agent" (another agent's run, AGENT_SLOTS at a time),
"build_poll" (a poll set) and "refset" (a root's Your take reference set). A finished job with a session (`sid`) is reported
to that session's Lead as a job_done event (ui/server.py).
"""
import json
import os
import subprocess
import sys
import time

_r = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _r)
import paths as P  # noqa: E402

LIVE = ("queued", "running")


def _path(key):
    return os.path.join(P.JOBS, key + ".json")


def _write(key, st):
    os.makedirs(P.JOBS, exist_ok=True)
    tmp = _path(key) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, indent=1, default=str)
    os.replace(tmp, _path(key))


def status(key):
    try:
        with open(_path(key), encoding="utf-8") as f:
            st = json.load(f)
    except (OSError, ValueError):
        return {"state": "unknown"}
    if st.get("state") in LIVE and not _alive(st.get("pid", -1)):
        st.update(state="error", reason="the job's process died")
        _write(key, st)
    return st


def _alive(pid):
    import image_vetting as T
    return T._pid_alive(int(pid))


def start(kind, key, **args):
    """Start `kind` with `args` unless the same job is already live."""
    st = status(key)
    if st.get("state") in LIVE:
        return key
    st = {"key": key, "kind": kind, "args": args, "state": "queued",
          "started": time.strftime("%Y-%m-%d %H:%M:%S")}
    _write(key, st)
    try:
        os.unlink(_path(key)[:-5] + ".watch")      # the last run's waiters were told
    except OSError:
        pass
    log = open(os.path.join(P.JOBS, key + ".log"), "a", encoding="utf-8")
    flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | \
        getattr(subprocess, "CREATE_NO_WINDOW", 0)
    p = subprocess.Popen([sys.executable, os.path.abspath(__file__), key],
                         stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                         creationflags=flags, env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    st["pid"] = p.pid
    _write(key, st)
    return key


def watch(key, sid):
    """Another session waits on the same job (a second user on a root whose
    poll set is being built): it is told when the job ends, too. Kept beside
    the status file, which the job's own process rewrites."""
    if sid and sid not in watchers(key):
        with open(_path(key)[:-5] + ".watch", "a", encoding="utf-8") as f:
            f.write(sid + "\n")


def watchers(key):
    """Every session told when the job ends: the one that started it first."""
    st = status(key)
    out = [(st.get("args") or {}).get("sid")]
    try:
        with open(_path(key)[:-5] + ".watch", encoding="utf-8") as f:
            out += [x.strip() for x in f]
    except OSError:
        pass
    return [x for x in dict.fromkeys(out) if x]


def _processes():
    """{pid: (parent pid, command line)} of every process (Windows: CIM)."""
    r = subprocess.run(["powershell", "-NoProfile", "-Command",
                        "Get-CimInstance Win32_Process | Select-Object ProcessId,ParentProcessId,"
                        "CommandLine | ConvertTo-Json -Compress"],
                       capture_output=True, text=True, encoding="utf-8", timeout=60,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    rows = json.loads(r.stdout or "[]")
    return {int(x["ProcessId"]): (int(x["ParentProcessId"] or 0), x.get("CommandLine") or "")
            for x in (rows if isinstance(rows, list) else [rows])}


def stop(key, reason):
    """Stop a live job and everything it started (the agent's CLI, its tool
    server, Blender) -- but not another job it started, which runs on by
    itself (a design's parts, admin 2026-11-05). State "stopped": not a
    failure, and not reported to the Lead as one."""
    st = status(key)
    if st.get("state") not in LIVE:
        return False
    st.update(state="stopped", reason=reason, ended=time.strftime("%Y-%m-%d %H:%M:%S"))
    _write(key, st)                       # first: the watcher must not read a dead pid as an error
    procs = _processes()
    kids = {}
    for pid, (ppid, _c) in procs.items():
        kids.setdefault(ppid, []).append(pid)
    me = os.path.abspath(__file__)
    doomed, todo = [], [int(st.get("pid", -1))]
    while todo:
        pid = todo.pop()
        cmd = procs.get(pid, (0, ""))[1]
        if me.lower() in cmd.lower() and key not in cmd:
            continue                      # another job: it outlives this one
        doomed.append(pid)
        todo += kids.get(pid, [])
    for pid in reversed(doomed):          # the leaves first
        subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    _write(key, st)
    return True


# ── one writer at a time; a few agents at a time ───────────────────────
AGENT_SLOTS = 3        # background agent runs at once (Claude Pro usage limits)


def _take_turn(name, slots=1):
    """Wait for one of `slots` turns named `name`; returns the turn's file."""
    k = 0
    while True:
        p = os.path.join(P.JOBS, f"{name}.{k % slots}.turn")
        k += 1
        try:
            fd = os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode())
            os.close(fd)
            return p
        except FileExistsError:
            try:
                held = int(open(p).read().strip() or -1)
            except (OSError, ValueError):
                held = -1
            if not _alive(held):
                os.unlink(p)
                continue
            if k % slots == 0:
                time.sleep(3)


def _run(key):
    st = status(key)
    st["pid"] = os.getpid()
    a = st["args"]
    turn = None
    try:
        if st["kind"] == "agent":
            import agent as A
            turn = _take_turn("agent", AGENT_SLOTS)
            st["state"] = "running"
            _write(key, st)
            st["results"] = {"answer": A.run(a["agent"], a["task"], a["sid"])}
        elif st["kind"] == "build_poll":
            import poll
            st["state"] = "running"
            _write(key, st)
            s = poll.build(a["root"], want_n=a["n"])
            st["results"] = {"set": s["n"], "queries": s["queries"]}
        elif st["kind"] == "refset":
            # a root's Your take reference set (agents/translator/reference_set.py):
            # Translator runs one after another, each taking an agent slot
            import reference_set
            st["state"] = "running"
            _write(key, st)
            st["results"] = reference_set.run_job(a["root"],
                                                  take=lambda: _take_turn("agent", AGENT_SLOTS))
        elif st["kind"] == "parts":
            sys.path.insert(0, P.MESH)
            import parts
            st["state"] = "running"
            _write(key, st)
            st["results"] = parts.make(a["design"], a["image"], a["session"], a["root"], a["sig"])
        else:
            raise ValueError(f"unknown job kind {st['kind']!r}")
        st["state"] = "done"
    except Exception as e:
        st.update(state="error", reason=f"{type(e).__name__}: {str(e)[:300]}")
    finally:
        if turn:
            try:
                os.unlink(turn)
            except OSError:
                pass
    st["ended"] = time.strftime("%Y-%m-%d %H:%M:%S")
    _write(key, st)


if __name__ == "__main__":
    _run(sys.argv[1])
