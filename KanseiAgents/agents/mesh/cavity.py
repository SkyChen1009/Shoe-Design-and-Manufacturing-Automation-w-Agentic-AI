"""
CUT THE FOOT CAVITY: shoe mesh minus the last, without breaking the outside.

    python agents/mesh/cavity.py <shoe.glb> [--last <last.obj>] [--size 9] [--collar low]

The Mesh agent runs Blender headless (no window, no clicks): this file starts
Blender with itself as the script, and the part below `if IN_BLENDER` does the
work inside Blender's Python. Decision, 2026-10-28: the cavity is the last
subtracted from the generated shoe; the shoe's textured outside must not break
anywhere except the collar opening -- if the last would break through, the
shoe is enlarged first (admin choice), never the last shrunk: the last is the
fit.

STEPS (inside Blender)
 1. Shoe: glTF splits vertices along UV seams, so a Meshy GLB imports as
    thousands of pieces; merge by distance closes it (UVs live on the face
    corners and survive). Scaled to millimetres by the last's length.
 2. Last: keep the largest piece, fill holes, voxel-remesh at LAST_VOXEL_MM
    (closed by construction). Cached: the raw template has 3.3 M faces.
 3. Align: both have length on X and height on Z; the heel is the end whose
    top is higher. The last is levelled first: rotated until its heel seat
    stands DROP_RATIO x length above its ball tread. Heel to heel (WALL_MM behind the last), centred in width,
    the last's lowest point SOLE_MM above the shoe's. Left and right are both
    tried (the photo may show either foot); the one that needs less
    enlarging wins.
 4. Clearance: every last vertex that must be ENCLOSED -- below the collar
    height, or ahead of the throat -- needs WALL_MM of shoe outside it.
    Where it has less, the shoe's surface is pushed out to WALL_MM beyond
    the last and the push is smoothed over neighbouring vertices (positions
    only: UVs stay, the texture stretches but does not break). Repeated
    until clear; a round that makes it worse is undone.
 5. Boolean difference (Manifold solver, Exact if Manifold refuses). Cavity
    faces get a plain material; the shoe's faces keep their texture.
 6. Verify, measured: the result is closed (no open or non-manifold edges)
    and the cavity meets the outside along exactly ONE loop -- the collar
    opening. A second loop is a break-through.
Writes <out>.glb (textured, for the viewer), <out>.stl (for slicing) and
<out>.json (the report).
"""
import json
import math
import os
import subprocess
import sys

try:
    import bpy  # noqa: F401
    IN_BLENDER = True
except ImportError:
    IN_BLENDER = False

WALL_MM = 2.0          # thinnest shoe wall left around the last
SOLE_MM = 10.0         # under-foot thickness: last bottom above shoe bottom
DROP_RATIO = 0.030     # heel seat above ball tread, x last length (= repair_params DROP_TYPICAL)
THROAT = 0.62          # opening may run from the heel to this fraction of the last
LAST_VOXEL_MM = 1.0    # voxel remesh of the last: closed by construction
MAX_ROUNDS = 8         # enlarging rounds; the best one is kept
SMOOTH_ITERS = 12      # neighbour rings a push fades out over
RIM_BAND_MM = 5.0      # the lip around the opening, exempt from the wall check
OPENING_FLOOR = 0.60   # the shoe's own collar may dip to this x the chosen collar
                       # height: a low-top's collar is highest at the heel and
                       # dips under the ankle bones (this one to ~40 mm)
MAX_EDGE_MM = 4.0      # shoe edges longer than this are split before pushing
LINING_DOT = 0.3       # a shoe vertex facing less along the last's normal is lining (-0.2 tried: worse)
COLLAR_RATIO = {"low": 0.240, "mid": 0.330, "high": 0.420}   # = resolve_size

BLENDER = os.environ.get("BLENDER_EXE", r"D:\Blender\blender.exe")


