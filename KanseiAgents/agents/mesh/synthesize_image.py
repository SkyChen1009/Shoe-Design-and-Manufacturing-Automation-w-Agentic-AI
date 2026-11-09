"""
KANSEI WORDS + PARAMETERS -> A DESIGN IMAGE -> (Meshy) -> MESH.

WHY THIS BEATS BOTH EARLIER ROUTES

  exemplar image -> Meshy          reconstructs the shoe someone ELSE made.
                                   The kansei words only chose which photo.
  parameters -> parametric solid   carries the proportions but nothing else:
                                   texture, colour, panelling and material are
                                   `consumer=finish` in the schema and a
                                   single-material lofted shell cannot express
                                   any of them.
  parameters -> IMAGE -> Meshy     the design brief is realised as a picture
                                   first, so the 21 descriptors DO reach the
                                   geometry, and Meshy does the one thing it is
                                   actually good at.

THE PROJECTION IS THE PRODUCT. Everything hangs on turning a kansei word and a
number into design language a generator can act on. "heel_stack 0.118" means
nothing to an image model; "a 33 mm heel stack tapering to 25 mm at the ball —
a low, gently rockered midsole" is a description of a shoe. That translation is
this module's real content, and it is written to be auditable: the prompt is
returned alongside the image so any surprise in the output can be traced to the
sentence that caused it.

THE GENERATED IMAGE IS VETTED LIKE ANY OTHER. It goes through the same Agent V
gate and the same prune as a crawled photograph. A generator that returns two
shoes, a foot, or a grey background must not get a free pass because we asked
for the picture -- if anything the standard matters more, because a synthetic
image is easy to produce and easy to over-trust.
"""
import os
import sys
import json
import base64

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
# Every location comes from runtime/paths.py; importing it also puts every
# agent folder on sys.path.
_r = os.path.dirname(os.path.abspath(__file__))
while not os.path.exists(os.path.join(_r, ".kansei_root")):
    _r = os.path.dirname(_r)
sys.path.insert(0, os.path.join(_r, "runtime"))
import paths as P  # noqa: E402
ROOT_DIR = P.ROOT


OUT_DIR = P.DESIGNS
os.makedirs(OUT_DIR, exist_ok=True)

IMAGE_MODEL = "gpt-image-2"
IMAGE_SIZE = "1024x1024"


# ── the projection: numbers -> design language ─────────────────────────
def _band(v, bands):
    for hi, word in bands:
        if v is not None and v <= hi:
            return word
    return bands[-1][1]


def describe_geometry(p, last):
    """Translate the measured ratios into sentences a generator can act on.

    Absolute millimetres are given as well as the qualitative band, because a
    generator anchors better on "33 mm" than on "moderate", and the mm figure is
    the one that is actually true of the user's size.
    """
    L = last["last_length_mm"]
    out = []

    STACK_BANDS = [(0.05, "very thin"), (0.09, "low-profile"),
                   (0.14, "moderately thick"), (0.20, "thick, stacked"),
                   (1.0, "extremely chunky")]
    TOE_BANDS = [(0.08, "shallow, close-fitting"), (0.13, "moderate"),
                 (1.0, "tall, roomy")]
    COUNTER_BANDS = [(0.15, "low, minimal"), (0.25, "standard"),
                     (1.0, "tall, structured")]

    heel = p.get("sole.heel_stack_height")
    fore = p.get("sole.forefoot_stack_height")
    if heel is not None:
        word = _band(heel, STACK_BANDS)
        out.append(f"a {word} midsole about {heel * L:.0f} mm at the heel")
    if heel is not None and fore is not None:
        drop = (heel - fore) * L
        if abs(drop) < 2:
            out.append("a flat, zero-drop profile")
        elif drop > 0:
            out.append(f"tapering to about {fore*L:.0f} mm at the ball, "
                       f"a {drop:.0f} mm heel-to-toe drop")
        else:
            out.append(f"rising slightly toward the forefoot ({abs(drop):.0f} mm)")

    tb = p.get("toe_box.toe_box_height")
    if tb is not None:
        out.append(f"a {_band(tb, TOE_BANDS)} toe box")
    sp = p.get("toe_box.toe_spring_angle")
    if sp:
        out.append(f"about {sp:.0f} degrees of toe spring")

    ch = p.get("counter.counter_height")
    if ch is not None:
        out.append(f"a {_band(ch, COUNTER_BANDS)} heel counter")

    # No eyelet count or lacing pattern (admin, 2026-10-30): "5 pairs of
    # eyelets, criss-cross lacing" fixed the closure on every design.
    pc = p.get("upper.panel_count")
    if pc:
        out.append(f"{int(pc)} main upper panels")
    perf = p.get("upper.perforation_density")
    if perf and perf != "none":
        out.append(f"{perf} perforation")
    return out


