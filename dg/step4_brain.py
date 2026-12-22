import bpy
from math import radians

ns = bpy.app.driver_namespace

# Safe to re-run
if "brain_timer" in ns and bpy.app.timers.is_registered(ns["brain_timer"]):
    bpy.app.timers.unregister(ns["brain_timer"])
old = bpy.data.objects.get("Readings")
if old:
    bpy.data.objects.remove(old, do_unlink=True)


def paint(name, color):
    mat = bpy.data.materials[name]
    mat.diffuse_color = (*color, 1)
    for node in mat.node_tree.nodes:
        if node.type == "BSDF_PRINCIPLED":
            node.inputs["Base Color"].default_value = (*color, 1)


def mix(a, b, f):
    f = max(0, min(1, f))
    return tuple(x + (y - x) * f for x, y in zip(a, b))


# Readings board above the back beam
curve = bpy.data.curves.new("Readings", "FONT")
curve.size = 0.4
curve.align_x = "CENTER"
board = bpy.data.objects.new("Readings", curve)
board.location = (0, 3.5, 3.9)
board.rotation_euler.x = radians(90)
bpy.context.collection.objects.link(board)

# Starting values
ns["twin"].update(moisture=55.0, temp=27.0, outside=28.0, auto=True)
DT = 0.2


def brain():
    s = ns["twin"]

    # 1) Physics: temperature and soil moisture
    target = s["outside"] - 4 if s["fan"] else s["outside"] + 8
    s["temp"] += (target - s["temp"]) * 0.1 * DT
    loss = 0.8 + max(0, s["temp"] - 28) * 0.1
    gain = 3.0 if s["pump"] else 0.0
    s["moisture"] = max(0, min(100, s["moisture"] + (gain - loss) * DT))

    # 2) Decisions
    if s["auto"]:
        if s["moisture"] < 40:
            s["pump"] = True
        elif s["moisture"] > 70:
            s["pump"] = False
        if s["temp"] > 30:
            s["fan"] = True
        elif s["temp"] < 26:
            s["fan"] = False

    # 3) Show it: soil color, plant color, numbers
    paint("SoilMat", mix((0.45, 0.25, 0.1), (0.07, 0.03, 0.015),
                         (s["moisture"] - 30) / 45))
    stress = max((45 - s["moisture"]) / 20, (s["temp"] - 31) / 5)
    paint("LeafMat", mix((0.05, 0.35, 0.05), (0.7, 0.5, 0.02), stress))
    curve.body = (
        f"Temp: {s['temp']:.1f} C    Moisture: {s['moisture']:.0f} %\n"
        f"Pump: {'ON' if s['pump'] else 'OFF'}    "
        f"Fan: {'ON' if s['fan'] else 'OFF'}"
    )
    return DT


ns["brain_timer"] = brain
bpy.app.timers.register(brain)
print("The twin is running automatically")
