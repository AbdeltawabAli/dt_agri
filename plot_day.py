"""
Plot one simulated day from the greenhouse data file.

Usage:
    python plot_day.py                      -> day 1 of data_schedule.csv
    python plot_day.py --day 10             -> day 10
    python plot_day.py --file data_threshold.csv --day 5
"""
import argparse
import pandas as pd
import matplotlib
matplotlib.use("Agg")          # draw into a file (no window needed)
import matplotlib.pyplot as plt

ap = argparse.ArgumentParser()
ap.add_argument("--file", default="data_schedule.csv")
ap.add_argument("--day", type=int, default=1, help="day number, starting from 1")
a = ap.parse_args()

df = pd.read_csv(a.file, parse_dates=["timestamp"])
start = (a.day - 1) * 1440
d = df.iloc[start:start + 1440].copy()
hours = (d["timestamp"] - d["timestamp"].iloc[0]).dt.total_seconds() / 3600.0

fig, ax = plt.subplots(3, 1, figsize=(11, 9), sharex=True)

# 1) temperature
ax[0].plot(hours, d["outside_temp"], label="Outside temperature", color="tab:gray")
ax[0].plot(hours, d["air_temp_true"], label="Inside (true)", color="tab:red")
ax[0].plot(hours, d["air_temp"], label="Inside (sensor)", color="tab:orange", alpha=0.5, lw=0.8)
ax[0].set_ylabel("Temperature (C)")
ax[0].legend(loc="upper left")
ax[0].set_title(f"{a.file} - day {a.day}")

# 2) soil moisture + pump
ax[1].plot(hours, d["soil_moisture_true"], label="Soil moisture (true)", color="tab:blue")
ax[1].plot(hours, d["soil_moisture"], label="Soil moisture (sensor)", color="tab:cyan", alpha=0.5, lw=0.8)
ax[1].fill_between(hours, ax[1].get_ylim()[0], ax[1].get_ylim()[1],
                   where=d["pump"] == 1, color="tab:green", alpha=0.2, label="Pump ON")
ax[1].set_ylabel("Soil moisture (%)")
ax[1].legend(loc="upper right")

# 3) humidity + fan
ax[2].plot(hours, d["air_humidity_true"], label="Air humidity (true)", color="tab:purple")
ax[2].plot(hours, d["air_humidity"], label="Air humidity (sensor)", color="tab:pink", alpha=0.5, lw=0.8)
ax[2].fill_between(hours, ax[2].get_ylim()[0], ax[2].get_ylim()[1],
                   where=d["fan"] == 1, color="tab:orange", alpha=0.15, label="Fan ON")
ax[2].set_ylabel("Humidity (%)")
ax[2].set_xlabel("Hour of day")
ax[2].set_xticks(range(0, 25, 3))
ax[2].legend(loc="upper right")

plt.tight_layout()
out = f"day_{a.day}.png"
plt.savefig(out, dpi=130)
print("saved", out)
