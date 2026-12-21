"""
The "brain" of the digital twin, part 1: soil-moisture forecasting.

Task   : predict the soil moisture 60 minutes ahead.
Inputs : ONLY what the twin can see in reality - noisy sensor readings, their recent
         history, the pump/fan state, and the time of day. Hidden true values are never used
         as inputs.
Target : the sensor reading 60 min ahead (what exists in reality).
Scoring: against the hidden TRUE soil moisture 60 min ahead. We can do this only because
         the farm is simulated - this is a real advantage of a simulation study.

Split  : chronological. Days 1-21 = training, days 22-30 = test (the test period contains
         the hottest days of the month, so it is a hard, honest test).

Usage:
    python train_forecast.py
    python train_forecast.py --horizon 30
"""
import argparse
import time

import joblib
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error

ap = argparse.ArgumentParser()
ap.add_argument("--file", default="data_schedule.csv")
ap.add_argument("--horizon", type=int, default=60, help="minutes ahead to predict")
ap.add_argument("--train_days", type=int, default=21)
a = ap.parse_args()
H = a.horizon

df = pd.read_csv(a.file, parse_dates=["timestamp"])

# ---------------- features (built only from sensor readings and actuator states) ----------------
f = pd.DataFrame(index=df.index)
for col in ["soil_moisture", "air_temp", "air_humidity", "light"]:
    f[col] = df[col].rolling(5, min_periods=1).median()        # light smoothing against spikes
for lag in [10, 30, 60, 120]:
    f[f"soil_lag{lag}"] = f["soil_moisture"].shift(lag)
    f[f"temp_lag{lag}"] = f["air_temp"].shift(lag)
f["soil_trend_30"] = f["soil_moisture"] - f["soil_lag30"]
f["pump"] = df["pump"]
f["fan"] = df["fan"]
f["pump_min_last120"] = df["pump"].rolling(120, min_periods=1).sum()
minute_of_day = df["timestamp"].dt.hour * 60 + df["timestamp"].dt.minute
f["tod_sin"] = np.sin(2 * np.pi * minute_of_day / 1440)
f["tod_cos"] = np.cos(2 * np.pi * minute_of_day / 1440)

# targets
y_sensor = df["soil_moisture"].shift(-H)          # what is available in reality
y_true = df["soil_moisture_true"].shift(-H)       # hidden truth (evaluation only)

ok = f.notna().all(axis=1) & y_sensor.notna() & y_true.notna()
split = a.train_days * 1440
train = ok & (df.index < split)
test = ok & (df.index >= split)
print(f"features: {f.shape[1]} | train rows: {train.sum():,} | test rows: {test.sum():,} | horizon: {H} min\n")

# ---------------- models ----------------
models = {
    "Persistence (baseline)": None,
    "Ridge regression": Ridge(alpha=1.0),
    "Random Forest": RandomForestRegressor(n_estimators=150, min_samples_leaf=5, n_jobs=-1, random_state=0),
    "Gradient Boosting": HistGradientBoostingRegressor(max_iter=300, learning_rate=0.06, random_state=0),
}

rows, preds = [], {}
for name, m in models.items():
    t0 = time.time()
    if m is None:
        p = f.loc[test, "soil_moisture"].values            # "tomorrow = today"
        fit_s = 0.0
    else:
        m.fit(f.loc[train], y_sensor[train])
        fit_s = time.time() - t0
        p = m.predict(f.loc[test])
    preds[name] = p
    truth = y_true[test].values
    mae = mean_absolute_error(truth, p)
    rmse = mean_squared_error(truth, p) ** 0.5
    rows.append((name, mae, rmse, fit_s))

res = pd.DataFrame(rows, columns=["Model", "MAE (%)", "RMSE (%)", "Train time (s)"]).round(3)
print("Error vs hidden TRUE soil moisture, test days (lower is better):\n")
print(res.to_string(index=False))

best_name = res.iloc[1:].sort_values("RMSE (%)").iloc[0]["Model"]
best = models[best_name]
joblib.dump({"model": best, "features": list(f.columns), "horizon": H}, "forecast_model.joblib")
res.to_csv("forecast_results.csv", index=False)
print(f"\nBest model: {best_name}  -> saved to forecast_model.joblib")

# ---------------- plot: hottest test day ----------------
test_idx = np.where(test.values)[0]
day = (df.loc[test, "outside_temp"].groupby((df.loc[test].index // 1440)).max()).idxmax()
mask = (df.loc[test].index // 1440) == day
fig, ax = plt.subplots(figsize=(11, 4.5))
hrs = np.arange(mask.sum()) / 60.0
ax.plot(hrs, y_true[test].values[mask], label="True soil moisture", color="tab:blue", lw=2)
ax.plot(hrs, preds["Persistence (baseline)"][mask], label="Persistence", color="gray", lw=1)
ax.plot(hrs, preds[best_name][mask], label=f"{best_name}", color="tab:red", lw=1.4)
ax.set_xlabel(f"Hour of day (day {day + 1}, target = soil moisture {H} min ahead)")
ax.set_ylabel("Soil moisture (%)")
ax.set_xticks(range(0, 25, 3))
ax.legend()
ax.set_title(f"{H}-minute-ahead forecast on the hottest test day")
plt.tight_layout()
plt.savefig("forecast_day.png", dpi=130)
print("plot saved -> forecast_day.png")
