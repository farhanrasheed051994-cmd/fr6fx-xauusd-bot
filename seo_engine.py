import json
import os
import random
import re
from datetime import UTC, datetime
import requests

from config import generate_ai_json, load_env

load_env()

TELEGRAM_LINK = os.environ.get("TELEGRAM_LINK", "https://t.me").strip()
if "huggingface.co" in TELEGRAM_LINK:
    TELEGRAM_LINK = "https://t.me"

HOOK_ARCHETYPES = [
    "EXACT PRICE REJECTION (lead with the exact dollar supply/demand level defending price)",
    "DXY INTERMARKET SQUEEZE (lead with DXY % move forcing Gold's next liquidity run)",
    "KILLZONE LIQUIDITY MAGNET (lead with exact Asia High/Low or EQH/EQL dollar target)",
    "5M CONFIRMATION BREAKDOWN (lead with confirmed M5 CHoCH/FVG structure shift price)",
    "INVALIDATION & RISK TRAP (lead with the exact price level that flips institutional bias)",
]

def load_recent_hooks(limit=8):
    if os.path.exists("state/analytics_log.json"):
        try:
            with open("state/analytics_log.json", "r", encoding="utf-8") as f:
                logs = json.load(f)
            if isinstance(logs, list):
                return [str(x.get("hook_title") or x.get("yt_title") or "") for x in logs[-limit:] if x]
        except Exception:
            pass
    return []

def fetch_live_gold_autocomplete():
    """Google autocomplete suggestions (JSON endpoint; the bare google.com URL returns HTML)."""
    suggestions = []
    for q in ("xauusd", "gold price", "xauusd analysis"):
        try:
            resp = requests.get(
                "https://suggestqueries.google.com/complete/search",
                params={"client": "firefox", "q": q},
                headers={"User-Agent": "Mozilla/5.0"},
                timeout=5,
            )
            if resp.status_code == 200:
                suggestions.extend(str(x) for x in resp.json()[1][:4])
            else:
                print(f"⚠️ Autocomplete HTTP {resp.status_code} for '{q}'")
        except Exception as e:
            print(f"⚠️ Autocomplete failed for '{q}': {type(e).__name__}")
    return list(dict.fromkeys(suggestions))[:8]


def _cut(text, limit):
    """Trim to `limit` chars on a word boundary."""
    text = str(text or "").strip()
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0]
    return (cut or text[:limit]).rstrip(" -|,:")


def sanitize_yt_metadata(seo):
    """Enforce YouTube limits so an LLM answer can never make the upload fail."""
    title = re.sub(r"\s+", " ", str(seo.get("yt_title", ""))).strip()
    suffix = ""
    if title.lower().endswith("#shorts"):
        title, suffix = title[: -len("#shorts")].rstrip(), " #Shorts"
    seo["yt_title"] = (_cut(title, 95 - len(suffix)) + suffix).strip() or "XAUUSD Analysis #Shorts"

    seo["yt_description"] = str(seo.get("yt_description", ""))[:4800]

    tags, total = [], 0
    raw_tags = seo.get("yt_tags") or []
    if isinstance(raw_tags, str):
        raw_tags = raw_tags.split(",")
    for t in raw_tags:
        t = re.sub(r"[<>]", "", str(t)).strip().lstrip("#")
        if not t or len(t) > 60 or t.lower() in (x.lower() for x in tags):
            continue
        cost = len(t) + (2 if " " in t else 0) + 1  # YouTube counts quotes + separator
        if total + cost > 470:
            break
        tags.append(t)
        total += cost
    seo["yt_tags"] = tags[:15]
    return seo

