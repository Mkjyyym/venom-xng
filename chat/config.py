"""Venom XNG chat/auth service configuration (environment driven)."""
import os
import secrets


def _bool(v: str, default: bool = False) -> bool:
    if v is None or v == "":
        return default
    return v.strip().lower() in ("1", "true", "yes", "on")


# Where mutable data lives. On Railway mount a Volume and point VENOM_DATA_DIR at it.
def _pick_data_dir() -> str:
    override = os.environ.get("VENOM_DATA_DIR")
    if override:
        return override
    for candidate in ("/data", "/var/cache/searxng/venom"):
        try:
            os.makedirs(candidate, exist_ok=True)
            probe = os.path.join(candidate, ".venom-write-probe")
            with open(probe, "w") as fh:
                fh.write("ok")
            os.remove(probe)
            return candidate
        except OSError:
            continue
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")


DATA_DIR = _pick_data_dir()
DB_PATH = os.path.join(DATA_DIR, "venom.db")

# SearXNG upstream (granian) that this service reverse-proxies.
SEARXNG_UPSTREAM = os.environ.get("SEARXNG_UPSTREAM", "http://127.0.0.1:9080").rstrip("/")

# Instance branding / URLs
SITE_NAME = os.environ.get("VENOM_SITE_NAME", "Venom XNG")

# Session / crypto
SECRET_KEY = os.environ.get("VENOM_SECRET_KEY", "")  # falls back to a value persisted in the DB
SESSION_COOKIE = "venom_session"
SESSION_TTL_DAYS = 30

# SMTP for real email verification codes. Leave unset to run in dev mode
# (codes are returned in the API response and printed in the logs).
SMTP_HOST = os.environ.get("SMTP_HOST", "")
SMTP_PORT = int(os.environ.get("SMTP_PORT", "587"))
SMTP_USER = os.environ.get("SMTP_USER", "")
SMTP_PASS = os.environ.get("SMTP_PASS", "")
SMTP_FROM = os.environ.get("SMTP_FROM") or SMTP_USER
SMTP_TLS = os.environ.get("SMTP_TLS", "starttls").lower()  # starttls | ssl | none
SMTP_ENABLED = bool(SMTP_HOST) and not _bool(os.environ.get("VENOM_DEV_MODE"), False)

DEV_MODE = (not SMTP_ENABLED)

# Codes
CODE_TTL_MINUTES = int(os.environ.get("VENOM_CODE_TTL_MINUTES", "15"))
CODE_MAX_ATTEMPTS = 5
CODE_RESEND_COOLDOWN_SECONDS = 45

# Limits
MSG_MAX_LEN = 2000
MSG_RATE_PER_MINUTE = 30
NAME_MAX_LEN = 40
USERNAME_RE_MAX = 32