# A REAL SHOE FIRST (admin, 2026-11-01): the design shows how real the shoe
# can be before printing narrows it. The TPU block (one printed polymer, at
# most 5 flat colours, moulded laces) and the 3D-printing block are gone, and
# materials and colours come from the reference shoes again -- they are sent
# with the brief, so the model sees them. The one floor is that the shoe is
# reasonable: a believable, wearable sneaker. (Until then, 2026-10-28/30, the
# image was made to look printed, because Meshy reconstructs what it shows.)
REASONABLE = (
    "REASONABLE: it must be a believable, wearable sneaker -- materials that "
    "belong together, a construction a shoemaker could make, no extra "
    "accessories, no fantasy parts."
)
REAL_SHOE = (
    "MATERIALS AND COLOURS: take them from the reference shoes -- leather, "
    "suede, mesh, knit, canvas, rubber, whatever they show -- and combine them "
    "into one coherent colourway and material plan, each material where a "
    "real shoe uses it.\n" + REASONABLE
)
# THE COLOURS ARE WRITTEN, NOT ONLY SHOWN (admin, 2026-11-04). The user chose
# black on Your take and got a light-blue shoe: the only reference left was
# another user's light-blue photo, and the brief said only "take them from the
# reference shoes". Now the brief states what the user's reading means (and
# does not), and each reference's six components -- colour, material, shape,
# as Visual read them -- and the user's sense wins where a photo disagrees.
APPEARANCE_PARTS = (("upper", "upper"), ("vamp", "vamp and tongue"), ("toe_box", "toe box"),
                    ("counter", "heel counter and collar"), ("eyelet", "eyelets and lacing"),
                    ("sole", "sole"))


def appearance_block(ref_params, reading=None):
    """MATERIALS AND COLOURS from the user's reading and each reference's
    appearance; REAL_SHOE when there is neither."""
    lines = []
    if reading and reading.get("means"):
        lines.append("- What the user means by these words: " + "; ".join(reading["means"]) + ".")
    if reading and reading.get("not_means"):
        lines.append("- What the user does NOT mean: " + "; ".join(reading["not_means"]) + ".")
    for i, p in enumerate(ref_params or (), 1):
        parts = []
        for c, lab in APPEARANCE_PARTS:
            col, tex, shp = ((p or {}).get(f"{c}.{f}") for f in ("color", "texture", "shape"))
            if col or tex:
                parts.append(f"{lab} {' '.join(x for x in (col, tex) if x)}"
                             + (f" ({shp})" if shp else ""))
        if parts:
            lines.append(f"- Image {i}: " + "; ".join(parts) + ".")
    if not lines:
        return REAL_SHOE
    return ("MATERIALS AND COLOURS: from the user's own sense of the words and the "
            "reference shoes, part by part:\n" + "\n".join(lines) + "\n"
            "Combine them into one coherent colourway and material plan, each material "
            "where a real shoe uses it. Where a reference's colour or material disagrees "
            "with what the user means, follow the user.\n" + REASONABLE)


REAL_SHOE_NO_REFS = (
    "MATERIALS AND COLOURS: real sneaker materials and colours that express "
    "the words.\n" + REASONABLE
)

