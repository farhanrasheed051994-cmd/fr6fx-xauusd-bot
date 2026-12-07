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
                "https://google.com",
                params={"client": "firefox", "q": q},
                timeout=5,
            )
            if resp.status_code == 200:
                suggestions.extend(resp.json()[1][:4])
        except Exception:
            pass
    return list(dict.fromkeys(suggestions))[:8]


def build_seo_package(smc, session_name, analysis=None):
    """Unified platform-native SEO generator for YouTube Shorts, Instagram Reels & Facebook Reels."""
    analysis = analysis or {}
    date_str = datetime.now(UTC).strftime("%d %b %Y")
    chosen_angle = random.choice(HOOK_ARCHETYPES)
    trending_queries = fetch_live_gold_autocomplete()

    live_price = f"${smc.get('live_price', '')}"
    bias_label = analysis.get("institutional_bias") or smc.get("bias_label", "NEUTRAL")
    catalyst = analysis.get("top_catalyst", "")
    topic_title = analysis.get("hook_headline") or analysis.get("hook_title") or f"GOLD {session_name.upper()} TRAP"

    levels_summary = (
        f"Supply OB: {smc.get('supply_zone')} | Watch Zone: ${smc.get('watch_low')}-${smc.get('watch_high')} | "
        f"Demand OB: {smc.get('demand_zone')} | Invalidation: ${smc.get('invalidation')}"
    )

    fallback = {
        "varied_hook_headline": str(topic_title).upper()[:40],
        "yt_title": f"XAUUSD {session_name} Setup ({date_str}) | Gold {live_price} #Shorts"[:85],
        "yt_description": (
            f"XAUUSD {session_name} Smart Money Concepts breakdown for {date_str}.\n"
            f"Bias: {bias_label} | {levels_summary}\n"
            f"5M Confirmation: {smc.get('m5_status', 'Pending')}\n"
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
        "yt_pinned_comment": f"Bullish or Bearish on Gold ({live_price}) this session? Drop your level below. Free chart markup: {TELEGRAM_LINK}",
        "ig_caption": (
            f"Smart Money just set the {session_name} trap on Gold ({live_price})\n\n"
            f"- Bias: {bias_label}\n"
            f"- {levels_summary}\n"
            f"- 5M Status: {smc.get('m5_status', 'Pending')}\n\n"
            f"Save this setup before the move & check bio for full MT5 markup\n"
            f"#xauusd #goldtrading #smartmoneyconcepts #priceaction"
        ),
        "fb_caption": (
            f"Traders: is Gold ({live_price}) sweeping liquidity for a reversal, or continuing {bias_label.lower()} this {session_name}? Drop your view below\n\n"
            f"{levels_summary}\n"
            f"#XAUUSD #GoldTrading #SmartMoneyConcepts"
        ),
        "fb_first_comment": f"Full high-res MT5 chart markup & execution plan in our free FR6FX Telegram: {TELEGRAM_LINK}",
        "tg_report_seo": analysis.get("telegram_caption", "")[:4090],
        "model_used": "offline-fallback",
    }

    prompt = f"""You are the FR6FX Growth & SEO Strategist for an institutional XAUUSD Smart Money Concepts channel.
Generate DISTINCT, platform-native metadata so YouTube Shorts, Instagram Reels, and Facebook Reels each rank natively.

Session: {session_name} ({date_str})
Spot Gold: {live_price}
Institutional Bias: {bias_label}
5M Confirmation Status: {smc.get('m5_status', 'Pending')}
Catalyst: {catalyst}
Key Levels: {levels_summary}
Live Google Trending Searches Today: {", ".join(trending_queries) or "xauusd analysis today, gold price prediction"}
Draft Hook: {topic_title}
Creative Hook Angle: {chosen_angle}
Telegram Link: {TELEGRAM_LINK}

Strict Rules:
1. varied_hook_headline: Max 5 words, ALL CAPS, punchy.
2. yt_title: Under 72 chars, high-intent trader search title (e.g., "XAUUSD {session_name} Setup: Watch {live_price} Liquidity! #Shorts").
3. yt_description: Clean 4-line institutional breakdown with exact levels, trending keywords, Telegram link ({TELEGRAM_LINK}), and educational disclaimer.
4. yt_tags: 14 high-intent search tags blending XAUUSD tags + today's trending queries.
5. yt_pinned_comment: Short debate question asking traders for their bias + free Telegram link ({TELEGRAM_LINK}).
6. ig_caption: Instagram Reels style - 1-line scroll-stopping hook + 3 crisp level bullets + "Save this chart before the move & check bio for full MT5 markup" + 4 niche hashtags (#xauusd #goldtrading #smartmoneyconcepts #priceaction). Under 380 chars.
7. fb_caption: Facebook Reels style - engaging trader debate question in line 1 + 2-line setup summary + 3 hashtags. DO NOT include any URL/link in fb_caption.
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

    parsed, model_used, _ = generate_ai_json(prompt, temperature=0.55, agent_name="SEOEngine")
    if isinstance(parsed, dict) and parsed.get("yt_title") and parsed.get("ig_caption"):
        if not parsed.get("fb_caption") or parsed.get("fb_caption").strip() == parsed.get("ig_caption").strip():
            parsed["fb_caption"] = fallback["fb_caption"]
        parsed["fb_caption"] = re.sub(r"https?://\S+|t\.me/\S+", "", parsed["fb_caption"]).strip()
        parsed.setdefault("fb_first_comment", fallback["fb_first_comment"])
        parsed["tg_report_seo"] = fallback["tg_report_seo"]
        parsed["model_used"] = model_used
        return parsed

    return fallback
