import os
import re
import json
import sys
import requests
from google import genai
from google.genai import types

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    from config import load_env, get_gemini_model_candidates, generate_ai_json

    load_env()
except Exception:
    def get_gemini_model_candidates, generate_ai_json(default=None):
        raw = os.environ.get("GEMINI_MODELS", "").strip()
        if raw:
            return [m.strip() for m in raw.split(",") if m.strip()]
        return list(default or ["gemini-3.8-flash", "gemini-2.5-flash"])

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()


def fetch_google_trending_gold_queries():
    queries = []
    seeds = ["xauusd analysis", "gold price prediction", "xauusd strategy"]
    ac_host = ".".join(["suggestqueries", "google", "com"])
    for seed in seeds:
        try:
            url = f"https://{ac_host}/complete/search?client=firefox&q={requests.utils.quote(seed)}"
            resp = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=8)
            if resp.status_code == 200:
                data = resp.json()
                if isinstance(data, list) and len(data) > 1:
                    queries.extend(data.pop(1)[:3])
        except Exception:
            pass
    return list(dict.fromkeys(queries))[:8]

def run_reach_boost(topic_title, session_name, bias_label, catalyst, live_price=""):
    client = genai.Client(api_key=GEMINI_API_KEY) if GEMINI_API_KEY else None
    live_queries = fetch_google_trending_gold_queries()
    trending_str = ", ".join(live_queries) if live_queries else "xauusd analysis today, gold price forecast, smc trading"

    tg_link = (
        (os.environ.get("TELEGRAM_LINK") or "t.me/fr6fx_official")
        .replace("https://", "")
        .replace("http://", "")
        .strip()
    )
    full_tg_url = f"https://{tg_link}"

    prompt = f"""
You are ReachBoost, an elite short-form video SEO specialist for YouTube Shorts, Instagram Reels, and Facebook Reels in the XAUUSD / Smart Money Concepts niche.

VIDEO CONTEXT:
- Topic / Session: {topic_title} ({session_name})
- Bias: {bias_label} | Live Price: {live_price}
- Macro Catalyst: {catalyst}
- Official Telegram Link: {full_tg_url}
- Live Google Trending Queries Right Now: {trending_str}

Generate high-CTR, search-optimized metadata designed to maximize Shorts/Reels discovery.
CRITICAL RULE: Whenever including a Telegram link in descriptions, captions, or pinned comments, use ONLY the exact URL {full_tg_url} (never use placeholders like t.me/yourchannel).

Return ONLY valid JSON:
{{
  "yt_title": "Curiosity-driven YouTube Shorts title under 62 chars with #XAUUSD #Gold",
  "yt_description": "3-paragraph SEO description naturally weaving in live search terms + {full_tg_url} CTA + disclaimer",
  "yt_tags": ["xauusd", "gold trading", "smc trading", "xauusd analysis today", "12 more targeted tags"],
  "yt_pinned_comment": "Engaging question + CTA linking to {full_tg_url}",
  "ig_fb_caption": "Punchy 3-line Instagram/Facebook Reels caption with {full_tg_url} + 12 high-reach hashtags",
  "top_keyword_used": "{live_queries if live_queries else 'xauusd analysis today'}"
}}
"""

    seo = None
    model_used = None
    model_errors = []
    if client:
        for model_name in get_gemini_model_candidates, generate_ai_json(
            ["gemini-3.8-flash", "gemini-2.5-flash"]
        ):
            try:
                resp = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.5),
                )
                if resp and resp.text:
                    seo = json.loads(resp.text)
                    model_used = model_name
                    print(f"🚀 ReachBoost SEO package generated via {model_name}")
                    break
            except Exception as e:
                model_errors.append(f"{model_name}: {e}")
                print(f"⚠️ ReachBoost {model_name} warning: {e}")

    if not seo:
        seo = {
            "yt_title": f"XAUUSD {session_name} Trap! Gold {bias_label} Levels #XAUUSD #Gold",
            "yt_description": (
                f"Live XAUUSD {session_name} Smart Money Concepts breakdown. {catalyst}\n\n"
                f"Trending searches: {trending_str}\n\n"
                f"Join our free FR6FX Telegram community for daily levels & chart markups: {full_tg_url}\n\n"
                f"Disclaimer: Educational analysis only, not financial advice."
            ),
            "yt_tags": ["xauusd", "gold trading", "xauusd analysis today", "smc trading", "forex gold", "ict concepts"],
            "yt_pinned_comment": f"Where is Gold heading next in {session_name}? Drop your bias below & grab full markups in our free Telegram: {full_tg_url} 👇",
            "ig_fb_caption": (
                f"Gold {session_name} Liquidity Breakdown ({bias_label}) ⚡\n"
                f"{catalyst}\n\n"
                f"📲 Free Telegram Chart Markups: {full_tg_url}\n\n"
                f"#xauusd #goldtrading #smartmoneyconcepts #forexsignals #priceaction #tradingview #fr6fx"
            ),
            "top_keyword_used": live_queries if live_queries else "xauusd analysis today",
            "model_used": "offline-fallback",
            "fallback_reason": "No Gemini response; used deterministic SEO fallback.",
        }

    if not isinstance(seo, dict):
        seo = {}
    seo.setdefault("yt_title", f"XAUUSD {session_name} Trap! Gold {bias_label} Levels #XAUUSD #Gold")
    seo.setdefault("yt_description", "")
    seo.setdefault("yt_tags", [])
    seo.setdefault("yt_pinned_comment", "")
    seo.setdefault("ig_fb_caption", "")
    seo.setdefault("model_used", model_used or "offline-fallback")
    if model_errors and seo.get("model_used") == "offline-fallback":
        seo.setdefault("fallback_reason", "All Gemini model candidates failed.")
        seo.setdefault("model_errors", model_errors[:5])

    # The model sometimes ignores the "exact URL" rule; force real links and
    # reject placeholders before they are published.
    placeholder = re.compile(r"(?:https?://)?t\.me/(yourchannel|your_channel|link_in_bio|channel)", re.I)
    for key in ("yt_description", "yt_pinned_comment", "ig_fb_caption"):
        if isinstance(seo.get(key), str):
            seo[key] = placeholder.sub(full_tg_url, seo[key])
            if "t.me/" not in seo[key] and full_tg_url not in seo[key]:
                seo[key] = f"{seo[key].rstrip()}\n\n📲 Free Telegram: {full_tg_url}"

    os.makedirs("data", exist_ok=True)
    with open("data/seo_package.json", "w", encoding="utf-8") as f:
        json.dump(seo, f, indent=2)

    return seo
