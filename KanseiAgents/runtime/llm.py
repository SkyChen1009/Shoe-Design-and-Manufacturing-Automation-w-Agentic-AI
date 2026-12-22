"""
The one way any Kansei agent talks to Claude.

WHY A SUBPROCESS AND NOT THE SDK
The project runs on a Claude Pro subscription (decision, 2026-10-22). The
Anthropic SDK authenticates with a Console API key, which a Pro subscription
does not provide; the Claude Code CLI does accept the Pro login. So every call
goes through `claude -p` in headless mode. If the project later moves to an API
key, only this file changes -- callers see `ask()` / `ask_json()` either way.

ISOLATION
Each call runs with no tools, no MCP servers, no settings and no session
persistence, from a temporary working directory, so the project's CLAUDE.md
(written for a human-in-the-loop chat) never leaks into an agent's judgement.
`--bare` would be stricter but refuses the subscription login, so it is not
used.

COST
Pro usage is rate-limited per 5-hour window, not billed per token. Callers
should batch (many words per call) and cache results on disk, as the R4/R5
gates already do.
"""
import base64
import json
import os
import re
import shutil
import subprocess
import tempfile

# The model alias handed to `claude --model`. Override per run with the
# environment variable, e.g. KANSEI_CLAUDE_MODEL=sonnet.
DEFAULT_MODEL = os.environ.get("KANSEI_CLAUDE_MODEL", "opus")
TIMEOUT_S = 300

_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$")


class LLMError(RuntimeError):
    pass


class UsageLimit(LLMError):
    """The Pro login's usage window is spent (admin 2026-12-17: wait for the
    reset and go on, never stop on it). `resets_at`: epoch seconds, or None
    when the CLI's message gives no time."""

    def __init__(self, msg, resets_at=None):
        super().__init__(msg)
        self.resets_at = resets_at


_LIMIT = re.compile(r"usage limit|hit your (?:[\w-]+ )?limit|limit reached|limit will reset|"
                    r"out of (?:extra )?usage|rate_limit_error|too many requests", re.I)
_EPOCH = re.compile(r"\|(\d{10})\b")
_CLOCK = re.compile(r"resets?(?:\s+at)?\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)?", re.I)


def usage_limit(text, now=None):
    """(True, resets_at) when a CLI message says the usage limit is reached.
    resets_at is read from "...|<epoch>" or "resets 3pm" / "resets at 15:30"
    (local time, the next such time); None when the message gives none."""
    import time
    text = str(text or "")
    if not _LIMIT.search(text):
        return False, None
    m = _EPOCH.search(text)
    if m:
        return True, int(m.group(1))
    m = _CLOCK.search(text)
    if not m:
        return True, None
    h, mi, ap = int(m.group(1)), int(m.group(2) or 0), (m.group(3) or "").lower()
    if ap == "pm" and h < 12:
        h += 12
    if ap == "am" and h == 12:
        h = 0
    if h > 23 or mi > 59:
        return True, None
    now = time.time() if now is None else now
    t = time.localtime(now)
    at = time.mktime((t.tm_year, t.tm_mon, t.tm_mday, h, mi, 0, 0, 0, -1))
    if at <= now:
        at += 24 * 3600
    return True, int(at)


_NO_CREDIT = re.compile(r"credit_balance_exhausted|no credits remaining|insufficient_quota", re.I)


def out_of_credit(err):
    """The paid API account (OpenAI) has no money left. Its 429 looks like a
    busy server, but no retry helps until the admin adds credit."""
    return bool(_NO_CREDIT.search(str(err or "")))


def _fail(msg):
    """The error a failed call raises: UsageLimit when it is one."""
    hit, at = usage_limit(msg)
    raise (UsageLimit(msg, at) if hit else LLMError(msg))


def wait_for_usage(resets_at=None, on_wait=None, poll_s=900, probe_model="haiku"):
    """Block until the Pro login answers again: sleep to `resets_at` (when
    known), then probe with a tiny prompt; a probe still refused sleeps
    `poll_s` and tries again, with no limit (admin 2026-12-17). Any other
    failure is retried for an hour, then raised. `on_wait(until)` is told
    each time it goes to sleep (for a status file)."""
    import time
    other = 0
    while True:
        if resets_at and resets_at > time.time():
            if on_wait:
                on_wait(resets_at)
            time.sleep(resets_at - time.time() + 60)
        resets_at = None
        try:
            ask("Reply with the single word: ok", model=probe_model, timeout=120)
            return
        except UsageLimit as e:
            resets_at = e.resets_at if e.resets_at and e.resets_at > time.time() \
                else time.time() + poll_s
        except LLMError:
            other += 1
            if other > 12:
                raise
            resets_at = time.time() + 300


