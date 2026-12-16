"""
Carve the outsole's tread into a design's mesh (admin, 2026-11-03: "把紋路刻
上去"). Meshy builds the outline of the sole from the hidden bottom view but
leaves its face flat; this puts the tread back.

    python agents/mesh/tread.py <mesh.glb> <bottom_view.png> <out.glb> <shoe_mm>

1. The tread from the bottom view (scipy, outside Blender): the raised lugs --
   white on white, seen only by their edges -- are the closed outlines of the
   shading edges, filled. Anything inside the sole's outline that is not a
   lug is ground to be recessed.
2. In Blender (headless): the mesh's underside is sampled from below on a
   GRID_MM grid; the bottom view is fitted onto that footprint (box to box,
   heel/toe and medial/lateral by the best overlap). A rim RIM_MM wide stays
   whole, so the cut never reaches the shoe's side.
3. Everything inside the rim that is not a lug sinks DEPTH_MM, following the
   underside (toe spring included): one boolean difference with a stamp. The
   lugs and the rim stay where the ground is, so the shoe's length, width,
   height and footprint do not change, and the last's room (SOLE_MM above
   the bottom, cavity.py) is never reached.

Only the face that touches the ground changes; the mesh is not bent or
stretched. Writes <out.glb>, <out>.json (what it measured), <out>.mask.png
(the lugs found, over the view) and <out>.bottom.png (the carved underside).
"""
import json
import os
import subprocess
import sys

try:
    import bpy
    IN_BLENDER = True
except ImportError:
    IN_BLENDER = False

if IN_BLENDER:
    BLENDER = None         # already inside Blender
else:                      # where blender.exe is: runtime/paths.py (BLENDER_EXE overrides)
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "runtime"))
    import paths as _P     # noqa: E402
    BLENDER = _P.BLENDER
DEPTH_MM = 1.2      # how far the ground between the lugs is recessed
RIM_MM = 4.0        # the outer band of the sole that stays whole
GRID_MM = 0.4       # the stamp's grid (a 0.4 mm nozzle draws no finer)
MIN_IOU = 0.80      # the bottom view's outline against the mesh's footprint
# lug detection on the bottom view (1024 px, a sole ~980 px long)
EDGE_SIGMA = 1.5    # gradient smoothing: the rubber's grain is finer
EDGE_LO, EDGE_HI = 2.2, 4.5   # hysteresis on the gradient (grey levels/px)
CLOSE_PX = 5        # joins a lug's two sides (a 9 px line) and a dot's arc
OPEN_PX = 4         # drops edge bands that enclosed nothing
MIN_LUG_PX = 80
RIM_PX = 14         # the view's own rim, never a lug


def tread_mask(view_png, out_png):
    """Lugs and outline of the bottom view -> out_png (R: lug, G: sole) and
    a preview (<out_png>.preview.png). Returns what it found."""
    import numpy as np
    from PIL import Image
    from scipy import ndimage as nd
    g = np.asarray(Image.open(view_png).convert("RGB"), dtype=float).mean(2)
    sil = nd.binary_fill_holes(nd.binary_closing(g < 248, iterations=3))
    lab, n = nd.label(sil)
    if not n:
        raise ValueError("no sole in the bottom view")
    sil = lab == (np.argmax(nd.sum(sil, lab, range(1, n + 1))) + 1)
    inner = nd.binary_erosion(sil, iterations=RIM_PX)

    def disk(r):
        return np.add.outer(np.arange(-r, r + 1) ** 2, np.arange(-r, r + 1) ** 2) <= r * r
    gm = nd.gaussian_gradient_magnitude(g, EDGE_SIGMA)
    weak = (gm > EDGE_LO) & inner
    lab, n = nd.label(weak)
    ids = np.unique(lab[(gm > EDGE_HI) & weak])
    e = np.isin(lab, ids[ids > 0])
    e = nd.binary_opening(e, structure=disk(1))
    m = nd.binary_fill_holes(nd.binary_closing(e, structure=disk(CLOSE_PX)))
    m = nd.binary_opening(m, structure=disk(OPEN_PX))
    lab, n = nd.label(m)
    sz = nd.sum(m, lab, range(1, n + 1))
    m = np.isin(lab, 1 + np.flatnonzero(sz >= MIN_LUG_PX)) & inner
    rgb = np.zeros(g.shape + (3,), np.uint8)
    rgb[..., 0], rgb[..., 1] = m * 255, sil * 255
    Image.fromarray(rgb).save(out_png)
    vis = np.stack([g] * 3, -1).astype(np.uint8)
    vis[m] = (220, 60, 40)
    vis[sil & ~inner] = (60, 120, 220)
    Image.fromarray(vis).save(out_png[:-4] + ".preview.png")
    return {"lugs": int((sz >= MIN_LUG_PX).sum()),
            "lug_share_of_sole": round(float(m.sum() / max(inner.sum(), 1)), 3)}


