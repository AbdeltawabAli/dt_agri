"""
Greenhouse simulator (the "physical twin" side) for an arid-region digital twin.

Layers
  1. Process model : outside weather + greenhouse air temperature, humidity, soil moisture
  2. Actuators     : irrigation pump, ventilation fan
  3. Sensor layer  : noisy readings + injected faults (spike / stuck / drift) with labels
  4. Policies      : "schedule" (fixed timetable) and "threshold" (reactive on soil moisture)

Time step is 1 minute. All randomness is seeded for reproducibility.
"""
import argparse
import numpy as np
import pandas as pd

DT_MIN = 1.0  # minutes per step


# --------------------------------------------------------------------------
# Irrigation / ventilation policies
# --------------------------------------------------------------------------
class SchedulePolicy:
    """Fixed timetable: pump ON for 15 min at 06:00 and 18:00. Fan ON above 34 C."""
    name = "schedule"

    def __init__(self):
        self.pump = 0
        self.fan = 0

    def act(self, minute_of_day, soil, t_in):
        self.pump = int((360 <= minute_of_day < 375) or (1080 <= minute_of_day < 1095))
        self.fan = int(t_in > 34.0) if not self.fan else int(t_in > 32.0)
        return self.pump, self.fan


class ThresholdPolicy:
    """Reactive: pump ON when soil < 25 % until it reaches 32 %. Fan ON above 34 C."""
    name = "threshold"

    def __init__(self, low=25.0, high=32.0):
        self.low, self.high = low, high
        self.pump = 0
        self.fan = 0

    def act(self, minute_of_day, soil, t_in):
        if self.pump == 0 and soil < self.low:
            self.pump = 1
        elif self.pump == 1 and soil >= self.high:
            self.pump = 0
        self.fan = int(t_in > 34.0) if not self.fan else int(t_in > 32.0)
        return self.pump, self.fan