# NOT THE SAME SHOE EVERY TIME (admin, 2026-10-30). The fixed FOOT_OPENING and
# TONGUE blocks (a wide laceless slip-in collar, a tongue between two eyelet
# panels) are gone; this says outright that those parts are not a default.
NOT_A_TEMPLATE = (
    "NOT A TEMPLATE: do not fall back on a stock shoe -- not a laceless "
    "slip-on, not a strip of eyelets without laces, not an extra-tall collar, "
    "not a plain one-piece tongue -- unless the references show it. How the "
    "shoe closes, how high the collar is, the tongue and the toe all come from "
    "the references."
)

# ROOM FOR A WHOLE FOOT (admin, 2026-10-29). The last stands on the design's
# own footbed; the second design had a thick platform midsole under a low
# upper, so above its footbed there was far less room than a foot needs.
# Since 2026-10-30 it no longer forbids a platform, nor asks for a tall heel
# counter or a tongue: those fixed the silhouette.
FOOT_ROOM = (
    "ROOM FOR THE FOOT: a real foot goes inside, standing on top of the "
    "midsole. Above the midsole the upper is roomy enough to hold a whole "
    "foot -- full toe-box height and a high instep."
)


# WHAT EACH REFERENCE BRINGS (admin, 2026-10-30). "Combine what they have in
# common" left only what every exemplar shares -- a sole and a colour -- so the
# shoe was generic. Now, measured on each exemplar's own parameters against
# the corpus (deviation = (value - corpus mean) / corpus range):
#   shared  a parameter at least two references push the same way, past
#           FEATURE_MIN; it is claimed, so no reference can contradict it;
#   own     each reference's strongest unclaimed deviation, one feature per
#           component across references, so two never fight over one part;
#           a reference with none passes on its shape words instead.
# Eyelet parameters are left out: closure is not to be fixed by a count.
FEATURE_MIN = 0.15
MAX_SHARED = 4
FEATURES = {   # parameter: (above the corpus, below it)
    "counter.ankle_collar_height": ("a high collar line", "a low-cut collar"),
    "counter.counter_height": ("a tall heel counter", "a low heel counter"),
    "sole.forefoot_stack_height": ("a thick forefoot sole", "a thin forefoot sole"),
    "sole.heel_stack_height": ("a thick heel stack", "a thin heel stack"),
    "sole.heel_to_toe_drop": ("a pronounced heel-to-toe drop", "a flat, level sole line"),
    "sole.outsole_thickness": ("a thick outsole", "a thin outsole"),
    "toe_box.taper_angle": ("a sharply tapered toe", "a broad, blunt toe"),
    "toe_box.toe_box_height": ("a tall toe box", "a low, sleek toe box"),
    "upper.coverage_height": ("an upper that rises high up the foot", "a low-cut upper"),
    "vamp.instep_curvature": ("a strongly curved instep", "a flat, straight instep"),
    "vamp.tongue_height": ("a tall tongue", "a low tongue"),
}


def reference_features(ref_params, corpus):
    """-> (shared phrases, [own phrases per reference]). See above."""
    dev = []
    for p in ref_params:
        d = {}
        for k in FEATURES:
            v, c = (p or {}).get(k), corpus.get(k)
            if isinstance(v, (int, float)) and c and c[2] > c[1]:
                d[k] = (v - c[0]) / (c[2] - c[1])
        dev.append(d)
    shared, claimed = [], set()
    for k in FEATURES:
        for sign in (1, -1):
            hits = [d[k] for d in dev if k in d and d[k] * sign >= FEATURE_MIN]
            if len(hits) >= 2:
                shared.append((abs(sum(hits) / len(hits)), FEATURES[k][sign < 0]))
                claimed.add(k)
    shared = [w for _a, w in sorted(shared, reverse=True)[:MAX_SHARED]]
    own, parts = [], set()
    for p, d in zip(ref_params, dev):
        mine = []
        for k, v in sorted(d.items(), key=lambda kv: -abs(kv[1])):
            part = k.split(".")[0]
            if abs(v) >= FEATURE_MIN and k not in claimed and part not in parts:
                mine.append(FEATURES[k][v < 0])
                parts.add(part)
                claimed.add(k)
                break
        if not mine:
            shp = [f"a {(p or {}).get(f'{c}.shape')} {lab}"
                   for c, lab in (("upper", "upper"), ("toe_box", "toe"))
                   if (p or {}).get(f"{c}.shape")]
            mine = shp
        own.append(mine)
    return shared, own


