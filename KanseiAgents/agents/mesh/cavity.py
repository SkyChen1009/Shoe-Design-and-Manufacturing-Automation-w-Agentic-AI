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

STEPS (inside Blender) -- the full account, with the admin's decisions and
the expected report, is in skills/design-generation/SKILL.md ("The cavity").
 1. Last: largest piece, holes filled, voxel-remeshed, upright, levelled.
 2. Shoe: UV-seam splits merged, fins and twists removed, loose bits dropped.
 3. Align heel to heel, the last on the design's footbed (at least SOLE_MM
    above the bottom), left/right tried;
    long edges split; the forefoot widened if narrower than the last.
 4. Heel tab pulled back; opening measured once; where the design covers
    the last (a tongue) the way in passes under it and the tongue is lifted
    -- design parts are moved, never cut.
 5. FFD: the shoe bends until the last has WALL_MM of skin outside the
    opening; the collar is stretched over the last's cone.
 6. Eyelets found -- holes in the mesh, and moulded cups in a row -- and
    channelled through; thin sheets thickened; the last
    grown by the wall,
    clipped at the rim, united with the voxel-rebuilt shoe; minus the last,
    its way in and the channels (Manifold; re-voxeled, never patched).
 7. Slits closed, outside snapped back onto the design, collar edge smoothed,
    colours from the texture; walls measured on the finished shoe.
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
# (A fourth, (14, 7, 7) lattice moved the breach to the heel collar and bent
# a flap out of it on the second design, 2026-10-29: not a local fix.)
RIM_MARGIN_MM = 3.0    # last points this close under the shoe's rim count as opening
ENTRY_MM = 400.0       # the opening part of the last is raised this far: the way in
EDGE_BAND_MM = 6.0     # the collar edge: this close under the rim surface, reported apart
OVERLAP_MM = 0.7       # solids that meet on one surface are made to overlap this much
RIM_LIP_MM = 15.0      # under the rim the wall is measured horizontally
GROW_MARGIN_MM = 0.6   # the grown last is voxel-remeshed (1 mm): grow a little more than the wall
BALL = (0.55, 0.80)    # the ball / forefoot band, x last length, where width is checked
FFD_RIDGE = 1e-3       # keeps the lattice from moving more than the constraints need
FFD_SMOOTH = 0.05      # neighbouring control points move alike, this firmly
ANCHOR_WEIGHT = 0.3    # shoe vertices well clear of the last hold their place this firmly
FFD_CLEAR_MM = 6.0     # the FFD moves the skin this far out, past the grown last (5.6 mm), so
                       # the wall stays inside the design's surface; at 2 mm the wall broke
                       # through the upper in flat, ragged plateaus (admin: widen, 2026-10-29)
SNAP_MM = 1.5          # outside voxel vertices this close to the design surface go back onto it
HEEL_PULL_X = 0.10     # the heel is pulled back in full behind this, x last length
HEEL_PULL_FADE_MM = 40.0  # ... fading to nothing this far forward
HOLE_RIM_CLEAR_MM = 12.0  # ... and not within this of the collar's rim (that is the collar edge)
FOOTBED_X = (0.08, 0.30)  # the heel seat, x last length, where the footbed is found
                       # (15 left the tip, 16 mm deep in the last, behind: a 30 mm membrane)
MIN_SHEET_MM = 2.0     # thinner sheets of the design are thickened to this (voxels shred them)
HOLE_MAX_MM = 8.0      # a cluster of skinless last points at most this wide is a design hole
EYELET_DIMPLE_MM = 0.6    # a moulded eyelet: its ring stands this far above its floor all round
EYELET_STEP_MM = (12.0, 30.0)  # eyelets in a row are this far apart
EYELET_HOLE_MM = 2.0   # radius of the hole punched through a moulded eyelet (a 4 mm lace)
SHOE_VOXEL_MM = 0.7    # the shoe is rebuilt as a solid at this voxel size before the cut
GROUND_LOCK_MM = 20.0  # the FFD moves nothing at the ground, fully free this far above it
MAX_STEP_MM = 6.0      # the most one round may ask any vertex to move
COLLAR_SMOOTH_BAND_MM = 3.0   # the collar's top edge band that is relaxed
COLLAR_SMOOTH_ROUNDS = 12     # relaxation rounds there
SLIT_MM = 10.0         # faces looking at the last this far past the wall bound a slit to close
MAX_EDGE_MM = 4.0      # shoe edges longer than this are split before fitting
LINING_DOT = 0.3       # a shoe vertex facing less along the last's normal is lining (-0.2 tried: worse)
COLLAR_RATIO = {"low": 0.240, "mid": 0.330, "high": 0.420}   # = resolve_size

BLENDER = os.environ.get("BLENDER_EXE", r"D:\Blender\blender.exe")


