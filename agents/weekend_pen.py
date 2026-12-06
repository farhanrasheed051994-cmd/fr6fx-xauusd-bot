import json
import os
import re
import sys
from datetime import UTC, datetime

from google import genai

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from agents.gold_brain import retrieve_trained_rules
from agents.reach_boost import run_reach_boost
from config import generate_ai_json, load_env
from smc_engine import get_smc_market_data

load_env()
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()

SLOT_BLUEPRINTS = [
    {
        "slot": 1,
        "session_label": "Saturday Weekly Post-Mortem",
        "theme": "WEEKLY INSTITUTIONAL POST-MORTEM & LIQUIDITY TRAP",
        "angle": "Break down how Smart Money engineered liquidity sweeps across this past week on XAUUSD and why retail breakout entries failed.",
        "callout_label": "WEEKLY POST-MORTEM",
        "chart_focus": {
            "highlight_asia": True,
            "highlight_fvg": True,
            "show_rr_box": False,
            "callout_label": "WEEKLY POST-MORTEM",
        },
    },
    {
        "slot": 2,
        "session_label": "SMC Execution Masterclass",
        "theme": "INSTITUTIONAL FVG & DISPLACEMENT PLAYBOOK",
        "angle": "Teach a pure Smart Money Concepts lesson on identifying high-probability Fair Value Gaps, MSS confirmation, and avoiding inducement traps.",
        "callout_label": "SMC MASTERCLASS",
        "chart_focus": {
            "highlight_asia": False,
            "highlight_fvg": True,
            "show_rr_box": True,
            "callout_label": "SMC MASTERCLASS",
        },
    },
    {
        "slot": 3,
        "session_label": "Macro & DXY Outlook",
        "theme": "XAUUSD VS DXY MACRO CORRELATION BRIEFING",
        "angle": "Explain the macro relationship between DXY institutional structure, real yields, and how institutional desks position Gold ahead of next week.",
        "callout_label": "MACRO & DXY OUTLOOK",
        "chart_focus": {
            "highlight_asia": True,
            "highlight_fvg": False,
            "show_rr_box": False,
            "callout_label": "MACRO & DXY OUTLOOK",
        },
    },
    {
        "slot": 4,
        "session_label": "Monday Open Gameplan",
        "theme": "MONDAY OPEN LIQUIDITY MAP & EXECUTION PLAN",
        "angle": "Deliver a complete Sunday night institutional gameplan mapping Monday Asian range liquidity pools, premium/discount zones, and strict invalidation.",
        "callout_label": "MONDAY OPEN PLAN",
        "chart_focus": {
            "highlight_asia": True,
            "highlight_fvg": True,
            "show_rr_box": True,
            "callout_label": "MONDAY OPEN PLAN",
        },
    },
]


def _clean_tts_prices(text):
    text = re.sub(r"\$(\d+(?:\.\d+)?)", r"\1", str(text or ""))
    text = re.sub(r"\b(\d{4})\.\d+\b", lambda m: str(round(float(m.group(0)))), text)
    return text


