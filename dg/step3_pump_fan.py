import bpy
from math import radians

ns = bpy.app.driver_namespace

# Stop the old timer and remove old step-3 objects (safe to re-run)
if "twin_timer" in ns and bpy.app.timers.is_registered(ns["twin_timer"]):
    bpy.app.timers.unregister(ns["twin_timer"])
for obj in list(bpy.data.objects):
    if obj.get("step3"):
        bpy.data.objects.remove(obj, do_unlink=True)


def material(name, color):
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    mat.use_nodes = True
    paint(mat, color)
    return mat


def paint(mat, color):
    mat.diffuse_color = (*color, 1)
    for node in mat.node_tree.nodes:
        if node.type == "BSDF_PRINCIPLED":
            node.inputs["Base Color"].default_value = (*color, 1)


def box(name, location, size, mat):
    bpy.ops.mesh.primitive_cube_add(size=1, location=location)
    obj = bpy.context.object
    obj.name, obj.scale = name, size
    obj.data.materials.append(mat)
    obj["step3"] = True
    return obj


blue = material("PumpMat", (0.02, 0.15, 0.6))
pipe = material("PipeMat", (0.05, 0.05, 0.05))
water = material("WaterMat", (0.05, 0.45, 0.9))
white = material("FanMat", (0.8, 0.8, 0.8))
lamp = material("LampMat", (0.1, 0.8, 0.1))

# Pump with status lamp
box("Pump", (-4.2, -2.5, 0.3), (0.6, 0.6, 0.6), blue)
box("PumpLamp", (-4.2, -2.5, 0.68), (0.18, 0.18, 0.15), lamp)

# Pipes
box("PipeOut", (-3.95, -2.5, 0.45), (0.5, 0.1, 0.1), pipe)
box("PipeUp", (-3.7, -2.5, 1.08), (0.1, 0.1, 1.35), pipe)
box("PipeMain", (-3.7, -0.45, 1.7), (0.1, 4.2, 0.1), pipe)
for y in (-1.6, 0, 1.6):
    box("PipeRow", (-0.2, y, 1.7), (7.0, 0.08, 0.08), pipe)

# Water drops
bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2, radius=0.06)
first = bpy.context.object
first.data.materials.append(water)
first["step3"] = True
drops = []
for i in range(5):
    for j in range(3):
        for k in range(3):
            d = first.copy()
            d["phase"] = k / 3
            d.location = (-2.35 + i * 1.4, -1.6 + j * 1.6, 1.65)
            bpy.context.collection.objects.link(d)
            drops.append(d)
bpy.data.objects.remove(first, do_unlink=True)

# Fan
box("FanHolder", (0, 3.62, 2.65), (0.1, 0.1, 0.8), pipe)
rotor = bpy.data.objects.new("FanRotor", None)
rotor.location = (0, 3.5, 2.2)
rotor["step3"] = True
bpy.context.collection.objects.link(rotor)
for angle in (0, 90):
    blade = box("Blade", (0, 0, 0), (1.3, 0.05, 0.22), white)
    blade.parent = rotor
    blade.rotation_euler.y = radians(angle)

# Twin state: later MQTT will change these values
ns["twin"] = {"pump": True, "fan": True}
clock = {"t": 0.0}


def tick():
    state = ns["twin"]
    clock["t"] += 0.05
    if state["fan"]:
        rotor.rotation_euler.y += 0.5
    for d in drops:
        d.hide_viewport = not state["pump"]
        p = (clock["t"] * 1.2 + d["phase"]) % 1
        d.location.z = 1.65 - 1.2 * p
    paint(lamp, (0.1, 0.8, 0.1) if state["pump"] else (0.6, 0.05, 0.05))
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == "VIEW_3D":
                area.tag_redraw()
    return 0.05


ns["twin_timer"] = tick
bpy.app.timers.register(tick)
print("Pump and fan are running")
