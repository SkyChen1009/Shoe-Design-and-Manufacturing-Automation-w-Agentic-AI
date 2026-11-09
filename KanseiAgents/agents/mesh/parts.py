"""
The six components of a design, each shown on its own before assembly.

Developer mode (admin, 2026-11-05: "將未組合前的六個部件的圖片結果生成出來";
one image per component, made for EVERY design image). PAID: six image
generations per design. The design image is image 1 of each edit, so the
part keeps the design's colour, material and details.

Run as a background job (runtime/jobs.py, kind "parts") that generate_design
and revise_design start: it runs beside the Mesh agent and outlives it -- a
Mesh run stopped for the user's feedback leaves its design's parts to finish.
The images go to data/generated/designs/parts/<design>/<part>.png, never into
the session (the job would race the Mesh agent writing it); the page reads
the folder (GET /api/designs).
"""
import base64
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack

_r = os.path.dirname(os.path.abspath(__file__))
while not os.path.exists(os.path.join(_r, ".kansei_root")):
    _r = os.path.dirname(_r)
sys.path.insert(0, os.path.join(_r, "runtime"))
import paths as P  # noqa: E402
import agent as A  # noqa: E402

DIR = os.path.join(P.DESIGNS, "parts")
# the six components Visual reads (extract_2d), as a shoemaker cuts or
# moulds them before they are put together
PARTS = (
    ("upper", "the quarters -- the side panels of the upper -- as the separate cut pieces "
              "before they are stitched, laid flat side by side"),
    ("vamp", "the vamp and the tongue -- the front panel over the instep and the tongue -- "
             "as separate cut pieces, laid flat side by side"),
    ("toe_box", "the toe box -- the toe cap that covers the toes -- as the separate piece "
                "before it is stitched on, seen from the side and from above"),
    ("counter", "the heel counter with its collar -- the piece that wraps the heel -- on its "
                "own, seen from the side"),
    ("eyelet", "the eyelet stay -- the strip that carries the lace holes, with its eyelets -- "
               "as the separate piece, laid flat, without laces"),
    ("sole", "the sole unit -- midsole and outsole together -- on its own with no upper on "
             "it, seen from the side"),
)
WORKERS = 3


def folder(design):
    return os.path.join(DIR, os.path.basename(design))


def _client():
    import acquire
    from openai import OpenAI
    return OpenAI(api_key=acquire.load_key("OPENAI_API_KEY"))


def _prompt(what):
    return ("Image 1 is a sneaker design. Show ONLY one of its components, taken apart "
            f"from the rest of the shoe: {what}. It is exactly that component of this "
            "shoe -- its shape, colour, material, texture, stitching and details as image 1 "
            "shows them, nothing added -- with every other part of the shoe left out. "
            "Photorealistic product photo, the whole piece in frame, on a plain white "
            "background, no shadow, no text, no logo, no brand marks, no labels.")


def _one(client, image, design, part, what, session, root, sig):
    import synthesize_image as SY
    out = os.path.join(folder(design), part + ".png")
    if os.path.exists(out):
        return "kept"
    prompt = _prompt(what)
    for fidelity in ("high", None):
        try:
            with ExitStack() as st:
                kw = {"input_fidelity": fidelity} if fidelity else {}
                r = client.images.edit(model=SY.IMAGE_MODEL, prompt=prompt, size=SY.IMAGE_SIZE,
                                       n=1, image=[st.enter_context(open(image, "rb"))], **kw)
            break
        except Exception as e:
            if not fidelity or "fidelity" not in str(e).lower():
                raise
    with open(out + ".tmp", "wb") as f:
        f.write(base64.b64decode(r.data[0].b64_json))
    os.replace(out + ".tmp", out)
    with open(os.path.join(folder(design), part + ".prompt.txt"), "w", encoding="utf-8") as f:
        f.write(prompt + "\n\nREFERENCE:\n" + image + "\n")
    A.emit(session, "ui", action="parts", root=root, sig=sig, design=design, part=part)
    return "made"


def make(design, image, session, root, sig):
    """Each of the six parts of `design` (its image `image`), three at a time;
    a part already made is kept. Returns {part: "made" | "kept" | error}."""
    if os.environ.get("KANSEI_DRY_RUN"):
        raise PermissionError("dry run: the parts are not made (they cost money)")
    os.makedirs(folder(design), exist_ok=True)
    client = _client()

    def run(p):
        try:
            return p[0], _one(client, image, design, p[0], p[1], session, root, sig)
        except Exception as e:
            return p[0], f"{type(e).__name__}: {str(e)[:200]}"
    with ThreadPoolExecutor(WORKERS) as ex:
        res = dict(ex.map(run, PARTS))
    A.emit(session, "ui", action="parts", root=root, sig=sig, design=design, part=None)
    return res


def listing(design):
    """{part: path} of the parts made so far, in PARTS order."""
    return {p: os.path.join(folder(design), p + ".png") for p, _w in PARTS
            if os.path.exists(os.path.join(folder(design), p + ".png"))}
