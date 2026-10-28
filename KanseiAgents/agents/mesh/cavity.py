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
 4. Clearance: every last vertex outside the shoe's OWN collar opening
    (above the rim of its side walls, uncovered, behind the throat) needs
    WALL_MM of outer skin over it,
    measured along the last's normal. Where it has less, the shoe is
    enlarged by FREE-FORM DEFORMATION -- a lattice around the shoe, fitted
    by least squares, so the whole shoe bends smoothly and the collar
    widens to take the last's cone. (A local per-vertex push after it made
    things worse on the first shoe, 2026-10-28, and was dropped.) Positions
    only: UVs stay, the texture stretches but does not break.
 5. Boolean difference with the last and its way in -- the opening part of
    the last raised ENTRY_MM, so the column the foot comes through is clear
    (Manifold solver, Exact if Manifold refuses). No collar trim: the collar is the shoe's own, stretched over
    the last (a flat trim at the chosen height cut this shoe's whole collar
    off, 2026-10-28). Cut faces get a plain material; the shoe's keep their
    texture. Loose bits are dropped.
 6. Verify, measured: one closed piece (no open or non-manifold edges),
    no breach and no wall under WALL_MM outside the opening.
Writes <out>.glb (textured, for the viewer), <out>.stl (for slicing),
<out>.json (the report) and <out>.blend: every stage in its own collection
(result, last, FFD lattice, shoe after FFD, shoe as generated)
to open in Blender and turn around.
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

