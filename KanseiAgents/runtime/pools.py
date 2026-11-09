"""
A candidate pool: the photos Trend found for one path, for Translator to judge.

Trend searches and downloads into a pool; Translator vets what is in it and
commits a winner. The pool is the hand-over between them, so neither has to
pass image bytes through an agent's text.

    data/sessions/pools/<pool_id>/pool.json   {root, feature, reading, cands: [...]}
                                 /<cid>.img    the downloaded photo
"""
import json
import os
import sys
import time

_r = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _r)
import paths as P  # noqa: E402

DIR = os.path.join(P.SESSIONS, "pools")


def _dir(pid):
    if not pid or "/" in pid or "\\" in pid or ".." in pid:
        raise ValueError(f"bad pool id {pid!r}")
    return os.path.join(DIR, pid)


def new(root, feature, reading=None):
    pid = f"{root}_{feature}_{reading or 'generic'}_{int(time.time() * 1000)}"
    os.makedirs(_dir(pid))
    save(pid, {"id": pid, "root": root, "feature": feature, "reading": reading or None,
               "created": time.strftime("%Y-%m-%d %H:%M:%S"), "cands": []})
    return pid


def load(pid):
    with open(os.path.join(_dir(pid), "pool.json"), encoding="utf-8") as f:
        return json.load(f)


def save(pid, pool):
    tmp = os.path.join(_dir(pid), "pool.json.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(pool, f, indent=1, ensure_ascii=False)
    os.replace(tmp, os.path.join(_dir(pid), "pool.json"))


def image_path(pid, cid):
    return os.path.join(_dir(pid), f"{cid}.img")


def cand_bytes(pid, c):
    """The candidate as `acquire.fetch_batch` returns it (what vetting reads)."""
    p = image_path(pid, c["cid"])
    data = open(p, "rb").read() if c.get("reachable") and os.path.exists(p) else None
    return dict(c, bytes=data)
