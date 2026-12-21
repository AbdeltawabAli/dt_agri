"""
Closed-loop experiment: the digital twin controls the irrigation.

Three controllers run on the SAME 30-day weather (same seed), each in its own simulated greenhouse:
  1. schedule  : fixed timetable (15 min at 06:00 and 18:00)
  2. threshold : pump ON below 25 %, OFF above 32 %
  3. twin      : every 15 minutes the digital twin asks its forecasting model
                 "if I run the pump for m minutes in the next hour, what will the soil moisture
                 be in 60 minutes?" for several candidate values of m, picks the SMALLEST m that
                 keeps the forecast above the target, runs the pump for the first 15 minutes of
                 that plan, then re-plans (receding-horizon / model-predictive control).

The twin sees ONLY noisy sensor readings. Results are scored on the hidden TRUE soil moisture,
over the test days 22-30 (the model was trained on days 1-21 of the open-loop data).

Simplification (stated in the paper): in this closed-loop experiment sensors have noise but no
injected faults.

Usage:
    python closed_loop.py
    python closed_loop.py --target 27 --seed 42
"""
import argparse

import joblib
import numpy as np
import pandas as pd

from greenhouse_sim import GreenhouseSimulator, SchedulePolicy, ThresholdPolicy

ap = argparse.ArgumentParser()
ap.add_argument("--days", type=int, default=30)
ap.add_argument("--seed", type=int, default=42)
ap.add_argument("--target", type=float, default=27.0, help="twin keeps forecast soil moisture above this")
ap.add_argument("--model", default="forecast_model_v2.joblib")
ap.add_argument("--stress", type=float, default=25.0, help="soil moisture below this = plant stress")
ap.add_argument("--every", type=int, default=15, help="twin decision interval (minutes)")
ap.add_argument("--min_run", type=int, default=0, help="minimum pump run (minutes) once the twin decides to irrigate")
ap.add_argument("--only", default="all", help="run only one controller: schedule | threshold | twin")
a = ap.parse_args()

H = 60
DECISION_EVERY = a.every           # minutes between twin decisions
CANDIDATES = [0, 5, 10, 15, 20, 25, 30, 40, 50, 60]   # planned pump minutes in the next hour
FLOW_L_PER_MIN = 40.0
NOISE_SD = {"soil": 0.25, "temp": 0.15, "hum": 0.8, "light": 8.0}

bundle = joblib.load(a.model)
model, FEATS = bundle["model"], bundle["features"]


def build_last_row(win):
    """Same feature recipe as train_forecast_v2.py, evaluated on the newest row of a window."""
    f = pd.DataFrame(index=win.index)
    for col in ["soil_moisture", "air_temp", "air_humidity", "light"]:
        f[col] = win[col].rolling(5, min_periods=1).median()
    for lag in [10, 30, 60, 120]:
        f[f"soil_lag{lag}"] = f["soil_moisture"].shift(lag)
        f[f"temp_lag{lag}"] = f["air_temp"].shift(lag)
    f["soil_trend_30"] = f["soil_moisture"] - f["soil_lag30"]
    f["pump"] = win["pump"]
    f["fan"] = win["fan"]
    f["pump_min_last120"] = win["pump"].rolling(120, min_periods=1).sum()
    return f.iloc[[-1]]


class TwinPolicy:
    """Digital-twin controller (what-if search over irrigation plans)."""
    name = "twin"

    def __init__(self, target):
        self.target = target
        self.pump = 0
        self.fan = 0
        self.run_left = 0            # minutes of pump run still to execute
        self.decisions = 0

    def act(self, minute_of_day, soil, t_in, hist=None, step=0):
        # thermostat fan (same rule as the other controllers)
        self.fan = int(t_in > 34.0) if not self.fan else int(t_in > 32.0)
        if hist is not None and len(hist) >= 130 and step % DECISION_EVERY == 0:
            base = build_last_row(hist.iloc[-130:])
            if base.notna().all(axis=None):
                X = pd.concat([base] * len(CANDIDATES), ignore_index=True)
                X["plan_pump_next"] = CANDIDATES
                X["plan_fan_next"] = float(H * self.fan)     # assume fan keeps its current state
                pred = model.predict(X[FEATS])
                chosen = CANDIDATES[-1]
                for m, p in zip(CANDIDATES, pred):
                    if p >= self.target:
                        chosen = m
                        break
                self.run_left = min(chosen, DECISION_EVERY)
                if chosen > 0:
                    self.run_left = max(self.run_left, a.min_run)   # avoid very short pump cycles
                self.decisions += 1
        self.pump = int(self.run_left > 0)
        if self.run_left > 0:
            self.run_left -= 1
        return self.pump, self.fan


