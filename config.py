"""Shared bootstrap: repo-relative paths, .env loading and secret redaction.

Import this module before importing agent modules that read environment
variables at import time (for example agents/channel_pilot.py).
"""
import os
import re
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

# Telegram bot tokens look like "123456789:AA...". Never persist or log them.
_SECRET_PATTERNS = (
    re.compile(r"(?<!\d)\d{8,10}:[A-Za-z0-9_-]{30,}"),        # Telegram bot token (may follow "bot")
    re.compile(r"EAA[A-Za-z0-9]{30,}"),                       # Meta access token
    re.compile(r"AIza[0-9A-Za-z_-]{30,}"),                    # Google API key
    re.compile(r"ghp_[0-9A-Za-z]{30,}"),                      # GitHub PAT
    re.compile(r"eyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{10,}"),  # JWT
)


def load_env(path=None):
    """Load .env without overriding real environment variables.

    Also switches the process to the repository root so every existing
    relative path ("data/...", "assets/...", "state/...") keeps working
    regardless of where the script was launched from.
    """
    env_path = Path(path) if path else BASE_DIR / ".env"
    if env_path.exists():
        for raw in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            if key.startswith("export "):
                key = key[7:].strip()
            if key:
                os.environ.setdefault(key, value.strip().strip('"').strip("'"))
    try:
        os.chdir(BASE_DIR)
    except OSError:
        pass
    return BASE_DIR


def base_path(*parts):
    """Absolute path inside the repository."""
    return str(BASE_DIR.joinpath(*parts))


def scrub_secrets(value, max_length=500):
    """Recursively redact credentials and cap string length for state/log files."""
    if isinstance(value, str):
        for pattern in _SECRET_PATTERNS:
            value = pattern.sub("<redacted>", value)
        return value[:max_length]
    if isinstance(value, dict):
        return {str(k): scrub_secrets(v, max_length) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [scrub_secrets(v, max_length) for v in value]
    return value


def get_gemini_model_candidates(default=None):
    """Return configured Gemini model candidates, with env override.

    Set GEMINI_MODELS as comma-separated model IDs to override defaults.
    """
    raw = os.environ.get("GEMINI_MODELS", "").strip()
    if raw:
        candidates = [m.strip() for m in raw.split(",") if m.strip()]
        if candidates:
            return candidates
    if default:
        return list(default)
    return ["gemini-2.0-flash", "gemini-1.5-flash", "gemini-1.5-pro"]
