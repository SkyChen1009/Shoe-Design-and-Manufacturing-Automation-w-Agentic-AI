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

    ec = p.get("eyelet.pair_count")
    if ec:
        out.append(f"{int(ec)} pairs of eyelets")
    lp = p.get("eyelet.lacing_pattern")
    if lp and lp != "other":
        out.append(f"{str(lp).replace('_',' ')} lacing")
    pc = p.get("upper.panel_count")
    if pc:
        out.append(f"{int(pc)} main upper panels")
    perf = p.get("upper.perforation_density")
    if perf and perf != "none":
        out.append(f"{perf} perforation")
    return out


def describe_materials(p):
    """The 21 descriptors, verbatim. These are the whole reason for this route."""
    out = []
    for comp, label in (("upper", "upper"), ("sole", "midsole and outsole"),
                        ("toe_box", "toe box"), ("counter", "heel counter"),
                        ("vamp", "vamp"), ("eyelet", "eyelets")):
        tex = p.get(f"{comp}.texture")
        col = p.get(f"{comp}.color")
        shp = p.get(f"{comp}.shape")
        bits = [b for b in (tex, col) if b]
        if bits:
            out.append(f"{label}: {', '.join(bits)}"
                       + (f" ({shp})" if shp else ""))
    return out


# THE SHOE IS 3D-PRINTED (admin, 2026-10-28). The design image becomes the
# Meshy mesh, so whatever the image shows is what gets printed: an image of
# knit, suede or leather with laces and pull loops reconstructs into textures
# and parts a printer cannot make. The first sentence is the admin's own
# wording. It sits AFTER the materials line on purpose: the exemplar-derived
# materials (often "knit mesh", "suede") are read as colour zones, not textures.
PRINTABLE = (
    "3D PRINTING (overrides the materials above where they conflict): please "
    "generate the image and 3D mesh suitable for 3D printing, don't add extra "
    "accessories, and textures cannot be added on a 3D printing product. The "
    "shoe will be printed by a 3D printer; take this into consideration when "
    "deciding the textures, the shape and everything else. So: a simplified, "
    "one-piece moulded shoe with smooth printed surfaces; at most 5 flat solid "
    "colours, each a clean zone; no fabric, knit, mesh, suede, felt or leather "
    "texture (read any material named above only as its colour); no laces, "
    "toggles, pull loops, tags or other separate parts -- any lacing or panel "
    "detail is moulded into the surface as a shallow relief."
)

# THE FOOT GOES IN THROUGH THE COLLAR (admin, 2026-10-28). A printed shoe has
# no laces to open, and the cavity is cut with a real last: a Meshy shoe whose
# collar was narrower than the last's ankle was destroyed by the cut and could
# not be stretched cleanly. So the opening is designed wide from the start.
FOOT_OPENING = (
    "FOOT OPENING: a wide, generous collar opening -- it runs from the heel to "
    "about the middle of the shoe and is wide enough for a foot to slide in "
    "with no laces to open; a clearly visible, smooth, thick collar rim all "
    "the way round."
)

# THE TONGUE IS DRAWN, AND IT LIES FORWARD (admin, 2026-10-29). The first
# printable design was a slip-on with no tongue in the image, so Meshy made
# none. And a printed tongue cannot be pushed aside by the foot: one that leans
# back into the opening stands in the way in and is cut (cavity.py moves it
# forward, but the design should not need that).
TONGUE = (
    "TONGUE: a clearly visible tongue, moulded in one piece with the upper, "
    "rising in the throat between the two eyelet panels; it lies forward along "
    "the instep and ends at the front edge of the collar opening -- it does "
    "not lean back into the opening."
)

# ROOM FOR A WHOLE FOOT (admin, 2026-10-29). The last stands on the design's
# own footbed; the second design had a thick platform midsole under a low
# upper, so above its footbed there was far less room than a foot needs and
# stretching the upper over the last tore it.
FOOT_ROOM = (
    "ROOM FOR THE FOOT: a real foot goes inside, standing on top of the "
    "midsole. Above the midsole the upper is tall and roomy enough to hold a "
    "whole foot -- full toe-box height, a high instep under the tongue, the "
    "heel counter rising well above the heel. The midsole is of moderate "
    "thickness, not a platform: the upper is clearly taller than the sole."
)


def build_prompt(kansei_words, params, last, extra=""):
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
    mat = describe_materials(params)
    ws = [w for w in kansei_words if w]
    root = ws[0] if ws else ""
    leaves = ws[1:]

    character = (
        f"GOVERNING PRINCIPLE: the shoe must read as {root} — this constrains "
        f"the whole design.\n"
        f"DIFFERENTIATING CHARACTER: within that, it is specifically "
        f"{', '.join(leaves)}. These are what must make this shoe visibly "
        f"DIFFERENT from other {root} shoes — express them strongly in the "
        f"silhouette, the panelling and the materials, not subtly.\n"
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
        "Footwear design concept.\n"
        + character + "\n"
        + ("PROPORTIONS: " + "; ".join(geo) + ".\n\n" if geo else "")
        + ("MATERIALS AND COLOUR: " + "; ".join(mat) + ".\n\n" if mat else "")
        + PRINTABLE + "\n\n"
        + FOOT_OPENING + "\n\n"
        + TONGUE + "\n\n"
        + FOOT_ROOM + "\n\n"
        + (extra + "\n\n" if extra else "")
        + "OUTPUT CONSTRAINTS (for downstream 3D reconstruction, not style): "
        "exactly ONE shoe, seen in side profile (lateral view), whole shoe in "
        "frame, on a plain white background. No text, no logo, no brand marks, "
        "no human foot or leg."
    )


# ── generation ─────────────────────────────────────────────────────────
def generate(kansei_words, params, last, client, extra="", stem=None):
    prompt = build_prompt(kansei_words, params, last, extra)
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
    return {"path": path, "prompt": prompt, "bytes": data}


def vet(image_bytes, client):
    """Same Agent V gate a crawled photograph faces. No free pass."""
    import image_vetting as T
    vlm = T.classify_image(image_bytes, "image/png", client)
    return T.v_verdict(vlm)


def pipeline(kansei_words, params, last, client, wall_mm=1.2, stem=None,
             do_mesh=True, verbose=True):
    """words + parameters -> image -> vet -> prune -> Meshy -> scaled mesh."""
    from prune import prune
    from scale_mesh import scale_to_last
    from repair_params import repair

    # This route used to skip repair() entirely -- only compose_design ran it --
    # so the raw, height-inflated aggregate went straight into the brief.
    params, repairs = repair(params, last.get("collar", "low"))
    gen = generate(kansei_words, params, last, client, stem=stem)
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
