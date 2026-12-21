"""
Digital-twin data collector (first layer of the twin).

Subscribes to  greenhouse/sensors , stores every reading in a SQLite database
(twin.db) and measures the end-to-end latency of each message
(time received - time sent). Stops after --max messages, or press Ctrl+C.

Usage:
    python twin_collector.py                 # stop after 1440 messages
    python twin_collector.py --max 5000
"""
import argparse
import json
import sqlite3
import statistics
import time

import paho.mqtt.client as mqtt

ap = argparse.ArgumentParser()
ap.add_argument("--max", type=int, default=1440, help="stop after this many messages")
ap.add_argument("--db", default="twin.db")
ap.add_argument("--host", default="localhost")
ap.add_argument("--topic", default="greenhouse/sensors")
a = ap.parse_args()

db = sqlite3.connect(a.db, check_same_thread=False)  # MQTT callbacks run in their own thread
db.execute("DROP TABLE IF EXISTS readings")
db.execute("""CREATE TABLE readings (
    seq INTEGER PRIMARY KEY, ts_sim TEXT,
    air_temp REAL, air_humidity REAL, soil_moisture REAL, light REAL,
    latency_ms REAL)""")
db.commit()

latencies = []
done = False


def on_connect(client, userdata, flags, reason_code, properties):
    print("Connected to broker, waiting for sensor messages ...")
    client.subscribe(a.topic, qos=1)


def on_message(client, userdata, msg):
    global done
    recv_ns = time.time_ns()
    m = json.loads(msg.payload)
    lat = (recv_ns - m["sent_ns"]) / 1e6          # nanoseconds -> milliseconds
    latencies.append(lat)
    db.execute("INSERT OR REPLACE INTO readings VALUES (?,?,?,?,?,?,?)",
               (m["seq"], m["ts_sim"], m["air_temp"], m["air_humidity"],
                m["soil_moisture"], m["light"], lat))
    n = len(latencies)
    if n % 200 == 0:
        db.commit()
        print(f"  received {n} messages (last latency {lat:.2f} ms)")
    if n >= a.max:
        done = True


client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="twin_collector")
client.on_connect = on_connect
client.on_message = on_message
client.connect(a.host, 1883)
client.loop_start()

try:
    while not done:
        time.sleep(0.2)
except KeyboardInterrupt:
    print("stopped by user")

client.loop_stop()
client.disconnect()
db.commit()
db.close()

if latencies:
    s = sorted(latencies)
    p95 = s[int(0.95 * (len(s) - 1))]
    print("\n===== Latency summary =====")
    print(f"messages : {len(s)}")
    print(f"mean     : {statistics.mean(s):.2f} ms")
    print(f"median   : {statistics.median(s):.2f} ms")
    print(f"95th pct : {p95:.2f} ms")
    print(f"max      : {s[-1]:.2f} ms")
    print(f"saved to : {a.db}")
