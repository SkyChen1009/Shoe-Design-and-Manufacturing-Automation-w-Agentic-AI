"""
Agent skills: discovered from agents/<agent>/skills/<name>/SKILL.md.

Progressive disclosure, as in Anthropic's Agent Skills: an agent's loop keeps
only the catalogue (name + one-line description) in view, and loads a skill's
full instructions when it is about to do that job.

    import skills
    skills.catalog("lead")              # [{"name", "description", "path"}, ...]
    skills.load("lead", "kansei-poll")  # the instructions, without frontmatter
    skills.prompt_block("lead")         # the catalogue as text for a system prompt
"""
import glob
import os
import re

import paths as P

_FRONT = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.S)


def _parse(path):
    text = open(path, encoding="utf-8").read()
    m = _FRONT.match(text)
    if not m:
        raise ValueError(f"{path}: no frontmatter")
    meta = {}
    for line in m.group(1).splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip()
    return meta, text[m.end():]


def catalog(agent):
    out = []
    for p in sorted(glob.glob(os.path.join(P.AGENTS, agent, "skills", "*", "SKILL.md"))):
        meta, _ = _parse(p)
        out.append({"name": meta.get("name", ""), "description": meta.get("description", ""),
                    "path": p})
    return out


def load(agent, name):
    for s in catalog(agent):
        if s["name"] == name:
            return _parse(s["path"])[1]
    raise KeyError(f"{agent} has no skill {name!r}")


def prompt_block(agent):
    return "\n".join(f"- {s['name']}: {s['description']}" for s in catalog(agent))


def all_agents():
    return sorted(os.path.basename(d) for d in glob.glob(os.path.join(P.AGENTS, "*"))
                  if os.path.isdir(os.path.join(d, "skills")))
