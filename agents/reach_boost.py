import os
import random
import sys
from datetime import UTC, datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import generate_ai_json, load_env

load_env()

TELEGRAM_LINK = os.environ.get("TELEGRAM_LINK", "https://huggingface.co").strip()

HOOK_ARCHETYPES = [
    "LIQUIDITY TRAP ALERT (expose where retail stop-losses are resting before reversal)",
    "INSTITUTIONAL FOOTPRINT (highlight Smart Money displacement, FVG, or Order Block)",
    "MACRO & DXY DIVERGENCE (connect real-time macro catalyst & DXY pressure to Gold)",
    "CONTRARIAN EXECUTION RULE (challenge emotional FOMO entries with strict invalidation)",
    "SESSION KILLZONE GAMEPLAN (frame exact London/NY open sweep & target levels)",
]


def run_reach_boost(topic_title, session_name, bias_label, catalyst, live_price=""):
    date_str = datetime.now(UTC).strftime("%d %b %Y")
    chosen_angle = random.choice(HOOK_ARCHETYPES)

    prompt = f"""You are ReachBoost, Growth & Algorithm Strategist for FR6FX (XAUUSD Smart Money Concepts channel).
Generate DISTINCT, platform-native metadata so YouTube Shorts, Instagram Reels, and Facebook Reels each perform natively without duplicate text.

Session: {session_name} ({date_str})
Spot Gold: {live_price}
Institutional Bias: {bias_label}
Catalyst: {catalyst}
Draft Topic: {topic_title}
Creative Hook Angle to Use: {chosen_angle}
Bio / Free Desk Link: {TELEGRAM_LINK}

Strict Rules:
1. varied_hook_headline: Max 6 words, ALL CAPS, punchy. Do NOT start with "STOP BUYING" or "STOP SHORTING" unless strictly warranted—use the Creative Hook Angle above.
2. yt_title: Under 75 chars, search-optimized (include "XAUUSD" or "Gold", price/session context, and #Shorts).
3. yt_description: 4-5 lines structured for YouTube search indexing + key levels + educational disclaimer + link ({TELEGRAM_LINK}).
4. yt_tags: 12 high-volume comma-free keyword strings.
5. yt_pinned_comment: Engaging question + CTA to join free FR6FX desk ({TELEGRAM_LINK}).
6. ig_caption: Instagram Reels native style — 2-line curiosity hook + 3 concise bullet takeaways + "Full chart & levels in bio 🔗" + 6 targeted hashtags (#xauusd #goldtrading #smartmoneyconcepts #icttrading #forexanalysis #priceaction). Keep under 420 chars.
7. fb_caption: Facebook Reels native style — conversational trader debate question in line 1 to drive comments + short 2-line institutional insight + link ({TELEGRAM_LINK}) + 3 hashtags. Must be completely different wording from ig_caption.

Return ONLY valid JSON with exact keys:
{{
  "varied_hook_headline": "...",
  "yt_title": "...",
  "yt_description": "...",
  "yt_tags": ["...", "..."],
  "yt_pinned_comment": "...",
  "ig_caption": "...",
  "fb_caption": "..."
}}"""

    fallback = {
        "varied_hook_headline": str(topic_title or f"GOLD {session_name} MAP").upper()[
            :42
        ],
        "yt_title": f"XAUUSD {session_name} Liquidity Map ({date_str}) | Gold {live_price} #Shorts"[
            :95
        ],
        "yt_description": (
            f"Institutional XAUUSD {session_name} breakdown for {date_str}.\n"
            f"Bias: {bias_label} | Catalyst: {catalyst}\n"
            f"Live Spot Gold Levels & Free Telegram Desk: {TELEGRAM_LINK}\n"
            f"Educational Smart Money Concepts analysis only."
        ),
        "yt_tags": [
            "XAUUSD",
            "Gold Trading",
            "XAUUSD Analysis Today",
            "Smart Money Concepts",
            "ICT Trading",
            "Gold Price Prediction",
            "London Session Gold",
            "New York Session Gold",
            "Order Block",
            "Fair Value Gap",
            "FR6FX",
            "Shorts",
        ],
        "yt_pinned_comment": f"Are you bullish or bearish on Gold ({live_price}) this session? Drop your bias below 👇 Free chart & levels: {TELEGRAM_LINK}",
        "ig_caption": (
            f"Institutions just mapped the next move on Gold ({live_price}) 👀\n\n"
            f"• Session: {session_name}\n"
            f"• Bias: {bias_label}\n"
            f"• Catalyst: {catalyst}\n\n"
            f"Full annotated chart & levels in bio 🔗\n"
            f"#xauusd #goldtrading #smartmoneyconcepts #icttrading #priceaction #forexanalysis"
        ),
        "fb_caption": (
            f"Traders: is Gold ({live_price}) sweeping liquidity before a reversal, or continuing {bias_label.lower()}? Drop your chart view below 👇\n\n"
            f"Full {session_name} institutional levels & free Telegram desk: {TELEGRAM_LINK}\n"
            f"#XAUUSD #GoldTrading #SmartMoneyConcepts"
        ),
    }

    parsed, model_used, _ = generate_ai_json(
        prompt, temperature=0.55, agent_name="ReachBoost"
    )
    if isinstance(parsed, dict) and parsed.get("yt_title") and parsed.get("ig_caption"):
        if not parsed.get("fb_caption") or parsed.get("fb_caption") == parsed.get(
            "ig_caption"
        ):
            parsed["fb_caption"] = fallback["fb_caption"]
        parsed["ig_fb_caption"] = parsed["ig_caption"]
        parsed["model_used"] = model_used
        return parsed

    fallback["ig_fb_caption"] = fallback["ig_caption"]
    fallback["model_used"] = "offline-fallback"
    return fallback