def build_seo_package(smc, session_name, analysis=None):
    analysis = analysis or {}
    date_str = datetime.now(UTC).strftime("%d %b %Y")
    chosen_angle = random.choice(HOOK_ARCHETYPES)
    trending_queries = fetch_live_gold_autocomplete()
    recent_hooks = load_recent_hooks(8)

    live_price = f"${smc.get('live_price', '')}"
    dxy_suffix = "" if smc.get("dxy_stale") else f" | DXY: {smc.get('dxy_bias')}"
    bias_label = analysis.get("institutional_bias") or smc.get("bias_label", "NEUTRAL")
    catalyst = analysis.get("top_catalyst", "")
    setup = smc.get("trade_setup", {})

    levels_summary = (
        f"Supply OB: {smc.get('supply_zone')} | Watch: ${smc.get('watch_low')}-${smc.get('watch_high')} | "
        f"Target: ${setup.get('tp')} | SL: ${setup.get('sl')} (1:{setup.get('rr')} R:R)"
    )

    fallback = {
        "varied_hook_headline": _cut(f"GOLD {live_price} {setup.get('direction', 'SETUP')} MAP", 38),
        "yt_title": f"XAUUSD {session_name}: Watch {live_price} Liquidity ({date_str}) #Shorts",
        "yt_description": (
            f"XAUUSD {session_name} Smart Money Concepts & Liquidity Map ({date_str}).\n"
            f"Bias: {bias_label} | {levels_summary}\n"
            f"5M Status: {smc.get('m5_status', 'Pending')}{dxy_suffix}\n"
            f"#XAUUSD #GoldTrading #SmartMoneyConcepts #ForexTrading #Shorts\n"
            f"Educational analysis only. Not financial advice."
        ),
        "yt_tags": list(
            dict.fromkeys(
                [
                    "XAUUSD",
                    "XAUUSD analysis today",
                    "Gold trading",
                    "Gold price prediction",
                    f"XAUUSD {session_name.lower()}",
                    "Smart Money Concepts",
                    "ICT trading",
                    "Order block",
                    "Fair value gap",
                    "FR6FX",
                    "Shorts",
                    *trending_queries,
                ]
            )
        )[:15],
        "yt_pinned_comment": f"Are you LONG or SHORT on Gold ({live_price}) this {session_name}? Drop your target below! Free daily MT5 chart markups: {TELEGRAM_LINK}",
        "ig_caption": (
            f"Gold ({live_price}) {session_name} Institutional Map\n\n"
            f"- Bias: {bias_label}\n"
            f"- {levels_summary}\n"
            f"- 5M Trigger: {smc.get('m5_status', 'Pending')}\n\n"
            f"Save this setup before liquidity sweeps & check bio for full MT5 chart\n"
            f"#xauusd #goldtrading #smartmoneyconcepts #priceaction #forexsignals"
        ),
        "fb_caption": (
            f"Gold traders: does {live_price} hold or sweep next in the {session_name}? Drop your level below\n\n"
            f"{levels_summary}\n"
            f"#XAUUSD #GoldTrading #SmartMoneyConcepts"
        ),
        "fb_first_comment": f"Full high-res MT5 chart markup & live session desk updates in our free FR6FX Telegram: {TELEGRAM_LINK}",
        "tg_report_seo": analysis.get("telegram_caption", "")[:4090],
        "model_used": "offline-fallback",
    }

    if smc.get("dxy_stale"):
        hook_requirement = (
            'an exact price number (e.g., "GOLD $3784 SUPPLY REJECTION"). '
            "The DXY feed is stale: NEVER mention DXY or the dollar index anywhere."
        )
    else:
        hook_requirement = (
            'an exact price number or DXY % (e.g., "GOLD $3784 SUPPLY REJECTION" '
            'or "DXY +0.12% CRUSHES GOLD").'
        )

    prompt = f"""You are the FR6FX YouTube Shorts, Instagram Reels & Facebook Reels Growth Strategist.
Generate UNIQUE, high-CTR metadata grounded in exact live XAUUSD levels.

Session: {session_name} ({date_str})
Spot Gold: {live_price}{dxy_suffix}
Institutional Bias: {bias_label}
5M Execution Status: {smc.get('m5_status', 'Pending')}
Catalyst: {catalyst}
Key Levels: {levels_summary}
Live Google Trending Searches: {", ".join(trending_queries) or "xauusd analysis today, gold price prediction"}
Creative Hook Angle: {chosen_angle}
BANNED RECENT HOOKS (DO NOT REPEAT OR PARAPHRASE THESE): {json.dumps(recent_hooks)}
Telegram Link (ONLY for pinned/first comments, NEVER in yt_description or fb_caption): {TELEGRAM_LINK}

Strict Rules:
1. varied_hook_headline: 4-5 words, ALL CAPS, MUST include {hook_requirement} NEVER use "STOP FOMO BUYING" or "THE EXACT TRAP".
2. yt_title: Under 70 chars, curiosity-driven search title with exact price + #Shorts.
3. yt_description: 4 lines with exact levels, 5M status, 4 hashtags (#XAUUSD #GoldTrading #SmartMoneyConcepts #Shorts), and educational disclaimer. DO NOT include any URL/link in yt_description (links go in yt_pinned_comment so Shorts algorithm does not throttle reach).
4. yt_tags: 14 high-intent search tags blending XAUUSD tags + today's trending queries.
5. yt_pinned_comment: Short engaging poll question + free Telegram link ({TELEGRAM_LINK}).
6. ig_caption: 1-line specific hook + 3 level bullets + "Save this chart before the move & check bio for full MT5 markup" + 5 niche hashtags. Under 380 chars.
7. fb_caption: Engaging trader question in line 1 + 2-line setup summary + 3 hashtags. NO URLs.
8. fb_first_comment: Short comment with free Telegram link ({TELEGRAM_LINK}).

Return ONLY valid JSON with exact keys:
{{
  "varied_hook_headline": "...",
  "yt_title": "...",
  "yt_description": "...",
  "yt_tags": ["...", "..."],
  "yt_pinned_comment": "...",
  "ig_caption": "...",
  "fb_caption": "...",
  "fb_first_comment": "..."
}}"""

    parsed, model_used, _ = generate_ai_json(prompt, temperature=0.72, agent_name="SEOEngine")
    if isinstance(parsed, dict) and parsed.get("yt_title") and parsed.get("ig_caption"):
        if not parsed.get("fb_caption") or parsed.get("fb_caption").strip() == parsed.get("ig_caption").strip():
            parsed["fb_caption"] = fallback["fb_caption"]
        parsed["yt_description"] = re.sub(r"https?://\S+|t\.me/\S+", "", parsed.get("yt_description", fallback["yt_description"])).strip()
        parsed["fb_caption"] = re.sub(r"https?://\S+|t\.me/\S+", "", parsed["fb_caption"]).strip()
        parsed.setdefault("fb_first_comment", fallback["fb_first_comment"])
        parsed["tg_report_seo"] = fallback["tg_report_seo"]
        parsed["model_used"] = model_used
        return sanitize_yt_metadata(parsed)

    return sanitize_yt_metadata(fallback)
