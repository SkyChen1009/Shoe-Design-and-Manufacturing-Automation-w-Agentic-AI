---
name: project-agentic-rollout
description: Plan and status of turning the pipeline into live LLM agents (3 phases); Mesh agent may regenerate a design up to 3 times per selection
metadata:
  node_type: memory
  type: project
  originSessionId: d281590a-04d8-4f76-a7a5-2679b6c99483
  modified: 2026-11-04T15:27:08.306Z
---

Approved by the admin on 2026-10-30. Each phase is tested before the next one starts, and the admin is asked before each phase begins.

1. **Runtime and Lead.** Done 2026-10-30.
   - `runtime/agent.py`: `claude -p` loop, prompt passed via `--system-prompt-file`, session state and event log, `Inbox`.
   - `runtime/mcp_server.py`: stdio MCP server that serves `agents/<agent>/tools.py`.
   - `runtime/jobs.py`: detached background jobs.
   - `agents/lead/tools.py`.
   - UI: posts events to `/api/agent/event`, polls `/api/agent/events`, has a "Studio assistant" panel; `?admin=1` shows tool traces.
   - The old `/api/poll*` endpoints are removed.
2. **Mesh agent.** Built 2026-10-30 (`agents/mesh/tools.py`).
   - The design steps (image, then mesh, then cavity) are tools. The agent reads the cavity report and decides: accept, re-run with free parameter changes, regenerate with a prompt change, or escalate.
   - Admin: **at most 3 design images and 3 meshes per selection**. The tools refuse beyond that; then the agent asks the admin.
   - 2026-11-03 exemption: the admin said "如果是因為切出空腔的限制而無法生成，可不限三次，可持續生成至3D model 完整生成出來". A design whose mesh failed the cavity's delivery checks is not counted (`_cavity_failed` / `_used` in tools.py), with no cap. Each agent run spawns its own MCP server, so tool changes need no server restart.
   - `KANSEI_DRY_RUN=1` refuses every paid step. The dry run worked; a paid end-to-end run has not been done yet.
3. **Translator, Trend and Visual** as sub-agents. Built 2026-10-30.
   - Each has its own `tools.py`. Shared tools live in `runtime/common_tools.py`: `ask_agent` / `dispatch` follow `MAY_ASK`. `runtime/pools.py` passes candidates from Trend to Translator.
   - The server watches finished jobs and reports each to the Lead as a `job_done` event.
   - Removed endpoints: `/api/design`, `/api/cavity`, `/api/refetch`.
   - Still hard-coded: `/api/mesh`, the 3D button on each exemplar tile. Waiting on the admin's decision.

**Poll set 1 rule (admin, 2026-10-30):** the Lead builds set 1 itself the first time a user picks a root without one. The page shows "preparing the question"; the admin spot-checks the set afterwards.
- The admin's conditions: the five must differ enough to cover most kinds, and above all must fit the word. Both are enforced in code:
  - one search per feature word, then one shoe per kind first;
  - a poll image must be one the vision model confirms shows the root. A title containing the word is not enough.
- A failed build gets no second automatic try.
- `request_approval` does not repeat an open request.

**Why:** [[feedback-agents-at-runtime]]. The admin also agreed that end users see plain messages and only the admin sees decision traces.

**How to apply:**
- The Windows `claude` command is a .cmd shim: never pass a multi-line argument (cmd.exe cuts it at the first newline and drops every argument after it).
- The agent model defaults to sonnet (`KANSEI_AGENT_MODEL`); a Lead turn takes about 5–12 s.
- Approvals go to `data/approvals.jsonl`. There is no admin page yet.

**SUPERSEDED 2026-11-04 by [[project-appearance-required]]:** Visual now asks the Translator itself, with no round limit. `await_exemplars`, `MAX_EXEMPLAR_ROUNDS` and the Lead's handling were removed; the report channel stays as generic plumbing.

**2026-11-03, the Lead coordinates exemplar repair.** The admin said: "visual 發現圖用不了，要通報給 lead agent，lead agent 派工給 translator 和 trend 進行補圖…讓 lead agent 有其作用". It came from a minimal/streamlined test that failed with "no usable reference photo".
- **Report channel:** `A.report(sid, …)` writes a file to `data/sessions/reports/`. The server watcher hands it to the Lead as an `agent_report`, so a server restart is needed.
- **Visual:** `verdict(usable=False)` auto-reports the asset's root, feature, reading and shoe count.
- **Mesh:** `await_exemplars` records `design_waiting`, reports to the Lead and ends its run, at most `MAX_EXEMPLAR_ROUNDS` 2 times. Mesh may NOT ask the Translator directly (`MAY_ASK`).
- **Lead:** dispatches one Translator job per feature for a generic single-shoe image. The Translator asks Trend. When those jobs are done, the Lead dispatches Mesh again.
- **Fallback after the rounds:** the photos are used as style references only, with corpus-mean proportions (`parameters_from`).
- **Translator commits:** a commit off the user's reading emits `images` with that reading, which the UI ignores, so the screen does not change.
- **One Mesh job per session:** `dispatch` returns the running job.
