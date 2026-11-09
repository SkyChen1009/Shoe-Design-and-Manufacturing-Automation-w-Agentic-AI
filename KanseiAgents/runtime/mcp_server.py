"""
An agent's tools, served to its `claude -p` loop over MCP (stdio).

    python runtime/mcp_server.py <agent>

loads the tools every agent has (`common_tools.py`) and `agents/<agent>/tools.py`,
and serves every function they registered with `@tool`. The agent loop (runtime/agent.py) starts this as the agent's only MCP
server, so an agent can call exactly its own tools and nothing else.

The protocol is small enough to speak directly -- newline-delimited JSON-RPC
2.0: initialize, tools/list, tools/call, ping -- so no MCP package is needed.

    from mcp_server import tool

    @tool("What the tool does, for the agent.",
          {"root": "the kansei root"})            # params: name -> description
    def poll_status(root): ...

A param is a required string unless its description says otherwise:
`{"n": ("integer", "set number")}`, and a trailing "?" on the name makes it
optional (`"note?"`). The return value is sent back as JSON text; an exception
comes back as a tool error the agent can read and act on.
"""
import importlib.util
import inspect
import json
import os
import sys
import traceback

_r = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _r)
import paths as P  # noqa: E402

TOOLS = {}
# run as a script, this module is __main__: a tools.py that imports
# mcp_server must get THIS module (and this TOOLS), not a second copy
sys.modules.setdefault("mcp_server", sys.modules[__name__])


def tool(description, params=None):
    def wrap(fn):
        props, required = {}, []
        for name, spec in (params or {}).items():
            optional = name.endswith("?")
            name = name.rstrip("?")
            kind, desc = spec if isinstance(spec, tuple) else ("string", spec)
            props[name] = ({"type": kind, "description": desc} if kind != "array" else
                           {"type": "array", "items": {"type": "string"}, "description": desc})
            if not optional:
                required.append(name)
        TOOLS[fn.__name__] = {
            "fn": fn,
            "spec": {"name": fn.__name__, "description": inspect.cleandoc(description),
                     "inputSchema": {"type": "object", "properties": props,
                                     "required": required}}}
        return fn
    return wrap


def load(agent):
    """The tools every agent has (common_tools.py), then the agent's own."""
    os.environ.setdefault("KANSEI_AGENT", agent)
    import common_tools  # noqa: F401
    p = os.path.join(P.AGENTS, agent, "tools.py")
    if os.path.exists(p):
        spec = importlib.util.spec_from_file_location(f"{agent}_tools", p)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)


def _image(path, side=768):
    """A picture for the agent, downscaled: it judges a look, not pixels."""
    import base64
    from io import BytesIO
    from PIL import Image
    im = Image.open(path).convert("RGB")
    im.thumbnail((side, side))
    buf = BytesIO()
    im.save(buf, "JPEG", quality=80)
    return {"type": "image", "data": base64.b64encode(buf.getvalue()).decode(),
            "mimeType": "image/jpeg"}


def _reply(mid, result=None, error=None):
    msg = {"jsonrpc": "2.0", "id": mid}
    if error:
        msg["error"] = error
    else:
        msg["result"] = result
    sys.stdout.write(json.dumps(msg) + "\n")
    sys.stdout.flush()


def _call(name, args):
    t = TOOLS.get(name)
    if not t:
        return {"content": [{"type": "text", "text": f"no tool {name!r}"}], "isError": True}
    try:
        out = t["fn"](**(args or {}))
        # a tool lets the agent SEE pictures by returning their paths in
        # "_images" (a design, a candidate photo, a render)
        pics = out.pop("_images", []) if isinstance(out, dict) else []
        text = out if isinstance(out, str) else json.dumps(out, ensure_ascii=False, default=str)
        return {"content": [{"type": "text", "text": text}] + [_image(p) for p in pics]}
    except Exception as e:
        # stdout is the protocol channel; a tool's own prints went to stderr
        traceback.print_exc(file=sys.stderr)
        return {"content": [{"type": "text", "text": f"{type(e).__name__}: {e}"}],
                "isError": True}


def serve(agent):
    # a tool that prints must not corrupt the protocol: its prints go to stderr
    proto, sys.stdout = sys.stdout, sys.stderr
    load(agent)
    sys.stdout = proto
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        mid, method = msg.get("id"), msg.get("method", "")
        if mid is None:                         # a notification: nothing to answer
            continue
        if method == "initialize":
            _reply(mid, {"protocolVersion": (msg.get("params") or {}).get(
                             "protocolVersion", "2025-06-18"),
                         "capabilities": {"tools": {}},
                         "serverInfo": {"name": f"kansei-{agent}", "version": "1"}})
        elif method == "tools/list":
            _reply(mid, {"tools": [t["spec"] for t in TOOLS.values()]})
        elif method == "tools/call":
            p = msg.get("params") or {}
            sys.stdout = sys.stderr
            try:
                res = _call(p.get("name"), p.get("arguments"))
            finally:
                sys.stdout = proto
            _reply(mid, res)
        elif method == "ping":
            _reply(mid, {})
        else:
            _reply(mid, error={"code": -32601, "message": f"unknown method {method}"})


if __name__ == "__main__":
    serve(sys.argv[1])
