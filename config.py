import os
import re
import time
import json
from pathlib import Path
import requests

BASE_DIR = Path(__file__).resolve().parent


def load_env(override=False):
    """Load key=value pairs from repo-root .env without clobbering CI secrets."""
    env_file = BASE_DIR / ".env"
    if not env_file.exists():
        return
    with open(env_file, "r", encoding="utf-8", errors="ignore") as f:
        for raw_line in f:
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip()
            if (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
                val = val[1:-1]
            if key and (override or key not in os.environ):
                os.environ[key] = val


try:
    os.chdir(BASE_DIR)
except Exception:
    pass


def get_gemini_keys():
    keys = []
    for k in ("GEMINI_API_KEY", "GEMINI_API_KEY_2"):
        val = os.environ.get(k, "").strip()
        if val and val not in keys:
            keys.append(val)
    return keys


def get_groq_keys():
    keys = []
    for k in ("GROQ_API_KEY", "GROQ_API_KEY_2"):
        val = os.environ.get(k, "").strip()
        if val and val not in keys:
            keys.append(val)
    return keys


def get_gemini_model_candidates(default=None):
    raw = os.environ.get("GEMINI_MODELS", "").strip()
    if raw:
        models = [m.strip() for m in raw.split(",") if m.strip() and "1.5" not in m and "2.0" not in m and "2.5" not in m]
        if models:
            return models
    return list(default or ["gemini-3.8-flash", "gemini-3.8-flash-lite"])


def get_groq_model_candidates(default=None):
    raw = os.environ.get("GROQ_MODELS", "").strip()
    if raw:
        models = [m.strip() for m in raw.split(",") if m.strip()]
        if models:
            return models
    return list(default or ["llama-3.3-70b-versatile", "llama-3.1-8b-instant"])


def generate_ai_json(prompt, temperature=0.35, agent_name="Agent"):
    errors = []
    gemini_keys = get_gemini_keys()
    if gemini_keys:
        try:
            from google import genai
            from google.genai import types

            for key_idx, api_key in enumerate(gemini_keys, start=1):
                client = genai.Client(api_key=api_key)
                for model_name in get_gemini_model_candidates():
                    for attempt in range(2):
                        try:
                            resp = client.models.generate_content(
                                model=model_name,
                                contents=prompt,
                                config=types.GenerateContentConfig(
                                    response_mime_type="application/json",
                                    temperature=temperature,
                                ),
                            )
                            if resp and resp.text:
                                parsed = json.loads(resp.text)
                                label = f"{model_name} (key#{key_idx})"
                                print(f"? {agent_name} succeeded via {label}")
                                return parsed, label, errors
                        except Exception as e:
                            err_str = str(e)
                            if "503" in err_str and attempt == 0:
                                time.sleep(2)
                                continue
                            err_msg = f"gemini-key{key_idx}/{model_name}: {err_str[:160]}"
                            errors.append(err_msg)
                            print(f"?? {agent_name} {err_msg}")
                            break
        except Exception as e:
            errors.append(f"gemini-init: {e}")

    groq_keys = get_groq_keys()
    for key_idx, api_key in enumerate(groq_keys, start=1):
        for model_name in get_groq_model_candidates():
            try:
                resp = requests.post(
                    "https://api.groq.com/openai/v1/chat/completions",
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json",
                        "User-Agent": "FR6FX-Bot/1.0",
                    },
                    data=json.dumps({
                        "model": model_name,
                        "messages": [
                            {
                                "role": "system",
                                "content": "You are a precise JSON API. Return ONLY valid JSON matching the requested schema.",
                            },
                            {"role": "user", "content": prompt},
                        ],
                        "response_format": {"type": "json_object"},
                        "temperature": temperature,
                    }),
                    timeout=35,
                )
                if resp.status_code == 200:
                    body = resp.json()
                    content = body["choices"][0]["message"]["content"]
                    parsed = json.loads(content)
                    label = f"groq/{model_name} (key#{key_idx})"
                    print(f"? {agent_name} succeeded via {label}")
                    return parsed, label, errors
                else:
                    err_msg = f"groq-key{key_idx}/{model_name}: HTTP {resp.status_code} {resp.text[:160]}"
                    errors.append(err_msg)
                    print(f"?? {agent_name} {err_msg}")
            except Exception as e:
                err_msg = f"groq-key{key_idx}/{model_name}: {str(e)[:160]}"
                errors.append(err_msg)
                print(f"?? {agent_name} {err_msg}")

    return None, "offline-fallback", errors


_SECRET_PATTERNS = (
    re.compile(r"(https?://api\.telegram\.org/bot)[^/\s\"\x27]+", re.I),
    re.compile(r"\b\d{8,11}:[A-Za-z0-9_-]{30,50}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b"),
    re.compile(r"\bgsk_[0-9A-Za-z_-]{20,}\b"),
    re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[0-9A-Za-z_]{20,}\b"),
    re.compile(r"\bgithub_pat_[0-9A-Za-z_]{20,}\b"),
    re.compile(r"\bEAA[0-9A-Za-z]{20,}\b"),
    re.compile(r"\bya29\.[0-9A-Za-z_-]{20,}\b"),
    re.compile(r"\b1//[0-9A-Za-z_-]{20,}\b"),
    re.compile(r"(Bearer\s+)[A-Za-z0-9._-]+", re.I),
    re.compile(r"(access_token=)[^&\s\"\x27]+", re.I),
)


def scrub_secrets(text):
    out = str(text or "")
    for pat in _SECRET_PATTERNS:
        out = pat.sub(r"\1[REDACTED]" if pat.groups else "[REDACTED]", out)
    return out
