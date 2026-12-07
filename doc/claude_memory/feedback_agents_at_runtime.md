---
name: feedback-agents-at-runtime
description: The agents must be LLM agents running while the end user uses the UI; Python code is only their tools — never a hard-coded pipeline
metadata:
  node_type: memory
  type: feedback
  originSessionId: d281590a-04d8-4f76-a7a5-2679b6c99483
  modified: 2026-10-30T02:56:00.135Z
---

Every agent (Lead, Trend, Translator, Visual, Mesh) must run as an LLM agent loop **while the end user interacts with the UI**: it reads the situation, picks a tool, reads the measured result and decides the next step. Existing Python (poll.py, cavity.py, synthesize_image.py, …) is the agents' *tools*, not the flow. The Lead watches the user's session (not the admin's chat with Claude Code), dispatches the others and tells the user what is happening (e.g. a root with no poll set must not silently skip "your take").

**Why:** admin (2026-10-30): "就跟你講過要用Agents 來跑這些了，你寫成程式我幹嘛叫agents" / "整個流程都使用agentic AI，而不是背後都跑程式". Until then server.py hard-coded every sequence and agent.md/SKILL.md were read only by Claude Code during development.

**How to apply:** measurements stay in code ([[feedback-measure-over-llm]]) and are returned to the agent as tool results; the agent decides. Paid tools keep code-level budget limits (cost-and-consent). Agent runs go through runtime/llm.py's Claude Pro bridge (`claude -p`, see [[project-ke-engine]]). Don't add a new hard-coded step to server.py — make it a tool an agent calls.
