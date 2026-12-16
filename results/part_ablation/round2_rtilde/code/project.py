"""Carry points from the side view to the three-quarter view through the mesh.

    project.run(mesh, side_cam, cam34, points, res)  ->  [(x, y, visible), ...]

Each side-view pixel is cast as a ray from the side camera onto Meshy's mesh
(orthographic, so every ray is parallel to the view); the hit is projected
into the 3/4 camera, and counted visible when a ray cast back from the 3/4
camera reaches that same point first. Camera conventions as render.py
(same base frame: bounding-box centre, ortho_scale = diagonal / scale).
"""
import json
import math
import os
import subprocess
import sys

try:
    import bpy
    IN_BLENDER = True
except ImportError:
    IN_BLENDER = False


def run(mesh, side_cam, cam34, points, res, blender=None):
    if blender is None:
        import config as C
        blender = C.BLENDER
    import tempfile
    fd, argf = tempfile.mkstemp(suffix=".json", prefix="project_")
    os.close(fd)
    out = argf + ".out.json"
    with open(argf, "w", encoding="utf-8") as f:
        json.dump({"mesh": os.path.abspath(mesh), "side": side_cam, "c34": cam34,
                   "points": points, "res": res, "out": out}, f)
    p = subprocess.run([blender, "-b", "--factory-startup", "--python", os.path.abspath(__file__),
                        "--", argf], capture_output=True, text=True, encoding="utf-8", errors="replace")
    os.remove(argf)
    if not os.path.exists(out):
        raise RuntimeError("projection failed:\n" + (p.stdout + p.stderr)[-3000:])
    with open(out, encoding="utf-8") as f:
        r = json.load(f)
    os.remove(out)
    return r


if IN_BLENDER:
    from mathutils import Vector

    def frame(cam, centre, diag):
        az, el = math.radians(cam["az"]), math.radians(cam.get("elev", 0.0))
        d = Vector((math.cos(az), math.sin(az), math.tan(el))).normalized()
        rot = (-d).to_track_quat("-Z", "Y")
        right, up = rot @ Vector((1, 0, 0)), rot @ Vector((0, 1, 0))
        s = cam.get("scale", 1.0)
        loc = centre + d * diag * 3 + right * cam.get("du", 0.0) * diag + up * cam.get("dv", 0.0) * diag
        return loc, d, right, up, diag / s

    def main(argf):
        with open(argf, encoding="utf-8") as f:
            a = json.load(f)
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.gltf(filepath=a["mesh"])
        obs = [o for o in bpy.data.objects if o.type == "MESH"]
        pts = [o.matrix_world @ Vector(c) for o in obs for c in o.bound_box]
        lo = Vector([min(p[i] for p in pts) for i in range(3)])
        hi = Vector([max(p[i] for p in pts) for i in range(3)])
        centre, diag = (lo + hi) / 2, (hi - lo).length
        dg = bpy.context.evaluated_depsgraph_get()
        sc = bpy.context.scene
        n = a["res"]
        L1, D1, R1, U1, O1 = frame(a["side"], centre, diag)
        L2, D2, R2, U2, O2 = frame(a["c34"], centre, diag)
        res = []
        for x, y in a["points"]:
            ou = ((x + 0.5) / n - 0.5) * O1
            ov = (0.5 - (y + 0.5) / n) * O1
            hit, loc, *_ = sc.ray_cast(dg, L1 + R1 * ou + U1 * ov, -D1)
            if not hit:
                res.append({"hit": False, "visible": False, "xy": None, "inside": False})
                continue
            rel = loc - L2
            u, v = rel.dot(R2), rel.dot(U2)
            px = (u / O2 + 0.5) * n - 0.5
            py = (0.5 - v / O2) * n - 0.5
            back, loc2, *_ = sc.ray_cast(dg, L2 + R2 * u + U2 * v, -D2)
            vis = bool(back) and (loc2 - loc).length < diag * 0.01
            res.append({"hit": True, "visible": vis, "xy": [px, py],
                        "inside": 0 <= px < n and 0 <= py < n})
        with open(a["out"], "w", encoding="utf-8") as f:
            json.dump(res, f)

    main(sys.argv[sys.argv.index("--") + 1])
