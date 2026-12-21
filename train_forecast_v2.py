"""
The "brain" of the digital twin, part 2: PLAN-CONDITIONED (what-if) forecasting.

Idea
  Soil moisture one hour from now depends on whether the pump will run during that hour.
  A model that is not told the plan has to guess the farm's irrigation habits, and fails
  when the habits change (see eval_generalization.py).
  Here the model receives the PLANNED pump and fan minutes of the next hour as inputs, so it
  answers: "if I run the pump for X minutes, what will the soil moisture be in 60 minutes?"
  This is exactly how a digital twin is used to test irrigation plans before applying them.

Experiments (all scored against the hidden TRUE soil moisture, test days 22-30)
  1. Persistence baseline
  2. Gradient Boosting WITHOUT plan, trained on both policies
  3. Gradient Boosting WITH plan, trained on the schedule policy only  (cross-policy test)
  4. Gradient Boosting WITH plan, trained on both policies

Usage:
    python train_forecast_v2.py
"""
import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error

H = 60
TRAIN_DAYS = 21
POLICIES = ["schedule", "threshold"]


def build(df, plan):
    f = pd.DataFrame(index=df.index)
    for col in ["soil_moisture", "air_temp", "air_humidity", "light"]:
        f[col] = df[col].rolling(5, min_periods=1).median()
    for lag in [10, 30, 60, 120]:
        f[f"soil_lag{lag}"] = f["soil_moisture"].shift(lag)
        f[f"temp_lag{lag}"] = f["air_temp"].shift(lag)
    f["soil_trend_30"] = f["soil_moisture"] - f["soil_lag30"]
    f["pump"] = df["pump"]
    f["fan"] = df["fan"]
    f["pump_min_last120"] = df["pump"].rolling(120, min_periods=1).sum()
    if plan:   # planned actuator minutes in the NEXT hour (what-if inputs)
        f["plan_pump_next"] = df["pump"][::-1].rolling(H, min_periods=1).sum()[::-1].shift(-1)
        f["plan_fan_next"] = df["fan"][::-1].rolling(H, min_periods=1).sum()[::-1].shift(-1)
    return f


def load(policy, plan):
    df = pd.read_csv(f"data_{policy}.csv", parse_dates=["timestamp"])
    f = build(df, plan)
    y_sensor = df["soil_moisture"].shift(-H)
    y_true = df["soil_moisture_true"].shift(-H)
    ok = f.notna().all(axis=1) & y_sensor.notna() & y_true.notna()
    train = ok & (df.index < TRAIN_DAYS * 1440)
    test = ok & (df.index >= TRAIN_DAYS * 1440)
    return f, y_sensor, y_true, train, test


def fit(train_policies, plan):
    X, Y = [], []
    for p in train_policies:
        f, ys, yt, tr, te = load(p, plan)
        X.append(f[tr]); Y.append(ys[tr])
    m = HistGradientBoostingRegressor(max_iter=300, learning_rate=0.06, random_state=0)
    return m.fit(pd.concat(X), pd.concat(Y))


def score(model, policy, plan, persistence=False):
    f, ys, yt, tr, te = load(policy, plan)
    truth = yt[te].values
    pred = f.loc[te, "soil_moisture"].values if persistence else model.predict(f[te])
    return mean_squared_error(truth, pred) ** 0.5, mean_absolute_error(truth, pred)


rows = []
rows.append(("Persistence baseline",
             *[score(None, p, False, True)[0] for p in POLICIES]))

m = fit(POLICIES, plan=False)
rows.append(("GB, no plan, trained on both policies",
             *[score(m, p, False)[0] for p in POLICIES]))

m = fit(["schedule"], plan=True)
rows.append(("GB + plan, trained on schedule only",
             *[score(m, p, True)[0] for p in POLICIES]))

m = fit(POLICIES, plan=True)
rows.append(("GB + plan, trained on both policies",
             *[score(m, p, True)[0] for p in POLICIES]))
f, *_ = load("schedule", True)
joblib.dump({"model": m, "features": list(f.columns), "horizon": H}, "forecast_model_v2.joblib")

res = pd.DataFrame(rows, columns=["Model", "RMSE on schedule (%)", "RMSE on threshold (%)"]).round(3)
print("\nRMSE vs hidden TRUE soil moisture, test days 22-30 (lower is better)\n")
print(res.to_string(index=False))
res.to_csv("forecast_results_v2.csv", index=False)
print("\nsaved: forecast_results_v2.csv, forecast_model_v2.joblib")