# THE REFERENCES ARE SEEN, NOT ONLY MEASURED (admin, 2026-10-29). The pruned
# exemplars of the chosen paths are sent with the brief (images.edit), and the
# shoe follows their outline and proportion -- admin's choice over style-only.
def reference_block(words, n, ref_params=()):
    lines = []
    if ref_params:
        import aggregate as AG
        shared, own = reference_features(ref_params, AG.corpus_stats())
        if shared:
            lines.append("- Shared: " + "; ".join(shared) + ".")
        for i, mine in enumerate(own, 1):
            if mine:
                lines.append(f"- From image {i}: " + "; ".join(mine) + ".")
    return (
        f"REFERENCE SHOES: the {n} attached image{'s are' if n > 1 else ' is'} "
        f"real shoe{'s' if n > 1 else ''} that people picked as \"{', '.join(words)}\". "
        "Follow their outline and proportions closely. "
        + ("Do not average them into a generic shoe: keep what they share AND "
           "the feature each one brings of its own, and resolve them into one "
           "coherent design in which every feature belongs (continuous lines, "
           "one rhythm of panels). " if n > 1 else
           "Make a new shoe from it rather than a copy of it. ")
        + "Leave out every logo, brand stripe, wordmark and tag."
        + ("\n" + "\n".join(lines) if lines else "")
    )


def build_prompt(kansei_words, params, last, extra="", n_refs=0, ref_params=(),
                 reading=None):
    """The design brief. Returned with the image so it can be audited.

    L1 IS A PRINCIPLE; THE LEAVES ARE THE DIFFERENTIATOR.
    The first word is the ontology root and every design under it shares it, so
    stating all the words as one flat list let the root dominate and made every
    shoe on a branch look alike. The root is now framed as a constraint the
    design must satisfy, and the L2/L3 words as what distinguishes THIS design
    from its siblings under the same root -- which is the job the leaf words
    were selected to do.
    """
    geo = describe_geometry(params, last)
    ws = [w for w in kansei_words if w]
    root = ws[0] if ws else ""
    leaves = ws[1:]

    character = (
        f"GOVERNING PRINCIPLE: the shoe must read as {root} — this constrains "
        f"the whole design.\n"
        f"DIFFERENTIATING CHARACTER: within that, it is specifically "
        f"{', '.join(leaves)}. These are what must make this shoe visibly "
        f"DIFFERENT from other {root} shoes — express them strongly in the "
        f"silhouette, the proportions and the panelling, not subtly.\n"
    ) if leaves else f"DESIGN CHARACTER: the shoe should read as {root}.\n"

    # THE DESIGN LEADS; THE FRAMING IS ONLY A CONSTRAINT.
    # This used to open with "A single athletic shoe, product photograph" and
    # close with "catalogue photography" -- the same frame on every design. An
    # image model anchors hardest on the opening noun phrase, so every brief
    # began by asking for the generic catalogue running shoe, and the words and
    # numbers after it only recoloured that one shoe. "athletic" in particular
    # was never chosen by any user. The framing that remains is what the
    # downstream gate, prune and Meshy actually need (one shoe, lateral view,
    # clean background), and nothing that prescribes a style.
    return (
        ("Footwear design concept, based on the reference shoes attached.\n"
         if n_refs else "Footwear design concept.\n")
        + character + "\n"
        + (appearance_block(ref_params, reading) if n_refs else REAL_SHOE_NO_REFS) + "\n\n"
        + (reference_block(ws, n_refs, ref_params) + "\n\n" if n_refs else "")
        + ("PROPORTIONS: " + "; ".join(geo) + ".\n\n" if geo else "")
        + NOT_A_TEMPLATE + "\n\n"
        + FOOT_ROOM + "\n\n"
        + (extra + "\n\n" if extra else "")
        + "OUTPUT CONSTRAINTS (for downstream 3D reconstruction, not style): "
        "exactly ONE shoe, seen in side profile (lateral view), whole shoe in "
        "frame, on a plain white background. No text, no logo, no brand marks, "
        "no human foot or leg."
    )


