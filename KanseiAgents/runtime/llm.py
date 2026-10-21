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
should batch (many words per call) and cache results on disk, as the R8/R9
gates already do.
"""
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


def _claude():
    exe = shutil.which("claude")
    if not exe:
        raise LLMError("the `claude` CLI is not on PATH -- install Claude Code "
                       "and log in with the Pro account")
    return exe


def ask(prompt, system="You are a precise assistant. Follow the instructions exactly.",
        model=None, timeout=TIMEOUT_S, json_schema=None):
    """One prompt in, the model's final text out."""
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
                               encoding="utf-8", timeout=timeout, cwd=cwd)
        except subprocess.TimeoutExpired as e:
            raise LLMError(f"claude -p timed out after {timeout}s") from e
    if r.returncode != 0:
        raise LLMError(f"claude -p exited {r.returncode}: "
                       f"{(r.stderr or r.stdout)[:400]}")
    try:
        env = json.loads(r.stdout)
    except ValueError as e:
        raise LLMError(f"unparseable CLI output: {r.stdout[:400]}") from e
    if env.get("is_error") or env.get("subtype", "success") != "success":
        raise LLMError(f"claude -p reported an error: {str(env)[:400]}")
    if json_schema is not None and env.get("structured_output") is not None:
        return json.dumps(env["structured_output"])
    return (env.get("result") or "").strip()


def ask_json(prompt, **kw):
    """`ask()` and parse the reply as JSON (markdown fences tolerated)."""
    text = _FENCE.sub("", ask(prompt, **kw).strip())
    try:
        return json.loads(text)
    except ValueError as e:
        raise LLMError(f"model did not return JSON: {text[:300]}") from e
