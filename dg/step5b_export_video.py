import bpy

ns = bpy.app.driver_namespace
scene = bpy.context.scene
objs = bpy.data.objects
FPS, SECONDS = 24, 70

# Stop the live timers so they do not fight the video
for key in ("twin_timer", "brain_timer", "demo_timer"):
    if key in ns and bpy.app.timers.is_registered(ns[key]):
        bpy.app.timers.unregister(ns[key])


def paint(name, color):
    mat = bpy.data.materials[name]
    mat.diffuse_color = (*color, 1)
    for node in mat.node_tree.nodes:
        if node.type == "BSDF_PRINCIPLED":
            node.inputs["Base Color"].default_value = (*color, 1)


def mix(a, b, f):
    f = max(0, min(1, f))
    return tuple(x + (y - x) * f for x, y in zip(a, b))


# 1) Simulate the whole scenario first, one state per frame
states = []
temp, moisture, pump, fan = 27.0, 55.0, False, False
dt = 1 / FPS
for f in range(FPS * SECONDS):
    t = f * dt
    outside, label = 28, "1) Normal day"
    if t >= 45:
        label = "3) Recovery"
    elif t >= 15:
        outside, label = 40, "2) Heat wave!"
    target = outside - 4 if fan else outside + 8
    temp += (target - temp) * 0.1 * dt
    loss = 0.8 + max(0, temp - 28) * 0.1
    moisture = max(0, min(100, moisture + ((3.0 if pump else 0) - loss) * dt))
    if moisture < 40:
        pump = True
    elif moisture > 70:
        pump = False
    if temp > 30:
        fan = True
    elif temp < 26:
        fan = False
    states.append((t, temp, moisture, pump, fan, label))

drops = [o for o in objs if "phase" in o]


# 2) Draw the state of any frame
def show(scn, depsgraph=None):
    t, temp, moisture, pump, fan, label = states[min(scn.frame_current, len(states)) - 1]
    if fan:
        objs["FanRotor"].rotation_euler.y = scn.frame_current * 0.5
    for d in drops:
        d.hide_viewport = not pump
        d.location.z = 1.65 - 1.2 * ((t * 1.2 + d["phase"]) % 1)
    paint("LampMat", (0.1, 0.8, 0.1) if pump else (0.6, 0.05, 0.05))
    paint("SoilMat", mix((0.45, 0.25, 0.1), (0.07, 0.03, 0.015), (moisture - 30) / 45))
    stress = max((45 - moisture) / 20, (temp - 31) / 5)
    paint("LeafMat", mix((0.05, 0.35, 0.05), (0.7, 0.5, 0.02), stress))
    objs["Readings"].data.body = (
        f"Temp: {temp:.1f} C    Moisture: {moisture:.0f} %\n"
        f"Pump: {'ON' if pump else 'OFF'}    Fan: {'ON' if fan else 'OFF'}")
    objs["Caption"].data.body = label


bpy.app.handlers.frame_change_post.clear()
bpy.app.handlers.frame_change_post.append(show)

# 3) Video settings
objs["BeamFront"].hide_viewport = True   # keeps the plants visible
scene.frame_start, scene.frame_end = 1, len(states)
r = scene.render
r.fps = FPS
r.resolution_x, r.resolution_y, r.resolution_percentage = 1280, 720, 100
r.image_settings.media_type = "VIDEO"
r.image_settings.file_format = "FFMPEG"
r.ffmpeg.format = "MPEG4"
r.ffmpeg.codec = "H264"
r.filepath = bpy.path.abspath("//greenhouse_demo.mp4")

# 4) Render through the 3D viewport
window = bpy.context.window
area = next(a for a in window.screen.areas if a.type == "VIEW_3D")
region = next(g for g in area.regions if g.type == "WINDOW")
space = area.spaces.active
space.region_3d.view_perspective = "CAMERA"
space.overlay.show_overlays = False
space.shading.type = "MATERIAL"
with bpy.context.temp_override(window=window, area=area, region=region):
    bpy.ops.render.opengl(animation=True, view_context=True)

bpy.app.handlers.frame_change_post.clear()
print("Video saved:", r.filepath)
