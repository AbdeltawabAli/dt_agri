# Greenhouse Digital Twin

A simulated greenhouse that forecasts soil moisture one hour ahead and uses the forecast to decide when to irrigate. It compares three watering strategies in Python and shows simulated greenhouse conditions, pump activity, and ventilation in Blender. The readings are synthetic; no physical sensors or equipment are connected.

[![Blender greenhouse during a simulated heat wave, with the pump and fan running.](dg/greenhouse-preview.jpg)](dg/greenhouse_demo.mp4)

[Watch the standalone heat-wave demo (70 s)](dg/greenhouse_demo.mp4) · [Watch five simulated days over MQTT (75 s)](dg/greenhouse_5days.mp4) · [دليل التشغيل بالعربي (PDF)](greenhouse-run-guide-ar.pdf)

## What it does

- Simulates greenhouse weather, indoor temperature, humidity, light, and soil moisture at one-minute intervals. The data generator can add sensor noise and faults.
- Compares fixed-schedule irrigation, moisture-threshold irrigation, and a controller that tests different pump runtimes against a soil-moisture forecast.
- Runs the plant and controller as separate Python processes over a local MQTT broker. Blender can subscribe to the same simulated readings and display the pump, fan, and conditions as they change.
- Provides a separate sensor replay demo that logs readings to SQLite, plus CSV outputs and plots for inspecting the offline experiments.

## How it works

```mermaid
flowchart LR
    Plant[Simulated greenhouse] -->|Sensor readings| MQTT[Local MQTT broker]
    MQTT -->|Readings and recent history| Twin[Python twin controller]
    Twin -->|Pump and fan commands| MQTT
    MQTT -->|Next-minute commands| Plant
    MQTT -->|Sensor stream| View[Blender 3D view]
```

1. **Simulate and publish.** The plant publishes soil moisture, air temperature, humidity, light, and the current pump and fan states on `greenhouse/sensors`.
2. **Forecast.** The live controller uses a histogram gradient-boosting model trained on synthetic data from the schedule and threshold policies. It combines recent sensor history with proposed pump and fan runtimes to predict soil moisture 60 simulated minutes ahead.
3. **Choose a pump plan.** After the history fills, the controller replans every 15 simulated minutes by default. It picks the smallest candidate pump runtime that meets the default 27% forecast target, or the largest candidate if none do. It applies the current part of the plan subject to its minimum-run setting. The fan uses separate temperature thresholds, not the ML forecast.
4. **Send and visualize.** The twin publishes the next minute's pump and fan commands on `greenhouse/commands`. Blender listens to the sensor stream; it displays the state but does not decide the commands. The standalone heat-wave clip instead uses a simpler self-contained Blender model.

## Simulation plots

### One-hour moisture forecast on the hottest test day

[![Day 24 forecast plot comparing simulated true soil moisture, a persistence baseline, and a gradient-boosting forecast.](forecast_day.png)](forecast_day.png)

This plot comes from the first forecasting experiment, before irrigation-plan inputs were added. It compares the forecasts against the simulator's hidden soil-moisture values, which the model does not see as inputs.

### Fixed-schedule greenhouse traces

Both plots show temperature, soil moisture, and humidity, with pump and fan activity marked. Click either plot to see its full-size version.

| Day 1 | Day 24 (hottest forecast test day) |
| :---: | :---: |
| [![Day 1 temperature, soil moisture, and humidity traces.](day_1.png)](day_1.png) | [![Day 24 temperature, soil moisture, and humidity traces.](day_24.png)](day_24.png) |

For tabular results, see [forecast comparisons](forecast_results_v2.csv), [closed-loop results](closed_loop_results.csv), and [five-seed summary with a 15-minute minimum pump run](summary_mean_std_minrun15.csv). The closed-loop comparison tracks simulated water use, time below the 25% soil-moisture stress threshold by default, and pump starts. It assumes a 40 L/min pump; this is not measured water use.

## Tech stack and requirements

| Tool | What it does | When you need it |
| --- | --- | --- |
| Python 3.10+ with NumPy and pandas | Simulation and time-series features | Python workflows |
| scikit-learn, joblib, Matplotlib | Model training and storage, results, and plots | Python workflows |
| Mosquitto and Paho MQTT 2.x | Local messaging between plant, controller, and viewer | Live control, sensor replay, or live Blender view |
| SQLite (Python standard library) | Stores replayed sensor readings | Sensor replay only |
| Blender 5.2 and `bpy` | 3D scene, animations, and on-screen readings | Blender demos only |

## Run the project

### 1. Set up Python

Clone this repository or use **Code → Download ZIP**. Open a terminal in the repository root:

