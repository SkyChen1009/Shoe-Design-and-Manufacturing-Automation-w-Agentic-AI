"""
SIX COMPONENTS -> ONE SHOE -> ONE MESH.

The single-prompt route asked one generation to satisfy every claim at once, and
it quietly dropped the ones it found awkward: the brief said "a tall, roomy toe
box" and the image ignored it. A claim that can be ignored is a claim that is
not really driving anything.

So each component is designed on its own first:

    repair          bound-check the extracted parameters, record every edit
    per-component   six small studies -- sole, toe box, eyelet, counter,
                    upper, vamp -- each generated against ITS OWN spec,
                    including the collar height implied by low/mid/high
    compound        the six studies are passed back as REFERENCES for one
                    final full-shoe generation
    vet             the same Agent V gate a crawled photograph faces
    mesh            prune -> Meshy -> scaled to the user's last

WHY REFERENCES RATHER THAN PIXEL COMPOSITING
Six separately generated studies cannot be pasted into a coherent shoe: they
have no common perspective, lighting or scale, and a seam-wise paste produces a
collage, not a product. Passing them as references keeps their DESIGN
CONTENT -- proportion, material, colour -- while letting one generation resolve
the geometry consistently. The composition step is where they become a shoe.

Each study is kept on disk, so when the final shoe disagrees with a component
the disagreement is visible rather than inferred.
"""
import os
import sys
import json
import base64

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.dirname(SCRIPT_DIR)
# Shared data root: walk up to the `.kansei_root` marker, so this file does not
# care how deeply its agent folder nests it.
ROOT_DIR = SCRIPT_DIR
while not os.path.exists(os.path.join(ROOT_DIR, ".kansei_root")):
    _p = os.path.dirname(ROOT_DIR)
    if _p == ROOT_DIR:
        raise RuntimeError("no .kansei_root marker above " + __file__)
    ROOT_DIR = _p

for _agent, _skill in (("KanseiTranslatorAgent", "kansei-image-vetting"),
                       ("TrendMarketIntelligenceAgent", "market-intel-target-search"),
                       ("VisualDesignAgent", "mesh-parameter-extraction")):
    sys.path.insert(0, os.path.join(ROOT_DIR, _agent, "skills", _skill, "scripts"))
sys.path.insert(0, SCRIPT_DIR)

from repair_params import repair                      # noqa: E402
import synthesize_image as SY                          # noqa: E402

STUDIES = os.path.join(SKILL_DIR, "generated", "studies")
os.makedirs(STUDIES, exist_ok=True)

IMAGE_MODEL = "gpt-image-2"
SIZE = "1024x1024"

# What each study must show, and which parameters govern it. `collar` is folded
# into the counter study because collar height is a property of the rear of the
# shoe, and generating it separately would leave nothing to attach it to.
COMPONENT_SPEC = {
    "sole": dict(
        title="midsole and outsole",
        view="a shoe sole seen from the side, isolated",
        keys=["sole.heel_stack_height", "sole.forefoot_stack_height",
              "sole.heel_to_toe_drop", "sole.outsole_thickness"]),
    "toe_box": dict(
        title="toe box",
        view="the front cap of a shoe upper, isolated",
        keys=["toe_box.toe_box_height", "toe_box.toe_spring_angle",
              "toe_box.taper_angle"]),
    "eyelet": dict(
        title="eyelet row and lacing",
        view="the lacing panel of a shoe, isolated",
        keys=["eyelet.pair_count", "eyelet.spacing", "eyelet.vertical_spacing",
              "eyelet.lacing_pattern"]),
    "counter": dict(
        title="heel counter and ankle collar",
        view="the heel of a shoe seen from the side, isolated",
        keys=["counter.counter_height", "counter.ankle_collar_height",
              "counter.curvature_radius"]),
    "upper": dict(
        title="upper body panel",
        view="the main side panel of a shoe upper, isolated",
        keys=["upper.coverage_height", "upper.panel_count",
              "upper.perforation_density"]),
    "vamp": dict(
        title="vamp and tongue",
        view="the instep and tongue of a shoe, isolated",
        keys=["vamp.tongue_height", "vamp.instep_curvature",
              "vamp.seam_count"]),
}

COLLAR_WORDS = {
    "low": "a LOW-TOP collar, sitting clearly BELOW the ankle bone",
    "mid": "a MID-TOP collar, sitting AT the ankle bone",
    "high": "a HIGH-TOP collar, rising ABOVE the ankle bone",
}


def _mm(v, L):
    return None if not isinstance(v, (int, float)) else v * L


def component_brief(name, params, last, kansei, collar):
    spec = COMPONENT_SPEC[name]
    L = last["last_length_mm"]
    lines = []
    for k in spec["keys"]:
        v = params.get(k)
        if v is None:
            continue
        short = k.split(".", 1)[1]
        if isinstance(v, (int, float)) and ("height" in short or "thickness" in short
                                            or "spacing" in short):
            lines.append(f"{short.replace('_',' ')} about {_mm(v, L):.0f} mm")
        elif isinstance(v, (int, float)) and "angle" in short:
            lines.append(f"{short.replace('_',' ')} about {v:.0f} degrees")
        else:
            lines.append(f"{short.replace('_',' ')}: {v}")
    tex = params.get(f"{name}.texture")
    col = params.get(f"{name}.color")
    shp = params.get(f"{name}.shape")
    mat = ", ".join(x for x in (tex, col, shp) if x)

    extra = ""
    if name == "counter":
        extra = f" It must show {COLLAR_WORDS.get(collar, COLLAR_WORDS['low'])}."

    root = kansei[0] if kansei else ""
    leaves = [w for w in kansei[1:] if w]
    char = (f"CHARACTER: it belongs to a {root} shoe, and within that it must "
            f"express {', '.join(leaves)} distinctly — the leaf qualities are "
            f"what set this component apart from the same component on any "
            f"other {root} shoe.\n"
            if leaves else
            f"CHARACTER: it belongs to a shoe that reads as {root}.\n")
    return (
        f"A design study of ONE shoe component: the {spec['title']}. "
        f"{spec['view'].capitalize()}, on a pure white background.\n\n"
        + char
        + (f"MEASUREMENTS: {'; '.join(lines)}.\n" if lines else "")
        + (f"MATERIAL: {mat}.\n" if mat else "")
        + extra
        + "\nShow ONLY this component, nothing else. No whole shoe, no text, "
          "no labels, no logo. Even studio lighting, sharp focus."
    )


