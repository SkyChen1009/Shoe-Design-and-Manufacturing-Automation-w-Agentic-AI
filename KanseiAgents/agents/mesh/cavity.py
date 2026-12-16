"""
CUT THE FOOT CAVITY: the largest last the generated shoe holds, cut out of it.

    python agents/mesh/cavity.py <shoe.glb> [--last <last.obj>] [--size 9] [--collar low]

The Mesh agent runs Blender headless (no window, no clicks): this file starts
Blender with itself as the script, and the part below `if IN_BLENDER` does the
work inside Blender's Python. Decision, 2026-10-29 (admin): the generated mesh
is the size -- repaired once when it arrives, then never bent, stretched,
rebuilt or patched; the last is scaled to fit inside it with a WALL_MM wall,
however small that leaves it (a warning says so). (Until then the shoe was
bent to the last by an FFD lattice and rebuilt as voxels; stretching the
shoe instead was tried and refused the same day.)

STEPS (inside Blender) -- the full account, with the admin's decisions and
the expected report, is in skills/design-generation/SKILL.md ("The cavity").
 1. Last: largest piece, holes filled, voxel-remeshed, upright, levelled,
    scaled to the user's last length.
 2. The one repair: UV-seam splits merged, holes filled, fins, twists and
    bowties removed, large pieces united -- or the mesh is turned back.
 3. Placed heel to heel -- the last's heel at the design's heel cup, not
    the sole's back -- on the design's footbed; left/right tried.
 4. Envelope: the shoe on a voxel grid -- the room it offers the last (its
    material and the hollows it encloses, less the wall), its opening.
 5. Fit: the last scaled per axis -- length first, then width, then
    height -- and shifted until it is in the room.
 6. Roof: the last's top raised to the shell, WALL_MM under the skin (no
    fill under the vamp); way in over the opening; hollow: all the fill
    above the last's bottom goes, the walls keep WALL_MM, under a tongue up
    to its slit; eyelets -- holes in the mesh, and moulded cups in a row --
    channelled through; one cut (Manifold).
 7. Walls measured on the cut shoe where the last took its material.
Writes <out>.glb (textured, for the viewer), <out>.stl (for slicing),
<out>.align.glb (the shoe see-through with the fitted last), <out>.json (the
report) and <out>.blend: every stage in its own collection to open in Blender.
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
RIM_MARGIN_MM = 3.0    # last points this close under the shoe's rim count as opening
ENTRY_MM = 400.0       # the opening part of the last is raised this far: the way in
ROOF_NORMAL_Z = 0.3     # a last vertex facing up more than this is roof: it rises to the shell
ROOF_NEAR_MM = 1.5      # ... to the lowest room top this close round it
FOOTBED_MAX_MM = 40.0   # a 'footbed' higher than this over the sole seat is a solid fill's top
HOLLOW_MARGIN_MM = 3.0  # the fill is hollowed this much further in than the room's edge
HOLLOW_SMOOTH = 12      # smoothing passes over the hollow's voxel steps
TONGUE_MIN_MM = 6.0    # covered air under this much material is a tongue's slit, not a lace's
                       # (at 10 the 8 mm tail of a tongue left a plate under it)
# delivery checks (admin 2026-11-02): what the Mesh agent may deliver
FILL_MM = 12.0         # material above the last's bottom this far from the outside is fill
FILL_MAX_CM3 = 0.2     # ... allowed (voxel noise: 0.01-0.02; an 8 mm strip at a tongue's edge 0.55)
FOOT_PASSAGE_MM = 8.0  # the way in is at least this wide (not an eyelet or a slit)
EDGE_BAND_MM = 6.0     # the collar edge: this close under the rim surface, reported apart
OVERLAP_MM = 0.7       # solids that meet on one surface are made to overlap this much
HOLE_RIM_CLEAR_MM = 12.0  # a design hole is not within this of the collar's rim (that is its edge)
HEEL_CUP_MM = 40.0     # the heel seat: the last's heel is placed at the shoe's back this high
FOOTBED_X = (0.08, 0.30)  # the heel seat, x last length, where the footbed is found
                       # (15 left the tip, 16 mm deep in the last, behind: a 30 mm membrane)
HOLE_MAX_MM = 8.0      # a cluster of skinless last points at most this wide is a design hole
EYELET_DIMPLE_MM = 0.6    # a moulded eyelet: its ring stands this far above its floor all round
EYELET_STEP_MM = (12.0, 30.0)  # eyelets in a row are this far apart
EYELET_HOLE_MM = 2.0   # radius of the hole punched through a moulded eyelet (a 4 mm lace)
FIT_MIN_SCALE = 0.5    # the last is never fitted smaller than this along any axis
FIT_SHIFT_MM = (25.0, 12.0)   # ... nor shifted further along / across the shoe
MAX_FIN_SHARE = 0.02   # a generated mesh with more of its faces in fins is turned back
WHOLE_PIECE = 0.05     # a piece of the generated mesh with this share of its faces is shoe, not debris
ENVELOPE_VOXEL_MM = 1.0   # the shoe's room for the last is measured on this grid
GAP_MM = 6.0           # gaps in the shoe up to this wide (eyelets, slits) still enclose its pocket
ENTRY_ROOM_MM = 60.0   # the grid reaches this far above the shoe, for the last's cone
FIT_SLACK = 0.001      # this share of the last's points may miss the room (voxel noise)
FIT_BACKOFF = 0.99     # length, then width, kept this much short of their largest
ALIGN_ALPHA = 0.3      # the shoe, seen through, in the alignment view

if IN_BLENDER:
    BLENDER = None         # already inside Blender
else:                      # where blender.exe is: runtime/paths.py (BLENDER_EXE overrides)
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "runtime"))
    import paths as _P     # noqa: E402
    BLENDER = _P.BLENDER


def run(shoe, last, out, size=9.0, collar="low", seat="footbed", last_mm=None,
        blender=BLENDER):
    """Run the cut in Blender; returns the report dict. seat: "footbed" (the
    last stands on the design's footbed) or "sole" (SOLE_MM above the
    shoe's bottom). last_mm: the user's last length (resolve_size); the
    template is scaled to it, otherwise used as it is."""
    args = {"shoe": os.path.abspath(shoe), "last": os.path.abspath(last),
            "out": os.path.abspath(out), "size": size, "collar": collar, "seat": seat,
            "last_mm": last_mm}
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
    from mathutils import Matrix, Vector, geometry
    from mathutils.bvhtree import BVHTree
    from mathutils.kdtree import KDTree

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
                "nonmanifold_verts": sum(1 for v in bm.verts if not v.is_manifold),
                "flipped_edges": sum(1 for e in bm.edges if len(e.link_loops) == 2
                                     and e.link_loops[0].vert == e.link_loops[1].vert),
                "degenerate_faces": sum(1 for f in bm.faces if f.calc_area() < 1e-10),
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
        # each station takes the highest rim within +-10 mm: at the very back
        # the side walls curve in and the last bin saw only low points, which
        # cut a notch into the heel counter (2026-10-28)
        rim = defaultdict(lambda: -1e9, {(k, m): max(rim.get((k + d, m), -1e9) for d in range(-2, 3))
                                         for (k, m) in list(rim)})
        # (A heel cap -- tab above it counted as opening -- left the tab
        # ragged; the admin wants it pulled back instead: heel_pullback.)
        opening_rim_raw = dict(rim)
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
        opening.rim_raw = opening_rim_raw
        opening.covered = covered
        return opening

    def _segments(tree, o, n, eps=1e-4, far=2000.0):
        """The stretches of material along a ray from o: [(enter, leave)] in
        mm. By PARITY -- every crossing counted to the far end -- not by the
        faces' normals: where Meshy's surface crosses itself its normals
        cannot all face out, and a point deep in a toe read as 'no material'
        and was taken for an eyelet hole (2026-10-29)."""
        ts, t, q = [], 0.0, o
        while len(ts) < 200:
            hit = tree.ray_cast(q, n, far - t)
            if hit[0] is None:
                break
            t += hit[3]
            ts.append(t)
            q = hit[0] + n * eps
        start = [0.0] if len(ts) % 2 else []               # odd: o is inside
        b = start + ts
        return [(b[i], b[i + 1]) for i in range(0, len(b) - 1, 2)]

    def material_ray(tree, p, n, reach=80.0):
        """The material between a last point and the outside, along n:
        (inside, mm). Inside the shoe's material, it is the distance to where
        the ray leaves it; in a hollow of the design (its own collar pocket,
        air under a tongue), the thickness of the first wall the ray meets --
        the design's own wall, which no fitting of the last changes.
        mm = -1: no material at all, the last stands outside the shoe."""
        back = 0.05    # start just inside the last: on a cut shoe the cavity
                       # wall lies exactly on the last and a ray from the
                       # surface may or may not see it (2026-10-28)
        seg = _segments(tree, p - n * back, n)
        if not seg or seg[0][0] > reach:
            return False, -1.0
        a, b = seg[0]
        return (True, max(0.0, b - back)) if a == 0.0 else (False, b - a)

    def wall_through(tree, p, n, inside, reach=80.0):
        """The verdict's wall: every layer of material along n from a point of
        the cut last, across air the shoe encloses (its own hollows: inside),
        until the ray reaches open air -- the room the fit measured. -1: no
        material at all. (The first layer alone read the web between the
        cavity and the hollow under a tongue as a 3 mm wall, 2026-10-29.)"""
        back = 0.05
        o0 = p - n * back
        seg = [s_ for s_ in _segments(tree, o0, n) if s_[0] <= reach]
        total = 0.0
        for i, (a, b) in enumerate(seg):
            total += b - max(a, back)
            if i + 1 == len(seg) or not inside(o0 + n * ((b + seg[i + 1][0]) / 2)):
                break
        return total if seg else -1.0

    def assess(shoe_bm, last_bm, opening, wall=WALL_MM):
        """Every last vertex outside the shoe's own collar opening must have
        WALL_MM of material round it. Returns the walls, the failing vertices
        (breach = no material, thin = under WALL_MM inside the material,
        hollow_thin = the design's own wall under WALL_MM where the last
        stands in its hollow)."""
        shoe_bm.normal_update()
        tree = BVHTree.FromBMesh(shoe_bm)
        vs = last_bm.verts
        m = [material_ray(tree, v.co, v.normal) for v in vs]
        w = [x[1] for x in m]
        op = [opening(v.co) for v in vs]
        breach = [v for v in vs if w[v.index] < 0 and not op[v.index]]
        thin = [v for v in vs if 0 <= w[v.index] < wall and m[v.index][0] and not op[v.index]]
        hollow = [v for v in vs if 0 <= w[v.index] < wall and not m[v.index][0] and not op[v.index]]
        return {"w": w, "breach": breach, "thin": thin, "hollow_thin": hollow,
                "opening": opening, "in_opening": sum(op), "op": op}

    def _ball(r):
        """Integer offsets within a ball of r voxels."""
        n = int(math.ceil(r))
        return [(i, j, k) for i in range(-n, n + 1) for j in range(-n, n + 1)
                for k in range(-n, n + 1) if i * i + j * j + k * k <= r * r]

    def _dilate(mask, r):
        """Binary dilation by a ball of r voxels (numpy only: Blender has no
        scipy)."""
        import numpy as np
        out = mask.copy()
        X, Y, Z = mask.shape
        for i, j, k in _ball(r):
            out[max(i, 0):X + min(i, 0), max(j, 0):Y + min(j, 0), max(k, 0):Z + min(k, 0)] |= \
                mask[max(-i, 0):X - max(i, 0), max(-j, 0):Y - max(j, 0), max(-k, 0):Z - max(k, 0)]
        return out

    def _box_dilate(mask, r):
        """Binary dilation by a cube of r voxels each way (separable: a ball
        of 12 voxels took ~7000 shifts)."""
        out = mask.copy()
        n = int(round(r))
        for ax in range(3):
            acc = out.copy()
            for s in range(1, n + 1):
                a = [slice(None)] * 3
                b = [slice(None)] * 3
                a[ax], b[ax] = slice(s, None), slice(None, -s)
                acc[tuple(a)] |= out[tuple(b)]
                acc[tuple(b)] |= out[tuple(a)]
            out = acc
        return out

    def _grow(seed, mask):
        """seed flooded through mask, face to face."""
        H = seed & mask
        while True:
            g = H.copy()
            g[1:] |= H[:-1]
            g[:-1] |= H[1:]
            g[:, 1:] |= H[:, :-1]
            g[:, :-1] |= H[:, 1:]
            g[:, :, 1:] |= H[:, :, :-1]
            g[:, :, :-1] |= H[:, :, 1:]
            g &= mask
            if (g == H).all():
                return H
            H = g

    def _column_solid(bm, lo, shape, h):
        """Material on a voxel grid: ray parity up each column's centre."""
        import numpy as np
        tree = BVHTree.FromBMesh(bm)
        solid = np.zeros(shape, dtype=bool)
        up = Vector((0, 0, 1))
        z0 = lo[2]
        for i in range(shape[0]):
            for j in range(shape[1]):
                o = Vector((lo[0] + (i + .5) * h, lo[1] + (j + .5) * h, z0))
                zs = []
                while True:
                    hit = tree.ray_cast(o, up)
                    if hit[0] is None:
                        break
                    zs.append(hit[0].z)
                    o = hit[0] + up * 1e-4
                for a, b in zip(zs[0::2], zs[1::2]):
                    solid[i, j, int((a - z0) / h + .5):int((b - z0) / h + .5)] = True
        return solid

    class Envelope:
        """THE ROOM THE SHOE OFFERS, measured on a voxel grid (admin,
        2026-10-29: the last is fitted to the shoe, not the shoe to the last).
        solid: inside the shoe's material (ray parity up each column).
        inside: solid, or air the shoe encloses within its horizontal slice
            -- its pocket under the collar, the hollow under a tongue -- with
            gaps up to GAP_MM (eyelets, panel slits) closed for this test.
        room: inside, WALL_MM in from every side: where the last may stand.
        opening: air above the pocket with no shoe over it -- the way in.
        edge: within EDGE_BAND_MM of the opening (the collar's edge, reported
            apart). Classifying point by point with rays and a rim height
            failed on the first hollow, raked Meshy shoe: points above a dip
            in the collar, and behind a raked heel, belonged to neither the
            opening nor the shoe (2026-10-29)."""
        def __init__(self, shoe_bm, h=ENVELOPE_VOXEL_MM, pad=12.0):
            import numpy as np
            lo, hi = _bbox(shoe_bm)
            self.h = h
            self.lo = np.array(lo[:]) - pad
            n = np.ceil((np.array(hi[:]) + pad - self.lo) / h).astype(int)
            n[2] += int(ENTRY_ROOM_MM / h)              # room for the last above the shoe
            self.shape = tuple(n)
            solid = _column_solid(shoe_bm, self.lo, self.shape, h)
            wall =_dilate(solid, GAP_MM / 2 / h)       # a barrier with the small gaps shut
            air = ~wall
            out = np.zeros_like(air)
            out[0, :, :] = out[-1, :, :] = out[:, 0, :] = out[:, -1, :] = True
            out &= air
            while True:                                  # flood in each slice only
                grow = out.copy()
                grow[1:, :, :] |= out[:-1, :, :]
                grow[:-1, :, :] |= out[1:, :, :]
                grow[:, 1:, :] |= out[:, :-1, :]
                grow[:, :-1, :] |= out[:, 1:, :]
                grow &= air
                if (grow == out).all():
                    break
                out = grow
            inside = solid | (air & ~out) | (wall & ~solid & ~_dilate(out, GAP_MM / 2 / h))
            # under the shoe: any material higher in the same column
            above = np.flip(np.cumsum(np.flip(solid, 2), 2), 2) > 0
            above[:, :, :-1] = above[:, :, 1:]
            above[:, :, -1] = False
            # columns over an open pocket, GAP_MM of it at least: the closed
            # gaps' fringe left one-voxel 'pockets' at the heel and toe tips
            pocket = (inside & ~solid & ~above).sum(2) >= GAP_MM / h
            self.solid, self.inside = solid, inside
            self.opening = ~inside & ~above & pocket[:, :, None]
            # two voxels more than the wall: a point is anywhere in its voxel,
            # and the surface anywhere in its own; with one, 1 mm voxels left
            # walls of 4.2 mm at a toe (2026-10-29), and a length-first last,
            # pressed to the room on every side, 4.3-4.9 mm along the forefoot
            # (retro chic, 2026-10-30)
            margin = WALL_MM / h + 2
            self.room = ~_dilate(~inside, margin)
            # the edge reaches at least as far as the room's margin: a band
            # between them belonged to neither, and every last crossing from
            # the pocket into the opening missed there (2026-10-30)
            self.edge = _dilate(self.opening, max(EDGE_BAND_MM / h, margin)) & ~self.opening
            log(f"envelope {self.shape} at {h} mm: solid {int(solid.sum())}, "
                f"pocket {int((inside & ~solid).sum())}, opening {int(self.opening.sum())}")

        def index(self, P):
            import numpy as np
            ijk = np.floor((P - self.lo) / self.h).astype(int)
            ok = ((ijk >= 0) & (ijk < np.array(self.shape))).all(1)
            return np.clip(ijk, 0, np.array(self.shape) - 1), ok

        def floor(self):
            """z_open(x, y): where the opening starts over each column -- the
            way in rises from there; 1e4 where there is none (under a tongue
            the foot slides in beneath it: admin, 2026-10-29)."""
            import numpy as np
            k = np.where(self.opening.any(2), self.opening.argmax(2), -1)
            z = np.where(k >= 0, self.lo[2] + k * self.h, 1e4)
            def z_open(x, y):
                i = int((x - self.lo[0]) / self.h)
                j = int((y - self.lo[1]) / self.h)
                if 0 <= i < z.shape[0] and 0 <= j < z.shape[1]:
                    return float(z[i, j])
                return 1e4
            return z_open

        def classify(self, P):
            """Per point: 'room', 'opening', 'edge' or 'out' (no room: the last
            would break the shoe or thin its wall). Above the grid is opening."""
            import numpy as np
            ijk, ok = self.index(P)
            i, j, k = ijk.T
            c = np.full(len(P), "out", dtype=object)
            c[self.room[i, j, k]] = "room"
            c[self.edge[i, j, k]] = "edge"
            c[self.opening[i, j, k]] = "opening"
            c[~ok & (P[:, 2] > self.lo[2] + self.shape[2] * self.h - 1)] = "opening"
            return c

    def fit_last(env, last_bm, samples=20000):
        """THE LARGEST LAST THE SHOE HOLDS: the last is scaled -- length,
        width and height on their own, about the heel's bottom centre, so it
        stays on the footbed and gives in height under a tongue -- and
        shifted along and across, until every point is in the room, the
        opening or the collar's edge (FIT_SLACK of them may miss: voxel
        noise). LENGTH FIRST (admin, 2026-10-30): one scale on all axes
        stopped at the height -- the ankle against the heel counter, the
        instep under the tongue -- and left 70 mm before the toe. So the
        length is made as long as it can be with the others at their least,
        then the width, then the height, each over a grid of shifts; the
        first two a hair short (FIT_BACKOFF) so the next has room.
        Returns (scale, shift, misses, evaluations)."""
        import numpy as np
        step = max(1, len(last_bm.verts) // samples)
        P = np.array([v.co[:] for v in list(last_bm.verts)[::step]])
        allowed = 0
        evals = [0]
        def misses(s, t):
            evals[0] += 1
            Q = P * np.array(s) + np.array((t[0], t[1], 0.0))
            ijk, ok = env.index(Q)
            i, j, k = ijk.T
            good = env.room[i, j, k] | env.opening[i, j, k] | env.edge[i, j, k]
            good |= ~ok & (Q[:, 2] > env.lo[2] + env.shape[2] * env.h - 1)
            return int((~good).sum())
        allowed = int(FIT_SLACK * len(P))
        def largest(s_of, lo=FIT_MIN_SCALE, hi=1.0, it=12):
            """The largest u in [lo, hi] with s_of(u) fitting (bisection)."""
            if misses(*s_of(hi)) <= allowed:
                return hi
            if misses(*s_of(lo)) > allowed:
                return None
            for _ in range(it):
                m = (lo + hi) / 2
                lo, hi = (m, hi) if misses(*s_of(m)) <= allowed else (lo, m)
            return lo
        s, t = [FIT_MIN_SCALE] * 3, [0.0, 0.0]
        for ax in range(3):                               # length, width, height
            best = None
            for tx in np.arange(-FIT_SHIFT_MM[0], FIT_SHIFT_MM[0] + 1e-6, 2.5):
                for ty in np.arange(-FIT_SHIFT_MM[1], FIT_SHIFT_MM[1] + 1e-6, 2.0):
                    def s_of(u, ax=ax, tt=(tx, ty)):
                        q = list(s)
                        q[ax] = u
                        return q, tt
                    u = largest(s_of, lo=s[ax])
                    if u is not None and (best is None or u > best[0]):
                        best = (u, [tx, ty])
            if best is None:                  # not even at the least: report it
                break
            s[ax] = max(FIT_MIN_SCALE, best[0] * (FIT_BACKOFF if ax < 2 else 1.0))
            t = best[1]
        return s, t, misses(s, t), evals[0]

    def unpinch(bm):
        """Split every 'bowtie' vertex -- two fans of faces touching at one
        point -- into one vertex per fan. Manifold refuses a mesh with any
        (47 on the second Meshy shoe, 2026-10-28). Returns how many."""
        bad = [v for v in bm.verts if not v.is_manifold and v.link_faces
               and all(e.is_manifold for e in v.link_edges)]
        for v in bad:
            # the copies would still share one position, and Manifold welds by
            # position: nudge each 0.02 mm into its own fan
            for u in bmesh.utils.vert_separate(v, []):
                c = sum((f.calc_center_median() for f in u.link_faces), Vector()) / len(u.link_faces)
                u.co += (c - u.co).normalized() * 0.02
        return len(bad)

    def way_in(last_ob, z_top, box, rep, lift=-OVERLAP_MM, name="last + way in"):
        """The way the foot comes in: the part of the last above the rim (the
        cone tip, cut out by the rim surface) swept straight up ENTRY_MM --
        its flat cut face stays, every other vertex rises, so the faces
        between become vertical walls: a prism with the tip's own outline,
        which cannot fold. United with the last it is the cutter.
        (Raising the last's vertices by a smooth weight folded the cutter
        through itself, and Manifold left ~700 sampled points of the last in
        material, 2026-10-29; raising picked vertices cut a comb, 10-28.)"""
        # starts OVERLAP_MM under the rim surface: the wall is clipped AT it,
        # and two faces lying on one surface made the final cut non-manifold;
        # the "repair" then sealed part of the heel cavity (2026-10-29)
        above = _slab(lambda x, y: min(1900.0, z_top(x, y) + lift), lambda x, y: 2000.0,
                      box[0], box[1], "above the rim")
        tip = _boolean(last_ob, above, rep, "tip_solver", op="INTERSECT")
        bpy.data.objects.remove(above, do_unlink=True)
        bm = bmesh.new()
        bm.from_mesh(tip)
        bm.normal_update()
        stay = {v for f in bm.faces if f.normal.z < -0.7 for v in f.verts}
        for v in bm.verts:
            if v not in stay:
                v.co.z += ENTRY_MM
        col = _to_mesh(bm, "way in", [])
        bm.free()
        cut = _boolean(last_ob, col, rep, "way_in_solver", op="UNION")
        bpy.data.objects.remove(col, do_unlink=True)
        ob = bpy.data.objects.new(name, cut)
        bpy.context.scene.collection.objects.link(ob)
        return ob

    def roof(last_ob, env, rep, name="last + roof"):
        """THE CAVITY'S ROOF (admin, 2026-11-02): no fill between the last and
        the vamp. A Meshy shoe is often solid in front of its collar, so the
        last alone left a block of material between its top and the tongue.
        The last's upward-facing vertices rise, each in its own column, to the
        top of the room over it -- WALL_MM (+2 voxels) under the shoe's outer
        skin -- so the upper is a shell. Only the cutter rises: the shoe is
        not bent, and the fit and the verdict stay on the last itself. Points
        in the opening, the collar's edge or without room do not rise (the
        way in clears the opening)."""
        import numpy as np
        room = env.room
        ceil = np.full(room.shape, -1, dtype=np.int32)   # top of the room run holding k
        ceil[:, :, -1] = np.where(room[:, :, -1], room.shape[2] - 1, -1)
        for k in range(room.shape[2] - 2, -1, -1):
            ceil[:, :, k] = np.where(room[:, :, k],
                                     np.where(room[:, :, k + 1], ceil[:, :, k + 1], k), -1)
        # an opening anywhere above: the roof there reaches the collar's pocket
        op_above = np.flip(np.cumsum(np.flip(env.opening, 2), 2), 2) > 0
        bm = bmesh.new()
        bm.from_mesh(last_ob.data)
        bm.normal_update()
        vs = [v for v in bm.verts if v.normal.z > ROOF_NORMAL_Z]
        P = np.array([v.co[:] for v in vs]).reshape(-1, 3)
        # the lowest top over the vertex's neighbourhood (ROOF_NEAR_MM), two
        # voxels under it: a face spans columns, and on the retro slim
        # high-top a roof at each vertex's own top left the shell 3.9-4.98 mm
        # between them (2026-11-02). A neighbour with no room is passed over
        # (letting it stop the rise left 0.1 mm pillars of the fill standing).
        zc = np.full(len(P), np.inf)
        thru = np.zeros(len(P), dtype=bool)
        for dx in (-ROOF_NEAR_MM, 0.0, ROOF_NEAR_MM):
            for dy in (-ROOF_NEAR_MM, 0.0, ROOF_NEAR_MM):
                ijk, ok = env.index(P + np.array((dx, dy, 0.0)))
                c = ceil[ijk[:, 0], ijk[:, 1], ijk[:, 2]]
                z = np.where(ok & (c >= 0), env.lo[2] + (c - 1) * env.h, np.inf)
                zc = np.minimum(zc, z)
                if dx == 0.0 and dy == 0.0:
                    k1 = np.clip(c + 1, 0, env.shape[2] - 1)
                    thru = ok & (c >= 0) & op_above[ijk[:, 0], ijk[:, 1], k1]
        up = np.isfinite(zc) & (zc > P[:, 2])
        idx = np.array([v.index for v in vs])
        for v, z in zip(np.array(vs, dtype=object)[up], zc[up]):
            v.co.z = float(z)
        raise_mm = zc[up] - P[up, 2]
        # under an opening: once the fill is gone such a point may look out
        # through it -- the way the foot comes in, not a breach (a high-top's
        # lower half was solid under its ankle pocket, and the verdict counted
        # 1775 breaches, 2026-11-02)
        through = set(idx[thru].tolist())
        rep["roof"] = {"points_raised": int(up.sum()),
                       "max_raise_mm": round(float(raise_mm.max()), 1) if up.any() else 0.0,
                       "points_into_the_opening": len(through)}
        log(f"roof: {rep['roof']}")
        ob = _to_mesh(bm, name, [])
        bm.free()
        return ob, through

    def hollow(cutter_ob, env, last_ob, rep, name="last + way in + hollow"):
        """NO FILL ANYWHERE (admin, 2026-11-02: "不只鞋楦的空腔需要移除、其餘的
        填充也要移除"). The roof rises only over the last, so the fill beside
        it -- where the last is narrower than the shoe at the instep -- and a
        25-30 mm wedge under the tongue stayed (low-top retro colourful). Every
        voxel of the room above the last's bottom that connects to the last
        joins the cutter, HOLLOW_MARGIN_MM further in (the smoothed voxel
        surface came 1-1.5 mm nearer the skin than the room's edge: 3.7 mm
        walls); the sole under the footbed stays. The slit under a tongue
        counts as the shoe's inside, so the fill goes up to it and the tongue
        lies over the cavity. Only the cutter grows: the shoe is not bent."""
        import numpy as np
        nx, ny, nz = env.shape
        h = env.h
        P = np.array([v.co[:] for v in last_ob.data.vertices])
        ijk, ok = env.index(P)
        ijk = ijk[ok]
        # the floor: the last's bottom in each column, beside it the nearest one
        fl = np.full((nx, ny), np.inf)
        np.minimum.at(fl, (ijk[:, 0], ijk[:, 1]), ijk[:, 2].astype(float))
        while not np.isfinite(fl).all():
            g = fl.copy()
            for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                sh = np.full_like(fl, np.inf)
                sh[max(di, 0):nx + min(di, 0), max(dj, 0):ny + min(dj, 0)] = \
                    fl[max(-di, 0):nx - max(di, 0), max(-dj, 0):ny - max(dj, 0)]
                g = np.minimum(g, sh)
            g = np.where(np.isfinite(fl), fl, g)
            if (np.isfinite(g) == np.isfinite(fl)).all():
                break
            fl = g
        K = np.arange(nz)[None, None, :]
        above_floor = K >= fl[:, :, None]
        # under a tongue: covered outside air the collar's pocket reaches,
        # under at least TONGUE_MIN_MM of material (a tongue, not a lace). It
        # counts as inside here: kept a wall from it, a 17 mm block stayed
        # under the slit, and at the tongue's edges, where the slit stops
        # short, an 8 mm strip in front of it -- pink with the tongue's
        # texture (low-top retro colourful, 2026-11-02)
        S = env.solid
        run = np.zeros(S.shape, dtype=np.int16)        # solid run from k upward
        cov = np.zeros(S.shape, dtype=np.int16)        # the solid run over the air at k
        run[:, :, -1] = S[:, :, -1]
        for k in range(nz - 2, -1, -1):
            run[:, :, k] = np.where(S[:, :, k], run[:, :, k + 1] + 1, 0)
            cov[:, :, k] = np.where(S[:, :, k + 1], run[:, :, k + 1], cov[:, :, k + 1])
        # over the last only: covered air low on a side counted too, and the
        # medial wall at the collar's front went to 3.8 mm
        top = np.full((nx, ny), nz, dtype=float)
        top_ = np.full((nx, ny), -1.0)
        np.maximum.at(top_, (ijk[:, 0], ijk[:, 1]), ijk[:, 2].astype(float))
        top = np.where(top_ >= 0, top_, top)
        covered = ~env.inside & (cov >= TONGUE_MIN_MM / h) & (K > top[:, :, None])
        pocket = env.opening | (env.inside & ~env.solid)
        slit = _grow(covered & _dilate(pocket, 1), covered)
        room = ~_dilate(~(env.inside | slit), WALL_MM / h + 2 + HOLLOW_MARGIN_MM / h)
        seed = np.zeros_like(room)
        seed[ijk[:, 0], ijk[:, 1], ijk[:, 2]] = True
        H = _grow(seed, room & above_floor)
        env.above_floor, env.slit = above_floor, slit     # for the delivery checks
        rep["hollow"] = {"hollowed_cm3": round(float(H.sum()) * h ** 3 / 1000, 1),
                         "tongue_slit_cm3": round(float(slit.sum()) * h ** 3 / 1000, 1)}
        # the voxels' outer faces as a mesh, remeshed closed and smoothed
        lo = env.lo
        Hp = np.pad(H, 1)
        verts, vid, faces = [], {}, []

        def vert(c):
            c = tuple(c)
            if c not in vid:
                vid[c] = len(verts)
                verts.append(tuple(lo[a] + (c[a] - 1) * h for a in range(3)))
            return vid[c]
        for ax in range(3):
            d = np.diff(Hp.astype(np.int8), axis=ax)
            a1, a2 = (ax + 1) % 3, (ax + 2) % 3
            for sgn in (1, -1):
                for c in np.argwhere(d == sgn):
                    c[ax] += 1
                    q = []
                    for o1, o2 in ((0, 0), (1, 0), (1, 1), (0, 1)):
                        p = c.copy()
                        p[a1] += o1
                        p[a2] += o2
                        q.append(vert(p))
                    faces.append(q if sgn == -1 else q[::-1])
        me = bpy.data.meshes.new("hollow")
        me.from_pydata(verts, [], faces)
        hv = bpy.data.objects.new("hollow", me)
        bpy.context.scene.collection.objects.link(hv)
        bpy.context.view_layer.objects.active = hv
        md = hv.modifiers.new("remesh", "REMESH")
        md.mode = "VOXEL"
        md.voxel_size = h * 0.75
        bpy.ops.object.modifier_apply(modifier="remesh")
        md = hv.modifiers.new("smooth", "SMOOTH")       # the voxel steps showed inside
        md.factor = 1.0
        md.iterations = HOLLOW_SMOOTH
        bpy.ops.object.modifier_apply(modifier="smooth")
        data = _boolean(cutter_ob, hv, rep, "hollow_solver", op="UNION")
        bpy.data.objects.remove(hv, do_unlink=True)
        cutter_ob.data = data
        cutter_ob.name = name
        log(f"hollow: {rep['hollow']}")
        return cutter_ob

    def delivery_checks(result, env, last_ob, rep):
        """WHAT THE MESH AGENT MAY DELIVER, measured on the finished shoe: one
        closed piece; no breach; no fill -- material above the last's bottom
        farther than FILL_MM from the shoe's outside (the low-top's pink wedge
        under its tongue). Sets rep["deliverable"].
        RELAXED (admin, 2026-11-05: "薄壁點已經不是重點了，只要是閉合的就可以…
        也不用考慮高度卡50%以及腳放不放的進去的問題，只有可以切出對應尺寸的空腔即
        可"): thin points (body_thin) and the way in (foot_reached_share, a
        passage FOOT_PASSAGE_MM wide reaching the last's room) are reported,
        no longer judged; the last's fitted share is no reason to refuse.
        No breach and no fill stay (admin, the same day)."""
        import numpy as np
        h = env.h
        bm = bmesh.new()
        bm.from_mesh(result)
        fin = _column_solid(bm, env.lo, env.shape, h)
        bm.free()
        outside = ~(env.inside | env.slit)
        fill = fin & env.above_floor & ~_box_dilate(outside, FILL_MM / h)
        cells = {}
        for i, _j, k in np.argwhere(fill):
            c = (int((env.lo[0] + i * h) // 10 * 10), int((env.lo[2] + k * h) // 10 * 10))
            cells[c] = cells.get(c, 0) + 1
        rep["fill_left_cm3"] = round(float(fill.sum()) * h ** 3 / 1000, 2)
        rep["fill_left_where"] = [{"x": x, "z": z, "cm3": round(n * h ** 3 / 1000, 2)}
                                  for (x, z), n in sorted(cells.items(), key=lambda t: -t[1])[:6]]
        # the way in: air FOOT_PASSAGE_MM wide at least (an eyelet is no way in)
        wide = ~_dilate(fin, FOOT_PASSAGE_MM / 2 / h)
        seed = np.zeros_like(wide)
        seed[:, :, -1] = True
        reach = _grow(seed, wide)
        P = np.array([(v.co - v.normal * FOOT_PASSAGE_MM)[:] for v in last_ob.data.vertices])
        ijk, ok = env.index(P)
        room = ok & wide[ijk[:, 0], ijk[:, 1], ijk[:, 2]]
        got = room & reach[ijk[:, 0], ijk[:, 1], ijk[:, 2]]
        rep["foot_reached_share"] = round(float(got.sum()) / max(1, int(room.sum())), 3)
        health = rep["result_health"]
        checks = {
            "one_closed_piece": health["open_edges"] == 0 and health["nonmanifold_edges"] == 0
                                and health["pieces"] == 1,
            "no_breach": rep["body_breach"] == 0,
            "no_fill": rep["fill_left_cm3"] <= FILL_MAX_CM3}
        rep["delivery_checks"] = checks
        rep["deliverable"] = all(checks.values())
        log(f"delivery checks: {checks}, fill {rep['fill_left_cm3']} cm3, "
            f"foot reached {rep['foot_reached_share']}")

    def _slab(z_lo, z_hi, lo, hi, name, step=2.0):
        """A closed solid between two height surfaces z_lo(x, y) .. z_hi(x, y)
        over the box lo..hi in x and y."""
        nx = int((hi[0] - lo[0]) / step) + 1
        ny = int((hi[1] - lo[1]) / step) + 1
        bm = bmesh.new()
        xy = [[(lo[0] + i * step, lo[1] + j * step) for j in range(ny)] for i in range(nx)]
        top = [[bm.verts.new((x, y, z_hi(x, y))) for (x, y) in row] for row in xy]
        bot = [[bm.verts.new((x, y, z_lo(x, y))) for (x, y) in row] for row in xy]
        for i in range(nx - 1):
            for j in range(ny - 1):
                bm.faces.new((top[i][j], top[i + 1][j], top[i + 1][j + 1], top[i][j + 1]))
                bm.faces.new((bot[i][j], bot[i][j + 1], bot[i + 1][j + 1], bot[i + 1][j]))
        def rim(g):
            return ([g[i][0] for i in range(nx)] + [g[nx - 1][j] for j in range(1, ny)]
                    + [g[i][ny - 1] for i in range(nx - 2, -1, -1)]
                    + [g[0][j] for j in range(ny - 2, 0, -1)])
        rt, rb = rim(top), rim(bot)
        for k in range(len(rt)):
            bm.faces.new((rt[(k + 1) % len(rt)], rt[k], rb[k], rb[(k + 1) % len(rt)]))
        bmesh.ops.triangulate(bm, faces=bm.faces)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        ob = _to_mesh(bm, name, [])
        bm.free()
        return ob

    def keep_largest(bm):
        """Drop every piece but the largest; returns the dropped sizes."""
        pieces = sorted(_shells(bm), key=len)
        bmesh.ops.delete(bm, geom=[f for p in pieces[:-1] for f in p], context="FACES")
        bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context="VERTS")
        return [len(p) for p in pieces[:-1]]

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
        # Twisted spots: two faces running an edge the SAME way. Recomputing
        # normals cannot fix a twist (39 on the second Meshy shoe, 2026-10-28)
        # and Manifold refuses the mesh: cut the faces round it out, refill.
        for _ in range(6):
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
            flip = [e for e in bm.edges if len(e.link_loops) == 2
                    and e.link_loops[0].vert == e.link_loops[1].vert]
            if not flip:
                break
            drop = {f for e in flip for v in e.verts for f in v.link_faces}
            deleted += len(drop)
            bmesh.ops.delete(bm, geom=list(drop), context="FACES_ONLY")
            bmesh.ops.delete(bm, geom=[e for e in bm.edges if not e.link_faces], context="EDGES")
            bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_edges], context="VERTS")
            bmesh.ops.holes_fill(bm, edges=[e for e in bm.edges if e.is_boundary], sides=0)
            if any(e.is_boundary for e in bm.edges):
                _fan_fill(bm)
        return deleted

    def footbed_lift(shoe_bm, last_bm, L):
        """How far the last must rise to stand on the design's footbed: along
        the centre line of the heel seat (FOOTBED_X x L), a ray up from under
        the shoe leaves the sole through the footbed (the first face looking
        up); the last's bottom is found the same way. The median gap over the
        stations, never below 0 -- the last is at least SOLE_MM above the
        shoe's bottom either way. 0 when the design has no footbed there."""
        st = BVHTree.FromBMesh(shoe_bm)
        lt = BVHTree.FromBMesh(last_bm)
        up = Vector((0, 0, 1))
        z0 = min(v.co.z for v in shoe_bm.verts) - 1.0
        gaps = []
        for i in range(12):
            x = (FOOTBED_X[0] + (FOOTBED_X[1] - FOOTBED_X[0]) * i / 11) * L
            lb = lt.ray_cast(Vector((x, 0.0, -200.0)), up)
            if lb[0] is None:
                continue
            o, bed = Vector((x, 0.0, z0)), None
            for _ in range(6):
                hit = st.ray_cast(o, up)
                if hit[0] is None:
                    break
                if hit[1].z > 0.5:                       # leaving the sole, upward
                    bed = hit[0].z
                    break
                o = hit[0] + up * 1e-3
            if bed is not None:
                gaps.append(bed - lb[0].z)
        if len(gaps) < 3:
            return 0.0
        gaps.sort()
        lift = max(0.0, gaps[len(gaps) // 2])
        # Meshy filled a high-top solid up to its ankle pocket: the first face
        # looking up was that pocket's floor, 74-80 mm up, and the last stood
        # on it, out of the collar (2026-11-02). A thick midsole is ~17 mm.
        if lift > FOOTBED_MAX_MM:
            log(f"footbed {lift:.1f} mm up is a solid fill's top: the sole seat is used")
            footbed_lift.ignored = round(lift, 1)
            return 0.0
        return lift

    def heel_offset(shoe_bm, last_bm):
        """How far the last's heel must start forward of the shoe's back, so
        it sits at the design's heel CUP, not at the sole: over the heel seat
        (HEEL_CUP_MM above the last's bottom, along the centre line) the
        shoe's back must be WALL_MM behind the last's back. Admin, 2026-11-02:
        a chunky runner's sole flared 9 mm behind its raked counter, and the
        least last found no place within FIT_SHIFT_MM of the sole's back (the
        fit reported 50/50/50; 45 mm of shift held 82/72/51). Never below 0:
        a shoe whose back is its heel cup keeps the placement it had."""
        import numpy as np
        S = np.array([v.co[:] for v in shoe_bm.verts])
        L = np.array([v.co[:] for v in last_bm.verts])
        z0 = L[:, 2].min()
        S, L = S[np.abs(S[:, 1]) < 10.0], L[np.abs(L[:, 1]) < 10.0]
        need = []
        for z in np.arange(z0, z0 + HEEL_CUP_MM, 5.0):
            s = S[(S[:, 2] >= z) & (S[:, 2] < z + 5.0), 0]
            l_ = L[(L[:, 2] >= z) & (L[:, 2] < z + 5.0), 0]
            if len(s) and len(l_):
                need.append(s.min() + WALL_MM - l_.min())
        return round(max([0.0] + need), 1)

    def eyelet_holes(breach, opening, throat_x):
        """The design's through-holes, found from the last's side: points
        whose outward ray meets no outer skin, in small clusters (at most
        HOLE_MAX_MM across) away from the opening -- what no lattice can
        cover, because it is a hole. Returns [(centre, axis, radius)]."""
        pts = {v.index: v for v in breach if not opening(v.co)}
        seen, holes = set(), []
        for i, v in pts.items():
            if i in seen:
                continue
            comp, stack = [], [v]
            seen.add(i)
            while stack:
                u = stack.pop()
                comp.append(u)
                for e in u.link_edges:
                    w = e.other_vert(u)
                    if w.index in pts and w.index not in seen:
                        seen.add(w.index)
                        stack.append(w)
            c = sum((u.co for u in comp), Vector()) / len(comp)
            r = max((u.co - c).length for u in comp)
            # not the collar: skinless points just under the rim are its edge
            rim_here = max(opening.rim.get((int(c.x // 5), m), -1e9) for m in (False, True))
            if c.x < throat_x and c.z > rim_here - HOLE_RIM_CLEAR_MM:
                continue
            if 2 <= len(comp) and r <= HOLE_MAX_MM / 2:
                n = sum((u.normal for u in comp), Vector()).normalized()
                holes.append((c.copy(), n, min(4.0, max(1.0, r + 0.4))))
        return holes

    def eyelet_recesses(shoe_bm, last_bm):
        """The design's MOULDED eyelets: Meshy shapes them as cups with a
        floor, so nothing reaches the last and eyelet_holes finds none -- the
        wall sealed them (admin: punch them through, 2026-10-29). A cup is a
        vertex above the midsole whose surface rises EYELET_DIMPLE_MM all
        round it (8 sectors, 2.5-5.5 mm out), seen from outside (one ray of a
        25-degree cone escapes) and with the last under it within 30 mm. Of
        these, the eyelets are each side's best ROW: >= 3 cups, evenly spaced
        (EYELET_STEP_MM), turning < 30 degrees -- alone the cups include the
        slit beside a tongue, sole grooves and collar ribs (third design).
        Returns [(centre on the last, axis, radius)], as eyelet_holes."""
        shoe_bm.normal_update()
        shoe_bm.verts.ensure_lookup_table()
        kd = KDTree(len(shoe_bm.verts))
        for v in shoe_bm.verts:
            kd.insert(v.co, v.index)
        kd.balance()
        st = BVHTree.FromBMesh(shoe_bm)
        lt = BVHTree.FromBMesh(last_bm)
        ground = min(v.co.z for v in shoe_bm.verts)
        tilt = math.tan(math.radians(25))
        cups = []
        for v in shoe_bm.verts:
            if v.co.z < ground + 35.0:
                continue
            near = kd.find_range(v.co, 7.0)
            n = sum((shoe_bm.verts[i].normal for _c, i, _d in near
                     if shoe_bm.verts[i].normal.dot(v.normal) > 0.3), Vector())
            if n.length == 0:
                continue
            n.normalize()
            if lt.ray_cast(v.co, -n, 30.0)[0] is None:
                continue
            a = n.orthogonal().normalized()
            b = n.cross(a)
            sec = [[] for _ in range(8)]
            for co, i, _d in near:
                if shoe_bm.verts[i].normal.dot(n) < 0.3:
                    continue
                p = co - v.co
                h = p.dot(n)
                q = p - n * h
                if 2.5 <= q.length <= 5.5:
                    k = int((math.atan2(q.dot(b), q.dot(a)) + math.pi) / (2 * math.pi) * 8) % 8
                    sec[k].append(h)
            if any(not s for s in sec):
                continue
            m = [sum(s) / len(s) for s in sec]
            if min(m) < EYELET_DIMPLE_MM or min(m) < 0.3 * max(m):
                continue
            if all(st.ray_cast(v.co + n * 0.3, (n + e * tilt).normalized(), 40.0)[0] is not None
                   for e in (Vector(), a, -a, b, -b, (a + b) * 0.7, (a - b) * 0.7,
                             (b - a) * 0.7, -(a + b) * 0.7)):
                continue
            cups.append((min(m), v.co.copy(), n))
        cups.sort(key=lambda t: -t[0])
        kept = []
        for c in cups:
            if all((c[1] - k[1]).length > 6.0 for k in kept):
                kept.append(c)
        holes = []
        for side in (1, -1):
            P = sorted((c for c in kept if c[1].y * side > 0), key=lambda c: c[1].x)
            # chains by their last two cups, so each step is checked against
            # the one before; uneven spacing costs 0.1 per mm (a cup between
            # two eyelets outscored the real one, 156 vs 150 mm, third design)
            best = {}
            for i in range(len(P)):
                for j in range(i):
                    d = P[i][1] - P[j][1]
                    if not (EYELET_STEP_MM[0] <= d.length <= EYELET_STEP_MM[1] and d.x > 0):
                        continue
                    tot, ch = P[j][0] + P[i][0], [j, i]
                    for (k, jj), (t2, c2) in list(best.items()):
                        if jj != j:
                            continue
                        d0 = P[j][1] - P[k][1]
                        if (d0.normalized().dot(d.normalized()) >= math.cos(math.radians(30))
                                and 0.6 <= d.length / d0.length <= 1.6):
                            t = t2 + P[i][0] - 0.1 * abs(d.length - d0.length)
                            if t > tot:
                                tot, ch = t, c2 + [i]
                    best[(j, i)] = (tot, ch)
            ch = max(best.values(), key=lambda t: t[0])[1] if best else []
            if len(ch) < 3:
                continue
            for k in ch:
                # straight from the cup's floor to the nearest point of the
                # last: along the cup's own axis the front cup ran 27 mm
                # through the wall and left 0.6 mm sides. 3 mm past the floor:
                # the voxel rebuild and the snap move it ~1 mm, and at 1 mm
                # two floors stayed shut (third design)
                e = P[k][1]
                q = lt.find_nearest(e)[0]
                holes.append((q, (e - q).normalized(), EYELET_HOLE_MM, (e - q).length + 5.0))
        return holes

    def _channels(holes, length=30.0):
        """One closed cylinder per hole, from 2 mm inside the last outward
        along its axis; `length` unless the hole gives its own."""
        bm = bmesh.new()
        for c, n, r, *own in holes:
            L = own[0] if own else length
            m = (Matrix.Translation(c + n * (L / 2 - 2.0))
                 @ n.to_track_quat("Z", "Y").to_matrix().to_4x4())
            bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=16,
                                  radius1=r, radius2=r, depth=L, matrix=m)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        ob = _to_mesh(bm, "eyelet channels", [])
        bm.free()
        return ob

    def _boolean(ob, cutter, rep, key, op="DIFFERENCE"):
        """ob minus (or united with) cutter as a new mesh: Manifold solver,
        Exact if Manifold refuses. The cut faces take the cutter's material."""
        for solver in ("MANIFOLD", "EXACT"):
            mod = ob.modifiers.new("cut", "BOOLEAN")
            mod.operation = op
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
            bm = bmesh.new()
            bm.from_mesh(me)
            h = _health(bm)
            # the cutter's own pieces (last, way in, channels) touching exactly
            # are welded; the shoe itself is never patched after its first
            # repair (admin, 2026-10-29)
            if solver == "MANIFOLD" and op == "UNION" and h["open_edges"] == 0                     and 0 < h["nonmanifold_edges"] < 200:
                repair_shoe(bm)
                unpinch(bm)
                keep_largest(bm)
                bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
                bm.to_mesh(me)
                h = _health(bm)
                log(f"{solver}: repaired touching spots -> {h}")
            bm.free()
            # a cut that is not one closed solid is no cut: Exact, given a
            # non-manifold shoe, once welded the way-in column onto the shoe
            # as a 400 mm tower (2026-10-28)
            if len(me.polygons) and len(me.polygons) != len(ob.data.polygons)                     and h["open_edges"] == 0 and h["nonmanifold_edges"] == 0:
                rep[key] = solver
                return me
            log(f"{solver} solver gave no clean cut ({h}); trying the next")
        raise RuntimeError("no boolean solver gave a clean cut -- see the shoe's health")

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
        for name in ("last", "last + way in (cutter)", "wall (last grown, under the rim)"):
            for ob in groups.get(name, []):
                ob.display_type = "WIRE"
        for o in list(sc.collection.objects):        # leftovers outside the groups
            sc.collection.objects.unlink(o)
        sc.unit_settings.scale_length = 0.001        # the scene is in millimetres
        sc.unit_settings.length_unit = "MILLIMETERS"
        bpy.ops.file.pack_all()
        bpy.ops.wm.save_as_mainfile(filepath=path, compress=True)

    def export_align(path, shoe_ob, last_ob):
        """The alignment, to look at in the page: the shoe as generated, seen
        through, with the fitted last inside it (decimated: the view needs
        the shape, not the 1 mm voxels)."""
        ghost = shoe_ob.copy()
        ghost.data = shoe_ob.data.copy()
        bpy.context.scene.collection.objects.link(ghost)
        for i, m in enumerate(ghost.data.materials):
            if m is None or not m.use_nodes:
                continue
            g = m.copy()
            b = next((n for n in g.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
            if b is not None:
                b.inputs["Alpha"].default_value = ALIGN_ALPHA
            if hasattr(g, "surface_render_method"):
                g.surface_render_method = "BLENDED"
            ghost.data.materials[i] = g
        fit = bpy.data.materials.new("fitted last")
        fit.use_nodes = True
        b = next(n for n in fit.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        b.inputs["Base Color"].default_value = (0.93, 0.42, 0.12, 1.0)
        lo = last_ob.copy()
        lo.data = last_ob.data.copy()
        lo.data.materials.clear()
        lo.data.materials.append(fit)
        bpy.context.scene.collection.objects.link(lo)
        lo.modifiers.new("lighter", "DECIMATE").ratio = 0.15
        bpy.ops.object.select_all(action="DESELECT")
        ghost.select_set(True)
        lo.select_set(True)
        bpy.ops.export_scene.gltf(filepath=path, export_format="GLB",
                                  use_selection=True, export_apply=True)
        for o in (ghost, lo):
            bpy.data.objects.remove(o, do_unlink=True)

    def main(a):
        global OUT
        OUT = a["out"]
        bpy.ops.wm.read_factory_settings(use_empty=True)
        rep = {"shoe": a["shoe"], "last": a["last"], "size_us_men": a["size"],
               "collar": a["collar"], "seat": a.get("seat", "footbed"),
               "wall_mm": WALL_MM, "sole_mm": SOLE_MM}

        last = clean_last(a["last"])
        rep["last_flipped_upright"] = upright_last(last)
        _heel_at_min_x(last)
        rep["last_heel_drop_mm"] = level_last(last, DROP_RATIO * (_bbox(last)[1].x - _bbox(last)[0].x))
        llo, lhi = _bbox(last)
        bmesh.ops.translate(last, verts=last.verts, vec=-Vector((llo.x, (llo.y + lhi.y) / 2, llo.z)))
        if a.get("last_mm"):
            # the template to the user's size, uniformly about the heel's bottom
            k = a["last_mm"] / (lhi.x - llo.x)
            bmesh.ops.scale(last, vec=(k, k, k), verts=last.verts)
            rep["last_scaled_to_size"] = round(k, 4)
        llo, lhi = _bbox(last)
        Ll = lhi.x - llo.x
        rep["last_mm"] = [round(lhi[i] - llo[i], 1) for i in range(3)]
        rep["last_health"] = _health(last)

        # THE ONE REPAIR (admin, 2026-10-29): the generated mesh is made whole
        # here -- UV-seam splits merged, holes filled, fins, twists, bowties
        # and loose bits removed -- and never patched, rebuilt or bent again.
        shoe0, mats = _import(a["shoe"])
        rep["shoe_raw"] = _health(shoe0)
        bmesh.ops.remove_doubles(shoe0, verts=shoe0.verts, dist=1e-6)
        bmesh.ops.holes_fill(shoe0, edges=[e for e in shoe0.edges if e.is_boundary], sides=0)
        nf0 = len(shoe0.faces)
        rep["shoe_fin_faces_removed"] = repair_shoe(shoe0)
        # TOO MUCH TO REPAIR: where Meshy glued the lining to the outside on
        # thousands of faces (4,191, 7%: retro vintage, 2026-10-29) the holes
        # their removal leaves are closed by fills that cut across the shoe,
        # and the fit finds no room. Only the one repair is allowed (admin),
        # so such a mesh is turned back.
        if rep["shoe_fin_faces_removed"] > MAX_FIN_SHARE * nf0:
            rep["ok"] = False
            rep["reason"] = (f"the generated mesh glues its lining to its outside on "
                             f"{rep['shoe_fin_faces_removed']} faces "
                             f"({rep['shoe_fin_faces_removed'] / nf0 * 100:.0f}%, more than "
                             f"{MAX_FIN_SHARE * 100:.0f}%): too broken to repair -- generate it again")
            with open(OUT + ".json", "w", encoding="utf-8") as f:
                json.dump(rep, f, indent=1)
            log(rep["reason"])
            return
        rep["shoe_pinched_verts_split"] = unpinch(shoe0)
        bmesh.ops.recalc_face_normals(shoe0, faces=shoe0.faces)
        # ONE SHOE, NOT ITS LARGEST HALF: where Meshy glued the lining to the
        # outside (4,191 fin faces), removing the fins split the shoe in two
        # -- 28,006 and 26,392 faces -- and keeping the largest piece threw
        # the medial side away (retro vintage, 2026-10-29). Pieces of at least
        # WHOLE_PIECE of the faces are united; smaller ones are debris.
        pieces = sorted(_shells(shoe0), key=len)
        nf = len(shoe0.faces)
        big = [p_ for p_ in pieces if len(p_) >= WHOLE_PIECE * nf]
        rep["shoe_loose_pieces_dropped"] = [len(p_) for p_ in pieces if len(p_) < WHOLE_PIECE * nf]
        rep["shoe_pieces_united"] = [len(p_) for p_ in big]
        shoe0.faces.index_update()
        obs = []
        for p_ in big:
            keep = {f.index for f in p_}
            b_ = shoe0.copy()
            b_.faces.index_update()
            bmesh.ops.delete(b_, geom=[f for f in b_.faces if f.index not in keep], context="FACES")
            obs.append(_to_mesh(b_, "shoe piece", mats))
            b_.free()
        shoe0.free()
        try:
            for o in obs[1:]:
                obs[0].data = _boolean(obs[0], o, rep, "pieces_solver", op="UNION")
        except RuntimeError:
            rep["ok"] = False
            rep["reason"] = (f"the generated mesh is not one shoe: its {len(big)} large pieces "
                             f"({', '.join(str(n) for n in rep['shoe_pieces_united'])} faces) "
                             f"would not unite -- generate it again")
            with open(OUT + ".json", "w", encoding="utf-8") as f:
                json.dump(rep, f, indent=1)
            log(rep["reason"])
            return
        shoe0 = bmesh.new()
        shoe0.from_mesh(obs[0].data)
        for o in obs:
            bpy.data.objects.remove(o, do_unlink=True)
        # shells the union left inside (a lining's own skin) are debris too;
        # two large ones are still two shoes' worth of surface
        rest = sorted(_shells(shoe0), key=len)
        if sum(1 for p_ in rest if len(p_) >= WHOLE_PIECE * len(shoe0.faces)) > 1:
            rep["ok"] = False
            rep["reason"] = (f"the generated mesh is not one clean shoe: after uniting, "
                             f"{len(rest)} shells remain, the largest "
                             f"{', '.join(str(len(p_)) for p_ in rest[-3:][::-1])} faces "
                             f"-- generate it again")
            with open(OUT + ".json", "w", encoding="utf-8") as f:
                json.dump(rep, f, indent=1)
            log(rep["reason"])
            return
        rep["shoe_loose_pieces_dropped"] += keep_largest(shoe0)
        bmesh.ops.recalc_face_normals(shoe0, faces=shoe0.faces)
        rep["shoe_repaired"] = _health(shoe0)
        log(f"shoe raw {rep['shoe_raw']} -> repaired {rep['shoe_repaired']}")
        _heel_at_min_x(shoe0)

        throat_x = THROAT * Ll
        rep["throat_mm"] = round(throat_x, 1)

        # The shoe's length is the user's last plus a wall at each end, heel to
        # heel; the last stands on its footbed and is fitted inside -- left/
        # right as photographed and mirrored, the longer last wins.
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
            bmesh.ops.translate(shoe, verts=shoe.verts, vec=Vector((
                -WALL_MM - lo.x, -(lo.y + hi.y) / 2, -SOLE_MM - lo.z)))
            # the last stands on the design's own footbed when it is higher
            # (admin 2026-10-29: a thick midsole sank the foot 35 mm into it)
            lift = footbed_lift(shoe, last, Ll) if a.get("seat", "footbed") == "footbed" else 0.0
            bmesh.ops.translate(shoe, verts=shoe.verts, vec=Vector((0, 0, -lift)))
            heel = heel_offset(shoe, last)
            bmesh.ops.translate(shoe, verts=shoe.verts, vec=Vector((-heel, 0, 0)))
            opening0 = make_opening(shoe, throat_x)
            env = Envelope(shoe)
            s, t, miss, evals = fit_last(env, last)
            vol = tuple(-x for x in s)            # the longer last wins, then wider
            log(f"{'mirrored' if mirror else 'as photographed'}: last x{s[0]:.3f} "
                f"y{s[1]:.3f} z{s[2]:.3f}, shift {t[0]:+.1f} {t[1]:+.1f} mm, "
                f"{miss} points without room, {evals} tries")
            if best is None or (miss, vol) < (best[0], best[1]):
                if best:
                    best[2].free()
                best = (miss, vol, shoe, mirror, opening0, env, s, t, lift, k, heel)
            else:
                shoe.free()
        miss, _v, shoe, rep["mirrored"], opening0, env, s, t, lift, k, heel = best
        shoe0.free()
        rep["shoe_scale"] = round(k, 4)
        rep["footbed_lift_mm"] = round(lift, 1)
        rep["heel_offset_mm"] = heel
        if getattr(footbed_lift, "ignored", None) is not None:
            rep["footbed_ignored_mm"] = footbed_lift.ignored
        names = ("length", "width", "height")
        given = list(rep["last_mm"])
        for v in last.verts:
            v.co = Vector((v.co.x * s[0] + t[0], v.co.y * s[1] + t[1], v.co.z * s[2]))
        last.normal_update()
        llo, lhi = _bbox(last)
        rep["last_fit"] = {
            "scale": {n: round(s[i], 3) for i, n in enumerate(names)},
            "shift_mm": {"along": round(t[0], 1), "across": round(t[1], 1)},
            "last_mm_given": given,
            "last_mm_fitted": [round(lhi[i] - llo[i], 1) for i in range(3)],
            "points_without_room": miss}
        log(f"last fit: {rep['last_fit']}")

        # the shoe's own hole, and the way in through it
        box = ((llo.x - 30, llo.y - 40), (lhi.x + 30, lhi.y + 40))
        z_top = env.floor()
        import numpy as np
        LP = np.array([v.co[:] for v in last.verts])
        cls = env.classify(LP)
        ijk, _in = env.index(LP)
        in_solid = env.solid[ijk[:, 0], ijk[:, 1], ijk[:, 2]]
        in_shoe = env.inside[ijk[:, 0], ijk[:, 1], ijk[:, 2]]
        def opening(p):
            """The envelope's opening, and whatever the way in cuts."""
            return env.classify(np.array([p[:]]))[0] == "opening" or p.z > z_top(p.x, p.y)
        opening.rim, opening.rim_raw = opening0.rim, opening0.rim_raw
        A = assess(shoe, last, opening)
        # a hole of the design is a gap the envelope closes (GAP_MM): inside
        # it, yet no material along the ray. Where the fit left a point without
        # room (FIT_SLACK) it is not a hole: taken for one, a channel was cut
        # through the toe (2026-10-29)
        holes = eyelet_holes([v for v in A["breach"]
                              if in_shoe[v.index] and cls[v.index] != "edge"], opening, throat_x)
        moulded = [h for h in eyelet_recesses(shoe, last)
                   if all((h[0] - g[0]).length > 6.0 for g in holes)]
        rep["eyelets_moulded"] = len(moulded)
        holes += moulded
        rep["eyelet_holes"] = [{"at": [round(c, 1) for c in h[0]], "r_mm": round(h[2], 1)}
                               for h in holes]
        rep["rim_mm"] = {f"x{k_[0] * 5}_{'medial' if k_[1] else 'lateral'}": round(z, 1)
                         for k_, z in sorted(opening.rim.items())
                         if k_[0] * 5 <= throat_x and k_[0] % 4 == 0}

        cav = bpy.data.materials.new("cavity")
        cav.diffuse_color = (0.82, 0.82, 0.80, 1.0)
        shoe_ob = _to_mesh(shoe, "shoe as generated (aligned)", mats)
        shoe_ob.data.materials.append(cav)
        last_ob = _to_mesh(last, "last (fitted)", [cav])
        shoe.free()
        last.free()
        export_align(OUT + ".align.glb", shoe_ob, last_ob)
        # The cutter is the last with its roof raised to the shell (roof),
        # PLUS its way in: every last vertex in the opening raised ENTRY_MM,
        # so the cut also clears the column the foot comes down through.
        roof_ob, through = roof(last_ob, env, rep)
        if any(v.co.z > z_top(v.co.x, v.co.y) for v in last_ob.data.vertices):
            cutter_ob = way_in(roof_ob, z_top, box, rep)
        else:                     # all of the last is under the opening: nothing to raise
            cutter_ob = bpy.data.objects.new("last + way in", roof_ob.data.copy())
            bpy.context.scene.collection.objects.link(cutter_ob)
            rep["way_in"] = "none: the last is wholly under the opening"
        bpy.data.objects.remove(roof_ob, do_unlink=True)
        cutter_ob = hollow(cutter_ob, env, last_ob, rep)
        cutter_ob.data.materials.append(cav)
        if holes:
            # the eyelets go right through, as in the design (admin, 2026-10-29)
            ch = _channels(holes)
            cut3 = _boolean(cutter_ob, ch, rep, "eyelet_solver", op="UNION")
            bpy.data.objects.remove(ch, do_unlink=True)
            cutter_ob.data = cut3
        # ONE CUT, into the design as generated: its texture stays on every
        # face the cut does not touch; the cut faces take the cavity's grey.
        result = _boolean(shoe_ob, cutter_ob, rep, "solver")
        bm = bmesh.new()
        bm.from_mesh(result)
        # the cut frees small bits (lace ends over the opening): keep the shoe
        rep["loose_pieces_dropped"] = keep_largest(bm)
        bm.to_mesh(result)
        rep["result_health"] = _health(bm)
        bm.free()
        # The verdict is measured on the FINISHED shoe: from every last point
        # outside the opening, along its normal, through the material.
        bl = bmesh.new()
        bl.from_mesh(last_ob.data)
        bl.normal_update()
        br = bmesh.new()
        br.from_mesh(result)
        rtree = BVHTree.FromBMesh(br)
        def inside(q):
            ijk_, ok_ = env.index(np.array([q[:]]))
            return bool(ok_[0]) and bool(env.inside[tuple(ijk_[0])])
        op = [cls[v.index] == "opening" or v.co.z > z_top(v.co.x, v.co.y) for v in bl.verts]
        w = [-2.0 if op[v.index] else wall_through(rtree, v.co, v.normal, inside) for v in bl.verts]
        for v in bl.verts:        # a roof point that sees out through the opening (roof)
            if w[v.index] < 0 and v.index in through:
                op[v.index] = True
        F = {"w": w, "op": op,
             "breach": [v for v in bl.verts if w[v.index] < 0 and not op[v.index]],
             "thin": [v for v in bl.verts if 0 <= w[v.index] < WALL_MM and not op[v.index]]}
        # A single ray can slip through the finished mesh along an edge
        # (lone 'breaches' 10 mm above the ground under a 15 mm sole, third
        # design, 2026-10-29): a breach must be seen by four rays started
        # 0.3 mm round it as well.
        def round_it(v):
            n = v.normal
            a_ = n.orthogonal().normalized()
            b_ = n.cross(a_)
            return [wall_through(rtree, v.co + d * 0.3, n, inside) for d in (a_, -a_, b_, -b_)]
        still = []
        for v in F["breach"]:
            ws = round_it(v)
            if max(ws) < 0:
                still.append(v)
            elif max(ws) < WALL_MM:
                F["w"][v.index] = max(ws)
                F["thin"].append(v)
        rep["breach_rays_rechecked"] = len(F["breach"]) - len(still)
        F["breach"] = still
        # A thin point likewise (admin, 2026-11-03): one ray decided it, and a
        # design failed on 6 lone points 0.2-1.6 mm in a 25 mm sole; it stays
        # thin only if the four rays round it find under WALL_MM too.
        thin = []
        for v in F["thin"]:
            ws = round_it(v)
            if max(ws) < WALL_MM:
                thin.append(v)
            else:
                F["w"][v.index] = max(ws)
        rep["thin_rays_rechecked"] = len(F["thin"]) - len(thin)
        F["thin"] = thin
        # JUDGED: the points the last took out of the shoe's material, out of
        # the collar's edge (EDGE_BAND_MM of the opening) and the eyelets. A
        # point in the design's own hollow keeps the design's wall -- or looks
        # out through the opening over it: reported as the design's, not
        # judged (the fit cannot thicken it, admin: the mesh is the size).
        def edge(v):
            return cls[v.index] == "edge"
        def eyelet(v):
            return any((v.co - Vector(c)).length < r + 2.0 for c, _a, r, *_ in holes)
        def kind(v, what):
            if eyelet(v):
                return "eyelet"
            if edge(v):
                return "collar_edge"
            return what if in_solid[v.index] else "design_wall"
        cells, count = {}, {}
        for what in ("breach", "thin"):
            for v in F[what]:
                kd = kind(v, what)
                count[kd] = count.get(kd, 0) + 1
                k_ = (kd, int(v.co.x // 10) * 10, int(v.co.z // 10) * 10,
                      "medial" if v.co.y > 0 else "lateral")
                n_, m_ = cells.get(k_, (0, 99.0))
                cells[k_] = (n_ + 1, min(m_, F["w"][v.index]))
        rep["failing_cells"] = [{"kind": k_[0], "x": k_[1], "z": k_[2], "side": k_[3],
                                 "points": n_, "min_wall_mm": round(m_, 2)}
                                for k_, (n_, m_) in sorted(cells.items(), key=lambda t_: -t_[1][0])
                                if k_[0] in ("breach", "thin", "design_wall")]
        rep["body_breach"] = count.get("breach", 0)
        rep["body_thin"] = count.get("thin", 0)
        rep["design_wall_under_5mm"] = count.get("design_wall", 0)
        rep["collar_edge_failing"] = count.get("collar_edge", 0)
        rep["eyelet_points"] = count.get("eyelet", 0)
        br.free()
        bl.free()
        rep["breach_points"], rep["thin_points"] = len(F["breach"]), len(F["thin"])
        rep["min_wall_mm"] = round(min((w for w, o in zip(F["w"], F["op"]) if not o and w >= 0),
                                       default=0), 2)
        hist = {}
        for w, o in zip(F["w"], F["op"]):
            if not o:
                k_ = "none" if w < 0 else f"{min(int(w), 10)}"
                hist[k_] = hist.get(k_, 0) + 1
        rep["wall_histogram_mm"] = dict(sorted(hist.items()))
        rep["ok"] = (rep["result_health"]["open_edges"] == 0
                     and rep["result_health"]["nonmanifold_edges"] == 0
                     and rep["result_health"]["pieces"] == 1
                     and rep["body_breach"] == 0 and rep["body_thin"] == 0)
        delivery_checks(result, env, last_ob, rep)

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
            "shoe as generated": [shoe_ob]}, show=("RESULT", "last"))
        with open(OUT + ".json", "w", encoding="utf-8") as f:
            json.dump(rep, f, indent=1)
        log(json.dumps({k_: v for k_, v in rep.items() if k_ not in ("seams", "failing_cells")}))

    main(json.loads(sys.argv[sys.argv.index("--") + 1]))

elif __name__ == "__main__":
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "runtime"))
    import paths as P
    a = sys.argv[1:]

    def opt(name, default):
        return a[a.index(name) + 1] if name in a else default

    shoe = a[0]
    last = opt("--last", P.LAST_OBJ)
    size = float(opt("--size", 9))
    collar = opt("--collar", "low")
    seat = opt("--seat", "footbed")
    stem = os.path.splitext(os.path.basename(shoe))[0]
    out = os.path.join(os.path.dirname(os.path.abspath(shoe)),
                       f"{stem}.cavity_US{size:g}_{collar}")
    # the last's length is the user's (resolve_size), as the page asks for it
    import resolve_size as R
    foot = R.foot_for_size(size)
    last_mm = R.resolve(foot, R.medium_width(foot), collar, R.USE_ATHLETIC)["last_length_mm"]
    rep = run(shoe, last, out, size=size, collar=collar, seat=seat, last_mm=last_mm)
    print(json.dumps({k: rep[k] for k in ("ok", "last_fit", "body_breach", "body_thin",
                                          "design_wall_under_5mm", "collar_edge_failing", "min_wall_mm",
                                          "eyelets_moulded", "result_health",
                                          "loose_pieces_dropped", "mirrored", "solver")
                      if k in rep}, indent=1))
