"""
Open a cavity scene in Blender's window, set up to look at: textured
(Material Preview), framed, from a chosen side. The window stays open for the
admin to orbit, toggle collections and inspect.

    python agents/mesh/open_scene.py <scene.blend> [view]     view: back34 | side | top | front34

Run with Blender itself (`blender scene.blend --python open_scene.py -- back34`)
the part below `if IN_BLENDER` configures the viewport once the window is up.
"""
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
VIEWS = {  # (azimuth deg around Z from +X, elevation deg)
    "back34": (215, 35), "side": (270, 5), "top": (270, 80), "front34": (35, 30),
}


def open_scene(blend, view="back34"):
    """Start Blender's window on the scene; returns at once, Blender stays open
    -- detached: started from an agent's tool server it died with the agent's
    run, and its log went into the tool server's stdout (2026-11-03)."""
    cmd = [BLENDER, os.path.abspath(blend), "--python", os.path.abspath(__file__), "--", view]
    kw = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL,
          "stderr": subprocess.DEVNULL, "close_fds": True}
    if os.name != "nt":
        return subprocess.Popen(cmd, start_new_session=True, **kw)
    detach = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    try:                                  # out of the agent's job, if it lets go
        return subprocess.Popen(cmd, creationflags=detach | subprocess.CREATE_BREAKAWAY_FROM_JOB, **kw)
    except OSError:
        return subprocess.Popen(cmd, creationflags=detach, **kw)


if IN_BLENDER:
    import math
    from mathutils import Euler

    def setup():
        view = sys.argv[sys.argv.index("--") + 1] if "--" in sys.argv else "back34"
        az, el = VIEWS.get(view, VIEWS["back34"])
        # only the result at first; every other stage is one click away in
        # the outliner (the last as a dense wireframe hid the shoe)
        for lc in bpy.context.view_layer.layer_collection.children:
            lc.hide_viewport = lc.name != "RESULT"
        for win in bpy.context.window_manager.windows:
            for area in win.screen.areas:
                if area.type != "VIEW_3D":
                    continue
                space = area.spaces.active
                space.shading.type = "MATERIAL"
                space.overlay.show_wireframes = False
                space.clip_end = 5000
                r3d = space.region_3d
                r3d.view_perspective = "PERSP"
                r3d.view_rotation = Euler((math.radians(90 - el), 0,
                                           math.radians(az + 90))).to_quaternion()
                region = next(r for r in area.regions if r.type == "WINDOW")
                with bpy.context.temp_override(window=win, area=area, region=region):
                    bpy.ops.view3d.view_all(center=False)
        return None

    bpy.app.timers.register(setup, first_interval=1.5)

elif __name__ == "__main__":
    open_scene(sys.argv[1], *(sys.argv[2:3]))