def compose_brief(params, last, kansei, collar, repairs):
    """The final assembly brief, built on the SAME projection as before."""
    base = SY.build_prompt(kansei, params, last)
    return (
        base
        + "\n\nThe six reference images provided are design studies of this "
          "shoe's own components — midsole, toe box, lacing panel, heel counter "
          "and collar, upper panel, vamp. Reproduce their proportions, "
          "materials and colours faithfully in one coherent shoe. "
        + f"The collar must be {COLLAR_WORDS.get(collar, COLLAR_WORDS['low'])}."
    )


def _image_bytes(resp):
    d = resp.data[0]
    if getattr(d, "b64_json", None):
        return base64.b64decode(d.b64_json)
    import acquire
    data, _ = acquire.fetch(d.url)
    return data


def build_studies(params, last, kansei, collar, client, stem, verbose=True):
    out = {}
    for name in COMPONENT_SPEC:
        brief = component_brief(name, params, last, kansei, collar)
        try:
            r = client.images.generate(model=IMAGE_MODEL, prompt=brief,
                                       size=SIZE, n=1)
            data = _image_bytes(r)
        except Exception as e:
            if verbose:
                print(f"    {name:9} FAILED {type(e).__name__}")
            continue
        p = os.path.join(STUDIES, f"{stem}_{name}.png")
        with open(p, "wb") as f:
            f.write(data)
        out[name] = {"path": p, "brief": brief}
        if verbose:
            print(f"    {name:9} -> {os.path.basename(p)}")
    return out


def compound(studies, params, last, kansei, collar, repairs, client, stem,
             verbose=True):
    """One shoe from the six studies, using them as references."""
    brief = compose_brief(params, last, kansei, collar, repairs)
    files = []
    try:
        for name, s in studies.items():
            files.append(open(s["path"], "rb"))
        r = client.images.edit(model=IMAGE_MODEL, image=files, prompt=brief,
                               size=SIZE, n=1)
        data = _image_bytes(r)
    finally:
        for f in files:
            try:
                f.close()
            except Exception:
                pass
    p = os.path.join(os.path.dirname(STUDIES), f"{stem}.png")
    with open(p, "wb") as f:
        f.write(data)
    if verbose:
        print(f"  compound -> {os.path.basename(p)}")
    return {"path": p, "prompt": brief, "bytes": data}


def pipeline(kansei, raw_params, last, client, collar="low", stem="design",
             do_mesh=True, verbose=True):
    from prune import prune
    from scale_mesh import scale_to_last

    params, repairs = repair(raw_params, collar)
    if verbose and repairs:
        print(f"  repaired {len(repairs)} parameter(s)")
        for r in repairs:
            print(f"    {r['parameter']}: {r['from']} -> {r['to']}")

    studies = build_studies(params, last, kansei, collar, client, stem, verbose)
    if not studies:
        return {"ok": False, "stage": "studies", "reason": "no component study generated"}

    gen = compound(studies, params, last, kansei, collar, repairs, client,
                   stem, verbose)

    verdict = SY.vet(gen["bytes"], client)
    if verbose:
        print(f"  V gate   -> {verdict['reject_reason'] or 'PASS'}")
    if verdict["reject_reason"] is not None:
        return {"ok": False, "stage": "vet", "reason": verdict["reject_reason"],
                "image": gen["path"], "prompt": gen["prompt"],
                "studies": {k: v["path"] for k, v in studies.items()},
                "repairs": repairs}

    png, pinfo = prune(gen["bytes"], background_uniform=True,
                       expect_shoes=verdict["shoe_count"])
    if png is None:
        return {"ok": False, "stage": "prune", "reason": pinfo.get("reason"),
                "image": gen["path"], "prompt": gen["prompt"],
                "studies": {k: v["path"] for k, v in studies.items()},
                "repairs": repairs}
    asset = os.path.join(os.path.dirname(STUDIES), f"{stem}.pruned.png")
    with open(asset, "wb") as f:
        f.write(png)

    out = {"ok": True, "image": gen["path"], "asset": asset,
           "prompt": gen["prompt"], "repairs": repairs,
           "studies": {k: v["path"] for k, v in studies.items()},
           "study_briefs": {k: v["brief"] for k, v in studies.items()},
           "parameters": {k: v for k, v in params.items()
                          if isinstance(v, (int, float))}}
    if do_mesh:
        import meshy_client
        m = meshy_client.generate(asset, stem=stem, formats=("glb", "stl"),
                                  verbose=verbose)
        out["mesh"] = m
        if m["files"].get("stl"):
            out["scaled"] = scale_to_last(m["files"]["stl"], last)
    return out
