"""
LIVE greenhouse (physical side), in simulation.

For every simulated minute:
    1. publish the noisy sensor readings on   greenhouse/sensors
    2. wait for the twin's command on         greenhouse/commands   (pump, fan)
    3. apply the command and simulate the next minute

The plant runs in lock-step with the twin because time is simulated (faster than real time).
A real farm would run asynchronously in real time; the message flow is the same.

Start live_twin.py FIRST, then this file.

Usage:
    python live_plant.py                 # 30 simulated days (about 43,200 round trips)
    python live_plant.py --days 5        # quick test
"""
import argparse
import json
import socket
import statistics
import sys
import threading
import time

import numpy as np
import pandas as pd
import paho.mqtt.client as mqtt

from greenhouse_sim import GreenhouseSimulator

ap = argparse.ArgumentParser()
ap.add_argument("--days", type=int, default=30)
ap.add_argument("--seed", type=int, default=42)
ap.add_argument("--host", default="localhost")
ap.add_argument("--stress", type=float, default=25.0)
a = ap.parse_args()

FLOW_L_PER_MIN = 40.0
NOISE_SD = {"soil": 0.25, "temp": 0.15, "hum": 0.8, "light": 8.0}
run_id = time.time_ns()

# ------------------------------------------------------------------ MQTT plumbing
commands = {}
cmd_event = threading.Event()
lock = threading.Lock()


def on_connect(client, userdata, flags, reason_code, properties):
    client.subscribe("greenhouse/commands", qos=0)


def on_message(client, userdata, msg):
    recv_ns = time.time_ns()
    m = json.loads(msg.payload)
    if m.get("run_id") != run_id:
        return
    m["recv_ns"] = recv_ns
    with lock:
        commands.setdefault(m["seq"], m)
    cmd_event.set()


client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="live_plant")
client.on_connect = on_connect
client.on_message = on_message
client.connect(a.host, 1883)
try:    # send small messages immediately (no Nagle delay) - important for a fast control loop
    client.socket().setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
except Exception:
    pass
client.loop_start()
time.sleep(0.5)


def publish_reading(seq, soil, temp, hum, light, pump, fan):
    msg = {"run_id": run_id, "seq": seq, "soil_moisture": soil, "air_temp": temp,
           "air_humidity": hum, "light": light, "pump": int(pump), "fan": int(fan),
           "sent_ns": time.time_ns()}
    client.publish("greenhouse/sensors", json.dumps(msg), qos=0)
    return msg


def wait_command(seq, last_msg):
    t0 = time.time()
    while True:
        with lock:
            if seq in commands:
                return commands.pop(seq)
        cmd_event.clear()
        with lock:
            if seq in commands:
                return commands.pop(seq)
        cmd_event.wait(1.0)
        waited = time.time() - t0
        if waited > 1.5:                                   # twin not ready yet -> repeat the reading
            last_msg["sent_ns"] = time.time_ns()
            client.publish("greenhouse/sensors", json.dumps(last_msg), qos=0)
            if seq == 1 and int(waited) % 5 == 0:
                print("waiting for the twin (is live_twin.py running?) ...", flush=True)
        if waited > 180:
            sys.exit("The twin did not answer for 3 minutes - stopping.")


# ------------------------------------------------------------------ plant physics (same as closed_loop.py)
sim = GreenhouseSimulator(days=a.days, policy="schedule", seed=a.seed)
rng_sensor = np.random.default_rng(a.seed + 1)
n = a.days * 1440
t_out, rh_out, solar = sim._weather(n)

t_in = np.zeros(n); rh_in = np.zeros(n); soil = np.zeros(n)
pump = np.zeros(n, dtype=int); fan = np.zeros(n, dtype=int)
t_in[0], rh_in[0], soil[0] = t_out[0] + 2, 45.0, 30.0
loop_ms = np.full(n, np.nan)
twin_ms = np.full(n, np.nan)
decided_flag = np.zeros(n, dtype=bool)

print(f"Plant started: {a.days} simulated days, {n:,} minutes.", flush=True)
last = publish_reading(0, float(soil[0]), float(t_in[0]), float(rh_in[0]), 0.0, 0, 0)
wall0 = time.time()

