import json
import os
import secrets
import shutil
import subprocess
from pathlib import Path


ROOT = Path("/opt/moneynut/app")
DATA = Path("/data")
DATABASE = DATA / "db.sqlite3"
SECRET_FILE = DATA / "django_secret_key"
IMPORT_DATABASE = Path("/share/moneynut-db.sqlite3")


def read_options():
    try:
        with (DATA / "options.json").open(encoding="utf-8") as file:
            return json.load(file)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def run(*args):
    subprocess.run(args, cwd=ROOT, check=True)


DATA.mkdir(parents=True, exist_ok=True)

if not DATABASE.exists() and IMPORT_DATABASE.exists():
    print("Importing the existing MoneyNut database from /share/moneynut-db.sqlite3")
    shutil.copy2(IMPORT_DATABASE, DATABASE)

if not SECRET_FILE.exists():
    SECRET_FILE.write_text(secrets.token_urlsafe(64), encoding="utf-8")
    SECRET_FILE.chmod(0o600)

options = read_options()
os.environ.update(
    {
        "DATABASE_PATH": str(DATABASE),
        "DJANGO_SECRET_KEY": SECRET_FILE.read_text(encoding="utf-8").strip(),
        "DJANGO_DEBUG": "false",
        "DJANGO_TIME_ZONE": options.get("timezone", "America/Edmonton"),
        "DJANGO_ALLOWED_HOSTS": options.get("allowed_hosts", "moneynut.online"),
        "DJANGO_CSRF_TRUSTED_ORIGINS": options.get(
            "csrf_trusted_origins", "https://moneynut.online"
        ),
        "DJANGO_SECURE_COOKIES": str(options.get("secure_cookies", True)).lower(),
        "ALLOW_PUBLIC_REGISTRATION": str(options.get("allow_public_registration", False)).lower(),
        "DEMO_USERNAME": (options.get("demo_username") or "demo") if options.get("demo_account") else "",
        "EMAIL_HOST_USER": options.get("email_host_user", ""),
        "EMAIL_HOST_PASSWORD": options.get("email_host_password", ""),
    }
)

os.environ["HA_SENSORS_USERNAME"] = options.get("ha_sensors_username", "")

run("python", "manage.py", "migrate", "--noinput")
run("python", "manage.py", "collectstatic", "--noinput")

# Optional demo login with sample data, rebuilt on every start.
if options.get("demo_account") and options.get("demo_password"):
    os.environ["DEMO_PASSWORD"] = options["demo_password"]
    subprocess.run(["python", "manage.py", "create_demo"], cwd=ROOT)  # a failure here never stops the app

# Every 15 minutes: email notifications, and sensor.moneynut_* for Home Assistant when enabled.
os.environ["HA_SENSORS_ENABLED"] = str(options.get("ha_sensors", True)).lower()
subprocess.Popen(["python", "/opt/moneynut/ha_sensors_loop.py"], cwd=ROOT)

os.execvp(
    "gunicorn",
    [
        "gunicorn",
        "budgetapp.wsgi:application",
        "--chdir",
        str(ROOT),
        "--bind",
        "0.0.0.0:8090",
        "--workers",
        "2",
        # Pages load several charts at once; threads let each worker serve them in parallel.
        "--threads",
        "4",
        "--timeout",
        "120",
        "--access-logfile",
        "-",
        "--error-logfile",
        "-",
    ],
)