# ── generation ─────────────────────────────────────────────────────────
MAX_REFS = 3   # exemplar images sent with the brief


def generate(kansei_words, params, last, client, extra="", stem=None, refs=(),
             ref_params=(), reading=None):
    """refs: exemplar image paths, best first; ref_params: each one's own
    extracted parameters, in the same order (for the reference features and
    their appearance); reading: the user's means / not_means."""
    pairs = [(r, p) for r, p in zip(refs, list(ref_params) + [None] * len(refs))
             if os.path.exists(r)][:MAX_REFS]
    refs = [r for r, _p in pairs]
    # all or none: "image 2" in the brief must be the second image sent
    ref_params = [p for _r, p in pairs] if all(p for _r, p in pairs) else []
    prompt = build_prompt(kansei_words, params, last, extra, n_refs=len(refs),
                          ref_params=ref_params, reading=reading)
    fidelity = None
    if refs:
        from contextlib import ExitStack
        # the references held closely (admin, 2026-10-30); a model that does
        # not take the setting is asked again without it, and the note says so
        # (gpt-image-2 refused it on its first call, 2026-10-30)
        for fidelity in ("high", None):
            try:
                with ExitStack() as st:
                    kw = {"input_fidelity": fidelity} if fidelity else {}
                    r = client.images.edit(model=IMAGE_MODEL, prompt=prompt, size=IMAGE_SIZE,
                                           n=1, **kw,
                                           image=[st.enter_context(open(p, "rb")) for p in refs])
                break
            except Exception as e:
                if not fidelity or "fidelity" not in str(e).lower():
                    raise
    else:
        r = client.images.generate(model=IMAGE_MODEL, prompt=prompt,
                                   size=IMAGE_SIZE, n=1)
    b64 = r.data[0].b64_json
    if not b64:                       # some models return a url instead
        import acquire
        data, _ = acquire.fetch(r.data[0].url)
    else:
        data = base64.b64decode(b64)
    stem = stem or ("_".join(w for w in kansei_words if w) or "design")
    path = os.path.join(OUT_DIR, f"{stem}.png")
    with open(path, "wb") as f:
        f.write(data)
    # the brief is the admin's to audit, not the user's to read: kept beside the
    # image (the /generated route serves images only), never sent to the page
    with open(os.path.join(OUT_DIR, f"{stem}.prompt.txt"), "w", encoding="utf-8") as f:
        f.write(prompt + "\n\nREFERENCES:\n" + "\n".join(refs or ["(none)"])
                + f"\ninput_fidelity: {fidelity or 'default (not accepted or no references)'}\n")
    return {"path": path, "prompt": prompt, "bytes": data, "refs": refs}


