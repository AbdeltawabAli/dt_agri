import json
import os
import shutil
import subprocess
import sys
import time

import bpy

DAYS = 5
MINUTES_PER_FRAME = 4          # 5 days = 1800 frames = 75 seconds

sys.path.append(bpy.utils.user_resource("SCRIPTS", path="modules"))
import paho.mqtt.client as mqtt

ns = bpy.app.driver_namespace
objs = bpy.data.objects

# 1) Find the project and Python
folders = [bpy.path.abspath("//.."),
           bpy.path.abspath("//../dt_agri"),
           os.path.expanduser("~/Desktop/dt_agri"),
           os.path.expanduser("~/OneDrive/Desktop/dt_agri")]
project = next((f for f in folders if os.path.isfile(os.path.join(f, "live_plant.py"))), None)
python = shutil.which("python")
if not project or not python:
    raise RuntimeError(f"Not found -> project: {project}, python: {python}")

results = os.path.join(project, "live_results.csv")
if os.path.isfile(results):    # keep a copy of the paper results
    shutil.copy(results, os.path.join(project, f"live_results_backup_{int(time.time())}.csv"))

# Stop anything live in Blender
for key in ("twin_timer", "brain_timer", "demo_timer", "mqtt_timer"):
    if key in ns and bpy.app.timers.is_registered(ns[key]):
        bpy.app.timers.unregister(ns[key])
if "mqtt_client" in ns:
    ns["mqtt_client"].loop_stop()
    ns["mqtt_client"].disconnect()

# 2) Run the twin and the plant, and record every reading
data = {}


def on_message(client, userdata, msg):
    m = json.loads(msg.payload)
    if "seq" in m:
        data[m["seq"]] = m


client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="blender_recorder")
client.on_connect = lambda c, *args: c.subscribe("greenhouse/sensors")
client.on_message = on_message
client.connect("localhost", 1883)
client.loop_start()

env = {k: v for k, v in os.environ.items() if k not in ("PYTHONHOME", "PYTHONPATH")}
twin = subprocess.Popen([python, "live_twin.py"], cwd=project, env=env)
try:
    time.sleep(6)
    subprocess.run([python, "live_plant.py", "--days", str(DAYS)],
                   cwd=project, env=env, check=True, timeout=600)
    time.sleep(2)
finally:
    twin.kill()
    client.loop_stop()
    client.disconnect()

states = [data[k] for k in sorted(data)][::MINUTES_PER_FRAME]
if len(states) < 100:
    raise RuntimeError(f"Only {len(data)} readings arrived")
drops = [o for o in objs if "phase" in o]


def paint(name, color):
    mat = bpy.data.materials[name]
    mat.diffuse_color = (*color, 1)
    for node in mat.node_tree.nodes:
        if node.type == "BSDF_PRINCIPLED":
            node.inputs["Base Color"].default_value = (*color, 1)


def mix(a, b, f):
    f = max(0, min(1, f))
    return tuple(x + (y - x) * f for x, y in zip(a, b))


# 3) Draw any frame from the recorded readings
def show(scene, depsgraph=None):
    frame = scene.frame_current
    m = states[min(frame, len(states)) - 1]
    soil, temp = m["soil_moisture"], m["air_temp"]
    if m["fan"]:
        objs["FanRotor"].rotation_euler.y = frame * 0.5
    for d in drops:
        d.hide_viewport = not m["pump"]
        d.location.z = 1.65 - 1.2 * ((frame / 20 + d["phase"]) % 1)
    paint("LampMat", (0.1, 0.8, 0.1) if m["pump"] else (0.6, 0.05, 0.05))
    paint("SoilMat", mix((0.45, 0.25, 0.1), (0.07, 0.03, 0.015), (soil - 24) / 12))
    paint("LeafMat", mix((0.05, 0.35, 0.05), (0.7, 0.5, 0.02),
                         max((26 - soil) / 4, (temp - 32) / 6)))
    objs["Readings"].data.body = (
        f"Temp: {temp:.1f} C    Soil: {soil:.1f} %    Hum: {m['air_humidity']:.0f} %\n"
        f"Pump: {'ON' if m['pump'] else 'OFF'}    Fan: {'ON' if m['fan'] else 'OFF'}")
    day, minute = divmod(m["seq"], 1440)
    objs["Caption"].data.body = f"Digital Twin - Day {day + 1}  {minute // 60:02d}:{minute % 60:02d}"


bpy.app.handlers.frame_change_post.clear()
bpy.app.handlers.frame_change_post.append(show)

# 4) Render the MP4
objs["BeamFront"].hide_viewport = True
scene = bpy.context.scene
scene.frame_start, scene.frame_end = 1, len(states)
r = scene.render
r.fps = 24
r.resolution_x, r.resolution_y, r.resolution_percentage = 1280, 720, 100
r.image_settings.media_type = "VIDEO"
r.image_settings.file_format = "FFMPEG"
r.ffmpeg.format = "MPEG4"
r.ffmpeg.codec = "H264"
r.filepath = bpy.path.abspath("//greenhouse_5days.mp4")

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
