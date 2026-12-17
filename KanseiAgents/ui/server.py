"""
Kansei Studio backend: serves the page and the agents' results.

The ontology is fixed at five roots with five L2 words each (2026-10-22). The
server runs no step of a user's session itself (admin, 2026-10-30): each
thing the user does goes to the Lead agent, which decides what happens and
asks the other agents (runtime/agent.py); the page reads back what they did.

Endpoints
  GET  /                  the page (ui/kansei_studio.html)
  GET  /api/health        ontology status
  POST /api/mesh          Meshy reconstruction of one exemplar (30 credits)
  POST /api/agent/event   what the user did -> the Lead agent decides
  GET  /api/agent/events  what the Lead did since (?admin=1: its tool calls)
  GET  /api/designs       every design of the selection, newest last: its
                          image, 3D model, cut shoe and six parts

Run:  python server.py          then open http://127.0.0.1:5000
"""
import os
import re
import sys
import csv
import time
from collections import defaultdict

from flask import Flask, request, jsonify, send_from_directory, abort

_r = os.path.dirname(os.path.abspath(__file__))
while not os.path.exists(os.path.join(_r, ".kansei_root")):
    _r = os.path.dirname(_r)
sys.path.insert(0, os.path.join(_r, "runtime"))
import paths as P  # noqa: E402  -- every location; agent folders on sys.path

# The server wires the agents together and owns none of them. Every network
# call goes through the Trend agent's `acquire`, so it holds no HTTP code.
UI_DIR = P.UI
ROOT = P.ROOT

app = Flask(__name__, static_folder=None)