# ── a design revised with the user's feedback (admin, 2026-11-05) ──────
# The user comments on a design they see (its image or its 3D model) under
# shape, colour and material; the next design is THAT design changed as they
# asked, not a new one from the references: image 1 is the design itself.
def revise(design_png, changes, keep, client, stem):
    """The design (image 1) made again with `changes` (the user's feedback as
    concrete edits) and everything in `keep` as it is. Writes <stem>.png and
    its prompt; returns {"path", "prompt", "bytes"}."""
    from contextlib import ExitStack
    prompt = (
        "Image 1 is the user's sneaker design. Draw this same design again with ONLY "
        "these changes, which the user asked for:\n"
        + "\n".join(f"- {c}" for c in changes) + "\n"
        + ("Keep everything else exactly as image 1 shows it:\n"
           + "\n".join(f"- {k}" for k in keep) + "\n" if keep else
           "Keep everything else exactly as image 1 shows it.\n")
        + REASONABLE + "\n\n"
        "OUTPUT CONSTRAINTS (for downstream 3D reconstruction, not style): exactly ONE "
        "shoe, seen in side profile (lateral view) like image 1, whole shoe in frame, on "
        "a plain white background. No text, no logo, no brand marks, no human foot or leg.")
    for fidelity in ("high", None):
        try:
            with ExitStack() as st:
                kw = {"input_fidelity": fidelity} if fidelity else {}
                r = client.images.edit(model=IMAGE_MODEL, prompt=prompt, size=IMAGE_SIZE, n=1,
                                       image=[st.enter_context(open(design_png, "rb"))], **kw)
            break
        except Exception as e:
            if not fidelity or "fidelity" not in str(e).lower():
                raise
    data = base64.b64decode(r.data[0].b64_json)
    path = os.path.join(OUT_DIR, f"{stem}.png")
    with open(path, "wb") as f:
        f.write(data)
    with open(os.path.join(OUT_DIR, f"{stem}.prompt.txt"), "w", encoding="utf-8") as f:
        f.write(prompt + "\n\nREFERENCES:\n" + design_png + "\n")
    return {"path": path, "prompt": prompt, "bytes": data}


# ── the other views, for Meshy (admin, 2026-11-03) ─────────────────────
# Meshy builds the mesh from several views of one shoe (multi-image-to-3D), so
# the outsole and the back are no longer guessed from a side view. These views
# are for Meshy only: the user never sees them (the page shows the design).
VIEWS = {
    "front": "seen straight from the front, the toe pointing at the camera, at the "
             "same height as image 1",
    "back": "seen straight from behind, the heel facing the camera, at the same "
            "height as image 1",
    "bottom": "seen straight from below: the outsole -- the face that touches the "
              "ground -- faces the camera, the whole sole from heel (left) to toe "
              "(right) in frame",
}
VIEWS_DIR = os.path.join(OUT_DIR, "views")


def generate_view(design_png, view, client, stem, outsole_png=None, extra=""):
    """The design (image 1) seen from another side; for "bottom" the outsole
    found under the user's words (image 2) gives the tread, drawn in the
    design's own sole colours, its logos left out. Writes
    views/<stem>.<view>.png and its prompt; returns {"path", "bytes"}."""
    from contextlib import ExitStack
    os.makedirs(VIEWS_DIR, exist_ok=True)
    refs = [design_png] + ([outsole_png] if view == "bottom" and outsole_png else [])
    prompt = (
        "Image 1 is a sneaker design. Show exactly this same single shoe -- the same "
        "shape, proportions, sole, colours, materials, laces and every detail, nothing "
        f"added or left out -- {VIEWS[view]}. Photorealistic product photo, the whole "
        "shoe in frame, on a plain white background, no shadow, no text, no logo, no "
        "brand marks, no human foot or leg.")
    if len(refs) > 1:
        prompt += (
            " The outsole's tread comes from image 2, a real sneaker's outsole: take its "
            "pattern -- lugs, grooves, flex lines, heel and forefoot zones -- fitted to "
            "this shoe's own sole outline, in the sole colours of image 1. Leave out any "
            "logo, emblem or lettering on image 2.")
    if extra:
        prompt += " " + extra.strip()
    for fidelity in ("high", None):
        try:
            with ExitStack() as st:
                kw = {"input_fidelity": fidelity} if fidelity else {}
                r = client.images.edit(model=IMAGE_MODEL, prompt=prompt, size=IMAGE_SIZE, n=1,
                                       image=[st.enter_context(open(x, "rb")) for x in refs], **kw)
            break
        except Exception as e:
            if not fidelity or "fidelity" not in str(e).lower():
                raise
    data = base64.b64decode(r.data[0].b64_json)
    path = os.path.join(VIEWS_DIR, f"{stem}.{view}.png")
    with open(path, "wb") as f:
        f.write(data)
    with open(os.path.join(VIEWS_DIR, f"{stem}.{view}.prompt.txt"), "w", encoding="utf-8") as f:
        f.write(prompt + "\n\nREFERENCES:\n" + "\n".join(refs) + "\n")
    return {"path": path, "bytes": data}