def run(mesh, view_png, out, shoe_mm):
    """Carve; returns the report (ok False with a reason when it could not)."""
    stem = out[:-4] if out.lower().endswith(".glb") else out
    mask_png = stem + ".mask.png"
    rep = {"mask": tread_mask(view_png, mask_png)}
    if rep["mask"]["lugs"] < 5:
        return {**rep, "ok": False, "reason": "no tread found in the bottom view"}
    for p in (stem + ".json", out):
        if os.path.exists(p):
            os.remove(p)
    r = subprocess.run([BLENDER, "-b", "--factory-startup", "--python", os.path.abspath(__file__), "--",
                        json.dumps({"mesh": os.path.abspath(mesh), "mask": os.path.abspath(mask_png),
                                    "out": os.path.abspath(out), "shoe_mm": float(shoe_mm)})],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if not os.path.exists(stem + ".json"):
        return {**rep, "ok": False, "reason": "Blender failed: " + (r.stdout + r.stderr)[-400:]}
    with open(stem + ".json", encoding="utf-8") as f:
        rep.update(json.load(f))
    rep["mask_preview"] = mask_png[:-4] + ".preview.png"
    return rep


if IN_BLENDER:
    import bmesh
    import numpy as np
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree

    def _health(bm):
        return {"faces": len(bm.faces),
                "open_edges": sum(1 for e in bm.edges if e.is_boundary),
                "nonmanifold_edges": sum(1 for e in bm.edges if not e.is_manifold)}

    def _erode(m, r):
        for _ in range(r):
            m = m & np.roll(m, 1, 0) & np.roll(m, -1, 0) & np.roll(m, 1, 1) & np.roll(m, -1, 1)
        return m

    def _no_checkers(m):
        """Two carved cells touching only at a corner would share a vertex
        between two walls (not a manifold): fill such a 2x2 block."""
        while True:
            a, b, c, d = m[:-1, :-1], m[:-1, 1:], m[1:, :-1], m[1:, 1:]
            bad = (a & d & ~b & ~c) | (b & c & ~a & ~d)
            if not bad.any():
                return m
            i, j = np.nonzero(bad)
            for di in (0, 1):
                for dj in (0, 1):
                    m[i + di, j + dj] = True

    def _sample(img, u, v):
        """Nearest pixel of img at (u, v) in [0, 1] (u along the width, v down)."""
        h, w = img.shape
        x = np.clip((u * (w - 1)).round().astype(int), 0, w - 1)
        y = np.clip((v * (h - 1)).round().astype(int), 0, h - 1)
        return img[y, x]

    def main(a):
        out = a["out"]
        stem = out[:-4]
        rep = {"ok": False, "depth_mm": DEPTH_MM, "rim_mm": RIM_MM, "grid_mm": GRID_MM}

        def done(reason=None):
            if reason:
                rep["reason"] = reason
                print("TREAD " + reason)
            with open(stem + ".json", "w", encoding="utf-8") as f:
                json.dump(rep, f, indent=1)

        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.gltf(filepath=a["mesh"])
        obs = [o for o in bpy.context.scene.objects if o.type == "MESH"]
        bpy.ops.object.select_all(action="DESELECT")
        for o in obs:
            o.select_set(True)
        bpy.context.view_layer.objects.active = obs[0]
        if len(obs) > 1:
            bpy.ops.object.join()
        shoe = bpy.context.view_layer.objects.active
        bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
        for o in list(bpy.context.scene.objects):
            if o is not shoe:
                bpy.data.objects.remove(o, do_unlink=True)
        # the shading normals as they are: Blender keeps custom normals relative
        # to each corner's neighbours, so merging the seams below bends them
        # (white patches on the upper, 2026-11-03) -- kept as plain vectors
        # and put back after the cut
        nrm = np.empty(len(shoe.data.loops) * 3)
        shoe.data.corner_normals.foreach_get("vector", nrm)
        shoe.data.attributes.new("tread_n", "FLOAT_VECTOR", "CORNER").data.foreach_set("vector", nrm)
        bm = bmesh.new()
        bm.from_mesh(shoe.data)
        # the UV seams Meshy splits are one surface: the cut needs it closed
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)
        rep["shoe_before"] = _health(bm)
        bm.to_mesh(shoe.data)
        bm.free()
        me = shoe.data
        co = np.empty(len(me.vertices) * 3)
        me.vertices.foreach_get("co", co)
        co = co.reshape(-1, 3)
        lo, hi = co.min(0), co.max(0)
        k = a["shoe_mm"] / (hi[0] - lo[0])          # mm per model unit (length = x)
        rep["mm_per_unit"] = round(float(k), 3)
        step = GRID_MM / k
        bvh = BVHTree.FromObject(shoe, bpy.context.evaluated_depsgraph_get())

        # the underside from below, on the grid
        nx = int((hi[0] - lo[0]) / step) + 1
        ny = int((hi[1] - lo[1]) / step) + 1
        xs = lo[0] + (np.arange(nx) + 0.5) * step
        ys = lo[1] + (np.arange(ny) + 0.5) * step
        z0 = lo[2] - 1.0
        bz = np.full((ny, nx), np.nan)
        poly = np.full((ny, nx), -1, int)
        down = Vector((0, 0, 1))
        for j, y in enumerate(ys):
            for i, x in enumerate(xs):
                hit, nrm, fi, _d = bvh.ray_cast(Vector((x, y, z0)), down)
                if hit is not None and nrm.z < -0.3:
                    bz[j, i], poly[j, i] = hit.z, fi
        foot = ~np.isnan(bz)
        rep["footprint_mm2"] = round(float(foot.sum() * GRID_MM ** 2))

        # the bottom view onto the footprint: box to box, the best of 4 turns
        img = bpy.data.images.load(a["mask"])
        w, h = img.size
        px = np.array(img.pixels[:], dtype=np.float32).reshape(h, w, 4)[::-1]   # row 0 = top
        lug, sil = px[..., 0] > 0.5, px[..., 1] > 0.5
        rr, cc = np.nonzero(sil)
        r0, r1, c0, c1 = rr.min(), rr.max(), cc.min(), cc.max()
        lug, sil = lug[r0:r1 + 1, c0:c1 + 1], sil[r0:r1 + 1, c0:c1 + 1]
        fj, fi = np.nonzero(foot)
        j0, j1, i0, i1 = fj.min(), fj.max(), fi.min(), fi.max()
        U, V = np.meshgrid((np.arange(nx) - i0) / max(i1 - i0, 1), (np.arange(ny) - j0) / max(j1 - j0, 1))
        best, tried = None, {}
        for fu in (False, True):
            for fv in (False, True):
                u, v = (1 - U if fu else U), (1 - V if fv else V)
                s = _sample(sil, u, v) & (U >= 0) & (U <= 1) & (V >= 0) & (V <= 1)
                iou = (s & foot).sum() / max((s | foot).sum(), 1)
                tried[f"heel_toe={fu} sides={fv}"] = round(float(iou), 3)
                if best is None or iou > best[0]:
                    best = (iou, fu, fv, u, v)
        iou, fu, fv, u, v = best
        rep["outline_iou"] = round(float(iou), 3)
        rep["view_flipped"] = {"heel_toe": fu, "sides": fv}
        rep["outline_iou_tried"] = tried
        if iou < MIN_IOU:
            return done(f"the bottom view's outline does not match the mesh's footprint "
                        f"(overlap {iou:.2f} < {MIN_IOU})")
        lugs = _sample(lug, u, v)
        carve = _erode(foot, int(round(RIM_MM / GRID_MM))) & ~lugs
        carve = _no_checkers(carve.copy())
        carve &= foot
        rep["recessed_mm2"] = round(float(carve.sum() * GRID_MM ** 2))
        rep["ground_kept_share"] = round(float(1 - carve.sum() / max(foot.sum(), 1)), 3)
        if carve.sum() < 100:
            return done("nothing to recess")

        # the stamp: a column under every recessed cell, up to DEPTH_MM into
        # the underside; corners shared, so it is one closed piece
        dz = DEPTH_MM / k
        zb = lo[2] - 2.0 / k
        cj, ci = np.nonzero(carve)
        corner_top = {}
        for j, i in zip(cj, ci):
            for c in ((j, i), (j, i + 1), (j + 1, i), (j + 1, i + 1)):
                corner_top.setdefault(c, []).append(bz[j, i] + dz)
        keys = list(corner_top)
        idx = {c: n for n, c in enumerate(keys)}
        X = lo[0] + np.array([c[1] for c in keys]) * step
        Y = lo[1] + np.array([c[0] for c in keys]) * step
        verts = [(x, y, max(t)) for x, y, t in zip(X, Y, (corner_top[c] for c in keys))]
        nv = len(verts)
        verts += [(x, y, zb) for x, y in zip(X, Y)]
        faces = []
        for j, i in zip(cj, ci):
            a_, b_, c_, d_ = idx[(j, i)], idx[(j, i + 1)], idx[(j + 1, i + 1)], idx[(j + 1, i)]
            faces.append((a_, b_, c_, d_))                       # top (normal +z)
            faces.append((d_ + nv, c_ + nv, b_ + nv, a_ + nv))   # bottom
        pad = np.zeros((ny + 2, nx + 2), bool)
        pad[1:-1, 1:-1] = carve
        for j, i in zip(cj, ci):
            for (dj, di), (p, q) in (((-1, 0), ((j, i + 1), (j, i))),
                                     ((1, 0), ((j + 1, i), (j + 1, i + 1))),
                                     ((0, -1), ((j, i), (j + 1, i))),
                                     ((0, 1), ((j + 1, i + 1), (j, i + 1)))):
                if not pad[j + dj + 1, i + di + 1]:
                    p, q = idx[p], idx[q]
                    faces.append((p, q, q + nv, p + nv))
        sm = bpy.data.meshes.new("stamp")
        sm.from_pydata(verts, [], faces)
        sm.validate()
        sb = bmesh.new()
        sb.from_mesh(sm)
        bmesh.ops.recalc_face_normals(sb, faces=sb.faces)
        bmesh.ops.dissolve_limit(sb, angle_limit=0.002, verts=sb.verts, edges=sb.edges)
        bmesh.ops.triangulate(sb, faces=sb.faces)
        rep["stamp"] = _health(sb)
        # the groove's walls take the sole's colour: the stamp carries the
        # sole's material and, everywhere, the UV of the sole's middle
        mid = np.argwhere(carve)[len(cj) // 2]
        fpoly = me.polygons[int(poly[mid[0], mid[1]])]
        uvl = me.uv_layers.active
        sb.to_mesh(sm)
        sb.free()
        if uvl is not None:
            suv = sm.uv_layers.new(name=uvl.name)
            uv = uvl.data[fpoly.loop_indices[0]].uv
            for d in suv.data:
                d.uv = uv
        if me.materials:
            sm.materials.append(me.materials[fpoly.material_index])
        stamp = bpy.data.objects.new("stamp", sm)
        bpy.context.scene.collection.objects.link(stamp)

        mod = shoe.modifiers.new("tread", "BOOLEAN")
        mod.operation, mod.solver, mod.object = "DIFFERENCE", "EXACT", stamp
        mod.material_mode = "TRANSFER"
        bpy.context.view_layer.objects.active = shoe
        bpy.ops.object.modifier_apply(modifier="tread")
        bpy.data.objects.remove(stamp, do_unlink=True)
        me = shoe.data
        n = np.empty(len(me.loops) * 3)
        me.attributes["tread_n"].data.foreach_get("vector", n)
        n = n.reshape(-1, 3)
        fn = np.empty(len(me.polygons) * 3)
        me.polygons.foreach_get("normal", fn)
        ls = np.empty(len(me.polygons), int)
        me.polygons.foreach_get("loop_start", ls)
        lt = np.empty(len(me.polygons), int)
        me.polygons.foreach_get("loop_total", lt)
        fn = np.repeat(fn.reshape(-1, 3), lt, axis=0)       # each corner's face normal
        ln = np.linalg.norm(n, axis=1)
        new = ln < 0.5                                     # the groove's own faces
        n[new] = fn[new]
        n[~new] /= ln[~new, None]
        me.normals_split_custom_set(n.tolist())
        me.attributes.remove(me.attributes["tread_n"])
        rep["corners_normal_kept"] = int((~new).sum())
        bm = bmesh.new()
        bm.from_mesh(shoe.data)
        rep["shoe_after"] = _health(bm)
        nb = rep["shoe_before"]
        na = rep["shoe_after"]
        bm.free()
        if na["faces"] <= nb["faces"] or na["nonmanifold_edges"] > nb["nonmanifold_edges"] + 50:
            return done(f"the cut did not close: {nb} -> {na}")
        # the shoe's size must not have changed
        co2 = np.empty(len(shoe.data.vertices) * 3)
        shoe.data.vertices.foreach_get("co", co2)
        co2 = co2.reshape(-1, 3)
        rep["size_change_mm"] = [round(float(x), 2) for x in
                                 ((co2.max(0) - co2.min(0)) - (hi - lo)) * k]
        bpy.ops.object.select_all(action="DESELECT")
        shoe.select_set(True)
        bpy.ops.export_scene.gltf(filepath=out, export_format="GLB", use_selection=True)

        # the underside, for a person to look at
        sc = bpy.context.scene
        cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
        sc.collection.objects.link(cam)
        sc.camera = cam
        cam.data.type = "ORTHO"
        cam.data.ortho_scale = float(hi[0] - lo[0]) * 1.05
        c = (lo + hi) / 2
        cam.location = (c[0], c[1], lo[2] - (hi[0] - lo[0]))
        cam.rotation_euler = (3.14159265, 0, 0)
        sc.render.engine = "BLENDER_WORKBENCH"
        sc.render.resolution_x, sc.render.resolution_y = 1400, 600
        sh = sc.display.shading
        sh.light, sh.color_type = "MATCAP", "SINGLE"
        sh.show_cavity, sh.cavity_type = True, "BOTH"
        sh.curvature_ridge_factor = sh.curvature_valley_factor = 2.0
        sc.render.filepath = stem + ".bottom.png"
        bpy.ops.render.render(write_still=True)
        rep["ok"] = True
        done()
        print("TREAD ok " + json.dumps({k_: rep[k_] for k_ in ("outline_iou", "recessed_mm2",
                                                               "ground_kept_share", "size_change_mm")}))

    main(json.loads(sys.argv[sys.argv.index("--") + 1]))

elif __name__ == "__main__":
    print(json.dumps(run(sys.argv[1], sys.argv[2], sys.argv[3], float(sys.argv[4])), indent=1))