```sh
python -m venv .venv
```

Activate the environment with `.venv\Scripts\activate.bat` in Windows Command Prompt or `source .venv/bin/activate` on macOS and Linux. Then install the dependencies:

```sh
python -m pip install -r requirements.txt
```

### 2. Reproduce the offline experiment

On Windows, run [`run_all.bat`](run_all.bat) from the activated Command Prompt. On macOS and Linux, run the same steps in order:

```sh
python greenhouse_sim.py --policy schedule --out data_schedule.csv
python greenhouse_sim.py --policy threshold --out data_threshold.csv
python train_forecast.py
python eval_generalization.py
python train_forecast_v2.py
python closed_loop.py --min_run 15
```

Each dataset covers 30 simulated days by default. The forecast experiments use a chronological split: days 1–21 for training and days 22–30 for testing. The pipeline writes CSVs and plots in the repository root and generates `forecast_model_v2.joblib`, which the live twin needs. Some outputs are already tracked; rerunning the commands can replace your local copies.

Use `python plot_day.py --day 1` or `python plot_day.py --day 24` to regenerate a daily plot. Run `python run_seeds.py --min_run 15` to repeat the controller comparison across five weather seeds.

### 3. Run the live MQTT loop

1. Start a Mosquitto broker listening only on `localhost:1883`. The demo clients do not configure authentication or TLS; do not expose this broker to the network.
2. With the generated `forecast_model_v2.joblib` in the repository root, activate the Python environment and start the controller:

   ```sh
   python live_twin.py
   ```

3. Once the twin says it's waiting for the plant, open a second terminal in the same folder, activate the environment there, and run:

   ```sh
   python live_plant.py --days 1
   ```

The plant writes `live_results.csv`. On Windows, [`run_live.bat`](run_live.bat) starts the default 30-day run instead. If you only want to log readings, run `python twin_collector.py --db demo-readings.db` before `python sensor_publisher.py` in separate terminals. Do not run that replay alongside the control demo: both use `greenhouse/sensors`. Use a scratch database file; the collector replaces its `readings` table.

### 4. Open the Blender view

1. Open [`dg/greenhouse_twin.blend`](dg/greenhouse_twin.blend) in Blender 5.2 and switch to **Scripting**. Run the scripts in Blender's **Text Editor**, not in a system Python terminal. Open them from `dg/` if they are not already in the text dropdown.
2. **Standalone heat wave:** Run [`step3_pump_fan.py`](dg/step3_pump_fan.py), [`step4_brain.py`](dg/step4_brain.py), and [`step5_demo.py`](dg/step5_demo.py), in that order. Watch the normal, heat-wave, and recovery stages in the 3D Viewport.
3. **Live MQTT view:** Start the local broker, then run [`step3_pump_fan.py`](dg/step3_pump_fan.py) and [`step6_mqtt.py`](dg/step6_mqtt.py) in Blender. Once Blender is listening, start the Python controller and plant as in step 3. If Paho MQTT is missing in Blender, `step6_mqtt.py` tries to install it on first run and needs internet access for that install.

See the [Blender demo notes](dg/README.md) and the [Arabic run guide](greenhouse-run-guide-ar.pdf). The PDF uses the original Desktop paths; in this checkout `dg/` is inside the repository and the Python commands start from the repository root.

## Repository layout

| Files | Purpose |
| --- | --- |
| [`greenhouse_sim.py`](greenhouse_sim.py), [`plot_day.py`](plot_day.py) | Greenhouse model, synthetic datasets, and day plots |
| [`train_forecast.py`](train_forecast.py), [`eval_generalization.py`](eval_generalization.py), [`train_forecast_v2.py`](train_forecast_v2.py) | Baseline forecasts, cross-policy testing, and plan-aware forecasting |
| [`closed_loop.py`](closed_loop.py), [`run_seeds.py`](run_seeds.py), [`twin_core.py`](twin_core.py) | Offline policy comparisons and live controller logic |
| [`live_plant.py`](live_plant.py), [`live_twin.py`](live_twin.py) | Simulated greenhouse and controller exchanging MQTT messages |
| [`sensor_publisher.py`](sensor_publisher.py), [`twin_collector.py`](twin_collector.py) | Synthetic data replay and SQLite logging |
| Root CSV and PNG files | Synthetic data, experiment outputs, and plots |
| [`dg/`](dg/) | Blender scene, scripts, demo videos, and the preview image |

## Scope and limitations

This is a research and demo prototype. The greenhouse model is not calibrated against farm measurements. The controller experiments use sensor noise without injected faults. The forecasts, simulated water use, and local MQTT timings do not establish how this would perform in the field.
