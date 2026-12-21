# Greenhouse Digital Twin

A Python simulation of irrigation in an arid-region greenhouse. It compares a fixed watering schedule, a soil-moisture threshold, and a digital-twin controller that uses 60-minute soil-moisture forecasts to choose a pump plan. It uses synthetic sensor readings and does not control real hardware.

## Set up

Use Python 3.10 or later. From the repository folder, create a virtual environment:

```sh
python -m venv .venv
```

Activate it with `.venv\Scripts\activate` in Windows Command Prompt or `source .venv/bin/activate` on macOS and Linux. Then run:

```sh
python -m pip install -r requirements.txt
```

## Run the offline experiment

On Windows, run `run_all.bat`. On macOS or Linux, run the same steps in order:

```sh
python greenhouse_sim.py --policy schedule --out data_schedule.csv
python greenhouse_sim.py --policy threshold --out data_threshold.csv
python train_forecast.py
python eval_generalization.py
python train_forecast_v2.py
python closed_loop.py --min_run 15
```

Each default simulation covers 30 days. Forecast errors are scored against the simulator's hidden soil moisture on days 22–30. The control experiment reports water use, minutes below the soil-moisture stress threshold, and pump starts. Water use assumes a 40 L/min pump. Outputs are written to the repository folder and can be regenerated from source.

Run `python plot_day.py --day 1` for a daily plot or `python run_seeds.py --min_run 15` to compare controllers across five weather seeds.

## Run the MQTT demos

Start a local Mosquitto broker on port 1883. Keep it on localhost: these scripts do not configure authentication or TLS.

- **Live control:** After training v2, run `python live_twin.py` in one terminal, then `python live_plant.py --days 1` in another. The simulated plant sends sensor readings and waits for pump and fan commands. On Windows, `run_live.bat` runs the default 30-day demo.
- **Sensor logging:** As a separate demo, run `python twin_collector.py --db demo-readings.db` in one terminal, then `python sensor_publisher.py` in another. The collector replaces the `readings` table in the selected local database; use a scratch file.

## Project map

| Files | Purpose |
| --- | --- |
| `greenhouse_sim.py`, `plot_day.py` | Simulate weather, greenhouse conditions, and sensor faults; plot a day |
| `train_forecast.py`, `eval_generalization.py`, `train_forecast_v2.py` | Train baseline and plan-aware forecasts and test how they transfer across irrigation policies |
| `closed_loop.py`, `run_seeds.py`, `twin_core.py` | Compare control strategies, repeat the experiment, and implement the live controller |
| `live_plant.py`, `live_twin.py` | Exchange simulated sensor readings and commands over MQTT |
| `sensor_publisher.py`, `twin_collector.py` | Replay synthetic readings and log them to SQLite |

The greenhouse model is not calibrated against real farm data. The controller tests use sensor noise without injected faults, and local MQTT timings do not represent field network latency.
