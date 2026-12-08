"""Two roles, four test users. Passwords come from environment variables (never the repository).

role "analytics"  : analytics page only
role "governance" : analytics page + governance page (quality, cluster, cost, access log)
Row rule (security rule of subject 4):
  governorate = "Tunis"  -> a governorate health office sees only its own beaches
  public = True          -> the public sees classified beaches only
"""
import csv
import hmac
import os
import threading
from datetime import datetime, timezone

USERS = {
    "analyst": dict(role="analytics", governorate=None, public=False, env="PWD_ANALYST",
                    label="National analyst (all governorates)"),
    "tunis": dict(role="analytics", governorate="Tunis", public=False, env="PWD_TUNIS",
                  label="Health office of Tunis (own beaches only)"),
    "public": dict(role="analytics", governorate=None, public=True, env="PWD_PUBLIC",
                   label="Public (classified beaches only)"),
    "manager": dict(role="governance", governorate=None, public=False, env="PWD_MANAGER",
                    label="Platform manager (governance role)"),
}
LOG_DIR = os.environ.get("LOG_DIR", "./logs")
LOG_FILE = os.path.join(LOG_DIR, "access_log.csv")
_lock = threading.Lock()


def load_dotenv(path=".env"):
    """Local runs only: read KEY=VALUE lines of .env (in Docker, compose already sets them)."""
    if not os.path.exists(path):
        return
    for line in open(path, encoding="utf-8"):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())


def passwords_configured():
    return any(os.environ.get(u["env"]) for u in USERS.values())


def log_access(username, role, event):
    """Append one line to the access log (who, which role, when, what)."""
    try:
        os.makedirs(LOG_DIR, exist_ok=True)
        new = not os.path.exists(LOG_FILE)
        with _lock, open(LOG_FILE, "a", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["timestamp_utc", "user", "role", "event"])
            w.writerow([datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"), username, role, event])
    except OSError:
        pass  # a log problem must never block the dashboard


def check(username, password):
    """Return the user dict if the login is valid, else None. A user without a password is disabled."""
    username = (username or "").strip().lower()
    u = USERS.get(username)
    expected = os.environ.get(u["env"], "") if u else ""
    ok = bool(u and expected) and hmac.compare_digest((password or "").encode(), expected.encode())
    log_access(username or "-", u["role"] if u else "-", "login_ok" if ok else "login_failed")
    return {**u, "name": username} if ok else None
