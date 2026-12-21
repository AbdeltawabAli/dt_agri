"""
Generalization test.

The forecasting model was trained on data from the FIXED-SCHEDULE irrigation policy.
Here we apply it, without retraining, to data from a different policy (THRESHOLD irrigation)
on the same weather, and compare its error with the error on its own policy.

Usage:
    python eval_generalization.py
"""
import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error, mean_squared_error

bundle = joblib.load("forecast_model.joblib")
model, feats, H = bundle["model"], bundle["features"], bundle["horizon"]


def build(df):
    """Same feature recipe as train_forecast.py (sensor readings + actuator states only)."""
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
    mod = df["timestamp"].dt.hour * 60 + df["timestamp"].dt.minute
    f["tod_sin"] = np.sin(2 * np.pi * mod / 1440)
    f["tod_cos"] = np.cos(2 * np.pi * mod / 1440)
    return f


def score(path, label):
    df = pd.read_csv(path, parse_dates=["timestamp"])
    f = build(df)
    y_true = df["soil_moisture_true"].shift(-H)
    ok = f.notna().all(axis=1) & y_true.notna() & (df.index >= 21 * 1440)   # test days only
    p_model = model.predict(f.loc[ok, feats])
    p_base = f.loc[ok, "soil_moisture"].values
    t = y_true[ok].values
    r = lambda p: (mean_absolute_error(t, p), mean_squared_error(t, p) ** 0.5)
    (m_mae, m_rmse), (b_mae, b_rmse) = r(p_model), r(p_base)
    print(f"{label:<34} model RMSE {m_rmse:.3f} | baseline RMSE {b_rmse:.3f} | "
          f"improvement {100 * (1 - m_rmse / b_rmse):.0f}%")
    return m_rmse


print(f"Model trained on the SCHEDULE policy, horizon = {H} min, test days 22-30\n")
a = score("data_schedule.csv", "Same policy (schedule)")
b = score("data_threshold.csv", "Different policy (threshold)")
print(f"\nError increase when the policy changes: {100 * (b / a - 1):.0f}%")