def run(policy_name):
    sim = GreenhouseSimulator(days=a.days, policy="schedule", seed=a.seed)
    rng_sensor = np.random.default_rng(a.seed + 1)
    n = a.days * 1440
    t_out, rh_out, solar = sim._weather(n)
    pol = {"schedule": SchedulePolicy(), "threshold": ThresholdPolicy(),
           "twin": TwinPolicy(a.target)}[policy_name]

    t_in = np.zeros(n); rh_in = np.zeros(n); soil = np.zeros(n)
    pump = np.zeros(n, dtype=int); fan = np.zeros(n, dtype=int)
    t_in[0], rh_in[0], soil[0] = t_out[0] + 2, 45.0, 30.0
    # noisy sensor readings (what the controllers see)
    s_soil = np.zeros(n); s_temp = np.zeros(n); s_hum = np.zeros(n); s_light = np.zeros(n)
    s_soil[0], s_temp[0], s_hum[0], s_light[0] = soil[0], t_in[0], rh_in[0], 0.0
    hist_cols = np.zeros((n, 6))      # soil, temp, hum, light, pump, fan
    use_hist = policy_name == "twin"

    for i in range(1, n):
        mod = i % 1440
        if use_hist:
            hist = None
            if i % DECISION_EVERY == 0 and i >= 130:      # build the history window only when a decision is due
                hist = pd.DataFrame(hist_cols[i - 130:i],
                                    columns=["soil_moisture", "air_temp", "air_humidity", "light", "pump", "fan"])
            p, f = pol.act(mod, s_soil[i - 1], s_temp[i - 1], hist, i)
        else:
            p, f = pol.act(mod, s_soil[i - 1], s_temp[i - 1])
        pump[i], fan[i] = p, f

        # ---- same physics as greenhouse_sim.py ----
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

        # ---- sensors ----
        s_soil[i] = soil[i] + rng_sensor.normal(0, NOISE_SD["soil"])
        s_temp[i] = t_in[i] + rng_sensor.normal(0, NOISE_SD["temp"])
        s_hum[i] = rh_in[i] + rng_sensor.normal(0, NOISE_SD["hum"])
        s_light[i] = solar[i] + rng_sensor.normal(0, NOISE_SD["light"])
        hist_cols[i] = [s_soil[i], s_temp[i], s_hum[i], s_light[i], p, f]

    return pd.DataFrame({"soil_true": soil, "t_in": t_in, "pump": pump, "fan": fan})


rows = []
runs = {}
for name in (["schedule", "threshold", "twin"] if a.only == "all" else [a.only]):
    print(f"running {name} ...", flush=True)
    df = run(name)
    runs[name] = df
    test = df.iloc[21 * 1440:]
    rows.append({
        "Controller": name,
        "Water (L)": test["pump"].sum() * FLOW_L_PER_MIN,
        "Stress min (<%g%%)" % a.stress: int((test["soil_true"] < a.stress).sum()),
        "Over-wet min (>35%)": int((test["soil_true"] > 35).sum()),
        "Mean soil (%)": round(test["soil_true"].mean(), 2),
        "Min soil (%)": round(test["soil_true"].min(), 2),
        "Pump starts": int(((test["pump"].diff() == 1)).sum()),
    })

res = pd.DataFrame(rows)
print(f"\nClosed-loop results on test days 22-30 (target for twin = {a.target}%)\n")
print(res.to_string(index=False))
res.to_csv("closed_loop_results.csv", index=False)
pd.concat({k: v.iloc[21 * 1440:].reset_index(drop=True) for k, v in runs.items()}, axis=1) \
    .to_csv("closed_loop_traces.csv", index=False)
print("\nsaved: closed_loop_results.csv, closed_loop_traces.csv")