def run(shoe, last, out, size=9.0, collar="low", seat="footbed", blender=BLENDER):
    """Run the cut in Blender; returns the report dict. seat: "footbed" (the
    last stands on the design's footbed) or "sole" (SOLE_MM above the
    shoe's bottom)."""
    args = {"shoe": os.path.abspath(shoe), "last": os.path.abspath(last),
            "out": os.path.abspath(out), "size": size, "collar": collar, "seat": seat}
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

    def walls(shoe_bm, last_bm, reach=80.0, eps=1e-4, direction=None):
        """Per last vertex: the distance, along the last's outward normal, to
        the first shoe face the ray LEAVES through -- the shoe's outer skin,
        i.e. the wall that remains after the cut. Faces the ray enters
        through (a modeled collar lining inside the last) are passed: the cut
        removes them. -1 = no outer skin within `reach`.
        (Measured to the nearest surface instead, the lining of the Meshy
        shoe's own opening read as a breach, 2026-10-28.)"""
        shoe_bm.normal_update()
        tree = BVHTree.FromBMesh(shoe_bm)
        return [wall_ray(tree, v.co, direction(v) if direction else v.normal, reach, eps)
                for v in last_bm.verts]

    def wall_ray(tree, p, n, reach=80.0, eps=1e-4):
        """walls() for one point and direction; -1 = no outer skin."""
        back = 0.05    # start just inside the last: on a cut shoe the cavity
                       # wall lies exactly on the last and a ray from the
                       # surface may or may not see it (2026-10-28)
        o, t = p - n * back, 0.0
        while t < reach:
            loc, fn, _i, d = tree.ray_cast(o, n, reach - t)
            if loc is None:
                break
            t += d
            if fn.dot(n) > 0:
                return max(0.0, t - back)
            o = loc + n * eps
        return -1.0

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

    def assess(shoe_bm, last_bm, opening, direction=None, wall=WALL_MM):
        """Every last vertex outside the shoe's own collar opening must have
        WALL_MM of outer skin over it. Returns the walls, the failing
        vertices (breach = no skin, thin = under WALL_MM) and the deficit."""
        w = walls(shoe_bm, last_bm, direction=direction)
        vs = last_bm.verts
        op = [opening(v.co) for v in vs]
        breach = [v for v in vs if w[v.index] < 0 and not op[v.index]]
        thin = [v for v in vs if 0 <= w[v.index] < wall and not op[v.index]]
        deficit = len(breach) * (wall + 1) + sum(wall - w[v.index] for v in thin)
        return {"w": w, "breach": breach, "thin": thin, "deficit": deficit,
                "opening": opening, "in_opening": sum(op), "op": op}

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

    def rim_surface(bm_last, opening, throat_x, rim=None):
        """z_top(x, y): the height the shoe's collar reaches over each point --
        the rim of its side walls, interpolated along the length and blended
        across the centre line; ahead of the shoe's own opening (faded over
        10 mm) there is no limit. Below it the last is enclosed; above it
        is the way in. Returns z_top."""
        import numpy as np
        rim = opening.rim if rim is None else rim
        # past the measured stations, the nearest one's rim: the default of
        # -1e9 made everything behind the heel 'above the rim' -- the wall
        # was clipped off there and a wider trim cut most of the shoe away
        # (2026-10-29)
        span = {m: sorted(k for (k, mm) in rim if mm == m and rim[(k, mm)] > -1e8)
                for m in (False, True)}
        def at(i, med):
            ks = span[med]
            if not ks:
                return -1e9
            return rim[(min(max(i, ks[0]), ks[-1]), med)] if (min(max(i, ks[0]), ks[-1]), med) in rim \
                else rim[(min(ks, key=lambda k: abs(k - i)), med)]
        def side_rim(x, med):
            k = x / 5.0 - 0.5
            i = int(np.floor(k))
            t = min(1.0, max(0.0, k - i))
            a, b = at(i, med), at(i + 1, med)
            return a + (b - a) * t
        def ss(t):
            t = min(1.0, max(0.0, t))
            return t * t * (3 - 2 * t)
        xs = sorted(v.co.x for v in bm_last.verts if opening(v.co))
        front = min(throat_x, xs[int(0.97 * (len(xs) - 1))]) if xs else -1e9
        half = max(abs(v.co.y) for v in bm_last.verts)
        def z_top(x, y):
            t = ss(0.5 + y / (0.4 * half))                   # 0 lateral .. 1 medial
            r = (1 - t) * side_rim(x, False) + t * side_rim(x, True) - RIM_MARGIN_MM
            f = ss((front - x) / 10.0)                        # 1 in the opening, 0 ahead
            return r * f + 1e4 * (1 - f) if f > 0 else 1e4
        return z_top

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
        """Make room with FFD: until every last vertex outside the shoe's own
        collar opening has FFD_CLEAR_MM of outer skin over it -- a collar
        narrower than the last's cone is stretched over it. The full WALL_MM
        is the grown last's job (see main): asked for 5 mm, the lattice
        pushed the whole heel 13 mm back to thicken the collar (2026-10-29).
        The ground is locked (GROUND_LOCK_MM).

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
            return assess(shoe_bm, last_bm, opening, wall=FFD_CLEAR_MM)

        # THE GROUND IS LOCKED: the lattice's displacement fades to nothing
        # over GROUND_LOCK_MM above the sole, so the outsole keeps the
        # design's shape. Unlocked, lifting the tongue lifted the forefoot
        # sole 10-20 mm and the admin saw the sole cave in (2026-10-29).
        def ground_fade(P):
            # height above the LOCAL sole bottom (per 5 mm station): measured
            # from the shoe's lowest point, the toe-spring sole was only half
            # locked and rose 5 mm (2026-10-29)
            k = np.floor(P[:, 0] / 5.0).astype(int)
            low = {}
            for kk, z in zip(k, P[:, 2]):
                low[kk] = min(low.get(kk, z), z)
            base_z = np.array([min(low.get(kk + d, 1e9) for d in (-1, 0, 1)) for kk in k])
            t = np.clip((P[:, 2] - base_z) / GROUND_LOCK_MM, 0.0, 1.0)
            return t * t * (3 - 2 * t)

        A = place(X0)
        log(f"start: {len(A['breach'])} breached, {len(A['thin'])} thin; "
            f"deficit {A['deficit']:.0f}")
        X, rnd, kept, ffd = X0.copy(), 0, 0, None
        for degree in FFD_DEGREES:
            ffd = FFD(X, degree)
            base = X.copy()
            fade = ground_fade(base)[:, None]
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
                    if v.normal.dot(n) >= LINING_DOT and not opening(q) and s < FFD_CLEAR_MM + 0.5:
                        rows.append(v.index)
                        targets.append(q + n * (FFD_CLEAR_MM + 0.5) - v.co)
                        wts.append(1.0)
                    elif s > FFD_CLEAR_MM + 6 and rng.random() < 0.25:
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
                    targets.append(lv.co + lv.normal * (FFD_CLEAR_MM + 0.5) - vv.co)
                    wts.append(1.0)
                T = np.array([t[:] for t in targets])
                ln = np.linalg.norm(T, axis=1, keepdims=True)
                T = T * np.minimum(1.0, MAX_STEP_MM / np.maximum(ln, 1e-9))
                Wm = ffd.weights(base[rows]) * fade[rows] * np.array(wts)[:, None]
                G = Wm.T @ Wm
                scale = np.trace(G) / G.shape[0]
                step = np.linalg.solve(G + scale * (FFD_RIDGE * np.eye(G.shape[0])
                                                    + FFD_SMOOTH * ffd.laplacian()),
                                       Wm.T @ (T * np.array(wts)[:, None]))
                better = None
                for alpha in (1.0, 0.5, 0.25):
                    dP = ffd.dP + alpha * step
                    Xt = base + fade * ffd.displacement(base, dP)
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

    def _voxel_solid(ob_src, mm, name):
        """A voxel-remeshed copy of the object: closed, manifold and free of
        self-intersection by construction."""
        ob = bpy.data.objects.new(name, ob_src.data.copy())
        bpy.context.scene.collection.objects.link(ob)
        rm = ob.modifiers.new("remesh", "REMESH")
        rm.mode = "VOXEL"
        rm.voxel_size = mm
        dg = bpy.context.evaluated_depsgraph_get()
        me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg))
        ob.modifiers.remove(rm)
        # voxels touching only along an edge or a corner make non-manifold
        # spots, and thin fragments become loose specks: clean both
        bm = bmesh.new()
        bm.from_mesh(me)
        repair_shoe(bm)
        unpinch(bm)
        keep_largest(bm)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        log(f"{name}: {_health(bm)}")
        bm.to_mesh(me)
        bm.free()
        ob.data = me
        return ob

    def smooth_collar(me, last_ob, z_top, collar_top):
        """Round off the collar's top edge: where the wall's smooth top meets
        the design's cut collar, the edge was a row of ragged teeth (admin:
        mend them, 2026-10-29). Vertices within COLLAR_SMOOTH_BAND_MM under
        the rim surface -- or under the collar's own top where it dips below
        the rim (teeth were left along the dip, third design) -- not the
        cavity, not under a tongue, are relaxed in place. Returns how many."""
        lt = BVHTree.FromObject(last_ob, bpy.context.evaluated_depsgraph_get())
        bm = bmesh.new()
        bm.from_mesh(me)
        def top(v):
            zt = z_top(v.co.x, v.co.y)
            own = collar_top.get((int(v.co.x // 5), v.co.y > 0), 1e9)
            return min(zt, own) if zt < 1e3 else zt
        band = [v for v in bm.verts
                if v.co.z > top(v) - COLLAR_SMOOTH_BAND_MM
                and lt.find_nearest(v.co)[3] > 0.6]
        for _ in range(COLLAR_SMOOTH_ROUNDS):
            bmesh.ops.smooth_vert(bm, verts=band, factor=0.5,
                                  use_axis_x=True, use_axis_y=True, use_axis_z=True)
        bm.to_mesh(me)
        bm.free()
        return len(band)

    def close_slits(me, last_ob, rep):
        """Weld the design's lining onto the wall. Faces that look AT the last
        from just beyond the grown last (5.6 .. 5.6 + SLIT_MM) are the near
        side of a slit between the two (the design was pushed out with its
        lining; the admin saw the slit at the collar, 2026-10-29). They are
        moved 0.8 mm into the wall and the shoe is voxel-rebuilt, which fuses
        the two. Faces looking outward -- eyelets, waves, panel lines -- never
        move. (Pulling the lining in with the lattice fought the skin and
        closed under a quarter of the gap.)"""
        meet = WALL_MM + GROW_MARGIN_MM
        lt = BVHTree.FromObject(last_ob, bpy.context.evaluated_depsgraph_get())
        bm = bmesh.new()
        bm.from_mesh(me)
        bm.normal_update()
        moved = 0
        for v in bm.verts:
            q, n, _i, d = lt.find_nearest(v.co)
            if q is not None and meet - 0.3 < d < meet + SLIT_MM and v.normal.dot(n) < -0.5:
                v.co = q + n * (meet - 0.8)
                moved += 1
        bm.to_mesh(me)
        bm.free()
        rep["slit_vertices_closed"] = moved
        tmp = bpy.data.objects.new("slits closed", me)
        bpy.context.scene.collection.objects.link(tmp)
        solid = _voxel_solid(tmp, SHOE_VOXEL_MM, "finished shoe (slits closed)")
        bpy.data.objects.remove(tmp, do_unlink=True)
        me2 = solid.data
        bpy.data.objects.remove(solid, do_unlink=True)
        return me2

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
        return max(0.0, gaps[len(gaps) // 2])

    def heel_pullback(shoe_bm, last_bm, L):
        """Pull the heel back where the last's back stands behind it: at each
        height, the design's rearmost point must be FFD_CLEAR_MM behind the
        last's. The pull is a shear of the heel only -- full behind
        HEEL_PULL_X x L, fading to nothing HEEL_PULL_FADE_MM further forward,
        smoothed over height and locked at the ground -- so a pull tab that
        leans over the last is moved back without pushing the rest of the
        heel (the lattice had moved the whole heel 13 mm, 2026-10-29).
        Returns the largest pull in mm."""
        import numpy as np
        lv = np.array([v.co[:] for v in last_bm.verts])
        sv = np.array([v.co[:] for v in shoe_bm.verts])
        z0, z1 = sv[:, 2].min(), sv[:, 2].max()
        nb = int((z1 - z0) / 5) + 1
        need = np.zeros(nb)
        for k in range(nb):
            za, zb = z0 + 5 * k, z0 + 5 * (k + 1)
            l = lv[(lv[:, 2] >= za) & (lv[:, 2] < zb)]
            sh = sv[(sv[:, 2] >= za) & (sv[:, 2] < zb) & (sv[:, 0] < 0.3 * L)]
            if len(l) and len(sh):
                need[k] = max(0.0, sh[:, 0].min() - (l[:, 0].min() - FFD_CLEAR_MM))
        for _ in range(2):                                   # smooth over height
            need = np.maximum(need, np.convolve(need, [0.25, 0.5, 0.25], mode="same"))
        xh = HEEL_PULL_X * L
        centres = z0 + 5 * np.arange(nb) + 2.5
        for v in shoe_bm.verts:
            pull = float(np.interp(v.co.z, centres, need))  # continuous: per-band
            t = min(1.0, max(0.0, (v.co.z - z0) / GROUND_LOCK_MM))  # steps striped the heel
            w = 1.0 if v.co.x <= xh else max(0.0, 1 - (v.co.x - xh) / HEEL_PULL_FADE_MM)
            v.co.x -= pull * t * t * (3 - 2 * t) * w
        return round(float(need.max()), 1)

    def local_rim(bm):
        """The collar's own top per 5 mm station and side: the highest point
        of the side walls (not the centre strip), undilated."""
        half, top = {}, {}
        for v in bm.verts:
            k = int(v.co.x // 5)
            half[k] = max(half.get(k, 0.0), abs(v.co.y))
        for v in bm.verts:
            k = int(v.co.x // 5)
            if abs(v.co.y) > 0.3 * half[k]:
                s = (k, v.co.y > 0)
                top[s] = max(top.get(s, -1e9), v.co.z)
        return top

    def covered_top(z_rim, last_bm, covered, box, step=2.0):
        """The way in, column by column: where the design covers the last's
        top -- a tongue over the instep, a collar curling in -- the foot
        slides in UNDER it, so the column is not cut (z_top 1e4) and the
        lattice lifts the design off the last instead. Elsewhere the rim.
        (The way in was cut straight down through the tongue, and moving the
        tongue forward out of it pushed it 30 mm onto the vamp; admin: lift
        it along the instep, 2026-10-29.) One cell in from the design's edge,
        so the way in reaches just under it."""
        lt = BVHTree.FromBMesh(last_bm)
        down, up = Vector((0, 0, -1)), Vector((0, 0, 1))
        lo, hi = box
        cov = set()
        for i in range(int((hi[0] - lo[0]) / step) + 1):
            for j in range(int((hi[1] - lo[1]) / step) + 1):
                x, y = lo[0] + i * step, lo[1] + j * step
                hit = lt.ray_cast(Vector((x, y, 1000.0)), down)
                if hit[0] is not None and covered(hit[0] + up * 0.2):
                    cov.add((i, j))
        cov = {c for c in cov
               if all((c[0] + a, c[1] + b) in cov for a in (-1, 0, 1) for b in (-1, 0, 1))}
        def z_top(x, y):
            k = (int(round((x - lo[0]) / step)), int(round((y - lo[1]) / step)))
            return 1e4 if k in cov else z_rim(x, y)
        z_top.covered_cells = len(cov)
        return z_top

    def thicken_sheets(bm):
        """Sheets of the design thinner than MIN_SHEET_MM -- the top edges of
        eyelet panels and tongue, a thin collar -- are thickened to it, half
        on each side, before the 0.7 mm voxel rebuild shreds them into the
        ragged edges the admin saw (2026-10-29). Returns vertices moved."""
        bm.normal_update()
        tree = BVHTree.FromBMesh(bm)
        moves = []
        for v in bm.verts:
            n = v.normal
            if n.length < 0.5:
                continue
            hit = tree.ray_cast(v.co - n * 1e-3, -n, MIN_SHEET_MM)
            if hit[0] is not None and hit[1].dot(n) < -0.5:
                moves.append((v, n * ((MIN_SHEET_MM - (hit[0] - v.co).length) / 2)))
        for v, d in moves:
            v.co += d
        return len(moves)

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

    def design_top(ob, cell=2.0):
        """z of the design's highest point over each 2 mm column (the 3 x 3
        neighbourhood), -1e9 where there is none."""
        top = {}
        for v in ob.data.vertices:
            k = (int(v.co.x // cell), int(v.co.y // cell))
            top[k] = max(top.get(k, -1e9), v.co.z)
        def f(x, y):
            i, j = int(x // cell), int(y // cell)
            return max(top.get((i + a, j + b), -1e9) for a in (-1, 0, 1) for b in (-1, 0, 1))
        return f

    def snap_to_skin(me, src_ob, last_ob, reach=SNAP_MM):
        """Move every outside vertex of the finished (voxel) shoe onto the
        textured design surface it stands for: along its normal, either way,
        to the nearest design face facing the same way, within `reach`. The
        cavity (vertices on the last) and the added wall (no design surface
        that close) stay put. Returns how many moved."""
        sb = bmesh.new()
        sb.from_mesh(src_ob.data)
        stree = BVHTree.FromBMesh(sb)
        ltree = BVHTree.FromObject(last_ob, bpy.context.evaluated_depsgraph_get())
        bm = bmesh.new()
        bm.from_mesh(me)
        bm.normal_update()
        moved = 0
        for v in bm.verts:
            p, n = v.co.copy(), v.normal
            hl = ltree.find_nearest(p)
            if hl[0] is not None and hl[3] < WALL_MM - 0.5:
                continue                                  # cavity and the wall next to it
            best = None
            for sgn in (1.0, -1.0):
                hit = stree.ray_cast(p, n * sgn, reach)
                if hit[0] is not None and hit[1].dot(n) > 0.5 and                         (best is None or hit[3] < best[3]):
                    best = hit
            if best is not None:
                hb = ltree.find_nearest(best[0])
                if hb[0] is not None and hb[3] < WALL_MM:
                    continue                              # would thin the wall
                v.co = best[0]
                moved += 1
        bm.to_mesh(me)
        bm.free()
        sb.free()
        return moved

    def paint_from(me, src_ob, last_ob, reach=12.0):
        """Colour the finished shoe from the textured one: every vertex takes
        the texture colour at the nearest point of the (stretched) textured
        shoe; the cavity -- vertices on the last -- is a plain light grey.
        Per vertex, not by UV transfer: the voxel shoe's faces straddle the
        texture's UV seams. A wall the grown last added where the design was
        thin takes the colour of the skin next to it. Returns a summary."""
        import numpy as np
        img = next((n.image for m in src_ob.data.materials if m and m.use_nodes
                    for n in m.node_tree.nodes if n.type == "TEX_IMAGE" and n.image), None)
        sb = bmesh.new()
        sb.from_mesh(src_ob.data)
        bmesh.ops.triangulate(sb, faces=sb.faces)
        sb.faces.ensure_lookup_table()
        uvl = sb.loops.layers.uv.active
        stree = BVHTree.FromBMesh(sb)
        ltree = BVHTree.FromObject(last_ob, bpy.context.evaluated_depsgraph_get())
        px = None
        if img is not None:
            w, h = img.size
            px = np.empty(w * h * 4, dtype=np.float32)
            img.pixels.foreach_get(px)
            px = px.reshape(h, w, 4)
        grey = (0.82, 0.82, 0.80, 1.0)
        cols = np.empty((len(me.vertices), 4), dtype=np.float32)
        on_last = sampled = 0
        for v in me.vertices:
            p = v.co
            hl = ltree.find_nearest(p)
            if hl[0] is not None and hl[3] < 0.6:
                cols[v.index] = grey
                on_last += 1
                continue
            # the skin this vertex shows: along its normal, either way, the
            # nearest source face facing the SAME way -- the nearest face of
            # any kind was sometimes the dark lining inside, and a wall the
            # grown last added showed as a dark patch (2026-10-29)
            hs = None
            for sgn in (1.0, -1.0):
                hit = stree.ray_cast(p, v.normal * sgn, reach)
                if hit[0] is not None and hit[1].dot(v.normal) > 0.3 and \
                        (hs is None or (hit[0] - p).length < (hs[0] - p).length):
                    hs = (hit[0], hit[1], hit[2], (hit[0] - p).length)
            if hs is None:
                hs = stree.find_nearest(p)
            if px is None or hs[0] is None or hs[3] > reach:
                cols[v.index] = grey
                continue
            f = sb.faces[hs[2]]
            a, b, c = (lp.vert.co for lp in f.loops)
            ua, ub, uc = (Vector((lp[uvl].uv.x, lp[uvl].uv.y, 0.0)) for lp in f.loops)
            uv = geometry.barycentric_transform(hs[0], a, b, c, ua, ub, uc)
            x = min(w - 1, max(0, int((uv.x % 1.0) * w)))
            y = min(h - 1, max(0, int((uv.y % 1.0) * h)))
            cols[v.index] = px[y, x]
            sampled += 1
        sb.free()
        attr = me.color_attributes.new("Col", "FLOAT_COLOR", "POINT")
        attr.data.foreach_set("color", cols.ravel())
        mat = bpy.data.materials.new("printed colours")
        mat.use_nodes = True
        nt = mat.node_tree
        bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
        ca = nt.nodes.new("ShaderNodeVertexColor")
        ca.layer_name = "Col"
        nt.links.new(ca.outputs["Color"], bsdf.inputs["Base Color"])
        me.materials.clear()
        me.materials.append(mat)
        for poly in me.polygons:
            poly.material_index = 0
        return {"vertices": len(me.vertices), "from_texture": sampled,
                "cavity_grey": on_last, "texture": img.name if img else None}

    def _grown(bm_src, mm, name, mats):
        """A closed copy of the mesh grown `mm` along its normals, voxel-
        remeshed so the offset cannot fold through itself."""
        bm = bm_src.copy()
        bm.normal_update()
        for v in bm.verts:
            v.co += v.normal * mm
        ob = _to_mesh(bm, name, mats)
        bm.free()
        rm = ob.modifiers.new("remesh", "REMESH")
        rm.mode = "VOXEL"
        rm.voxel_size = LAST_VOXEL_MM
        dg = bpy.context.evaluated_depsgraph_get()
        me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg))
        ob.modifiers.remove(rm)
        ob.data = me
        for m in mats:
            if m.name not in [x.name for x in me.materials]:
                me.materials.append(m)
        return ob

    def _boolean(ob, cutter, rep, key, op="DIFFERENCE", revoxel=False):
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
            # a handful of spots where the operands touched exactly (Blender
            # welds them on the way back) are repaired; more is a failed cut
            # On the final cut, never patch faces (a patch once sealed part of
            # the heel cavity, 2026-10-29): rebuild the result as voxels --
            # closed by construction, the cavity kept to half a voxel.
            if revoxel and solver == "MANIFOLD" and h["open_edges"] == 0                     and 0 < h["nonmanifold_edges"] < 500:
                bm.free()
                tmp = bpy.data.objects.new("cut (to rebuild)", me)
                bpy.context.scene.collection.objects.link(tmp)
                solid = _voxel_solid(tmp, SHOE_VOXEL_MM, "finished shoe (voxel)")
                bpy.data.objects.remove(tmp, do_unlink=True)
                me = solid.data
                bpy.data.objects.remove(solid, do_unlink=True)
                bm = bmesh.new()
                bm.from_mesh(me)
                h = _health(bm)
                rep[key + "_revoxelled"] = True
                log(f"{solver}: cut rebuilt as voxels -> {h}")
            # (never patch a cut: there a patch sealed part of the cavity)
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
        for name in ("last", "last + way in (cutter)", "wall (last grown, under the rim)"):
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
               "collar": a["collar"], "seat": a.get("seat", "footbed"),
               "wall_mm": WALL_MM, "sole_mm": SOLE_MM}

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
        log(f"shoe before split: {_health(shoe0)}")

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
            # the last stands on the design's own footbed when it is higher
            # (admin 2026-10-29: a thick midsole sank the foot 35 mm into it)
            lift = footbed_lift(shoe, last, Ll) if a.get("seat", "footbed") == "footbed" else 0.0
            bmesh.ops.translate(shoe, verts=shoe.verts, vec=Vector((0, 0, -lift)))
            deficit = assess(shoe, last, make_opening(shoe, throat_x))["deficit"]
            log(f"{'right/left mirrored' if mirror else 'as photographed'}: "
                f"deficit {deficit:.0f}")
            if best is None or deficit < best[0]:
                if best:
                    best[1].free()
                best = (deficit, shoe, mirror)
                rep["footbed_lift_mm"] = round(lift, 1)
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
        # splitting can leave a few edges shared by 3+ faces (242 on the second
        # Meshy shoe, 2026-10-28) and Manifold then refuses the cut: repair again
        bmesh.ops.remove_doubles(shoe, verts=shoe.verts, dist=1e-5)
        rep["split_fin_faces_removed"] = repair_shoe(shoe)
        rep["pinched_verts_split"] = unpinch(shoe)
        rep["split_pieces_dropped"] = keep_largest(shoe)
        bmesh.ops.recalc_face_normals(shoe, faces=shoe.faces)
        rep["shoe_after_split"] = _health(shoe)
        log(f"shoe after split: {rep['shoe_after_split']}")
        # Width first: across the ball, above the sole, the shoe must be at
        # least the last's width plus two walls and a margin. A design that
        # tapers there (the second Meshy shoe) left the FFD stuck at ~0 mm on
        # both forefoot sides; one uniform widening is cleaner than bulging.
        def width(bm, z0, z1):
            ys = [abs(v.co.y) for v in bm.verts
                  if BALL[0] * Ll <= v.co.x <= BALL[1] * Ll and z0 <= v.co.z <= z1]
            return 2 * max(ys) if ys else 0.0
        need = width(last, 10, 45) + 2 * (WALL_MM + 2.0)
        have = width(shoe, 10, 45)
        rep["ball_width_mm"] = {"last": round(width(last, 10, 45), 1),
                                "shoe": round(have, 1), "needed": round(need, 1)}
        if have and need > have:
            bmesh.ops.scale(shoe, vec=(1, need / have, 1), verts=shoe.verts)
            rep["ball_width_mm"]["widened_by"] = round(need / have, 3)
        rep["heel_pulled_back_mm"] = heel_pullback(shoe, last, Ll)
        # the shoe's own hole, measured once and kept
        box = ((llo.x - 30, llo.y - 40), (lhi.x + 30, lhi.y + 40))
        opening0 = make_opening(shoe, throat_x)
        z_top = covered_top(rim_surface(last, opening0, throat_x), last, opening0.covered, box)
        z_raw = rim_surface(last, opening0, throat_x, rim=opening0.rim_raw)
        rep["way_in_columns_under_the_design"] = z_top.covered_cells
        def opening(p):
            """...and whatever the way in cuts is opening too."""
            return opening0(p) or p.z > z_top(p.x, p.y)
        opening.rim, opening.rim_raw = opening0.rim, opening0.rim_raw
        aligned = shoe.copy()
        lo0, hi0 = _bbox(shoe)
        rounds, A, ffd = ffd_fit(shoe, last, opening)
        holes = eyelet_holes(A["breach"], opening, throat_x)
        collar_top = local_rim(shoe)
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
        rep["shoe_after_ffd"] = _health(shoe)
        log(f"shoe after FFD: {rep['shoe_after_ffd']}")
        rep["ffd_rounds"], rep["ffd_lattice"] = rounds, list(ffd.deg)
        rep["shoe_mm_before"] = [round(hi0[i] - lo0[i], 1) for i in range(3)]
        rep["shoe_mm_after"] = [round(hi1[i] - lo1[i], 1) for i in range(3)]

        rep["sheets_thickened"] = thicken_sheets(shoe)
        # moulded eyelets on the thickened skin: before, a thin cup floor
        # scored under EYELET_DIMPLE_MM and broke the lateral row
        moulded = [h for h in eyelet_recesses(shoe, last)
                   if all((h[0] - g[0]).length > 6.0 for g in holes)]
        rep["eyelets_moulded"] = len(moulded)
        holes += moulded
        rep["eyelet_holes"] = [{"at": [round(c, 1) for c in h[0]], "r_mm": round(h[2], 1)}
                               for h in holes]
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
        cutter_ob = way_in(last_ob, z_top, box, rep)
        cutter_ob.data.materials.append(cav)
        if holes:
            # the eyelets go right through, as in the design (admin: they were
            # sealed by the wall behind them, 2026-10-29)
            ch = _channels(holes)
            cut3 = _boolean(cutter_ob, ch, rep, "eyelet_solver", op="UNION")
            bpy.data.objects.remove(ch, do_unlink=True)
            cutter_ob.data = cut3
        # The WALL GUARANTEE: the last grown by WALL_MM, minus the way in, is
        # united with the shoe before the cut, so every enclosed point of the
        # last has WALL_MM of material round it whatever the design does
        # there. The FFD keeps this from showing; where it still shows -- a
        # deep decorative groove (the second shoe's wavy midsole) -- it fills
        # the groove floor without texture, and the report says how much.
        shell_ob = _grown(last, WALL_MM + GROW_MARGIN_MM, "last grown by the wall", [cav])
        shoe_ob.data.materials.append(cav)
        shoe.free()
        aligned.free()
        last.free()
        # only UNDER the rim: grown all the way up, the wall stood round the
        # last's cone as a 5 cm untextured sock above the collar (2026-10-28)
        # up to the RIM itself (the way in starts below it): the collar's top
        # is this smooth, solid wall -- it fills the jagged edge the cut left
        # in the design's thin collar (admin, 2026-10-29)
        dtop = design_top(shoe_ob)
        def wall_top(x, y):
            """The wall rises to the shoe's own collar (uncapped) and backs its
            thin flaps there -- admin: thicken them, don't cut them (10-29) --
            but never past the design's own top: above a low tongue it showed
            as a flat pale patch (10-29)."""
            top = dtop(x, y)
            hi = min(z_raw(x, y) + RIM_MARGIN_MM, top - 1.0)
            z = (max(z_top(x, y) + RIM_MARGIN_MM, hi) if hi > -1e8
                 else z_top(x, y) + RIM_MARGIN_MM)
            # ...anywhere: ahead of the opening z_top is unbounded, and where
            # the last's ankle stood above a tongue there the wall rose round
            # it as a 30 mm untextured fin (second design, 2026-10-29)
            return min(500.0, z if top < -1e8 else min(z, top - 1.0))
        under = _slab(lambda x, y: -200.0, wall_top,
                      box[0], box[1], "under the rim")
        # Solid, NOT hollowed here: hollowed first, its inner face lay exactly
        # on the last and the final cut left zero-thickness films there that
        # read as 0 mm walls on 24,000 points (2026-10-28). One cut, at the end.
        ring = _boolean(shell_ob, under, rep, "shell_clip_solver", op="INTERSECT")
        bpy.data.objects.remove(under, do_unlink=True)
        ring_ob = bpy.data.objects.new("wall ring", ring)
        bpy.context.scene.collection.objects.link(ring_ob)
        # SOLID FIRST: the stretched Meshy shoe -- thin skin and lining, folded
        # by the lattice -- crosses itself, and Manifold then got inside and
        # outside wrong: ~1,300 sampled points of the last stayed in material
        # after the cut (2026-10-28). Voxel-remeshed it is one clean solid;
        # its colours come back from the textured shoe afterwards.
        solid_ob = _voxel_solid(shoe_ob, SHOE_VOXEL_MM, "shoe solid (voxel)")
        rep["shoe_solid"] = {"faces": len(solid_ob.data.polygons), "voxel_mm": SHOE_VOXEL_MM}
        joined = _boolean(solid_ob, ring_ob, rep, "union_solver", op="UNION")
        joined_ob = bpy.data.objects.new("shoe + wall", joined)
        bpy.context.scene.collection.objects.link(joined_ob)

        # the cavity: the last and its way in. No collar trim -- the collar is
        # the shoe's own, stretched over the last (a flat trim cut it off)
        result = _boolean(joined_ob, cutter_ob, rep, "solver", revoxel=True)
        bpy.data.objects.remove(joined_ob, do_unlink=True)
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
        # The outside goes back onto the design's surface: the voxels rounded
        # its waves and reliefs away (admin: keep the original mesh's
        # features, 2026-10-29)
        result = close_slits(result, last_ob, rep)
        rep["snapped_to_design"] = snap_to_skin(result, shoe_ob, last_ob)
        rep["collar_smoothed"] = smooth_collar(result, last_ob, z_top, collar_top)
        bm = bmesh.new()
        bm.from_mesh(result)
        rep["result_health"] = _health(bm)
        bm.free()
        # The verdict is measured on the FINISHED shoe: from every last point
        # outside the opening, along its normal, to the outer surface.
        bl = bmesh.new()
        bl.from_mesh(last_ob.data)
        bl.normal_update()
        br = bmesh.new()
        br.from_mesh(result)
        # Just under the rim the last's shoulder faces up, and a ray along its
        # normal leaves through the TOP of the collar edge at once (24,000
        # points read 0 mm, 2026-10-28). The wall there is the collar's side:
        # measure horizontally within RIM_LIP_MM of the rim.
        def direction(v):
            n = v.normal
            if v.co.z > z_top(v.co.x, v.co.y) - RIM_LIP_MM:
                h = Vector((n.x, n.y, 0.0))
                if h.length > 0.2:
                    return h.normalized()
            return n
        F = assess(br, bl, opening, direction)
        # A single ray can slip through the finished mesh along an edge
        # (lone 'breaches' 10 mm above the ground under a 15 mm sole, third
        # design, 2026-10-29): a breach must be seen by four rays started
        # 0.3 mm round it as well.
        rtree = BVHTree.FromBMesh(br)
        still = []
        for v in F["breach"]:
            n = direction(v)
            a = n.orthogonal().normalized()
            b = n.cross(a)
            ws = [wall_ray(rtree, v.co + d * 0.3, n) for d in (a, -a, b, -b)]
            if max(ws) < 0:
                still.append(v)
            elif max(ws) < WALL_MM:
                F["w"][v.index] = max(ws)
                F["thin"].append(v)
        rep["breach_rays_rechecked"] = len(F["breach"]) - len(still)
        F["breach"] = still
        rep["after_ffd"] = {"breach": rep["breach_points"], "thin": rep["thin_points"]}
        cells = {}
        for kind in ("breach", "thin"):
            for v in F[kind]:
                k = (kind, int(v.co.x // 10) * 10, int(v.co.z // 10) * 10,
                     "medial" if v.co.y > 0 else "lateral")
                n_, m_ = cells.get(k, (0, 99.0))
                cells[k] = (n_ + 1, min(m_, F["w"][v.index]))
        rep["failing_cells"] = [{"kind": k[0], "x": k[1], "z": k[2], "side": k[3],
                                 "points": n_, "min_wall_mm": round(m_, 2)}
                                for k, (n_, m_) in sorted(cells.items(), key=lambda t: -t[1][0])]
        rep["rim_z_top_mm"] = {f"x{x}": round(z_top(x, 0.0), 1) for x in range(0, 200, 20)}
        # The collar EDGE (within EDGE_BAND_MM under the rim surface, or above
        # it) is where the opening is cut: reported apart from the body, and
        # the verdict is the body's.
        def edge(v):
            """Under the rim surface -- or under the collar's OWN top at this
            station: the rim takes the highest collar within 10 mm, so where
            the collar dips the points above the dip read as breaches
            (third design, 2026-10-29). Not under a tongue (z_top 1e4)."""
            # the lowest rim within EDGE_BAND_MM across: the band runs round
            # the back edge of a tongue too, where the way in meets the
            # covered columns (25 points at 4.5 mm there, 2026-10-29)
            zt = min(z_top(v.co.x + dx, v.co.y + dy)
                     for dx in (-EDGE_BAND_MM, 0.0, EDGE_BAND_MM)
                     for dy in (-EDGE_BAND_MM, 0.0, EDGE_BAND_MM))
            if v.co.z > zt - EDGE_BAND_MM:
                return True
            own = collar_top.get((int(v.co.x // 5), v.co.y > 0))
            return zt < 1e3 and own is not None and v.co.z > own - EDGE_BAND_MM
        def eyelet(v):
            return any((v.co - Vector(c)).length < r + 2.0 for c, _a, r, *_ in holes)
        rep["eyelet_points"] = sum(1 for v in F["breach"] + F["thin"] if eyelet(v))
        F["breach"] = [v for v in F["breach"] if not eyelet(v)]
        F["thin"] = [v for v in F["thin"] if not eyelet(v)]
        rep["collar_edge_failing"] = sum(1 for v in F["breach"] + F["thin"] if edge(v))
        rep["body_breach"] = sum(1 for v in F["breach"] if not edge(v))
        rep["body_thin"] = sum(1 for v in F["thin"] if not edge(v))
        br.free()
        bl.free()
        rep["breach_points"], rep["thin_points"] = len(F["breach"]), len(F["thin"])
        rep["min_wall_mm"] = round(min((w for w, o in zip(F["w"], F["op"]) if not o),
                                       default=0), 2)
        hist = {}
        for w, o in zip(F["w"], F["op"]):
            if not o:
                k = "none" if w < 0 else f"{min(int(w), 10)}"
                hist[k] = hist.get(k, 0) + 1
        rep["wall_histogram_mm"] = dict(sorted(hist.items()))
        rep["coloured"] = paint_from(result, shoe_ob, last_ob)
        rep["ok"] = (rep["result_health"]["open_edges"] == 0
                     and rep["result_health"]["nonmanifold_edges"] == 0
                     and rep["result_health"]["pieces"] == 1
                     and rep["body_breach"] == 0 and rep["body_thin"] == 0)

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
            "wall (last grown, under the rim)": [ring_ob],
            "shoe solid (voxel)": [solid_ob],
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
    seat = opt("--seat", "footbed")
    stem = os.path.splitext(os.path.basename(shoe))[0]
    out = os.path.join(os.path.dirname(os.path.abspath(shoe)),
                       f"{stem}.cavity_US{size:g}_{collar}")
    rep = run(shoe, last, out, size=size, collar=collar, seat=seat)
    print(json.dumps({k: rep[k] for k in ("ok", "breach_points", "thin_points", "min_wall_mm",
                                          "ffd_rounds", "result_health",
                                          "loose_pieces_dropped", "shoe_mm_before",
                                          "shoe_mm_after", "mirrored", "solver")
                      if k in rep}, indent=1))