def run(shoe, last, out, size=9.0, collar="low", blender=BLENDER):
    """Run the cut in Blender; returns the report dict."""
    args = {"shoe": os.path.abspath(shoe), "last": os.path.abspath(last),
            "out": os.path.abspath(out), "size": size, "collar": collar}
    p = subprocess.run([blender, "-b", "--factory-startup", "--python",
                        os.path.abspath(__file__), "--", json.dumps(args)],
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace")
    for line in p.stdout.splitlines():
        if line.startswith("CAVITY "):
            print(line[7:])
    rep = out + ".json"
    if not os.path.exists(rep):
        raise RuntimeError("Blender did not finish:\n" + (p.stdout + p.stderr)[-3000:])
    with open(rep, encoding="utf-8") as f:
        return json.load(f)


if IN_BLENDER:
    import bmesh
    from mathutils import Matrix, Vector
    from mathutils.bvhtree import BVHTree

    def log(msg):
        print("CAVITY " + msg, flush=True)

    def _import(path):
        before = set(bpy.data.objects)
        if path.lower().endswith((".glb", ".gltf")):
            bpy.ops.import_scene.gltf(filepath=path)
        else:
            bpy.ops.wm.obj_import(filepath=path)
        obs = [o for o in set(bpy.data.objects) - before if o.type == "MESH"]
        bm = bmesh.new()
        mats = []
        for o in obs:
            me = o.data.copy()
            me.transform(o.matrix_world)
            off = len(mats)
            mats += list(me.materials)
            for poly in me.polygons:
                poly.material_index += off
            bm.from_mesh(me)
        for o in set(bpy.data.objects) - before:
            bpy.data.objects.remove(o, do_unlink=True)
        return bm, mats

    def _shells(bm):
        bm.faces.ensure_lookup_table()
        seen, shells = set(), []
        for f in bm.faces:
            if f.index in seen:
                continue
            stack, shell = [f], []
            seen.add(f.index)
            while stack:
                g = stack.pop()
                shell.append(g)
                for e in g.edges:
                    for h in e.link_faces:
                        if h.index not in seen:
                            seen.add(h.index)
                            stack.append(h)
            shells.append(shell)
        return shells

    def _health(bm):
        return {"faces": len(bm.faces),
                "open_edges": sum(1 for e in bm.edges if e.is_boundary),
                "nonmanifold_edges": sum(1 for e in bm.edges if not e.is_manifold),
                "pieces": len(_shells(bm))}

    def _bbox(bm):
        xs = [v.co for v in bm.verts]
        return (Vector([min(c[i] for c in xs) for i in range(3)]),
                Vector([max(c[i] for c in xs) for i in range(3)]))

    def _heel_at_min_x(bm):
        """Rotate 180 degrees about Z if the heel (the higher top) is at +X."""
        lo, hi = _bbox(bm)
        L = hi.x - lo.x
        back = max((v.co.z for v in bm.verts if v.co.x < lo.x + 0.25 * L), default=0)
        front = max((v.co.z for v in bm.verts if v.co.x > hi.x - 0.25 * L), default=0)
        if front > back:
            bmesh.ops.rotate(bm, verts=bm.verts, cent=(lo + hi) / 2,
                             matrix=Matrix.Rotation(3.14159265, 3, "Z"))

    def _to_mesh(bm, name, mats):
        me = bpy.data.meshes.new(name)
        bm.to_mesh(me)
        for m in mats:
            me.materials.append(m)
        ob = bpy.data.objects.new(name, me)
        bpy.context.scene.collection.objects.link(ob)
        return ob

    def _fan_fill(bm):
        """Close every remaining boundary loop with a fan from its centre.
        holes_fill leaves the large, warped scan holes open (2 of 187 on the
        template); a fan closes any loop, planar or not."""
        bd = {e for e in bm.edges if e.is_boundary}
        seen = set()
        for e in list(bd):
            if e in seen:
                continue
            stack, comp = [e], []
            seen.add(e)
            while stack:
                g = stack.pop()
                comp.append(g)
                for v in g.verts:
                    for h in v.link_edges:
                        if h in bd and h not in seen:
                            seen.add(h)
                            stack.append(h)
            vs = {v for g in comp for v in g.verts}
            c = bm.verts.new(sum((v.co for v in vs), Vector()) / len(vs))
            for g in comp:
                lp = g.link_loops[0]                 # the one face on this edge
                a, b = lp.vert, lp.link_loop_next.vert
                bm.faces.new((b, a, c))              # opposite winding: same side out

    def clean_last(path):
        """Largest piece, holes closed, voxel-remeshed, outward normals. Cached."""
        cache = os.path.join(os.path.dirname(OUT), "_last_cache",
                             os.path.splitext(os.path.basename(path))[0]
                             + f"_voxel{LAST_VOXEL_MM:g}mm.obj")
        if os.path.exists(cache) and os.path.getmtime(cache) > os.path.getmtime(path):
            bm, _m = _import(cache)
            log(f"last from cache: {_health(bm)}")
            return bm
        bm, _m = _import(path)
        log(f"last raw: {_health(bm)}")
        keep_ids = {f.index for f in max(_shells(bm), key=len)}
        bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.index not in keep_ids],
                         context="FACES")
        bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context="VERTS")
        bmesh.ops.holes_fill(bm, edges=[e for e in bm.edges if e.is_boundary], sides=0)
        _fan_fill(bm)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        log(f"last closed: {_health(bm)}")
        ob = _to_mesh(bm, "last_raw", [])
        bm.free()
        # Voxel remesh: closed and manifold BY CONSTRUCTION, and a sane face
        # count (the scan has 3.3 M). Decimating instead left 473 open edges
        # (2026-10-28). The last carries no texture, so nothing is lost.
        rm = ob.modifiers.new("remesh", "REMESH")
        rm.mode = "VOXEL"
        rm.voxel_size = LAST_VOXEL_MM
        dg = bpy.context.evaluated_depsgraph_get()
        me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg))
        bpy.data.objects.remove(ob, do_unlink=True)
        bm = bmesh.new()
        bm.from_mesh(me)
        bmesh.ops.triangulate(bm, faces=bm.faces)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        log(f"last cleaned: {_health(bm)}")
        os.makedirs(os.path.dirname(cache), exist_ok=True)
        tmp = _to_mesh(bm, "last_cache", [])
        bpy.ops.object.select_all(action="DESELECT")
        tmp.select_set(True)
        bpy.ops.wm.obj_export(filepath=cache, export_selected_objects=True,
                              export_materials=False, export_uv=False)
        bpy.data.objects.remove(tmp, do_unlink=True)
        return bm

    def upright_last(bm):
        """Turn the last right side up. Its SOLE runs nearly the whole length;
        its top (the cone) is short. If the lowest band of points is shorter
        along X than the highest band, the last is upside down (the template
        is) -- rotate 180 degrees about X (a rotation: left stays left)."""
        lo, hi = _bbox(bm)
        H = hi.z - lo.z
        def span(test):
            xs = [v.co.x for v in bm.verts if test(v.co.z)]
            return max(xs) - min(xs) if xs else 0.0
        low = span(lambda z: z < lo.z + 0.15 * H)
        top = span(lambda z: z > hi.z - 0.15 * H)
        if top > low:
            bmesh.ops.rotate(bm, verts=bm.verts, cent=(lo + hi) / 2,
                             matrix=Matrix.Rotation(math.pi, 3, "X"))
            return True
        return False

    SEAT, TREAD = (0.05, 0.25), (0.55, 0.75)    # heel seat, ball tread (x length)

    def _sole_points(bm, regions):
        """The bottom envelope under the given length bands: the lowest point
        of every 5 mm column, across the middle 60% of the width."""
        import numpy as np
        P = np.array([v.co[:] for v in bm.verts])
        x0, L = P[:, 0].min(), np.ptp(P[:, 0])
        out = []
        for f0, f1 in regions:
            Q = P[(P[:, 0] >= x0 + f0 * L) & (P[:, 0] <= x0 + f1 * L)]
            y0, w = Q[:, 1].min(), np.ptp(Q[:, 1])
            Q = Q[(Q[:, 1] > y0 + 0.2 * w) & (Q[:, 1] < y0 + 0.8 * w)]
            cells = {}
            for x, y, z in Q:
                k = (int(x // 5), int(y // 5))
                cells[k] = min(cells.get(k, z), z)
            out += [((i + .5) * 5, (j + .5) * 5, z) for (i, j), z in cells.items()]
        return np.array(out)

    def level_last(bm, drop):
        """Stand the last on its sole: fit a plane through the bottom under
        the heel seat and the ball tread and turn it level (pitch AND roll --
        the template leans ~20 degrees sideways), then raise the heel seat
        `drop` mm above the ball tread. Returns the measured drop."""
        import numpy as np
        for _ in range(3):
            S = _sole_points(bm, (SEAT, TREAD))
            A = np.c_[np.ones(len(S)), S[:, 0], S[:, 1]]
            _a, bx, by = np.linalg.lstsq(A, S[:, 2], rcond=None)[0]
            q = Vector((-bx, -by, 1.0)).normalized().rotation_difference(Vector((0, 0, 1)))
            lo, hi = _bbox(bm)
            bmesh.ops.rotate(bm, verts=bm.verts, cent=(lo + hi) / 2, matrix=q.to_matrix())
        lo, hi = _bbox(bm)
        L = hi.x - lo.x
        ball = Vector((lo.x + 0.65 * L, 0, lo.z))
        bmesh.ops.rotate(bm, verts=bm.verts, cent=ball,
                         matrix=Matrix.Rotation(math.asin(drop / (0.5 * L)), 3, "Y"))
        seat = _sole_points(bm, (SEAT,))[:, 2].mean()
        tread = _sole_points(bm, (TREAD,))[:, 2].mean()
        return round(float(seat - tread), 1)

    def walls(shoe_bm, last_bm, reach=80.0, eps=1e-4):
        """Per last vertex: the distance, along the last's outward normal, to
        the first shoe face the ray LEAVES through -- the shoe's outer skin,
        i.e. the wall that remains after the cut. Faces the ray enters
        through (a modeled collar lining inside the last) are passed: the cut
        removes them. -1 = no outer skin within `reach`.
        (Measured to the nearest surface instead, the lining of the Meshy
        shoe's own opening read as a breach, 2026-10-28.)"""
        shoe_bm.normal_update()
        tree = BVHTree.FromBMesh(shoe_bm)
        out = []
        for v in last_bm.verts:
            n, o, t, w = v.normal, v.co.copy(), 0.0, -1.0
            while t < reach:
                loc, fn, _i, d = tree.ray_cast(o, n, reach - t)
                if loc is None:
                    break
                t += d
                if fn.dot(n) > 0:
                    w = t
                    break
                o = loc + n * eps
            out.append(w)
        return out

    def assess(shoe_bm, last_bm, enclosed, floor_z=None, throat_x=None):
        """Classify every last vertex, measured:
          opening  no outer skin, and connected over the last's surface
                   through skinless vertices to the region allowed to open
                   (above the collar, behind the throat) -- the shoe's own
                   opening, wherever its collar actually runs -- but never
                   below `floor_z` or ahead of `throat_x`: unbounded, a side
                   breach joined to the collar counted as opening (it reached
                   11 mm above the sole, 2026-10-28)
          rim      within RIM_BAND_MM of the opening: the lip, thin by nature
          breach   no outer skin, NOT connected to the opening: a hole
          thin     enclosed, outer skin present but under WALL_MM
        Returns a dict with the sets and the deficit (mm summed over
        breach + thin, a breach counted as WALL_MM + 1)."""
        from mathutils.kdtree import KDTree
        last_bm.verts.ensure_lookup_table()
        w = walls(shoe_bm, last_bm)
        vs = last_bm.verts
        opening = {v.index for v in vs if not enclosed(v.co) and w[v.index] < 0}
        stack = list(opening)
        while stack:
            i = stack.pop()
            for e in vs[i].link_edges:
                j = e.other_vert(vs[i]).index
                p = vs[j].co
                if j not in opening and w[j] < 0 and                         (floor_z is None or p.z >= floor_z) and                         (throat_x is None or p.x <= throat_x):
                    opening.add(j)
                    stack.append(j)
        rim = set()
        if opening:
            kd = KDTree(len(opening))
            for k, i in enumerate(opening):
                kd.insert(vs[i].co, k)
            kd.balance()
            rim = {v.index for v in vs if v.index not in opening
                   and kd.find(v.co)[2] < RIM_BAND_MM}
        breach = [v for v in vs if w[v.index] < 0 and v.index not in opening]
        thin = [v for v in vs if 0 <= w[v.index] < WALL_MM and enclosed(v.co)
                and v.index not in rim]
        deficit = len(breach) * (WALL_MM + 1) + sum(WALL_MM - w[v.index] for v in thin)
        return {"w": w, "opening": opening, "rim": rim, "breach": breach,
                "thin": thin, "deficit": deficit}

    def _inside(tree, p, eps=1e-4):
        """Odd number of surface crossings straight up = inside. Parity, not
        the nearest face's normal: the first run trusted normals and a few
        inward-facing faces made deep-inside points read as outside, so every
        enlarging round pushed them further 'out' (2026-10-28)."""
        n, o, up = 0, p.copy(), Vector((0, 0, 1))
        while True:
            hit = tree.ray_cast(o, up)
            if hit[0] is None:
                return n % 2 == 1
            n += 1
            o = hit[0] + up * eps

    def repair_shoe(bm):
        """Make the textured shoe edge-manifold without touching its texture:
        where 3-4 faces share an edge (reconstruction fins), keep the largest
        face and the largest one running the edge the other way, delete the
        rest, then fill the small holes left. Returns faces deleted."""
        deleted = 0
        for _ in range(5):
            nm = [e for e in bm.edges if len(e.link_faces) > 2]
            if not nm:
                break
            drop = set()
            for e in nm:
                fs = sorted(e.link_faces, key=lambda f: -f.calc_area())
                a = fs[0]
                fwd = next(lp for lp in a.loops if lp.edge == e).vert
                b = next((f for f in fs[1:] if
                          next(lp for lp in f.loops if lp.edge == e).vert != fwd), fs[1])
                drop |= {f for f in fs if f is not a and f is not b}
            deleted += len(drop)
            bmesh.ops.delete(bm, geom=list(drop), context="FACES_ONLY")
            bmesh.ops.delete(bm, geom=[e for e in bm.edges if not e.link_faces], context="EDGES")
            bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_edges], context="VERTS")
            bmesh.ops.holes_fill(bm, edges=[e for e in bm.edges if e.is_boundary], sides=0)
        if any(e.is_boundary for e in bm.edges):
            _fan_fill(bm)
        return deleted

    def enlarge(shoe_bm, last_bm, enclosed, bounds):
        """Push the shoe's outer skin out wherever the last comes within
        WALL_MM of it -- or through it -- outside the opening, then smooth
        the push over neighbouring vertices so the surface bends instead of
        kinking. Only positions move; UVs stay, so the texture stretches with
        the surface and never breaks. Up to MAX_ROUNDS; the best round is
        kept.

        (The first version scaled whole stations of the shoe in width, height
        and length; it inflated the shoe to 323 x 137 mm and still left the
        toe and sides breached, 2026-10-28.)
        Returns (rounds run, the kept round's assessment)."""
        from mathutils.kdtree import KDTree
        last_bm.normal_update()
        last_bm.verts.ensure_lookup_table()
        last_tree = BVHTree.FromBMesh(last_bm)
        kd = KDTree(len(last_bm.verts))
        for v in last_bm.verts:
            kd.insert(v.co, v.index)
        kd.balance()
        shoe_bm.verts.ensure_lookup_table()
        nbrs = [[e.other_vert(v).index for e in v.link_edges] for v in shoe_bm.verts]
        best = None
        for rnd in range(1, MAX_ROUNDS + 1):
            A = assess(shoe_bm, last_bm, enclosed, *bounds)
            log(f"round {rnd}: {len(A['breach'])} breached, {len(A['thin'])} thin "
                f"last points; opening {len(A['opening'])}; deficit {A['deficit']:.0f}")
            if best is None or A["deficit"] < best[0]["deficit"]:
                best = (A, [v.co.copy() for v in shoe_bm.verts], rnd - 1)
            if A["deficit"] == 0:
                break
            skip = A["opening"]       # the rim band is exempt from the thin
                                      # check only: a breach there is pushed
            # each OUTER-SKIN shoe vertex too close to (or inside) the last
            # goes to WALL_MM outside the last's nearest point, along its
            # normal. A vertex facing another way (< LINING_DOT) is
            # lining (the Meshy shoe's own opening): the cut removes it,
            # pushing it would fold the surface through itself.
            push = [Vector() for _ in shoe_bm.verts]
            for v in shoe_bm.verts:
                q, n, _i, d = last_tree.find_nearest(v.co)
                if q is None or not enclosed(q) or v.normal.dot(n) < LINING_DOT \
                        or kd.find(q)[1] in skip:
                    continue
                s = -d if _inside(last_tree, v.co) else d
                if s < WALL_MM + 0.5:
                    push[v.index] = (q + n * (WALL_MM + 0.5)) - v.co
            # spread it: each vertex takes the larger of its own push and the
            # neighbours' average, so a push never shrinks and the edge fades
            for _ in range(SMOOTH_ITERS):
                avg = [sum((push[j] for j in nb), Vector()) / max(1, len(nb)) for nb in nbrs]
                push = [p if p.length >= a.length else a for p, a in zip(push, avg)]
            for v, p in zip(shoe_bm.verts, push):
                v.co += p
        A, coords, kept = best
        for v, co in zip(shoe_bm.verts, coords):
            v.co = co
        return kept, A


    def seam_loops(me, cavity_index):
        """Loops where cavity faces meet shoe faces: the openings."""
        bm = bmesh.new()
        bm.from_mesh(me)
        seam = {e for e in bm.edges if len(e.link_faces) == 2 and
                (e.link_faces[0].material_index == cavity_index) !=
                (e.link_faces[1].material_index == cavity_index)}
        loops, seen = [], set()
        for e in seam:
            if e in seen:
                continue
            stack, comp = [e], []
            seen.add(e)
            while stack:
                g = stack.pop()
                comp.append(g)
                for v in g.verts:
                    for h in v.link_edges:
                        if h in seam and h not in seen:
                            seen.add(h)
                            stack.append(h)
            pts = [v.co for g in comp for v in g.verts]
            loops.append({"edges": len(comp),
                          "z_min": round(min(p.z for p in pts), 1),
                          "x_range": [round(min(p.x for p in pts), 1),
                                      round(max(p.x for p in pts), 1)]})
        bm.free()
        return sorted(loops, key=lambda d: -d["edges"])

    def main(a):
        global OUT
        OUT = a["out"]
        bpy.ops.wm.read_factory_settings(use_empty=True)
        rep = {"shoe": a["shoe"], "last": a["last"], "size_us_men": a["size"],
               "collar": a["collar"], "wall_mm": WALL_MM, "sole_mm": SOLE_MM}

        last = clean_last(a["last"])
        rep["last_flipped_upright"] = upright_last(last)
        _heel_at_min_x(last)
        rep["last_heel_drop_mm"] = level_last(last, DROP_RATIO * (_bbox(last)[1].x - _bbox(last)[0].x))
        llo, lhi = _bbox(last)
        bmesh.ops.translate(last, verts=last.verts, vec=-Vector((llo.x, (llo.y + lhi.y) / 2, llo.z)))
        llo, lhi = _bbox(last)
        Ll = lhi.x - llo.x
        rep["last_mm"] = [round(lhi[i] - llo[i], 1) for i in range(3)]
        rep["last_health"] = _health(last)

        shoe0, mats = _import(a["shoe"])
        rep["shoe_raw"] = _health(shoe0)
        bmesh.ops.remove_doubles(shoe0, verts=shoe0.verts, dist=1e-6)
        # the few holes left after merging are small (37 open edges on the
        # first mesh): fill them; their few faces carry no texture
        bmesh.ops.holes_fill(shoe0, edges=[e for e in shoe0.edges if e.is_boundary], sides=0)
        rep["shoe_fin_faces_removed"] = repair_shoe(shoe0)
        bmesh.ops.recalc_face_normals(shoe0, faces=shoe0.faces)
        pieces = sorted(_shells(shoe0), key=len)
        rep["shoe_loose_pieces_dropped"] = [len(p) for p in pieces[:-1]]
        bmesh.ops.delete(shoe0, geom=[f for p in pieces[:-1] for f in p], context="FACES")
        bmesh.ops.delete(shoe0, geom=[v for v in shoe0.verts if not v.link_faces], context="VERTS")
        rep["shoe_merged"] = _health(shoe0)
        log(f"shoe raw {rep['shoe_raw']} -> merged {rep['shoe_merged']}")
        _heel_at_min_x(shoe0)

        collar_z = COLLAR_RATIO[a["collar"]] * Ll
        throat_x = THROAT * Ll

        def enclosed(p):
            return p.z < collar_z or p.x > throat_x
        # the opening may follow the shoe's own collar down to this, no lower
        bounds = (OPENING_FLOOR * collar_z, throat_x)
        rep["collar_mm"], rep["opening_floor_mm"] = round(collar_z, 1), round(bounds[0], 1)

        best = None
        for mirror in (False, True):
            shoe = shoe0.copy()
            if mirror:
                bmesh.ops.scale(shoe, vec=(1, -1, 1), verts=shoe.verts)
                bmesh.ops.reverse_faces(shoe, faces=shoe.faces)
            lo, hi = _bbox(shoe)
            k = (Ll + 2 * WALL_MM) / (hi.x - lo.x)
            bmesh.ops.scale(shoe, vec=(k, k, k), verts=shoe.verts)
            lo, hi = _bbox(shoe)
            # heel to heel, centred in width, last SOLE_MM above the shoe's bottom
            bmesh.ops.translate(shoe, verts=shoe.verts, vec=Vector((
                -WALL_MM - lo.x, -(lo.y + hi.y) / 2, -SOLE_MM - lo.z)))
            deficit = assess(shoe, last, enclosed, *bounds)["deficit"]
            log(f"{'right/left mirrored' if mirror else 'as photographed'}: "
                f"deficit {deficit:.0f}")
            if best is None or deficit < best[0]:
                if best:
                    best[1].free()
                best = (deficit, shoe, mirror)
            else:
                shoe.free()
        _d, shoe, rep["mirrored"] = best
        shoe0.free()
        if os.environ.get("CAVITY_DEBUG") == "align":
            for bm_, nm in ((shoe, "dbg_shoe"), (last, "dbg_last")):
                ob_ = _to_mesh(bm_, nm, [])
                bpy.ops.object.select_all(action="DESELECT")
                ob_.select_set(True)
                bpy.ops.wm.stl_export(filepath=f"{OUT}.{nm}.stl", export_selected_objects=True)
            log("debug: aligned meshes written")
            return
        # Split long edges first: a push moves vertices, and a 15 mm Meshy
        # triangle can pass within 2 mm of the last while its three corners
        # stay farther away (2026-10-28). New vertices get interpolated UVs.
        for _ in range(4):
            long_ = [e for e in shoe.edges if e.calc_length() > MAX_EDGE_MM]
            if not long_:
                break
            bmesh.ops.subdivide_edges(shoe, edges=long_, cuts=1, use_grid_fill=True)
            bmesh.ops.triangulate(shoe, faces=shoe.faces)
        rep["shoe_faces_split"] = len(shoe.faces)
        lo0, hi0 = _bbox(shoe)
        rounds, A = enlarge(shoe, last, enclosed, bounds)
        # where it still fails, in 10 mm cells: what the admin sees
        cells = {}
        for kind in ("breach", "thin"):
            for v in A[kind]:
                k = (kind, int(v.co.x // 10) * 10, int(v.co.z // 10) * 10,
                     "medial" if v.co.y > 0 else "lateral")
                n, m = cells.get(k, (0, 99.0))
                cells[k] = (n + 1, min(m, A["w"][v.index]))
        rep["failing_cells"] = [{"kind": k[0], "x": k[1], "z": k[2], "side": k[3],
                                 "points": n, "min_wall_mm": round(m, 2)}
                                for k, (n, m) in sorted(cells.items(), key=lambda t: -t[1][0])]
        rep["breach_points"], rep["thin_points"] = len(A["breach"]), len(A["thin"])
        enc = [A["w"][v.index] for v in last.verts if enclosed(v.co)
               and v.index not in A["opening"] and v.index not in A["rim"]]
        rep["min_wall_mm"] = round(min(enc), 2) if enc else None
        # the opening's lowest point = the collar height the shoe really has
        rep["opening_z_min_mm"] = round(min((last.verts[i].co.z for i in A["opening"]),
                                            default=0), 1)
        if os.environ.get("CAVITY_DEBUG"):
            with open(OUT + ".dbg_fail.json", "w") as f:
                json.dump({k: [list(v.co) for v in A[k]] for k in ("breach", "thin")}, f)
            ob_ = _to_mesh(shoe, "dbg_pushed", [])
            bpy.ops.object.select_all(action="DESELECT")
            ob_.select_set(True)
            bpy.ops.wm.stl_export(filepath=OUT + ".dbg_pushed.stl", export_selected_objects=True)
            bpy.data.objects.remove(ob_, do_unlink=True)
        lo1, hi1 = _bbox(shoe)
        rep["enlarge_rounds"] = rounds
        rep["shoe_mm_before"] = [round(hi0[i] - lo0[i], 1) for i in range(3)]
        rep["shoe_mm_after"] = [round(hi1[i] - lo1[i], 1) for i in range(3)]
        rep["last_top_above_shoe_mm"] = round(lhi.z - hi1.z, 1)

        cav = bpy.data.materials.new("cavity")
        cav.diffuse_color = (0.82, 0.82, 0.80, 1.0)
        shoe_ob = _to_mesh(shoe, "shoe", mats)
        last_ob = _to_mesh(last, "last", [cav])
        shoe_ob.data.materials.append(cav)
        cav_index = len(shoe_ob.data.materials) - 1
        shoe.free()
        last.free()

        result = None
        for solver in ("MANIFOLD", "EXACT"):
            mod = shoe_ob.modifiers.new("cavity", "BOOLEAN")
            mod.operation = "DIFFERENCE"
            mod.object = last_ob
            try:
                mod.solver = solver
            except TypeError:
                shoe_ob.modifiers.remove(mod)
                continue
            if hasattr(mod, "material_mode"):
                mod.material_mode = "TRANSFER"
            dg = bpy.context.evaluated_depsgraph_get()
            me = bpy.data.meshes.new_from_object(shoe_ob.evaluated_get(dg))
            shoe_ob.modifiers.remove(mod)
            if len(me.polygons) and len(me.polygons) != len(shoe_ob.data.polygons):
                result, rep["solver"] = me, solver
                break
            log(f"{solver} solver gave no cut; trying the next")
        if result is None:
            raise RuntimeError("both boolean solvers failed")
        cav_index = next((i for i, m in enumerate(result.materials)
                          if m and m.name.startswith("cavity")), cav_index)
        bm = bmesh.new()
        bm.from_mesh(result)
        # the cut frees small bits (lace ends over the opening): keep the shoe
        pieces = sorted(_shells(bm), key=len)
        rep["loose_pieces_dropped"] = [len(p) for p in pieces[:-1]]
        bmesh.ops.delete(bm, geom=[f for p in pieces[:-1] for f in p], context="FACES")
        bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context="VERTS")
        bm.to_mesh(result)
        rep["result_health"] = _health(bm)
        rep["cavity_faces"] = sum(1 for f in bm.faces if f.material_index == cav_index)
        bm.free()
        rep["seams"] = seam_loops(result, cav_index)      # reference only
        rep["ok"] = (rep["result_health"]["open_edges"] == 0
                     and rep["result_health"]["nonmanifold_edges"] == 0
                     and rep["breach_points"] == 0 and rep["thin_points"] == 0)

        out_ob = bpy.data.objects.new("shoe_cavity", result)
        bpy.context.scene.collection.objects.link(out_ob)
        bpy.data.objects.remove(shoe_ob, do_unlink=True)
        bpy.ops.object.select_all(action="DESELECT")
        out_ob.select_set(True)
        bpy.context.view_layer.objects.active = out_ob
        bpy.ops.export_scene.gltf(filepath=OUT + ".glb", export_format="GLB",
                                  use_selection=True)
        bpy.ops.wm.stl_export(filepath=OUT + ".stl", export_selected_objects=True)
        last_ob.select_set(True)
        out_ob.select_set(False)
        bpy.ops.wm.stl_export(filepath=OUT + ".last.stl", export_selected_objects=True)
        with open(OUT + ".json", "w", encoding="utf-8") as f:
            json.dump(rep, f, indent=1)
        log(json.dumps(rep))

    main(json.loads(sys.argv[sys.argv.index("--") + 1]))

elif __name__ == "__main__":
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "runtime"))
    import paths as P
    a = sys.argv[1:]

    def opt(name, default):
        return a[a.index(name) + 1] if name in a else default

    shoe = a[0]
    last = opt("--last", os.path.join(P.ROOT, "..", "shoe-last-template.obj"))
    size = float(opt("--size", 9))
    collar = opt("--collar", "low")
    stem = os.path.splitext(os.path.basename(shoe))[0]
    out = os.path.join(os.path.dirname(os.path.abspath(shoe)),
                       f"{stem}.cavity_US{size:g}_{collar}")
    rep = run(shoe, last, out, size=size, collar=collar)
    print(json.dumps({k: rep[k] for k in ("ok", "breach_points", "thin_points", "min_wall_mm",
                                          "opening_z_min_mm", "result_health",
                                          "loose_pieces_dropped", "shoe_mm_before",
                                          "shoe_mm_after", "mirrored", "solver")
                      if k in rep}, indent=1))
