"""
Digital-twin controller logic (the "brain"), shared by the live MQTT twin.

Every `every` minutes the twin asks its forecasting model: "if I run the pump for m minutes in
the next hour, what will the soil moisture be in 60 minutes?" for several candidate values of m,
picks the smallest m whose forecast stays above the target, runs the pump for the first
`every` minutes of that plan (at least `min_run` minutes), then re-plans.
"""
import pandas as pd

H = 60
CANDIDATES = [0, 5, 10, 15, 20, 25, 30, 40, 50, 60]
COLS = ["soil_moisture", "air_temp", "air_humidity", "light", "pump", "fan"]


def build_last_row(win):
    """Feature recipe of train_forecast_v2.py (without the plan), evaluated on the newest row."""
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


class TwinController:
    def __init__(self, model, feats, target=27.0, every=15, min_run=15):
        self.model, self.feats = model, feats
        self.target, self.every, self.min_run = target, every, min_run
        self.pump = 0
        self.fan = 0
        self.run_left = 0

    def decide(self, step, last_temp, rows):
        """Command for minute `step`. rows[k] = [soil, temp, hum, light, pump, fan] of minute k
        (rows holds minutes 0 .. step-1). Returns (pump, fan, took_a_planning_decision)."""
        # thermostat fan with hysteresis
        self.fan = int(last_temp > 34.0) if not self.fan else int(last_temp > 32.0)
        decided = False
        if step >= 130 and step % self.every == 0:
            hist = pd.DataFrame(rows[step - 130:step], columns=COLS)
            base = build_last_row(hist)
            if base.notna().all(axis=None):
                X = pd.concat([base] * len(CANDIDATES), ignore_index=True)
                X["plan_pump_next"] = CANDIDATES
                X["plan_fan_next"] = float(H * self.fan)
                pred = self.model.predict(X[self.feats])
                chosen = CANDIDATES[-1]
                for m, p in zip(CANDIDATES, pred):
                    if p >= self.target:
                        chosen = m
                        break
                self.run_left = min(chosen, self.every)
                if chosen > 0:
                    self.run_left = max(self.run_left, self.min_run)
                decided = True
        self.pump = int(self.run_left > 0)
        if self.run_left > 0:
            self.run_left -= 1
        return self.pump, self.fan, decided
