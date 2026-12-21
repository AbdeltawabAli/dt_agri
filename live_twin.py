"""
LIVE digital twin (cyber side).

  greenhouse/sensors   (subscribe)  : one reading per simulated minute from the plant
  greenhouse/commands  (publish)    : pump / fan command for the next minute

Start this FIRST, then start live_plant.py in a second terminal.
It stops by itself when the plant announces the end of the run.

Usage:
    python live_twin.py
    python live_twin.py --target 27 --min_run 15
"""
import argparse
import json
import socket
import statistics
import time

import joblib
import paho.mqtt.client as mqtt

from twin_core import TwinController

ap = argparse.ArgumentParser()
ap.add_argument("--model", default="forecast_model_v2.joblib")
ap.add_argument("--target", type=float, default=27.0)
ap.add_argument("--every", type=int, default=15)
ap.add_argument("--min_run", type=int, default=15)
ap.add_argument("--host", default="localhost")
a = ap.parse_args()

bundle = joblib.load(a.model)
model, feats = bundle["model"], bundle["features"]

state = {"run_id": None, "ctrl": None, "rows": [], "last_cmd": None, "done": False}
compute_all, compute_dec = [], []


def on_connect(client, userdata, flags, reason_code, properties):
    client.subscribe("greenhouse/sensors", qos=0)
    print("Twin is online. Waiting for the plant (start live_plant.py in another window) ...", flush=True)


def on_message(client, userdata, msg):
    m = json.loads(msg.payload)
    if m.get("end"):
        if m["run_id"] == state["run_id"]:
            state["done"] = True
        return
    if m["run_id"] != state["run_id"]:                 # a new run starts with reading 0
        if m["seq"] != 0:
            return
        state.update(run_id=m["run_id"], rows=[], last_cmd=None,
                     ctrl=TwinController(model, feats, a.target, a.every, a.min_run))
        compute_all.clear(); compute_dec.clear()
        print("Plant connected - control loop running ...", flush=True)

    s = m["seq"]
    rows = state["rows"]
    if s < len(rows):                                  # duplicate reading: repeat the last answer
        if s == len(rows) - 1 and state["last_cmd"] is not None:
            client.publish("greenhouse/commands", json.dumps(state["last_cmd"]), qos=0)
        return
    if s > len(rows):
        return
    rows.append([m["soil_moisture"], m["air_temp"], m["air_humidity"], m["light"], m["pump"], m["fan"]])

    t0 = time.perf_counter()
    pump, fan, decided = state["ctrl"].decide(s + 1, m["air_temp"], rows)
    comp_ms = (time.perf_counter() - t0) * 1000.0
    compute_all.append(comp_ms)
    if decided:
        compute_dec.append(comp_ms)

    cmd = {"run_id": m["run_id"], "seq": s + 1, "pump": pump, "fan": fan,
           "compute_ms": comp_ms, "decided": decided}
    state["last_cmd"] = cmd
    client.publish("greenhouse/commands", json.dumps(cmd), qos=0)
    if (s + 1) % 5000 == 0:
        print(f"  minute {s + 1:,}", flush=True)


client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="live_twin")
client.on_connect = on_connect
client.on_message = on_message
client.connect(a.host, 1883)
try:    # send small messages immediately (no Nagle delay) - important for a fast control loop
    client.socket().setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
except Exception:
    pass
client.loop_start()
try:
    while not state["done"]:
        time.sleep(0.2)
except KeyboardInterrupt:
    print("stopped by user")
time.sleep(0.3)
client.loop_stop()
client.disconnect()

if compute_all:
    print("\n===== Twin processing time per minute-step =====")
    print(f"all steps        : mean {statistics.mean(compute_all):.3f} ms | max {max(compute_all):.2f} ms  (n={len(compute_all):,})")
    if compute_dec:
        s = sorted(compute_dec)
        print(f"planning steps   : mean {statistics.mean(s):.2f} ms | 95th pct {s[int(0.95 * (len(s) - 1))]:.2f} ms | "
              f"max {s[-1]:.2f} ms  (n={len(s):,})")
