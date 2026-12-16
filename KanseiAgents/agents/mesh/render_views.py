"""
Render a mesh ALL THE WAY ROUND with its texture, headless, for a person to
look at -- the cavity check measures the wall, this shows whether the outside
still looks whole.

    python agents/mesh/render_views.py <mesh.glb> [<out.png>]

Blender (Workbench engine, texture colours) renders a turntable -- every 30
degrees at a 20-degree elevation -- plus straight down and straight up, into
one 4 x 4 contact sheet. (Admin, 2026-10-28: a few three-quarter views missed
a deformed side; check the whole 360.)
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

if IN_BLENDER:
    BLENDER = None         # already inside Blender
else:                      # where blender.exe is: runtime/paths.py (BLENDER_EXE overrides)
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "runtime"))
    import paths as _P     # noqa: E402
    BLENDER = _P.BLENDER
SIZE = 480
VIEWS = tuple((f"{az:03d}", (math.cos(math.radians(az)), math.sin(math.radians(az)), 0.36))
              for az in range(0, 360, 30)) + (("top", (0.001, 0, 1)), ("bottom", (0.001, 0, -1)))
COLS, ROWS = 4, 4


def run(mesh, out=None):
    out = out or os.path.splitext(mesh)[0] + ".views.png"
    subprocess.run([BLENDER, "-b", "--factory-startup", "--python", os.path.abspath(__file__),
                    "--", json.dumps({"mesh": os.path.abspath(mesh), "out": os.path.abspath(out)})],
                   capture_output=True, text=True, encoding="utf-8", errors="replace")
    if not os.path.exists(out):
        raise RuntimeError("render failed")
    return out


if IN_BLENDER:
    from mathutils import Vector

    def main(a):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.gltf(filepath=a["mesh"])
        obs = [o for o in bpy.data.objects if o.type == "MESH"]
        pts = [o.matrix_world @ Vector(c) for o in obs for c in o.bound_box]
        lo = Vector([min(p[i] for p in pts) for i in range(3)])
        hi = Vector([max(p[i] for p in pts) for i in range(3)])
        centre, radius = (lo + hi) / 2, (hi - lo).length / 2
        sc = bpy.context.scene
        sc.render.engine = "BLENDER_WORKBENCH"
        sc.display.shading.light = "STUDIO"
        # a finished cavity shoe carries its colours per vertex (cavity.py)
        sc.display.shading.color_type = ("VERTEX" if any(o.data.color_attributes for o in obs)
                                         else "TEXTURE")
        sc.render.resolution_x = sc.render.resolution_y = SIZE
        sc.render.film_transparent = False
        sc.world = bpy.data.worlds.new("w")
        sc.world.color = (1, 1, 1)
        cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
        cam.data.type = "ORTHO"
        cam.data.ortho_scale = radius * 2.1
        sc.collection.objects.link(cam)
        sc.camera = cam
        tiles = []
        for name, d in VIEWS:
            d = Vector(d).normalized()
            cam.location = centre + d * radius * 4
            cam.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()
            cam.data.clip_end = radius * 10
            path = a["out"] + f".{len(tiles)}.png"
            sc.render.filepath = path
            bpy.ops.render.render(write_still=True)
            tiles.append((name, path))
        # contact sheet, COLS x ROWS, first view top-left
        import numpy as np
        sheet = np.ones((SIZE * ROWS, SIZE * COLS, 4), dtype=np.float32)
        for k, (_n, path) in enumerate(tiles):
            img = bpy.data.images.load(path)
            px = np.array(img.pixels[:], dtype=np.float32).reshape(SIZE, SIZE, 4)
            r, c = ROWS - 1 - k // COLS, k % COLS
            sheet[r * SIZE:(r + 1) * SIZE, c * SIZE:(c + 1) * SIZE] = px
            bpy.data.images.remove(img)
            os.remove(path)
        out = bpy.data.images.new("sheet", SIZE * COLS, SIZE * ROWS)
        out.pixels = sheet.ravel()
        out.filepath_raw = a["out"]
        out.file_format = "PNG"
        out.save()
        print("VIEWS " + " | ".join(n for n, _p in tiles))

    main(json.loads(sys.argv[sys.argv.index("--") + 1]))

elif __name__ == "__main__":
    print(run(*sys.argv[1:3]))
