import json
import subprocess
import sys
from collections import deque

import bpy

# Install paho-mqtt inside Blender (first run only, needs internet)
MODULES = bpy.utils.user_resource("SCRIPTS", path="modules", create=True)
if MODULES not in sys.path:
    sys.path.append(MODULES)
try:
    import paho.mqtt.client as mqtt
except ImportError:
    subprocess.check_call([sys.executable, "-m", "pip", "install",
                           "--target", MODULES, "paho-mqtt"])
    import paho.mqtt.client as mqtt

ns = bpy.app.driver_namespace
if "twin_timer" not in ns or not bpy.app.timers.is_registered(ns["twin_timer"]):
    raise RuntimeError("Run step3_pump_fan.py first, then this script")

# Stop the local simulator: data now comes from dt_agri
for key in ("brain_timer", "demo_timer", "mqtt_timer"):
    if key in ns and bpy.app.timers.is_registered(ns[key]):
        bpy.app.timers.unregister(ns[key])
if "mqtt_client" in ns:
    ns["mqtt_client"].loop_stop()
    ns["mqtt_client"].disconnect()

inbox = deque()
SPEED = 10  # simulated minutes shown every 0.1 s


def paint(name, color):
    mat = bpy.data.materials[name]
    mat.diffuse_color = (*color, 1)
    for node in mat.node_tree.nodes:
        if node.type == "BSDF_PRINCIPLED":
            node.inputs["Base Color"].default_value = (*color, 1)


def mix(a, b, f):
    f = max(0, min(1, f))
    return tuple(x + (y - x) * f for x, y in zip(a, b))


def on_connect(client, userdata, flags, reason_code, properties):
    client.subscribe("greenhouse/sensors")


def on_message(client, userdata, msg):   # background thread: only store
    m = json.loads(msg.payload)
    if "seq" in m:
        inbox.append(m)


def update():
    m = None
    for _ in range(min(SPEED, len(inbox))):
        m = inbox.popleft()
    if m is None:
        return 0.1
    ns["twin"].update(pump=bool(m["pump"]), fan=bool(m["fan"]))
    soil, temp = m["soil_moisture"], m["air_temp"]
    paint("SoilMat", mix((0.45, 0.25, 0.1), (0.07, 0.03, 0.015), (soil - 24) / 12))
    stress = max((26 - soil) / 4, (temp - 32) / 6)
    paint("LeafMat", mix((0.05, 0.35, 0.05), (0.7, 0.5, 0.02), stress))
    bpy.data.objects["Readings"].data.body = (
        f"Temp: {temp:.1f} C    Soil: {soil:.1f} %    Hum: {m['air_humidity']:.0f} %\n"
        f"Pump: {'ON' if m['pump'] else 'OFF'}    Fan: {'ON' if m['fan'] else 'OFF'}")
    day, minute = divmod(m["seq"], 1440)
    bpy.data.objects["Caption"].data.body = (
        f"Live from dt_agri - Day {day + 1}  {minute // 60:02d}:{minute % 60:02d}")
    return 0.1


client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="blender_view")
client.on_connect = on_connect
client.on_message = on_message
client.connect("localhost", 1883)
client.loop_start()
ns["mqtt_client"], ns["mqtt_timer"] = client, update
bpy.app.timers.register(update)
bpy.data.objects["Caption"].data.body = "Waiting for dt_agri..."
print("Blender is listening on greenhouse/sensors")