def vet(image_bytes, client):
    """Same Agent V gate a crawled photograph faces. No free pass."""
    import image_vetting as T
    vlm = T.classify_image(image_bytes, "image/png", client)
    return T.v_verdict(vlm)


def pipeline(kansei_words, params, last, client, wall_mm=1.2, stem=None,
             do_mesh=True, verbose=True, refs=(), ref_params=()):
    """words + parameters -> image -> vet -> prune -> Meshy -> scaled mesh."""
    from prune import prune
    from scale_mesh import scale_to_last
    from repair_params import repair

    # This route used to skip repair() entirely -- only compose_design ran it --
    # so the raw, height-inflated aggregate went straight into the brief.
    params, repairs = repair(params, last.get("collar", "low"))
    gen = generate(kansei_words, params, last, client, stem=stem, refs=refs,
                   ref_params=ref_params)
    if verbose:
        print(f"  image  -> {os.path.basename(gen['path'])}")

    verdict = vet(gen["bytes"], client)
    if verbose:
        print(f"  V gate -> {'PASS' if verdict['reject_reason'] is None else verdict['reject_reason']}"
              f"  (shoes={verdict['shoe_count']} view={verdict['view_quality']})")
    if verdict["reject_reason"] is not None:
        return {"ok": False, "stage": "vet", "reason": verdict["reject_reason"],
                "image": gen["path"], "prompt": gen["prompt"]}

    png, pinfo = prune(gen["bytes"], background_uniform=True,
                       expect_shoes=verdict["shoe_count"])
    if png is None:
        return {"ok": False, "stage": "prune", "reason": pinfo.get("reason"),
                "image": gen["path"], "prompt": gen["prompt"]}
    asset = os.path.join(OUT_DIR, (stem or "design") + ".pruned.png")
    with open(asset, "wb") as f:
        f.write(png)
    if verbose:
        print(f"  prune  -> subject {pinfo.get('subject_frac')}")

    out = {"ok": True, "image": gen["path"], "asset": asset,
           "prompt": gen["prompt"], "verdict": verdict, "prune": pinfo,
           "repairs": repairs,
           "parameters": {k: v for k, v in params.items()
                          if isinstance(v, (int, float))}}
    if do_mesh:
        import meshy_client
        m = meshy_client.generate(asset, stem=stem or "design",
                                  formats=("glb", "stl"), verbose=verbose)
        out["mesh"] = m
        if m["files"].get("stl"):
            out["scaled"] = scale_to_last(m["files"]["stl"], last)
    return out


if __name__ == "__main__":
    import argparse
    from resolve_size import resolve, USE_ATHLETIC
    import acquire
    from openai import OpenAI

    ap = argparse.ArgumentParser()
    ap.add_argument("--words", required=True, help="comma separated kansei words")
    ap.add_argument("--params", help="extract_2d cache json to seed parameters")
    ap.add_argument("--foot", type=float, required=True)
    ap.add_argument("--width", type=float, required=True)
    ap.add_argument("--collar", default="low", choices=["low", "mid", "high"])
    ap.add_argument("--no-mesh", action="store_true",
                    help="generate and vet the image only (no Meshy credits)")
    ap.add_argument("--stem")
    a = ap.parse_args()

    params = {}
    if a.params and os.path.exists(a.params):
        with open(a.params, encoding="utf-8") as f:
            params = (json.load(f) or {}).get("parameters", {})
    last = resolve(a.foot, a.width, a.collar, USE_ATHLETIC)
    cl = OpenAI(api_key=acquire.load_key("OPENAI_API_KEY"))
    words = [w.strip() for w in a.words.split(",")]

    res = pipeline(words, params, last, cl, stem=a.stem,
                   do_mesh=not a.no_mesh)
    print("\n" + json.dumps(
        {k: v for k, v in res.items() if k not in ("verdict", "prune")},
        indent=2, default=str))
