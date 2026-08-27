"""
Scale a generated mesh onto the last built from the user's foot.

Meshy returns a shape at ARBITRARY scale -- it is a reconstruction from one
photograph, and a photograph carries no size. This is the step that makes the
geometry physical: the mesh's longest axis is set to the last length computed
from the user's measured foot, and every other dimension follows.

Binary STL is parsed directly with numpy. A mesh library would be a heavier
dependency for what is a header, a triangle count, and 50 bytes per facet.

Run:
  python scripts/scale_mesh.py <mesh.stl> --foot 265 --width 98 --collar low
"""
import os
import sys
import struct
import numpy as np

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)
from resolve_size import resolve, USE_ATHLETIC


def read_stl(path):
    """Binary STL -> (n_facets, vertices Nx3x3). ASCII STL is not produced by
    Meshy, so it is rejected rather than half-supported."""
    with open(path, "rb") as f:
        raw = f.read()
    if raw[:5].lower().lstrip().startswith(b"solid") and b"facet" in raw[:512]:
        raise ValueError("ASCII STL not supported")
    n = struct.unpack("<I", raw[80:84])[0]
    expect = 84 + n * 50
    if len(raw) < expect:
        raise ValueError(f"truncated STL: {len(raw)} bytes, expected {expect}")
    data = np.frombuffer(raw[84:expect], dtype=np.uint8).reshape(n, 50)
    # bytes 12..48 of each facet are the 3 vertices (9 float32); 0..12 is the
    # normal, 48..50 the attribute word
    verts = data[:, 12:48].copy().view(np.float32).reshape(n, 3, 3)
    return n, verts


def write_stl(path, verts):
    n = verts.shape[0]
    out = bytearray(b"\0" * 80)
    out += struct.pack("<I", n)
    rec = np.zeros((n, 50), dtype=np.uint8)
    # recompute normals so the file is valid for slicers that trust them
    a, b, c = verts[:, 0], verts[:, 1], verts[:, 2]
    nrm = np.cross(b - a, c - a)
    ln = np.linalg.norm(nrm, axis=1, keepdims=True)
    nrm = np.divide(nrm, ln, out=np.zeros_like(nrm), where=ln > 0)
    rec[:, 0:12] = nrm.astype(np.float32).view(np.uint8).reshape(n, 12)
    rec[:, 12:48] = verts.astype(np.float32).view(np.uint8).reshape(n, 36)
    out += rec.tobytes()
    with open(path, "wb") as f:
        f.write(bytes(out))
    return path


def measure(verts):
    flat = verts.reshape(-1, 3)
    lo, hi = flat.min(axis=0), flat.max(axis=0)
    ext = hi - lo
    order = np.argsort(-ext)          # longest axis first
    return {"min": lo, "max": hi, "extent": ext,
            "length_axis": int(order[0]), "width_axis": int(order[2]),
            "height_axis": int(order[1])}


def scale_to_last(path, last, out_path=None):
    """Set the mesh's longest axis to last_length_mm. Returns a report.

    The longest extent is taken as shoe length. That holds for a shoe and is
    checked: if the longest axis is not clearly dominant the mesh is probably
    not a shoe, and the caller is told rather than silently handed a bad scale.
    """
    n, verts = read_stl(path)
    m = measure(verts)
    ext = m["extent"]
    longest = float(ext[m["length_axis"]])
    if longest <= 0:
        raise ValueError("degenerate mesh: zero extent")
    second = float(np.sort(ext)[-2])
    if longest < second * 1.15:
        raise ValueError(
            f"longest axis ({longest:.3f}) is not clearly dominant over the "
            f"next ({second:.3f}) -- this may not be a shoe; refusing to scale")

    factor = last["last_length_mm"] / longest
    scaled = verts * factor
    sm = measure(scaled)
    out_path = out_path or path.replace(".stl", ".scaled.stl")
    write_stl(out_path, scaled)
    return {
        "input": os.path.basename(path), "output": os.path.basename(out_path),
        "facets": n,
        "raw_extent": [round(float(x), 4) for x in ext],
        "scale_factor": round(factor, 4),
        "physical_mm": {
            "length": round(float(sm["extent"][m["length_axis"]]), 1),
            "height": round(float(sm["extent"][m["height_axis"]]), 1),
            "width": round(float(sm["extent"][m["width_axis"]]), 1),
        },
        "last": last,
    }


if __name__ == "__main__":
    import argparse, json
    ap = argparse.ArgumentParser()
    ap.add_argument("mesh")
    ap.add_argument("--foot", type=float, required=True, help="foot length mm")
    ap.add_argument("--width", type=float, required=True, help="foot width mm")
    ap.add_argument("--collar", default="low", choices=["low", "mid", "high"])
    ap.add_argument("--use", default=USE_ATHLETIC, choices=["casual", "athletic"])
    a = ap.parse_args()
    last = resolve(a.foot, a.width, a.collar, a.use)
    print(json.dumps(scale_to_last(a.mesh, last), indent=2))
