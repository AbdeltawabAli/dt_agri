# Blender greenhouse demo

This model shows the simulated greenhouse, including the pump and fan. There is no connection to real hardware.

- [Short heat-wave demo](greenhouse_demo.mp4)
- [Five-day MQTT demo](greenhouse_5days.mp4)
- [Arabic run guide (PDF)](../greenhouse-run-guide-ar.pdf)

Use Blender 5.2 or newer. Open `greenhouse_twin.blend`, switch to the Scripting workspace, then open and run the scripts from this folder:

- **Standalone heat-wave demo:** Run `step3_pump_fan.py`, `step4_brain.py`, then `step5_demo.py`.
- **Live MQTT demo:** Set up the Python project and start a local Mosquitto broker as described in the [main README](../README.md). Run `step3_pump_fan.py`, then `step6_mqtt.py` in Blender. Start `live_twin.py` and `live_plant.py` from the repository root. On first use `step6_mqtt.py` installs `paho-mqtt` into Blender's Python if it is missing.

The Arabic guide refers to the original Desktop folders. In this checkout, `dg/` is inside the Python project, so run the Python commands from the repository root instead.
