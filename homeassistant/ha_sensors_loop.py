"""Refresh MoneyNut's Home Assistant sensors every 15 minutes (runs beside the web server)."""
import os
import subprocess
import time

INTERVAL = int(os.environ.get("HA_SENSORS_INTERVAL", "900"))
time.sleep(30)  # let the web app finish starting
while True:
    cmd = ["python", "manage.py", "push_ha_sensors", "--username", os.environ.get("HA_SENSORS_USERNAME", "")]
    result = subprocess.run(cmd, cwd="/opt/moneynut/app", capture_output=True, text=True)
    print((result.stdout or result.stderr).strip().splitlines()[-1:] or ["ha sensors: no output"], flush=True)
    time.sleep(INTERVAL)
