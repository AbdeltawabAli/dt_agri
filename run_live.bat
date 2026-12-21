@echo off
REM ===========================================================
REM  LIVE digital-twin loop over MQTT
REM  Requires: Mosquitto running (it starts automatically after installation)
REM            forecast_model_v2.joblib (created by train_forecast_v2.py / run_all.bat)
REM ===========================================================
echo.
echo Starting the digital twin in a NEW window ...
start "Digital Twin" cmd /k python live_twin.py
echo Waiting 6 seconds for the twin to load its model ...
timeout /t 6 /nobreak >nul
echo.
echo Starting the greenhouse (plant) - 30 simulated days, about 1 minute ...
python live_plant.py
echo.
echo Finished. The twin's own summary is in the other window.
pause