# --------------------------------------------------------------------------
# Simulator
# --------------------------------------------------------------------------
class GreenhouseSimulator:
    def __init__(self, days=30, policy="schedule", seed=42,
                 mean_outside_temp=30.0, fault_rate=0.01):
        self.days = days
        self.rng = np.random.default_rng(seed)
        self.policy = SchedulePolicy() if policy == "schedule" else ThresholdPolicy()
        self.mean_outside_temp = mean_outside_temp
        self.fault_rate = fault_rate

    # ---- weather ----
    def _weather(self, n):
        t = np.arange(n) * DT_MIN
        hour = (t / 60.0) % 24
        # slow day-to-day variation in mean temperature (AR(1) per day)
        daily = np.zeros(self.days)
        for d in range(1, self.days):
            daily[d] = 0.8 * daily[d - 1] + self.rng.normal(0, 1.2)
        # heatwave episodes (3-5 days, +5 C) and cool spells (2-3 days, -4 C), common in arid climates
        for _ in range(max(1, self.days // 10)):
            d0 = int(self.rng.integers(0, max(1, self.days - 5)))
            daily[d0:d0 + int(self.rng.integers(3, 6))] += 5.0
        for _ in range(max(1, self.days // 15)):
            d0 = int(self.rng.integers(0, max(1, self.days - 3)))
            daily[d0:d0 + int(self.rng.integers(2, 4))] -= 4.0
        day_idx = (t // 1440).astype(int)
        base = self.mean_outside_temp + daily[day_idx]
        # smooth short-term noise
        noise = np.convolve(self.rng.normal(0, 0.25, n), np.ones(30) / 30, mode="same")
        t_out = base + 7.0 * np.sin(2 * np.pi * (hour - 9.0) / 24.0) + noise
        cloud = np.clip(1.0 - np.abs(np.convolve(self.rng.normal(0, 0.08, n),
                                                  np.ones(60) / 60, mode="same")) * 3, 0.6, 1.0)
        solar = np.clip(900.0 * np.sin(np.pi * (hour - 6.0) / 12.0), 0, None) * cloud  # W/m2
        rh_out = np.clip(38.0 - 16.0 * np.sin(2 * np.pi * (hour - 9.0) / 24.0)
                         + np.convolve(self.rng.normal(0, 1.0, n), np.ones(30) / 30, mode="same") * 3,
                         8.0, 85.0)
        return t_out, rh_out, solar

    # ---- sensor faults ----
    def _inject_faults(self, readings, ranges):
        """readings: dict name -> ndarray. Returns faulty copy and label arrays."""
        n = len(next(iter(readings.values())))
        out = {k: v.copy() for k, v in readings.items()}
        label = np.zeros(n, dtype=int)
        fault_type = np.array([""] * n, dtype=object)
        n_events = int(n * self.fault_rate / 20)  # each event ~20 steps long on average
        names = list(readings.keys())
        for _ in range(n_events):
            name = names[self.rng.integers(len(names))]
            start = int(self.rng.integers(60, n - 200))
            kind = self.rng.choice(["spike", "stuck", "drift"])
            lo, hi = ranges[name]
            if kind == "spike":
                length = int(self.rng.integers(1, 4))
                out[name][start:start + length] += self.rng.choice([-1, 1]) * (hi - lo) * 0.5
            elif kind == "stuck":
                length = int(self.rng.integers(20, 80))
                out[name][start:start + length] = out[name][start]
            else:
                length = int(self.rng.integers(60, 180))
                out[name][start:start + length] += np.linspace(0, (hi - lo) * 0.25, length)
            label[start:start + length] = 1
            fault_type[start:start + length] = kind
        return out, label, fault_type

    # ---- main loop ----
    def run(self):
        n = self.days * 1440
        t_out, rh_out, solar = self._weather(n)

        t_in = np.zeros(n); rh_in = np.zeros(n); soil = np.zeros(n)
        pump = np.zeros(n, dtype=int); fan = np.zeros(n, dtype=int)
        t_in[0], rh_in[0], soil[0] = t_out[0] + 2, 45.0, 30.0
        et = np.zeros(n)

        for i in range(1, n):
            mod = i % 1440
            p, f = self.policy.act(mod, soil[i - 1], t_in[i - 1])
            pump[i], fan[i] = p, f

            # air temperature (first-order thermal model)
            k_env = 0.010 + 0.060 * f            # envelope + fan exchange (1/min)
            dT = k_env * (t_out[i] - t_in[i - 1]) + 4.5e-5 * solar[i]  # envelope exchange + solar gain
            t_in[i] = t_in[i - 1] + DT_MIN * dT + self.rng.normal(0, 0.01)

            # evapotranspiration depends on radiation, air temperature and soil water
            water_factor = np.clip(soil[i - 1] / 30.0, 0.2, 1.2)
            et[i] = 0.012 * (0.2 + 0.8 * solar[i] / 1000.0) * (max(t_in[i - 1], 5.0) / 30.0) * water_factor

            # soil moisture (% volumetric): irrigation adds, ET removes, drainage above field capacity
            s = soil[i - 1] + DT_MIN * (0.25 * p - et[i])
            if s > 40.0:
                s = 40.0 + (s - 40.0) * 0.2
            soil[i] = np.clip(s, 5.0, 45.0)

            # air humidity: relax toward outside RH (temperature-corrected) + transpiration + irrigation
            rh_target = rh_out[i] * np.exp(-0.04 * (t_in[i] - t_out[i])) + 120.0 * et[i] + 6.0 * p
            k_h = 0.02 + 0.05 * f
            rh_in[i] = np.clip(rh_in[i - 1] + k_h * (rh_target - rh_in[i - 1]), 5.0, 98.0)

        # sensor layer (noise + faults)
        clean = {"air_temp": t_in, "air_humidity": rh_in, "soil_moisture": soil, "light": solar}
        noise_sd = {"air_temp": 0.15, "air_humidity": 0.8, "soil_moisture": 0.25, "light": 8.0}
        noisy = {k: v + self.rng.normal(0, noise_sd[k], n) for k, v in clean.items()}
        ranges = {"air_temp": (10, 50), "air_humidity": (0, 100), "soil_moisture": (0, 50), "light": (0, 1000)}
        faulty, label, ftype = self._inject_faults(noisy, ranges)

        ts = pd.date_range("2026-06-01", periods=n, freq="min")
        df = pd.DataFrame({
            "timestamp": ts,
            "outside_temp": t_out.round(3),
            "outside_humidity": rh_out.round(3),
            "air_temp_true": t_in.round(3),
            "air_humidity_true": rh_in.round(3),
            "soil_moisture_true": soil.round(3),
            "light_true": solar.round(2),
            "air_temp": faulty["air_temp"].round(3),
            "air_humidity": faulty["air_humidity"].round(3),
            "soil_moisture": faulty["soil_moisture"].round(3),
            "light": faulty["light"].round(2),
            "pump": pump,
            "fan": fan,
            "is_fault": label,
            "fault_type": ftype,
        })
        return df


def water_used_litres(df, area_m2=100.0, flow_l_per_min=40.0):
    """Water volume = pump-on minutes x flow rate (simple, documented assumption)."""
    return float(df["pump"].sum() * flow_l_per_min)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--policy", choices=["schedule", "threshold"], default="schedule")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default="greenhouse_data.csv")
    a = ap.parse_args()
    df = GreenhouseSimulator(days=a.days, policy=a.policy, seed=a.seed).run()
    df.to_csv(a.out, index=False)
    print(f"saved {len(df):,} rows -> {a.out}")
