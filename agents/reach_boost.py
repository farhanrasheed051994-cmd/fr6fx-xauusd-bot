import os
import random
import re
import sys
from datetime import UTC, datetime

import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import generate_ai_json, load_env

load_env()

TELEGRAM_LINK = os.environ.get("TELEGRAM_LINK", "https://t.me/fr6fx_official").strip()
if "huggingface.co" in TELEGRAM_LINK:
    TELEGRAM_LINK = "https://t.me/fr6fx_official"

HOOK_ARCHETYPES = [
    "LIQUIDITY TRAP ALERT (expose where retail stop-losses are resting before reversal)",
    "INSTITUTIONAL FOOTPRINT (highlight Smart Money displacement, FVG, or Order Block)",
    "MACRO & DXY DIVERGENCE (connect real-time macro catalyst & DXY pressure to Gold)",
    "CONTRARIAN EXECUTION RULE (challenge emotional FOMO entries with strict invalidation)",
    "SESSION KILLZONE GAMEPLAN (frame exact London/NY open sweep & target levels)",
]


def fetch_live_gold_autocomplete():
    """Fetches real-time trending Google search queries for XAUUSD/Gold (zero API key)."""
    suggestions = []
    for q in ("xauusd", "gold price", "xauusd analysis"):
        try:
            resp = requests.get(
                "https://suggestqueries.google.com/complete/search",
                params={"client": "firefox", "q": q},
                timeout=5,
            )
            if resp.status_code == 200:
                suggestions.extend(resp.json()[1][:4])
        except Exception:
            pass
    return list(dict.fromkeys(suggestions))[:8]


def run_reach_boost(
    topic_title, session_name, bias_label, catalyst, live_price="", smc=None
):
    date_str = datetime.now(UTC).strftime("%d %b %Y")
    chosen_angle = random.choice(HOOK_ARCHETYPES)
    trending_queries = fetch_live_gold_autocomplete()
    smc = smc or {}

    levels_summary = ""
    if smc:
        levels_summary = (
            f"Supply OB: {smc.get('supply_zone')} | Watch Zone: ${smc.get('watch_low')}-${smc.get('watch_high')} | "
            f"Demand OB: {smc.get('demand_zone')} | Invalidation: ${smc.get('invalidation')}"
        )

    prompt = f"""You are ReachBoost, Growth & Algorithm Strategist for FR6FX (XAUUSD Smart Money Concepts channel).
Generate DISTINCT, platform-native metadata so YouTube Shorts, Instagram Reels, and Facebook Reels each rank natively.

Session: {session_name} ({date_str})
Spot Gold: {live_price}
Institutional Bias: {bias_label}
Catalyst: {catalyst}
Key Levels: {levels_summary or "See chart"}
Live Google Trending Searches Today: {", ".join(trending_queries) or "xauusd analysis today, gold price prediction"}
Draft Topic: {topic_title}
Creative Hook Angle: {chosen_angle}
Telegram Link: {TELEGRAM_LINK}

Strict Rules:
1. varied_hook_headline: Max 5 words, ALL CAPS, punchy. Must fit the Creative Hook Angle.
2. yt_title: Under 72 chars, natural trader search title (e.g., "XAUUSD {session_name} Setup: Watch {live_price} Liquidity! #Shorts"). Never include spammy multi-year predictions.
3. yt_description: Clean, natural 4-line institutional breakdown with exact key levels, trending search keywords, Telegram link ({TELEGRAM_LINK}), and educational disclaimer.
4. yt_tags: 14 high-intent search tags (blend static XAUUSD tags + today's live Google trending queries).
5. yt_pinned_comment: Short debate question asking traders for their bias + free Telegram link ({TELEGRAM_LINK}).
6. ig_caption: Instagram Reels native style — 1-line scroll-stopping hook + 3 crisp level bullets + "Save this chart before the move & check bio for full MT5 markup" + 4 niche hashtags (#xauusd #goldtrading #smartmoneyconcepts #priceaction). Under 380 chars.
7. fb_caption: Facebook Reels native style — engaging trader debate question in line 1 + 2-line setup summary + 3 hashtags. DO NOT include any URL/link in fb_caption (links go in first comment to avoid Facebook reach suppression).
8. fb_first_comment: Short comment containing the free Telegram desk link ({TELEGRAM_LINK}) + bonus level note.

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

    fallback = {
        "varied_hook_headline": str(topic_title or f"GOLD {session_name} MAP").upper()[
            :40
        ],
        "yt_title": f"XAUUSD {session_name} Setup ({date_str}) | Gold {live_price} #Shorts"[
            :85
        ],
        "yt_description": (
            f"XAUUSD {session_name} Smart Money Concepts breakdown for {date_str}.\n"
            f"Bias: {bias_label} | {levels_summary}\n"
            f"Free FR6FX Telegram Chart Markups: {TELEGRAM_LINK}\n"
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
        "yt_pinned_comment": f"Bullish 🟢 or Bearish 🔴 on Gold ({live_price}) this session? Drop your level below 👇 Free chart markup: {TELEGRAM_LINK}",
        "ig_caption": (
            f"Smart Money just set the {session_name} trap on Gold ({live_price}) 👀\n\n"
            f"• Bias: {bias_label}\n"
            f"• {levels_summary or 'Watch M5 liquidity sweep'}\n\n"
            f"Save this setup before the move & grab the full chart in bio 🔗\n"
            f"#xauusd #goldtrading #smartmoneyconcepts #priceaction"
        ),
        "fb_caption": (
            f"Traders: is Gold ({live_price}) sweeping liquidity for a reversal, or continuing {bias_label.lower()} this {session_name}? Drop your chart view below 👇\n\n"
            f"{levels_summary}\n"
            f"#XAUUSD #GoldTrading #SmartMoneyConcepts"
        ),
        "fb_first_comment": f"📲 Full high-res MT5 chart markup & execution plan in our free FR6FX Telegram: {TELEGRAM_LINK}",
    }

    parsed, model_used, _ = generate_ai_json(
        prompt, temperature=0.55, agent_name="ReachBoost"
    )
    if isinstance(parsed, dict) and parsed.get("yt_title") and parsed.get("ig_caption"):
        if (
            not parsed.get("fb_caption")
            or parsed.get("fb_caption").strip() == parsed.get("ig_caption").strip()
        ):
            parsed["fb_caption"] = fallback["fb_caption"]
        # Strip any accidental URLs from fb_caption so Meta doesn't throttle reach
        parsed["fb_caption"] = re.sub(
            r"https?://\S+|t\.me/\S+", "", parsed["fb_caption"]
        ).strip()
        parsed.setdefault("fb_first_comment", fallback["fb_first_comment"])
        parsed["model_used"] = model_used
        return parsed

    fallback["ig_fb_caption"] = fallback["ig_caption"]
    fallback["model_used"] = "offline-fallback"
    return fallback