WALL_MM = 5.0          # thinnest shoe wall left around the last (admin: helps printing)
SOLE_MM = 15.0         # under-foot thickness: last bottom above shoe bottom (admin)
DROP_RATIO = 0.030     # heel seat above ball tread, x last length (= repair_params DROP_TYPICAL)
THROAT = 0.62          # the collar opening never reaches past this fraction of the last
LAST_VOXEL_MM = 1.0    # voxel remesh of the last: closed by construction
MAX_ROUNDS = 6         # FFD rounds per lattice; the best round is kept
FFD_DEGREES = ((6, 3, 3), (8, 4, 4), (10, 5, 5))   # coarse to fine (Bernstein degrees x, y, z)
RIM_MARGIN_MM = 3.0    # last points this close under the shoe's rim count as opening
ENTRY_MM = 400.0       # the opening part of the last is raised this far: the way in
FFD_RIDGE = 1e-3       # keeps the lattice from moving more than the constraints need
FFD_SMOOTH = 0.05      # neighbouring control points move alike, this firmly
ANCHOR_WEIGHT = 0.3    # shoe vertices well clear of the last hold their place this firmly
MAX_STEP_MM = 6.0      # the most one round may ask any vertex to move
MAX_EDGE_MM = 4.0      # shoe edges longer than this are split before fitting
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

    def make_opening(shoe_bm, throat_x, reach=200.0, eps=1e-4):
        """The shoe's OWN collar opening, measured on the shoe as it is now.
        A last point is in the opening when it is behind the throat, above
        the top of the shoe's side wall at that station and side (the rim,
        less RIM_MARGIN_MM), and no shoe skin covers it from above (a tongue
        does). Everything else -- the collar walls up to their rim included --
        must hold the last with WALL_MM to spare, so a collar narrower than
        the last's cone is stretched over it instead of being cut away.
        (Admin, 2026-10-28: a flat collar line at the chosen height cut the
        whole collar off this shoe -- 'a shoe you can wear keeps its collar'.)"""
        from collections import defaultdict
        shoe_bm.normal_update()
        half = defaultdict(float)
        for v in shoe_bm.verts:
            k = int(v.co.x // 5)
            half[k] = max(half[k], abs(v.co.y))
        rim = defaultdict(lambda: -1e9)
        for v in shoe_bm.verts:
            k = int(v.co.x // 5)
            if abs(v.co.y) > 0.3 * half[k]:                 # the side walls, not the tongue
                s = (k, v.co.y > 0)
                rim[s] = max(rim[s], v.co.z)
        tree = BVHTree.FromBMesh(shoe_bm)
        up = Vector((0, 0, 1))

        def covered(p):
            o, t = p.copy(), 0.0
            while t < reach:
                loc, fn, _i, d = tree.ray_cast(o, up, reach - t)
                if loc is None:
                    return False
                if fn.z > 0:
                    return True
                t += d
                o = loc + up * eps

        def opening(p):
            if p.x >= throat_x:
                return False
            r = rim[(int(p.x // 5), p.y > 0)]
            return p.z > r - RIM_MARGIN_MM and not covered(p)
        opening.rim = rim
        return opening

    def assess(shoe_bm, last_bm, opening):
        """Every last vertex outside the shoe's own collar opening must have
        WALL_MM of outer skin over it. Returns the walls, the failing
        vertices (breach = no skin, thin = under WALL_MM) and the deficit."""
        w = walls(shoe_bm, last_bm)
        vs = last_bm.verts
        op = [opening(v.co) for v in vs]
        breach = [v for v in vs if w[v.index] < 0 and not op[v.index]]
        thin = [v for v in vs if 0 <= w[v.index] < WALL_MM and not op[v.index]]
        deficit = len(breach) * (WALL_MM + 1) + sum(WALL_MM - w[v.index] for v in thin)
        return {"w": w, "breach": breach, "thin": thin, "deficit": deficit,
                "opening": opening, "in_opening": sum(op)}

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

    def _bernstein(n, t):
        import numpy as np
        from math import comb
        t = np.clip(t, 0.0, 1.0)[:, None]
        i = np.arange(n + 1)[None, :]
        return np.array([comb(n, k) for k in range(n + 1)])[None, :] * t ** i * (1 - t) ** (n - i)

    class FFD:
        """Free-Form Deformation (Sederberg & Parry): a lattice of control
        points around the shoe; moving a point bends the space inside the
        box smoothly (Bernstein polynomials), so every vertex -- skin,
        lining, laces -- moves together and the surface never tears. The
        displacement is linear in the control points, so a fit is a
        least-squares solve."""
        def __init__(self, pts, degree, margin=15.0):
            import numpy as np
            self.lo = pts.min(0) - margin
            self.size = pts.max(0) + margin - self.lo
            self.deg = degree
            self.dP = np.zeros(((degree[0] + 1) * (degree[1] + 1) * (degree[2] + 1), 3))

        def weights(self, pts):
            import numpy as np
            s = (pts - self.lo) / self.size
            bu, bv, bw = (_bernstein(self.deg[k], s[:, k]) for k in range(3))
            return np.einsum("ni,nj,nk->nijk", bu, bv, bw).reshape(len(pts), -1)

        def laplacian(self):
            """Graph Laplacian of the lattice: penalises neighbouring control
            points moving differently."""
            import numpy as np
            nu, nv, nw = (d + 1 for d in self.deg)
            idx = lambda i, j, k: (i * nv + j) * nw + k
            Lp = np.zeros((nu * nv * nw,) * 2)
            for i in range(nu):
                for j in range(nv):
                    for k in range(nw):
                        for di, dj, dk in ((1, 0, 0), (0, 1, 0), (0, 0, 1)):
                            if i + di < nu and j + dj < nv and k + dk < nw:
                                a, b = idx(i, j, k), idx(i + di, j + dj, k + dk)
                                Lp[a, a] += 1
                                Lp[b, b] += 1
                                Lp[a, b] -= 1
                                Lp[b, a] -= 1
            return Lp

        def displacement(self, pts, dP=None, chunk=20000):
            import numpy as np
            dP = self.dP if dP is None else dP
            return np.vstack([self.weights(pts[i:i + chunk]) @ dP
                              for i in range(0, len(pts), chunk)])

    def ffd_fit(shoe_bm, last_bm, opening):
        """Enlarge the shoe with FFD until every last vertex outside the
        shoe's own collar opening has WALL_MM of outer skin over it -- a
        collar narrower than the last's cone is stretched over it.

        Each round: shoe outer-skin vertices too close to (or inside) the
        last get a target WALL_MM + 0.5 outside the last's nearest point
        (at most MAX_STEP_MM per round); the skin nearest a breach is pulled
        to it; shoe vertices well clear of the last are anchored, so the
        design keeps its shape. The lattice displacement that best meets all
        of these (least squares, ridge + smooth lattice) is tried at full,
        half and quarter step and the best is kept only if it lowers the
        deficit -- every round improves or the lattice is refined. Coarse to
        fine lattices (FFD_DEGREES). Only positions move: UVs stay, the
        texture stretches with the surface.

        (Earlier versions: whole stations scaled -- the shoe inflated to
        323 x 137 mm; a per-vertex push -- local, the thin collar it could
        not reach was shredded by the cut; FFD without line search stalled
        at ~1,900 and a finer lattice made it worse, 2026-10-28.)
        Returns (rounds kept, assessment, lattice)."""
        import numpy as np
        last_bm.normal_update()
        last_tree = BVHTree.FromBMesh(last_bm)
        shoe_bm.verts.ensure_lookup_table()
        shoe_bm.faces.ensure_lookup_table()
        X0 = np.array([v.co[:] for v in shoe_bm.verts])
        rng = np.random.default_rng(0)

        # The opening is measured ONCE, on the shoe as generated, and held
        # fixed. Re-measured every round, the lining the lattice lifted over
        # the hole read as 'covering' the last, so the next round lifted it
        # further: the collar closed into a membrane (2026-10-28).
        def place(X):
            for v, p in zip(shoe_bm.verts, X):
                v.co = p
            return assess(shoe_bm, last_bm, opening)

        A = place(X0)
        log(f"start: {len(A['breach'])} breached, {len(A['thin'])} thin; "
            f"deficit {A['deficit']:.0f}")
        X, rnd, kept, ffd = X0.copy(), 0, 0, None
        for degree in FFD_DEGREES:
            ffd = FFD(X, degree)
            base = X.copy()
            for _ in range(MAX_ROUNDS):
                if A["deficit"] == 0:
                    break
                rnd += 1
                shoe_bm.normal_update()
                rows, targets, wts = [], [], []
                for v in shoe_bm.verts:
                    q, n, _i, d = last_tree.find_nearest(v.co)
                    if q is None:
                        continue
                    s = -d if _inside(last_tree, v.co) else d
                    if v.normal.dot(n) >= LINING_DOT and not opening(q) and s < WALL_MM + 0.5:
                        rows.append(v.index)
                        targets.append(q + n * (WALL_MM + 0.5) - v.co)
                        wts.append(1.0)
                    elif s > WALL_MM + 6 and rng.random() < 0.25:
                        rows.append(v.index)                 # anchor: stay put
                        targets.append(Vector())
                        wts.append(ANCHOR_WEIGHT)
                skin_tree = BVHTree.FromBMesh(shoe_bm)
                for lv in A["breach"]:                       # pull skin to a breach
                    hit = skin_tree.find_nearest(lv.co)
                    if hit[0] is None:
                        continue
                    vv = min(shoe_bm.faces[hit[2]].verts, key=lambda u: (u.co - lv.co).length)
                    rows.append(vv.index)
                    targets.append(lv.co + lv.normal * (WALL_MM + 0.5) - vv.co)
                    wts.append(1.0)
                T = np.array([t[:] for t in targets])
                ln = np.linalg.norm(T, axis=1, keepdims=True)
                T = T * np.minimum(1.0, MAX_STEP_MM / np.maximum(ln, 1e-9))
                Wm = ffd.weights(base[rows]) * np.array(wts)[:, None]
                G = Wm.T @ Wm
                scale = np.trace(G) / G.shape[0]
                step = np.linalg.solve(G + scale * (FFD_RIDGE * np.eye(G.shape[0])
                                                    + FFD_SMOOTH * ffd.laplacian()),
                                       Wm.T @ (T * np.array(wts)[:, None]))
                better = None
                for alpha in (1.0, 0.5, 0.25):
                    dP = ffd.dP + alpha * step
                    Xt = base + ffd.displacement(base, dP)
                    At = place(Xt)
                    if At["deficit"] < A["deficit"]:
                        better = (alpha, dP, Xt, At)
                        break
                if better is None:
                    place(X)                                  # put the best back
                    log(f"round {rnd} (lattice {degree}): no step helps -- refine")
                    break
                alpha, ffd.dP, X, A = better
                kept = rnd
                log(f"round {rnd} (lattice {degree}, step {alpha:g}): "
                    f"{len(A['breach'])} breached, {len(A['thin'])} thin; "
                    f"deficit {A['deficit']:.0f}")
            if A["deficit"] == 0:
                break
        place(X)
        return kept, A, ffd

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

    def _boolean(ob, cutter, rep, key):
        """ob minus cutter as a new mesh: Manifold solver, Exact if Manifold
        refuses. The cut faces take the cutter's material."""
        for solver in ("MANIFOLD", "EXACT"):
            mod = ob.modifiers.new("cut", "BOOLEAN")
            mod.operation = "DIFFERENCE"
            mod.object = cutter
            try:
                mod.solver = solver
            except TypeError:
                ob.modifiers.remove(mod)
                continue
            if hasattr(mod, "material_mode"):
                mod.material_mode = "TRANSFER"
            dg = bpy.context.evaluated_depsgraph_get()
            me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg))
            ob.modifiers.remove(mod)
            if len(me.polygons) and len(me.polygons) != len(ob.data.polygons):
                rep[key] = solver
                return me
            log(f"{solver} solver gave no cut; trying the next")
        raise RuntimeError("both boolean solvers failed")

    def _lattice_object(ffd):
        """The fitted FFD lattice as a Blender lattice, to look at: its points
        sit where the fit moved the control points."""
        nu, nv, nw = (d + 1 for d in ffd.deg)
        lat = bpy.data.lattices.new("FFD lattice")
        lat.points_u, lat.points_v, lat.points_w = nu, nv, nw
        ob = bpy.data.objects.new("FFD lattice", lat)
        bpy.context.scene.collection.objects.link(ob)
        ob.location = Vector(ffd.lo + ffd.size / 2)
        ob.scale = Vector(ffd.size)
        for w in range(nw):
            for v in range(nv):
                for u in range(nu):
                    p = lat.points[u + v * nu + w * nu * nv]
                    d = ffd.dP[u * nv * nw + v * nw + w]
                    p.co_deform = Vector([p.co[i] + d[i] / ffd.size[i] for i in range(3)])
        return ob

    def save_scene(path, groups, show=()):
        """A .blend to open and turn around: one collection per stage, only
        `show` visible at first (the others one click away in the outliner)."""
        sc = bpy.context.scene
        for name, obs in groups.items():
            col = bpy.data.collections.new(name)
            sc.collection.children.link(col)
            for ob in obs:
                for c in ob.users_collection:
                    c.objects.unlink(ob)
                col.objects.link(ob)
            lc = bpy.context.view_layer.layer_collection.children[col.name]
            lc.hide_viewport = name not in show
        for name in ("last", "last + way in (cutter)"):
            for ob in groups.get(name, []):
                ob.display_type = "WIRE"
        for o in list(sc.collection.objects):        # leftovers outside the groups
            sc.collection.objects.unlink(o)
        sc.unit_settings.scale_length = 0.001        # the scene is in millimetres
        sc.unit_settings.length_unit = "MILLIMETERS"
        bpy.ops.file.pack_all()
        bpy.ops.wm.save_as_mainfile(filepath=path, compress=True)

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

        rep["collar_mm"], rep["throat_mm"] = round(collar_z, 1), round(throat_x, 1)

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
            deficit = assess(shoe, last, make_opening(shoe, throat_x))["deficit"]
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
        # Split long edges: constraints sit on vertices, and a 15 mm Meshy
        # triangle can pass close to the last while its corners stay clear
        # (2026-10-28). New vertices get interpolated UVs.
        for _ in range(4):
            long_ = [e for e in shoe.edges if e.calc_length() > MAX_EDGE_MM]
            if not long_:
                break
            bmesh.ops.subdivide_edges(shoe, edges=long_, cuts=1, use_grid_fill=True)
            bmesh.ops.triangulate(shoe, faces=shoe.faces)
        rep["shoe_faces_split"] = len(shoe.faces)
        aligned = shoe.copy()
        opening = make_opening(aligned, throat_x)       # the shoe's own hole, fixed
        lo0, hi0 = _bbox(shoe)
        rounds, A, ffd = ffd_fit(shoe, last, opening)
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
        enc = [A["w"][v.index] for v in last.verts if not A["opening"](v.co)]
        rep["last_points_in_opening"] = A["in_opening"]
        # the collar the shoe really has: its rim at the back and both sides
        rim = A["opening"].rim
        rep["rim_mm"] = {f"x{k[0] * 5}_{'medial' if k[1] else 'lateral'}": round(z, 1)
                         for k, z in sorted(rim.items()) if k[0] * 5 <= throat_x and k[0] % 4 == 0}
        rep["min_wall_mm"] = round(min(enc), 2) if enc else None
        lo1, hi1 = _bbox(shoe)
        rep["ffd_rounds"], rep["ffd_lattice"] = rounds, list(ffd.deg)
        rep["shoe_mm_before"] = [round(hi0[i] - lo0[i], 1) for i in range(3)]
        rep["shoe_mm_after"] = [round(hi1[i] - lo1[i], 1) for i in range(3)]

        cav = bpy.data.materials.new("cavity")
        cav.diffuse_color = (0.82, 0.82, 0.80, 1.0)
        shoe_ob = _to_mesh(shoe, "shoe after FFD", mats)
        aligned_ob = _to_mesh(aligned, "shoe as generated (aligned)", mats)
        last_ob = _to_mesh(last, "last", [cav])
        # The cutter is the last PLUS its way in: every last vertex in the
        # opening raised ENTRY_MM, so the cut also clears the column the foot
        # comes down through -- nothing the lattice carried over the hole
        # (lining, laces) is left across it. The collar walls stand WALL_MM
        # outside the last, so the column does not touch them.
        entry = last.copy()
        for v in entry.verts:
            if opening(v.co):
                v.co.z += ENTRY_MM
        cutter_ob = _to_mesh(entry, "last + way in", [cav])
        entry.free()
        shoe_ob.data.materials.append(cav)
        shoe.free()
        aligned.free()
        last.free()

        # the cavity: the last. No collar trim -- the collar is the shoe's own,
        # stretched over the last (a flat trim cut it off, 2026-10-28)
        result = _boolean(shoe_ob, cutter_ob, rep, "solver")
        cav_index = next((i for i, m in enumerate(result.materials)
                          if m and m.name.startswith("cavity")), len(result.materials) - 1)
        bm = bmesh.new()
        bm.from_mesh(result)
        # the cut frees small bits (lace ends over the opening): keep the shoe
        pieces = sorted(_shells(bm), key=len)
        rep["loose_pieces_dropped"] = [len(p) for p in pieces[:-1]]
        bmesh.ops.delete(bm, geom=[f for p in pieces[:-1] for f in p], context="FACES")
        bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context="VERTS")
        bm.to_mesh(result)
        rep["result_health"] = _health(bm)
        bm.free()
        rep["seams"] = seam_loops(result, cav_index)      # reference only
        rep["ok"] = (rep["result_health"]["open_edges"] == 0
                     and rep["result_health"]["nonmanifold_edges"] == 0
                     and rep["result_health"]["pieces"] == 1
                     and rep["breach_points"] == 0 and rep["thin_points"] == 0)

        out_ob = bpy.data.objects.new("RESULT shoe with cavity", result)
        bpy.context.scene.collection.objects.link(out_ob)
        bpy.ops.object.select_all(action="DESELECT")
        out_ob.select_set(True)
        bpy.context.view_layer.objects.active = out_ob
        bpy.ops.export_scene.gltf(filepath=OUT + ".glb", export_format="GLB",
                                  use_selection=True)
        bpy.ops.wm.stl_export(filepath=OUT + ".stl", export_selected_objects=True)
        save_scene(OUT + ".blend", {
            "RESULT": [out_ob], "last": [last_ob], "last + way in (cutter)": [cutter_ob],
            "FFD lattice": [_lattice_object(ffd)], "shoe after FFD": [shoe_ob],
            "shoe as generated": [aligned_ob]}, show=("RESULT", "last"))
        with open(OUT + ".json", "w", encoding="utf-8") as f:
            json.dump(rep, f, indent=1)
        log(json.dumps({k: v for k, v in rep.items() if k not in ("seams", "failing_cells")}))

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
                                          "ffd_rounds", "result_health",
                                          "loose_pieces_dropped", "shoe_mm_before",
                                          "shoe_mm_after", "mirrored", "solver")
                      if k in rep}, indent=1))
