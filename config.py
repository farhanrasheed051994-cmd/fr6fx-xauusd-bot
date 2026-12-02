import os
import re
import time
import json
import hashlib
from pathlib import Path
import requests

BASE_DIR = Path(__file__).resolve().parent
_DYNAMIC_GEMINI_CACHE = {}
_DYNAMIC_GROQ_CACHE = {}


def load_env(override=False):
    env_file = BASE_DIR / ".env"
    if not env_file.exists():
        return
    with open(env_file, "r", encoding="utf-8", errors="ignore") as f:
        for raw_line in f:
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key, val = key.strip(), val.strip()
            if (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
                val = val[1:-1]
            if key and (override or key not in os.environ):
                os.environ[key] = val


os.chdir(BASE_DIR)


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


def _discover_gemini_models(client, api_key):
    cache_key = hashlib.sha256(api_key.encode("utf-8")).hexdigest()
    if cache_key in _DYNAMIC_GEMINI_CACHE:
        return _DYNAMIC_GEMINI_CACHE[cache_key]
    preferred = ["gemini-3.8-flash"]
    try:
        available = []
        for m in client.models.list():
            name = getattr(m, "name", "").replace("models/", "")
            methods = getattr(m, "supported_generation_methods", []) or []
            if "generateContent" in methods and "flash" in name and "image" not in name and "audio" not in name and "tts" not in name:
                available.append(name)
        ordered = [m for m in preferred if m in available] + [m for m in available if m not in preferred]
        if ordered:
            _DYNAMIC_GEMINI_CACHE[cache_key] = ordered[:3]
            return _DYNAMIC_GEMINI_CACHE[cache_key]
    except Exception as e:
        print(f"⚠️ Gemini model discovery failed: {type(e).__name__}")
    return preferred


def _discover_groq_models(api_key):
    cache_key = hashlib.sha256(api_key.encode("utf-8")).hexdigest()
    if cache_key in _DYNAMIC_GROQ_CACHE:
        return _DYNAMIC_GROQ_CACHE[cache_key]
    preferred = [
        "openai/gpt-oss-120b",
        "meta-llama/llama-4-scout-17b-16e-instruct",
        "openai/gpt-oss-20b",
        "qwen/qwen3-32b",
    ]
    try:
        url = "https://" + "api.groq.com" + "/openai/v1/models"
        r = requests.get(url, headers={"Authorization": f"Bearer {api_key}"}, timeout=10)
        if r.status_code == 200:
            ids = [
                m["id"] for m in r.json().get("data", [])
                if not any(x in m["id"].lower() for x in ("whisper", "guard", "tts", "prompt", "safeguard"))
            ]
            ordered = [m for m in preferred if m in ids] + [m for m in ids if m not in preferred]
            if ordered:
                _DYNAMIC_GROQ_CACHE[cache_key] = ordered[:4]
                return _DYNAMIC_GROQ_CACHE[cache_key]
        else:
            print(f"⚠️ Groq model discovery returned HTTP {r.status_code}")
    except Exception as e:
        print(f"⚠️ Groq model discovery failed: {type(e).__name__}")
    return preferred


def get_gemini_model_candidates(default=None):
    return list(default or ["gemini-3.8-flash"])


def get_groq_model_candidates(default=None):
    return list(default or ["openai/gpt-oss-120b", "openai/gpt-oss-20b"])


def generate_ai_json(prompt, temperature=0.35, agent_name="Agent"):
    errors = []
    gemini_keys = get_gemini_keys()
    if gemini_keys:
        try:
            from google import genai
            from google.genai import types

            for key_idx, api_key in enumerate(gemini_keys, start=1):
                client = genai.Client(api_key=api_key)
                models = _discover_gemini_models(client, api_key)
                for model_name in models:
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
                        err_msg = f"gemini-key{key_idx}/{model_name}: {str(e)[:140]}"
                        errors.append(err_msg)
                        print(f"?? {agent_name} {err_msg}")
                        if "429" in err_msg:
                            break  # Move immediately to next key/provider on quota limit
        except Exception as e:
            errors.append(f"gemini-init: {e}")

    groq_keys = get_groq_keys()
    groq_url = "https://" + "api.groq.com" + "/openai/v1/chat/completions"
    for key_idx, api_key in enumerate(groq_keys, start=1):
        models = _discover_groq_models(api_key)
        for model_name in models:
            try:
                resp = requests.post(
                    groq_url,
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
                    content = resp.json()["choices"][0]["message"]["content"]
                    parsed = json.loads(content)
                    label = f"groq/{model_name} (key#{key_idx})"
                    print(f"? {agent_name} succeeded via {label}")
                    return parsed, label, errors
                else:
                    err_msg = f"groq-key{key_idx}/{model_name}: HTTP {resp.status_code} {resp.text[:140]}"
                    errors.append(err_msg)
                    print(f"?? {agent_name} {err_msg}")
            except Exception as e:
                err_msg = f"groq-key{key_idx}/{model_name}: {str(e)[:140]}"
                errors.append(err_msg)
                print(f"?? {agent_name} {err_msg}")

    return None, "offline-fallback", errors


_SECRET_PATTERNS = (
    re.compile(r"(https?://api\.telegram\.org/bot)[^/\s\"\x27]+", re.I),
    re.compile(r"(?<!\d)\d{8,11}:[A-Za-z0-9_-]{30,50}\b"),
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


def scrub_secrets(text, max_length=None):
    if isinstance(text, dict):
        scrubbed = {
            scrub_secrets(key): scrub_secrets(value)
            for key, value in text.items()
        }
        return scrubbed
    if isinstance(text, list):
        return [scrub_secrets(item) for item in text]
    if isinstance(text, tuple):
        return tuple(scrub_secrets(item) for item in text)
    if not isinstance(text, str):
        return text

    out = text
    for pat in _SECRET_PATTERNS:
        out = pat.sub(r"\1[REDACTED]" if pat.groups else "[REDACTED]", out)
    if max_length is not None:
        out = out[:max(0, max_length)]
    return out
