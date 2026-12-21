"""
Virtual sensors -> MQTT broker.

Reads the simulated greenhouse data and publishes one JSON message per simulated
minute on the topic  greenhouse/sensors  . Only SENSOR readings are sent (noisy,
possibly faulty) - never the hidden "true" values, exactly like a real farm.

Each message carries 'sent_ns' (send time) so the receiver can measure latency.

Usage:
    python sensor_publisher.py                    # 1 simulated day, 60 msgs/second
    python sensor_publisher.py --rows 5000 --rate 200
"""
import argparse
import json
import time

import pandas as pd
import paho.mqtt.client as mqtt

ap = argparse.ArgumentParser()
ap.add_argument("--file", default="data_schedule.csv")
ap.add_argument("--rows", type=int, default=1440, help="how many simulated minutes to send")
ap.add_argument("--rate", type=float, default=60.0, help="messages per real second")
ap.add_argument("--host", default="localhost")
ap.add_argument("--topic", default="greenhouse/sensors")
a = ap.parse_args()

df = pd.read_csv(a.file).iloc[: a.rows]

client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="virtual_sensors")
client.connect(a.host, 1883)
client.loop_start()

print(f"Publishing {len(df)} messages to '{a.topic}' at {a.rate:g} msg/s ...")
period = 1.0 / a.rate
next_time = time.perf_counter()
for seq, row in enumerate(df.itertuples(index=False)):
    msg = {
        "seq": seq,
        "ts_sim": row.timestamp,
        "air_temp": row.air_temp,
        "air_humidity": row.air_humidity,
        "soil_moisture": row.soil_moisture,
        "light": row.light,
        "sent_ns": time.time_ns(),
    }
    client.publish(a.topic, json.dumps(msg), qos=1)
    next_time += period
    delay = next_time - time.perf_counter()
    if delay > 0:
        time.sleep(delay)

client.loop_stop()
client.disconnect()
print("done.")
