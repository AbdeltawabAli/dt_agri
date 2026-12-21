@echo off
REM ===========================================================
REM  Greenhouse digital twin - run the whole experiment pipeline
REM  Double-click this file, or run it from the dt_agri folder.
REM  Total time: about 3 to 6 minutes.
REM ===========================================================

echo.
echo [1/6] Simulating 30 days with the FIXED-SCHEDULE irrigation policy ...
python greenhouse_sim.py --policy schedule --out data_schedule.csv
if errorlevel 1 goto failed

echo.
echo [2/6] Simulating 30 days with the THRESHOLD irrigation policy ...
python greenhouse_sim.py --policy threshold --out data_threshold.csv
if errorlevel 1 goto failed

echo.
echo [3/6] Training the forecasting model (version 1, no irrigation plan) ...
python train_forecast.py
if errorlevel 1 goto failed

echo.
echo [4/6] Testing version 1 on a different irrigation policy ...
python eval_generalization.py
if errorlevel 1 goto failed

echo.
echo [5/6] Training the plan-conditioned model (version 2) ...
python train_forecast_v2.py
if errorlevel 1 goto failed

echo.
echo [6/6] Closed-loop test: schedule vs threshold vs digital twin ...
python closed_loop.py --min_run 15
if errorlevel 1 goto failed

echo.
echo ===========================================================
echo  DONE. Results files in this folder:
echo    forecast_results.csv, forecast_results_v2.csv,
echo    closed_loop_results.csv, closed_loop_traces.csv
echo  For 5 weather scenarios (longer): python run_seeds.py --min_run 15
echo ===========================================================
pause
exit /b 0

:failed
echo.
echo *** A step failed. Read the message above and send it to Claude. ***
pause
exit /b 1
