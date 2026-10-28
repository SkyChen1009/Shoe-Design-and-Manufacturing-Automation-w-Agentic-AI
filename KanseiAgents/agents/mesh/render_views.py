"""
Render a mesh from six sides with its texture, headless, for a person to look
at -- the cavity check measures the wall, this shows whether the outside
still looks whole.

    python agents/mesh/render_views.py <mesh.glb> [<out.png>]

Blender (Workbench engine, texture colours) renders front, back, both sides,
top and three-quarter views into one contact sheet.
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

BLENDER = os.environ.get("BLENDER_EXE", r"D:\Blender\blender.exe")
SIZE = 640
VIEWS = (("lateral", (0, -1, 0)), ("medial", (0, 1, 0)), ("back", (-1, 0, 0.15)),
         ("top", (0.001, 0, 1)), ("3/4 front", (1, -0.8, 0.6)), ("3/4 back", (-1, 0.8, 0.7)))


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
        sc.display.shading.color_type = "TEXTURE"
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
            cam.rotation_euler = (-d).to_track_quat("-Z", "Z").to_euler()
            cam.data.clip_end = radius * 10
            path = a["out"] + f".{len(tiles)}.png"
            sc.render.filepath = path
            bpy.ops.render.render(write_still=True)
            tiles.append((name, path))
        # contact sheet, 3 x 2
        import numpy as np
        sheet = np.ones((SIZE * 2, SIZE * 3, 4), dtype=np.float32)
        for k, (_n, path) in enumerate(tiles):
            img = bpy.data.images.load(path)
            px = np.array(img.pixels[:], dtype=np.float32).reshape(SIZE, SIZE, 4)
            r, c = 1 - k // 3, k % 3
            sheet[r * SIZE:(r + 1) * SIZE, c * SIZE:(c + 1) * SIZE] = px
            bpy.data.images.remove(img)
            os.remove(path)
        out = bpy.data.images.new("sheet", SIZE * 3, SIZE * 2)
        out.pixels = sheet.ravel()
        out.filepath_raw = a["out"]
        out.file_format = "PNG"
        out.save()
        print("VIEWS " + " | ".join(n for n, _p in tiles))

    main(json.loads(sys.argv[sys.argv.index("--") + 1]))

elif __name__ == "__main__":
    print(run(*sys.argv[1:3]))