def run_weekend_pen():
    smc = get_smc_market_data()
    client = genai.Client(api_key=GEMINI_API_KEY) if GEMINI_API_KEY else None
    rules = retrieve_trained_rules(
        client,
        "XAUUSD SMC liquidity sweep fair value gap weekly outlook",
        top_k=4,
    )

    trends = []
    if os.path.exists("data/weekend_trends.json"):
        try:
            with open("data/weekend_trends.json", "r", encoding="utf-8") as f:
                raw_trends = json.load(f)
            if isinstance(raw_trends, dict):
                trends = raw_trends.get("topics") or []
            elif isinstance(raw_trends, list):
                trends = raw_trends
        except Exception as e:
            print(f"⚠️ Weekend trend data could not be read: {type(e).__name__}")
            trends = []

    gold_int = round(float(smc.get("live_price", 3640)))
    asia_high = round(float(smc.get("asia_high", gold_int + 10)))
    asia_low = round(float(smc.get("asia_low", gold_int - 10)))
    sup_low = round(float(smc.get("supply_low", gold_int + 2)))
    sup_high = round(float(smc.get("supply_high", gold_int + 11)))
    dem_low = round(float(smc.get("demand_low", gold_int - 12)))
    dem_high = round(float(smc.get("demand_high", gold_int - 3)))
    dxy_bid = smc.get("dxy_now", "N/A")
    bias = smc.get("bias_label", "NEUTRAL")

    queue = []
    for idx, bp in enumerate(SLOT_BLUEPRINTS):
        trend_topic = (
            trends[idx]["topic"]
            if idx < len(trends)
            and isinstance(trends[idx], dict)
            and trends[idx].get("topic")
            else bp["theme"]
        )

        prompt = f"""You are WeekendPen, Senior Institutional XAUUSD Educator & Quantitative Analyst at FR6FX.
This is NOT a normal daily signal video—it is a deep, high-retention Weekend Masterclass Reel ({bp["session_label"]}).

Blueprint Theme: {bp["theme"]}
Editorial Angle: {bp["angle"]}
Trending Topic Hook: {trend_topic}

Current XAUUSD & Macro Context (use whole numbers ONLY, NO dollar signs or decimals in voiceover_script):
- Gold Reference Level: {gold_int}
- DXY Reference: {dxy_bid}
- Institutional Bias: {bias}
- Asia Liquidity Range: {asia_low} to {asia_high}
- Key Supply / Bearish OB: {sup_low} to {sup_high}
- Key Demand / Bullish OB: {dem_low} to {dem_high}
- FR6FX Knowledge Playbook Rules: {rules or "Wait for M15/M5 liquidity sweep + displacement + FVG retest before execution."}

Write a thorough, authoritative 40-second educational Reel script following this 4-step teaching arc:
1. Hook (0-5s): Pattern-interrupt opening exposing a specific institutional concept or trap.
2. Deep Institutional Breakdown (5-22s): Explain WHY Smart Money engineers liquidity and structure using concrete XAUUSD levels ({gold_int}, {sup_low}, {dem_high}) without sounding like a generic daily recap.
3. Rule-Based Execution Framework (22-33s): Give clear, step-by-step confirmation criteria (sweep -> displacement -> FVG/OB -> invalidation).
4. Weekend CTA (33-40s): Tell viewers to save this breakdown for Monday's open and join the free FR6FX Telegram desk in bio.

Return ONLY valid JSON with exact keys:
{{
  "hook_headline": "MAX 6 WORDS ALL CAPS PUNCHY TITLE",
  "voiceover_script": "95-115 words spoken script, plain numbers only (e.g. 3642), zero emojis, zero dollar signs, zero decimals",
  "telegram_caption": "Rich educational Telegram HTML summary with <b> headings, bullet points, key levels, and risk disclaimer"
}}"""

        ai_pkg, model_used, _ = generate_ai_json(
            prompt, temperature=0.45, agent_name=f"WeekendPen-Slot{bp['slot']}"
        )

        if not isinstance(ai_pkg, dict) or not ai_pkg.get("voiceover_script"):
            ai_pkg = {
                "hook_headline": bp["theme"][:38],
                "voiceover_script": (
                    f"Most Gold traders lose money on Monday because they skip weekend institutional mapping. "
                    f"Look at XAUUSD around {gold_int}. Smart Money builds resting liquidity above {asia_high} "
                    f"and below {asia_low} before delivering real displacement. Instead of guessing direction at the open, "
                    f"mark the institutional supply zone from {sup_low} to {sup_high} and demand from {dem_low} to {dem_high}. "
                    f"Wait for a clean liquidity sweep, an impulsive five-minute market structure shift, and a fair value gap retest "
                    f"with strict invalidation. Save this masterclass for Monday's session and join our free Telegram desk in bio."
                ),
                "telegram_caption": (
                    f"📚 <b>FR6FX WEEKEND MASTERCLASS — {bp['theme']}</b>\n\n"
                    f"• <b>Gold Reference:</b> ${gold_int} | <b>DXY:</b> {dxy_bid}\n"
                    f"• <b>Asia Liquidity Pool:</b> ${asia_low} – ${asia_high}\n"
                    f"• <b>Institutional Supply:</b> ${sup_low} – ${sup_high}\n"
                    f"• <b>Institutional Demand:</b> ${dem_low} – ${dem_high}\n\n"
                    f"📌 <i>Save this playbook before Monday's London open. Educational analysis only.</i>"
                ),
            }

        seo = run_reach_boost(
            topic_title=ai_pkg.get("hook_headline", bp["theme"]),
            session_name=bp["session_label"],
            bias_label=bias,
            catalyst=bp["theme"],
            live_price=f"${gold_int}",
            smc=smc,
        )

        queue.append(
            {
                "slot": bp["slot"],
                "session_label": bp["session_label"],
                "theme": bp["theme"],
                "hook_headline": str(ai_pkg.get("hook_headline", bp["theme"])).upper()[
                    :42
                ],
                "voiceover_script": _clean_tts_prices(
                    ai_pkg.get("voiceover_script", "")
                ),
                "telegram_caption": ai_pkg.get("telegram_caption", ""),
                "chart_focus": bp["chart_focus"],
                "seo": seo,
                "used": False,
                "status": "queued",
                "generated_utc": datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S"),
            }
        )

    os.makedirs("queue", exist_ok=True)
    with open("queue/weekend_reels.json", "w", encoding="utf-8") as f:
        json.dump(queue, f, indent=2)

    print(f"✅ WeekendPen generated {len(queue)} distinct weekend masterclass Reels!")
    return queue


if __name__ == "__main__":
    run_weekend_pen()