for i in range(1, n):
    cmd = wait_command(i, last)
    p, f = cmd["pump"], cmd["fan"]
    pump[i], fan[i] = p, f
    loop_ms[i] = (cmd["recv_ns"] - last["sent_ns"]) / 1e6
    twin_ms[i] = cmd["compute_ms"]
    decided_flag[i] = cmd["decided"]

    k_env = 0.010 + 0.060 * f
    dT = k_env * (t_out[i] - t_in[i - 1]) + 4.5e-5 * solar[i]
    t_in[i] = t_in[i - 1] + dT + sim.rng.normal(0, 0.01)
    water_factor = np.clip(soil[i - 1] / 30.0, 0.2, 1.2)
    et = 0.012 * (0.2 + 0.8 * solar[i] / 1000.0) * (max(t_in[i - 1], 5.0) / 30.0) * water_factor
    s = soil[i - 1] + (0.25 * p - et)
    if s > 40.0:
        s = 40.0 + (s - 40.0) * 0.2
    soil[i] = np.clip(s, 5.0, 45.0)
    rh_target = rh_out[i] * np.exp(-0.04 * (t_in[i] - t_out[i])) + 120.0 * et + 6.0 * p
    k_h = 0.02 + 0.05 * f
    rh_in[i] = np.clip(rh_in[i - 1] + k_h * (rh_target - rh_in[i - 1]), 5.0, 98.0)

    s_soil = soil[i] + rng_sensor.normal(0, NOISE_SD["soil"])
    s_temp = t_in[i] + rng_sensor.normal(0, NOISE_SD["temp"])
    s_hum = rh_in[i] + rng_sensor.normal(0, NOISE_SD["hum"])
    s_light = solar[i] + rng_sensor.normal(0, NOISE_SD["light"])

    if i < n - 1:
        last = publish_reading(i, float(s_soil), float(s_temp), float(s_hum), float(s_light), p, f)
    if i % 5000 == 0:
        print(f"  minute {i:,} of {n:,}  ({time.time() - wall0:.0f} s)", flush=True)

for _ in range(3):                                   # QoS 0: send the end marker a few times
    client.publish("greenhouse/sensors", json.dumps({"run_id": run_id, "end": True}), qos=0)
    time.sleep(0.3)
client.loop_stop()
client.disconnect()

# ------------------------------------------------------------------ results
df = pd.DataFrame({"soil_true": soil, "pump": pump, "fan": fan,
                   "loop_ms": loop_ms, "twin_compute_ms": twin_ms, "planning_step": decided_flag})
df.to_csv("live_results.csv", index=False)

start = 21 * 1440 if n > 21 * 1440 else n // 2     # test days 22-30 (or the 2nd half of a short run)
test = df.iloc[start:]
print(f"\n===== Live closed-loop results (test period = last {len(test) / 1440:.0f} days) =====")
print(f"Water              : {test['pump'].sum() * FLOW_L_PER_MIN:,.0f} L")
print(f"Stress minutes     : {int((test['soil_true'] < a.stress).sum())}  (soil < {a.stress:g} %)")
print(f"Over-wet minutes   : {int((test['soil_true'] > 35).sum())}  (soil > 35 %)")
print(f"Mean / min soil    : {test['soil_true'].mean():.2f} / {test['soil_true'].min():.2f} %")
print(f"Pump starts        : {int((test['pump'].diff() == 1).sum())}")

lat = df["loop_ms"].iloc[10:].dropna().values          # skip the first steps (start-up)
dec = df.loc[df["planning_step"], "loop_ms"].iloc[1:].dropna().values
srt = np.sort(lat)
print("\n===== Control-loop latency: sensor published -> command received =====")
print(f"all steps      : mean {lat.mean():.2f} ms | median {np.median(lat):.2f} | "
      f"95th pct {srt[int(0.95 * (len(srt) - 1))]:.2f} | max {srt[-1]:.2f}   (n={len(lat):,})")
if len(dec):
    sd = np.sort(dec)
    print(f"planning steps : mean {dec.mean():.2f} ms | median {np.median(dec):.2f} | "
          f"95th pct {sd[int(0.95 * (len(sd) - 1))]:.2f} | max {sd[-1]:.2f}   (n={len(dec):,})")
print(f"total wall time: {time.time() - wall0:.0f} s")
if a.seed == 42 and a.days == 30:
    print("\nReference (offline closed_loop.py --min_run 15, seed 42): water 12,000 L | 0 stress | "
          "min soil 27.08 | 20 pump starts")
print("saved: live_results.csv")
