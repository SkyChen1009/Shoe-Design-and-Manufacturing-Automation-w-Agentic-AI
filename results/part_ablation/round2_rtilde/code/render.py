"""S1 rendering: Meshy's mesh, headless Blender, orthographic.

    render.run(mesh, jobs)   one Blender launch, any number of views

A job is {"out": png, "az": deg, "elev": deg, "engine": "SIL"|"EEVEE"|"WORKBENCH",
"res": px, "scale": s, "du": f, "dv": f}. The base frame is fixed per mesh: the
camera looks at the bounding-box centre with ortho_scale = the box diagonal
(the shoe fits at any angle). `scale` zooms in by s and (du, dv) slide the
camera along its right / up axes, both in units of that base ortho_scale, so
a 2D similarity fitted on a silhouette (align.py) maps straight onto the
camera. Every view is rendered on a transparent film: the alpha channel is
the foreground, and the caller composites onto white.

  SIL        Workbench, flat white: silhouettes for the alignment search
  EEVEE      neutral three-point light, Standard view transform (spec §4)
  WORKBENCH  studio light, texture colours (CP4 comparison only)

Azimuth: the camera sits at (cos az, sin az, tan elev) from the centre.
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


def run(mesh, jobs, blender=None):
    """Render `jobs` of `mesh`; returns Blender's report (base frame)."""
    if blender is None:
        import config as C
        blender = C.BLENDER
    info = os.path.abspath(jobs[0]["out"]) + ".frame.json"
    arg = {"mesh": os.path.abspath(mesh), "jobs": jobs, "info": info}
    argf = info + ".args.json"
    with open(argf, "w", encoding="utf-8") as f:
        json.dump(arg, f)
    p = subprocess.run([blender, "-b", "--factory-startup", "--python",
                        os.path.abspath(__file__), "--", argf],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    os.remove(argf)
    missing = [j["out"] for j in jobs if not os.path.exists(j["out"])]
    if missing or not os.path.exists(info):
        raise RuntimeError(f"Blender failed ({len(missing)} views missing):\n"
                           + (p.stdout + p.stderr)[-3000:])
    with open(info, encoding="utf-8") as f:
        rep = json.load(f)
    os.remove(info)
    return rep


if IN_BLENDER:
    from mathutils import Vector

    def _engine(sc, name):
        for e in (name, name + "_NEXT"):
            try:
                sc.render.engine = e
                return e
            except TypeError:
                continue
        raise RuntimeError(f"no render engine {name}")

    def _sun(name, strength):
        lamp = bpy.data.objects.new(name, bpy.data.lights.new(name, "SUN"))
        lamp.data.energy = strength
        lamp.data.angle = math.radians(10)
        bpy.context.scene.collection.objects.link(lamp)
        return lamp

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
        sc = bpy.context.scene
        sc.render.film_transparent = True
        sc.render.image_settings.file_format = "PNG"
        sc.render.image_settings.color_mode = "RGBA"
        sc.view_settings.view_transform = "Standard"
        sc.view_settings.look = "None"
        sc.world = bpy.data.worlds.new("w")
        sc.world.use_nodes = True
        bg = sc.world.node_tree.nodes.get("Background")
        bg.inputs[0].default_value = (1, 1, 1, 1)
        bg.inputs[1].default_value = 0.25          # soft neutral ambient
        cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
        cam.data.type = "ORTHO"
        cam.data.clip_end = diag * 10
        sc.collection.objects.link(cam)
        sc.camera = cam
        key, fill, rim = _sun("key", 3.0), _sun("fill", 1.0), _sun("rim", 2.0)

        for j in a["jobs"]:
            az, el = math.radians(j["az"]), math.radians(j.get("elev", 0.0))
            d = Vector((math.cos(az), math.sin(az), math.tan(el))).normalized()
            rot = (-d).to_track_quat("-Z", "Y")
            right, up = rot @ Vector((1, 0, 0)), rot @ Vector((0, 1, 0))
            s = j.get("scale", 1.0)
            cam.data.ortho_scale = diag / s
            cam.location = (centre + d * diag * 3 + right * j.get("du", 0.0) * diag
                            + up * j.get("dv", 0.0) * diag)
            cam.rotation_euler = rot.to_euler()
            for lamp, where in ((key, d + 0.8 * up - 0.8 * right),
                                (fill, d + 0.2 * up + 0.9 * right),
                                (rim, -d + 0.8 * up)):
                lamp.rotation_euler = (-where.normalized()).to_track_quat("-Z", "Y").to_euler()
            eng = j.get("engine", "EEVEE")
            if eng == "SIL":
                _engine(sc, "BLENDER_WORKBENCH")
                sh = sc.display.shading
                sh.light, sh.color_type, sh.single_color = "FLAT", "SINGLE", (1, 1, 1)
                sc.render.film_transparent = True
            elif eng == "WORKBENCH":
                _engine(sc, "BLENDER_WORKBENCH")
                sh = sc.display.shading
                sh.light, sh.color_type = "STUDIO", "TEXTURE"
            else:
                _engine(sc, "BLENDER_EEVEE")
                try:
                    sc.eevee.taa_render_samples = 64
                except AttributeError:
                    pass
            for lamp in (key, fill, rim):
                lamp.hide_render = eng != "EEVEE"
            sc.render.resolution_x = sc.render.resolution_y = j.get("res", 1024)
            sc.render.filepath = j["out"]
            bpy.ops.render.render(write_still=True)

        with open(a["info"], "w", encoding="utf-8") as f:
            json.dump({"centre": list(centre), "diag": diag, "lo": list(lo), "hi": list(hi),
                       "objects": len(obs)}, f)

    main(sys.argv[sys.argv.index("--") + 1])