class Ontology:
    def __init__(self):
        self.tree = {}
        self.l1_words = []
        self.opposite = {}
        self.l2_cutoff = {}   # l1 -> 5th place L1_L2_score
        self.l3_cutoff = {}   # (l1,l2) -> 5th place L2_L3_score
        self.all_words = set()

    def load(self):
        with open(P.L1_CSV, encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                p, n = r["Positive"].lower(), (r.get("Opposite") or "").lower()
                self.l1_words.append(p)
                if n:                    # single roots since 2026-10-22
                    self.l1_words.append(n)
                    self.opposite[p] = n
                    self.opposite[n] = p

        rows = list(csv.DictReader(
            open(P.ONTOLOGY_CSV, encoding="utf-8-sig")))
        l2s, l3s = defaultdict(dict), defaultdict(dict)
        for r in rows:
            l1, l2, l3 = r["L1"], r["L2"], r["L3"]
            if not l1 or not l2:
                continue
            self.tree.setdefault(l1, {}).setdefault(l2, [])
            if l3 and l3 not in self.tree[l1][l2]:
                self.tree[l1][l2].append(l3)
            try:
                l2s[l1][l2] = float(r["L1_L2_score"])
                if l3:
                    l3s[(l1, l2)][l3] = float(r["L2_L3_score"])
            except (ValueError, KeyError):
                pass
        for l1, d in l2s.items():
            v = sorted(d.values(), reverse=True)
            self.l2_cutoff[l1] = v[4] if len(v) >= 5 else (v[-1] if v else 0.0)
        for k, d in l3s.items():
            v = sorted(d.values(), reverse=True)
            self.l3_cutoff[k] = v[4] if len(v) >= 5 else (v[-1] if v else 0.0)

        for l1, br in self.tree.items():
            self.all_words.add(l1)
            for l2, kids in br.items():
                self.all_words.add(l2)
                self.all_words.update(kids)
        print(f"ontology loaded: {len(self.tree)} branches, {len(self.all_words)} words")

    def branch_words(self, l1):
        s = {l1}
        for l2, kids in self.tree.get(l1, {}).items():
            s.add(l2)
            s.update(kids)
        return s


ONTO = Ontology()


@app.route("/")
def index():
    return send_from_directory(UI_DIR, "kansei_studio.html")


@app.route("/api/health")
def health():
    return jsonify({"ready": bool(ONTO.tree), "branches": len(ONTO.tree)})


@app.route("/api/roots")
def api_roots():
    """Which roots can be picked: a root whose Your take is still being built
    (agents/translator/reference_set.py) is locked and shows nothing until
    the whole set is complete (admin 2026-12-17)."""
    import reference_set
    with open(P.ONTOLOGY_CSV, encoding="utf-8-sig") as f:
        roots = list(dict.fromkeys(r["L1"] for r in csv.DictReader(f)))
    return jsonify({r: reference_set.state_brief(r) for r in roots})


# ── the agents, live (admin decision, 2026-10-30) ─────────────────────
# The server runs no step of the user's session itself: it hands each thing
# the user does to the Lead agent (runtime/agent.py: Claude with the Lead's
# tools, agents/lead/tools.py) and serves back what the Lead did. One run per
# session at a time; events that arrive meanwhile go into the next run.
import importlib.util                                 # noqa: E402
import threading                                      # noqa: E402
import agent as AG                                    # noqa: E402


def _lead_tools():
    spec = importlib.util.spec_from_file_location("lead_tools", os.path.join(P.LEAD, "tools.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


LEAD = AG.Inbox("lead", lambda sid, evs: _lead_tools().brief(sid, evs))
EVENTS = {"root_picked": ("root",), "poll_answer": ("root", "picked", "seen", "notes"),
          "design_requested": ("root", "l2", "reading", "us_size", "collar", "sig"),
          "replace_image": ("root", "l2", "url", "reading"),
          # developer mode (admin, 2026-11-05): feedback on each stage's result
          "feature_feedback": ("root", "l2", "url", "reading", "text"),
          "design_feedback": ("root", "sig", "design", "stage", "shape", "colour", "material")}
FEEDBACK_CHARS = 500


def _text(v):
    return str(v or "").strip()[:FEEDBACK_CHARS]


def _stop_mesh(sid, why):
    """Stop this session's Mesh run, if one is going (admin 2026-11-05: the
    user's feedback on a design asks for the next one at once, "不管是否在生成
    3D mesh"); the paid steps it already made stay paid. Returns the jobs."""
    import jobs
    out = []
    for n in sorted(os.listdir(P.JOBS)) if os.path.isdir(P.JOBS) else []:
        if not n.endswith(".json"):
            continue
        st = jobs.status(n[:-5])
        a = st.get("args") or {}
        if a.get("agent") == "mesh" and a.get("sid") == sid and st.get("state") in jobs.LIVE:
            if jobs.stop(st.get("key") or n[:-5], why):
                out.append(st.get("key") or n[:-5])
    return out


def _feedback(sid, ev):
    """Developer-mode feedback, kept in the session AS IT ARRIVES and shown in
    the Studio assistant. Feedback on a design (its 2D image or its 3D model)
    asks for the next design at once: the Mesh run going is stopped, the
    selection's limit gets one more, and the Lead has Mesh revise that design.
    Returns a reason when it is refused."""
    t = ev["type"]
    st = AG.state(sid)
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    if t == "feature_feedback":
        ev["text"] = _text(ev.get("text"))
        if not ev["text"] or ev.get("l2") not in ONTO.tree[ev["root"]]:
            return "write the feedback for one feature"
        AG.update(sid, feature_feedback=(st.get("feature_feedback") or [])
                  + [{k: ev.get(k) for k in ("root", "l2", "url", "reading", "text")} | {"time": now}])
        AG.emit(sid, "feedback", stage="features", what=f"{ev['root']} / {ev['l2']}", text=ev["text"])
        return None
    req = st.get("design_request") or {}
    if not req or str(ev.get("sig") or "") != req.get("sig"):
        return "this design is not the one in the session"
    fb = {k: _text(ev.get(k)) for k in ("shape", "colour", "material")}
    if not any(fb.values()):
        return "write feedback on the shape, colour or material"
    book = (st.get("design_book") or {}).get(req["sig"]) or {}
    design = str(ev.get("design") or "")
    if design not in [d["id"] for d in book.get("designs") or []]:
        return "this design is not one of the selection's"
    stage = "3d" if ev.get("stage") == "3d" else "2d"
    fb.update(sig=req["sig"], design=design, stage=stage, time=now)
    regen = dict(st.get("design_regen") or {})
    regen[req["sig"]] = int(regen.get(req["sig"], 0)) + 1
    AG.update(sid, design_feedback=(st.get("design_feedback") or []) + [fb], design_regen=regen)
    ev.update(fb)
    ev["stopped"] = _stop_mesh(sid, "stopped for the user's feedback: the next design is theirs")
    AG.emit(sid, "feedback", stage="spec " + stage, what=design,
            text="; ".join(f"{k}: {fb[k]}" for k in ("shape", "colour", "material") if fb[k])
            + (" (the running Mesh job was stopped)" if ev["stopped"] else ""))
    return None


def _design_request(sid, ev):
    """What the user chose, checked and stored in the session for the Mesh
    agent (its `get_request`); the Lead is told it was asked."""
    l2 = [w for w in (ev.get("l2") or []) if w in ONTO.tree[ev["root"]]]
    if not l2:
        return "choose at least one feature"
    _foot, _wid, bad = _foot_from_size(ev)
    if bad:
        return bad
    req = {"sig": str(ev.get("sig") or "")[:400], "l1": ev["root"], "l2": l2,
           "words": [ev["root"]] + l2, "reading": ev.get("reading") or None,
           "us_size": float(ev["us_size"]), "collar": _norm_collar(ev.get("collar"))}
    AG.update(sid, design_request=req)
    ev.clear()
    ev.update(type="design_requested", root=req["l1"], request=req)
    return None


def _report_jobs():
    """A finished background job is news for its session's Lead: it reviews
    what came back and decides what next (a job_done event)."""
    while True:
        time.sleep(3)
        try:
            _report_once()
        except Exception as e:            # never let the watcher die
            print(f"job watcher: {type(e).__name__}: {e}")


def _report_once():
    import json as _json
    # an agent's report to the Lead (runtime/agent.py: report)
    try:
        reps = sorted(n for n in os.listdir(P.REPORTS) if n.endswith(".json"))
    except OSError:
        reps = []
    for n in reps:
        fp = os.path.join(P.REPORTS, n)
        try:
            with open(fp, encoding="utf-8") as f:
                ev = _json.load(f)
            os.remove(fp)
        except (OSError, ValueError):
            continue
        sid = ev.pop("sid", None)
        if sid:
            LEAD.post(sid, {"type": "agent_report", **ev})
    try:
        names = [n for n in os.listdir(P.JOBS) if n.endswith(".json")]
    except OSError:
        return
    for n in names:
        fp = os.path.join(P.JOBS, n)
        try:
            with open(fp, encoding="utf-8") as f:
                st = _json.load(f)
        except (OSError, ValueError):
            continue
        a = st.get("args") or {}
        if st.get("state") not in ("done", "error") or st.get("reported") or not a.get("sid"):
            continue
        st["reported"] = True
        with open(fp, "w", encoding="utf-8") as f:
            _json.dump(st, f, indent=1, default=str)
        ans = (st.get("results") or {}).get("answer") or st.get("results")
        import jobs
        for sid in jobs.watchers(st.get("key") or n[:-5]):
            LEAD.post(sid, {"type": "job_done", "job": st.get("key"), "job_kind": st.get("kind"),
                            "agent": a.get("agent"), "label": a.get("label"),
                            "root": a.get("root"), "state": st.get("state"),
                            "answer": str(ans or "")[:1500], "reason": st.get("reason")})


threading.Thread(target=_report_jobs, daemon=True).start()


def _busy(sid):
    """The Lead is working, or a job of this session is still running."""
    if LEAD.busy(sid):
        return True
    import jobs
    try:
        names = [n[:-5] for n in os.listdir(P.JOBS) if n.endswith(".json")]
    except OSError:
        return False
    for k in names:
        st = jobs.status(k)
        if st.get("state") in ("done", "error") and not st.get("reported") \
                and sid in jobs.watchers(k):
            return True                  # ended, its Lead not told yet: more to come
        if st.get("state") in jobs.LIVE and (sid in jobs.watchers(k)
                                             or (st.get("args") or {}).get("session") == sid):
            return True                  # a design's parts (kind "parts"): no Lead to tell
    return False


@app.route("/api/agent/event", methods=["POST"])
def api_agent_event():
    d = request.get_json(silent=True) or {}
    try:
        sid = AG.check_sid(d.get("sid"))
    except ValueError as e:
        return jsonify({"ok": False, "reason": str(e)}), 400
    t = d.get("type")
    if t not in EVENTS:
        return jsonify({"ok": False, "reason": f"unknown event {t!r}"}), 400
    ev = {"type": t, **{k: d.get(k) for k in EVENTS[t]}}
    if ev["root"] not in ONTO.tree:
        return jsonify({"ok": False, "reason": "unknown root"}), 404
    if t == "poll_answer":
        # picks across the sets ("2:p3"; admin 2026-11-06: no "None of these",
        # at least one pick)
        ev["picked"] = [str(x) for x in (ev["picked"] or [])
                        if re.fullmatch(r"\d{1,2}:p\d{1,2}", str(x))][:25]
        if not ev["picked"]:
            return jsonify({"ok": False, "reason": "pick at least one shoe"}), 400
        ev["seen"] = sorted({int(x) for x in (ev.get("seen") or []) if str(x).isdigit()})[:10]
        notes = ev.pop("notes", None)
        notes = {str(k): _text(v)[:300] for k, v in (notes or {}).items()
                 if str(k) in ev["picked"] and _text(v)} if isinstance(notes, dict) else {}
        # read by the Lead's read_answer (developer mode, admin 2026-11-05)
        AG.update(sid, poll_notes={"root": ev["root"], "notes": notes})
        if notes:
            ev["notes"] = notes
            AG.emit(sid, "feedback", stage="your take", what=f"{ev['root']}",
                    text="; ".join(f"{k}: {v}" for k, v in notes.items()))
    if t == "design_requested":
        bad = _design_request(sid, ev)
        if bad:
            return jsonify({"ok": False, "reason": bad}), 400
    if t == "replace_image" and (ev.get("l2") not in ONTO.tree[ev["root"]] or not ev.get("url")):
        return jsonify({"ok": False, "reason": "unknown image"}), 400
    if t in ("feature_feedback", "design_feedback"):
        bad = _feedback(sid, ev)
        if bad:
            return jsonify({"ok": False, "reason": bad}), 400
    LEAD.post(sid, ev)
    return jsonify({"ok": True})


@app.route("/api/agent/events")
def api_agent_events():
    """What happened in a session after line `after`: the Lead's messages,
    the screens it opened, its status -- and with admin=1 its tool calls."""
    try:
        sid = AG.check_sid(request.args.get("sid"))
    except ValueError as e:
        return jsonify({"ok": False, "reason": str(e)}), 400
    evs, n = AG.events(sid, request.args.get("after", default=0, type=int))
    if not request.args.get("admin"):
        evs = [e for e in evs if e["kind"] != "trace"]
    return jsonify({"ok": True, "events": evs, "next": n, "busy": _busy(sid)})


def _url(path, base, prefix):
    """A file under `base` as the URL the page loads it from, or None."""
    if not path:
        return None
    rel = os.path.relpath(os.path.abspath(path), base)
    return None if rel.startswith("..") else prefix + rel.replace(os.sep, "/")


@app.route("/api/designs")
def api_designs():
    """Every design this selection made, oldest first, as the Spec page shows
    it (admin 2026-11-05: "spec 頁面只是為了讓使用者看迭代的結果" -- the
    results, none of the process text): the 2D image, the 3D model, the
    delivered shoe (the last inside it, the shoe ready to print) and the six
    parts made from the image. `waiting`: feedback was sent that no design
    has taken yet (its design is being made); `running`: Mesh is at work."""
    import jobs
    sys.path.insert(0, P.MESH)
    import parts as PT
    try:
        sid = AG.check_sid(request.args.get("sid"))
    except ValueError as e:
        return jsonify({"ok": False, "reason": str(e)}), 400
    st = AG.state(sid)
    req = st.get("design_request") or {}
    book = (st.get("design_book") or {}).get(req.get("sig")) or {}
    out = []
    for d in book.get("designs") or []:
        fits = d.get("fits") or []
        fit = next((f for f in fits if f.get("cavity") == d.get("delivered")), None) \
            if d.get("delivered") else None
        pj = jobs.status(f"parts_{d['id']}").get("state")
        out.append({"id": d["id"], "revised_from": d.get("revised_from"),
                    "image": _url(d.get("image_path"), P.DESIGNS, "/generated/")
                    if d.get("asset_path") else None,
                    "glb_url": d.get("glb_url"),
                    "align_url": (fit or {}).get("align_url"),
                    "result_url": (fit or {}).get("result_url"),
                    "cavity_failed": bool(fits) and not any(f.get("deliverable") for f in fits),
                    "parts": {k: _url(v, P.DESIGNS, "/generated/")
                              for k, v in PT.listing(d["id"]).items()},
                    "parts_making": pj in jobs.LIVE})
    fb = [f for f in st.get("design_feedback") or [] if f.get("sig") == req.get("sig")]
    running = False
    for n in os.listdir(P.JOBS) if os.path.isdir(P.JOBS) else []:
        if n.endswith(".json") and n.startswith("agent_mesh_" + sid[:8]):
            j = jobs.status(n[:-5])
            running = running or ((j.get("args") or {}).get("sid") == sid and j.get("state") in jobs.LIVE)
    used = max([d.get("feedback_used", 0) for d in book.get("designs") or []] + [0])
    return jsonify({"ok": True, "sig": req.get("sig"), "designs": out, "running": running,
                    "waiting": len(fb) > used,
                    "parts": [p for p, _w in PT.PARTS]})


@app.route("/poll/<root>/<path:fn>")
def poll_file(root, fn):
    return send_from_directory(os.path.join(P.POLL, root), fn)


@app.route("/asset/<path:fn>")
def asset_file(fn):
    return send_from_directory(P.ASSETS, fn)


MESH_DIR = P.MESHES


@app.route("/vendor/<path:fn>")
def vendor(fn):
    return send_from_directory(os.path.join(UI_DIR, "vendor"), fn)


@app.route("/mesh/<path:fn>")
def mesh_file(fn):
    return send_from_directory(MESH_DIR, fn)


@app.route("/api/mesh", methods=["POST"])
def api_mesh():
    """Generate (or reuse) a mesh for one committed path, scaled to the user's foot.

    COSTS 30 MESHY CREDITS on a cache miss, so it is strictly click-driven and
    reuses any mesh already generated for the same asset. The asset sha1 is the
    cache key: the same picture always yields the same reconstruction, and the
    path it is attached to does not change the geometry.
    """
    d = request.get_json(silent=True) or {}
    # l3 may be empty: in the two-level tree (2026-10-22) a path is (L1, L2)
    l1, l2, l3 = d.get("l1"), d.get("l2"), d.get("l3") or ""
    if not (l1 and l2):
        return jsonify({"ok": False, "reason": "missing path"}), 400
    foot_len, foot_wid, bad = _foot_from_size(d)
    if bad:
        return jsonify({"ok": False, "reason": bad}), 400
    collar = _norm_collar(d.get("collar"))
    use = d.get("use") or "athletic"

    # the committed row for this path
    row = None
    tsv = P.IMAGES_TSV
    if os.path.exists(tsv):
        with open(tsv, encoding="utf-8-sig") as f:
            for r in csv.DictReader(f, delimiter="\t"):
                if (r["L1"], r["L2"], r["L3"]) == (l1, l2, l3) and r.get("Asset"):
                    row = r
                    break
    if row is None:
        return jsonify({"ok": False, "reason": "no vetted image on this path"}), 404

    stem = os.path.splitext(row["Asset"])[0]
    glb = os.path.join(MESH_DIR, stem + ".glb")
    stl = os.path.join(MESH_DIR, stem + ".stl")
    cached = os.path.exists(glb) and os.path.exists(stl)

    try:
        import meshy_client
        from resolve_size import resolve
        from scale_mesh import scale_to_last

        if not cached:
            asset_path = os.path.join(P.ASSETS, row["Asset"])
            if not os.path.exists(asset_path):
                return jsonify({"ok": False, "reason": "asset file missing"}), 404
            meshy_client.generate(asset_path, stem=stem,
                                  formats=("glb", "stl"), verbose=False)

        last = resolve(foot_len, foot_wid, collar, use)
        rep = scale_to_last(stl, last)
    except Exception as e:
        return jsonify({"ok": False,
                        "reason": f"{type(e).__name__}: {str(e)[:200]}"}), 500

    phys = rep["physical_mm"]
    # conformance: uniform scaling can satisfy ONE dimension. Length is set
    # exactly; girth is whatever the photograph implied. Reporting the gap is
    # the point ??a shoe that fits long and loose is a fitting failure, and it
    # is invisible unless the number is shown.
    implied_girth = round(phys["width"] * 2.42, 1)
    return jsonify({
        "ok": True, "cached": cached,
        "glb_url": f"/mesh/{stem}.glb",
        "physical_mm": phys,
        "scale_factor": rep["scale_factor"],
        "facets": rep["facets"],
        "last": last,
        "conformance": {
            "length_target_mm": last["last_length_mm"],
            "length_actual_mm": phys["length"],
            "girth_target_mm": last["ball_girth_mm"],
            "girth_implied_mm": implied_girth,
            "girth_delta_mm": round(implied_girth - last["ball_girth_mm"], 1),
        },
        "provenance": {
            "path": f"{l1} / {l2} / {l3}",
            "asset": row["Asset"], "source": row.get("Source", ""),
            "sd_score": row.get("SD_Score", ""),
            "sd_evidence": row.get("SD_Evidence", ""),
            "view_quality": row.get("View_Quality", ""),
            "shoe_count": row.get("Shoe_Count", ""),
            "fused": row.get("Fused", ""),
            "gate_margin": row.get("Gate_Margin", ""),
            "words_unconfirmed": row.get("Words_Unconfirmed", ""),
        },
    })


def _foot_from_size(d):
    """The Fit page sends a US men's size (admin, 2026-10-28) -> (foot length,
    foot width) in mm, or an error. Width is the medium ("D") width until the
    last set supplies one last per size."""
    import resolve_size as R
    try:
        us = float(d.get("us_size") or 0)
    except (TypeError, ValueError):
        us = 0
    if us not in R.US_SIZES:
        return 0, 0, (f"choose a size from US M {R.US_SIZES[0]:g} to "
                      f"{R.US_SIZES[-1]:g} in half sizes")
    L = R.foot_for_size(us)
    return L, R.medium_width(L), ""


def _norm_collar(v):
    """Accept whatever the interface sends and return low|mid|high.

    The select carries human labels ("Low-top  繚  collar below the malleolus"),
    not the enum the resolver expects, so passing its value straight through
    raised `collar must be one of ['high','low','mid']` the moment anyone
    pressed Generate. Normalised here rather than at the call site because
    three endpoints read this field and each would otherwise need the fix.
    """
    s = str(v or "").strip().lower()
    for k in ("high", "mid", "low"):
        if s.startswith(k) or f"{k}-top" in s:
            return k
    return "low"


@app.route("/generated/<path:fn>")
def generated_file(fn):
    # send_from_directory keeps `fn` inside the root. Images only: the brief
    # (<stem>.prompt.txt) lives here too and is the admin's, not the page's
    if not fn.lower().endswith(".png"):
        abort(404)
    return send_from_directory(
        P.DESIGNS, fn)


if __name__ == "__main__":
    ONTO.load()
    # Loopback stays the DEFAULT: this server has no authentication and its
    # endpoints write to the image table and spend API credit, so it must not become
    # reachable from the network by accident. A container is the one case where
    # loopback is wrong -- 127.0.0.1 inside the namespace is unreachable from
    # the host -- so the Docker image sets KANSEI_HOST=0.0.0.0 explicitly and
    # publishes the port only to the host's loopback. Nothing else should.
    host = os.environ.get("KANSEI_HOST", "127.0.0.1")
    port = int(os.environ.get("KANSEI_PORT", "5000"))
    print(f"\n  Kansei Studio -> http://{'localhost' if host == '0.0.0.0' else host}:{port}\n")
    # threaded=False: the image table is rewritten in place by refetch and
    # vetting, and one writer at a time is the simplest correct policy.
    app.run(host=host, port=port, debug=False, threaded=False)

