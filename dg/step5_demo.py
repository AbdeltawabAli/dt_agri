import bpy
from math import radians

ns = bpy.app.driver_namespace
scene = bpy.context.scene

# Safe to re-run
if "demo_timer" in ns and bpy.app.timers.is_registered(ns["demo_timer"]):
    bpy.app.timers.unregister(ns["demo_timer"])
for name in ("DemoCam", "Caption"):
    old = bpy.data.objects.get(name)
    if old:
        bpy.data.objects.remove(old, do_unlink=True)

# Camera
cam = bpy.data.objects.new("DemoCam", bpy.data.cameras.new("DemoCam"))
cam.location = (0, -15, 10)
cam.rotation_euler.x = radians(60.5)
cam.data.lens = 35
scene.collection.objects.link(cam)
scene.camera = cam

# Caption in front of the greenhouse
text = bpy.data.curves.new("Caption", "FONT")
text.size = 0.55
text.align_x = "CENTER"
caption = bpy.data.objects.new("Caption", text)
caption.location = (0, -4.6, 0.1)
caption.rotation_euler.x = radians(60)
scene.collection.objects.link(caption)

# Look through the camera, clean view
for window in bpy.context.window_manager.windows:
    for area in window.screen.areas:
        if area.type == "VIEW_3D":
            space = area.spaces.active
            space.region_3d.view_perspective = "CAMERA"
            space.overlay.show_overlays = False
            space.shading.type = "MATERIAL"

# Scenario: (start second, outside temperature, caption)
PLAN = [(0, 28, "1) Normal day"),
        (15, 40, "2) Heat wave!"),
        (45, 28, "3) Recovery")]
ns["twin"].update(moisture=55.0, temp=27.0, outside=28, auto=True)
clock = {"t": 0.0}


def demo():
    for start, outside, label in PLAN:
        if clock["t"] >= start:
            ns["twin"]["outside"] = outside
            text.body = label
    clock["t"] += 0.5
    if clock["t"] > 70:
        text.body = "Demo finished"
        return None
    return 0.5


ns["demo_timer"] = demo
bpy.app.timers.register(demo)
print("Demo started (70 seconds)")
