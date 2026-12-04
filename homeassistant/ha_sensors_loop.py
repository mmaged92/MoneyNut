"""Background jobs beside the web server, every 15 minutes:
- email notifications that are due (unusual charges, over budget, bills tomorrow)
- MoneyNut sensors for Home Assistant (when enabled)
- exchange rates and gold price for Net worth (once a night, after 9 PM)
- ETF and stock prices for Investments (once a day, after 5 PM)
"""
import os
import subprocess
import time

INTERVAL = int(os.environ.get("HA_SENSORS_INTERVAL", "900"))
SENSORS = os.environ.get("HA_SENSORS_ENABLED", "true") == "true" and bool(os.environ.get("SUPERVISOR_TOKEN"))


def manage(*args):
    result = subprocess.run(["python", "manage.py", *args], cwd="/opt/moneynut/app", capture_output=True, text=True)
    lines = (result.stdout or result.stderr).strip().splitlines()
    print(f"[{args[0]}] {lines[-1] if lines else 'no output'}", flush=True)


time.sleep(30)  # let the web app finish starting
while True:
    manage("send_notifications")
    manage("update_prices")
    manage("update_investments")
    if SENSORS:
        manage("push_ha_sensors", "--username", os.environ.get("HA_SENSORS_USERNAME", ""))
    time.sleep(INTERVAL)