def _claude(wait=90):
    # waits out a Claude Code self-update: the CLI is gone for a few seconds
    # (2026-11-06; agent.claude_exe does the same for the agents)
    import time
    end = time.time() + wait
    exe = shutil.which("claude")
    while not exe and time.time() < end:
        time.sleep(3)
        exe = shutil.which("claude")
    if not exe:
        raise LLMError("the `claude` CLI is not on PATH -- install Claude Code "
                       "and log in with the Pro account")
    return exe


def ask(prompt, system="You are a precise assistant. Follow the instructions exactly.",
        model=None, timeout=TIMEOUT_S, json_schema=None, images=()):
    """One prompt in, the model's final text out. `images`: (bytes, mime)
    pairs shown to the model before the prompt (stream-json input, 2026-11-04:
    the poll reading looks at the user's picks instead of their text)."""
    if images:
        return _ask_with_images(prompt, system, model, timeout, images)
    cmd = [_claude(), "-p",
           "--system-prompt", system,
           "--tools", "",
           "--setting-sources", "",
           "--strict-mcp-config",
           "--no-session-persistence",
           "--output-format", "json",
           "--model", model or DEFAULT_MODEL]
    if json_schema is not None:
        cmd += ["--json-schema", json.dumps(json_schema)]
    with tempfile.TemporaryDirectory(prefix="kansei_llm_") as cwd:
        try:
            r = subprocess.run(cmd, input=prompt, capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=timeout, cwd=cwd)
        except subprocess.TimeoutExpired as e:
            raise LLMError(f"claude -p timed out after {timeout}s") from e
    if r.returncode != 0:
        _fail(f"claude -p exited {r.returncode}: {(r.stderr or r.stdout)[:400]}")
    try:
        env = json.loads(r.stdout)
    except ValueError as e:
        raise LLMError(f"unparseable CLI output: {r.stdout[:400]}") from e
    if env.get("is_error") or env.get("subtype", "success") != "success":
        _fail(f"claude -p reported an error: {str(env)[:400]}")
    if json_schema is not None and env.get("structured_output") is not None:
        return json.dumps(env["structured_output"])
    return (env.get("result") or "").strip()


def _ask_with_images(prompt, system, model, timeout, images):
    content = [{"type": "image", "source": {"type": "base64", "media_type": m,
                                            "data": base64.b64encode(b).decode()}}
               for b, m in images] + [{"type": "text", "text": prompt}]
    msg = {"type": "user", "message": {"role": "user", "content": content}}
    cmd = [_claude(), "-p", "--input-format", "stream-json",
           "--output-format", "stream-json", "--verbose",
           "--system-prompt", system, "--tools", "", "--setting-sources", "",
           "--strict-mcp-config", "--no-session-persistence",
           "--model", model or DEFAULT_MODEL]
    with tempfile.TemporaryDirectory(prefix="kansei_llm_") as cwd:
        try:
            r = subprocess.run(cmd, input=json.dumps(msg) + "\n", capture_output=True,
                               text=True, encoding="utf-8", errors="replace",
                               timeout=timeout, cwd=cwd)
        except subprocess.TimeoutExpired as e:
            raise LLMError(f"claude -p timed out after {timeout}s") from e
    if r.returncode != 0:
        _fail(f"claude -p exited {r.returncode}: {(r.stderr or r.stdout)[:400]}")
    for line in r.stdout.splitlines():
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if ev.get("type") == "result":
            if ev.get("is_error") or ev.get("subtype", "success") != "success":
                _fail(f"claude -p reported an error: {str(ev)[:400]}")
            return (ev.get("result") or "").strip()
    raise LLMError(f"no result in the CLI output: {r.stdout[-400:]}")


def ask_json(prompt, **kw):
    """`ask()` and parse the reply as JSON (markdown fences tolerated)."""
    text = _FENCE.sub("", ask(prompt, **kw).strip())
    try:
        return json.loads(text)
    except ValueError as e:
        raise LLMError(f"model did not return JSON: {text[:300]}") from e
