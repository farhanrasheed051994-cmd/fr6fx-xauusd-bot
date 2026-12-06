import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import generate_ai_json, load_env

load_env()


def load_winning_hook():
    if os.path.exists("state/winning_hooks.json"):
        try:
            with open("state/winning_hooks.json", "r", encoding="utf-8") as f:
                return json.load(f).get(
                    "best_hook_formula", "Liquidity Trap Hook + Exact Price Level"
                )
        except Exception:
            pass
    return "Liquidity Trap Hook + Exact Price Level"


def normalize_for_tts(text):
    """Prevents TTS from spelling out trading acronyms or splitting prices."""
    txt = str(text or "")
    # Convert $3,636.66 -> 3636
    txt = re.sub(r"\$\s?([\d,]+)(?:\.\d+)?", lambda m: m.group(1).replace(",", ""), txt)
    txt = re.sub(r"\b(\d{3,5})\.\d+\b", r"\1", txt)

    replacements = [
        (r"\bFR6\s?FX\b", "F R 6 F X"),
        (r"\bXAUUSDm?\b", "Gold"),
        (r"\bDXYm?\b", "dollar index"),
        (r"\bCHoCH\b", "change of character"),
        (r"\bBOS\b", "break of structure"),
        (r"\bMSS\b", "market structure shift"),
        (r"\bFVG\b", "fair value gap"),
        (r"\bOB\b", "order block"),
        (r"\bEQH\b", "equal highs"),
        (r"\bEQL\b", "equal lows"),
        (r"\bH4\b", "four hour"),
        (r"\bH1\b", "one hour"),
        (r"\bM15\b", "fifteen minute"),
        (r"\bM5\b", "five minute"),
        (r"\bSL\b", "stop loss"),
        (r"\bTP\b", "take profit"),
        (r"\bR:R\b", "risk to reward"),
        (r"\bATH\b", "all time high"),
    ]
    for pattern, repl in replacements:
        txt = re.sub(pattern, repl, txt, flags=re.IGNORECASE)

    txt = txt.replace("$", "").replace("%", " percent")
    txt = re.sub(r"\s+", " ", txt)
    return txt.strip()


def run_chart_director(smc, session_name, gold_brain_analysis):
    hook_style = load_winning_hook()

    live_int = int(round(float(smc["live_price"])))
    a_low_int = int(round(float(smc["asia_low"])))
    a_high_int = int(round(float(smc["asia_high"])))
    w_low_int = int(round(float(smc["watch_low"])))
    w_high_int = int(round(float(smc["watch_high"])))
    inv_int = int(round(float(smc["invalidation"])))

    prompt = f"""
You are ChartDirector, an elite viral short-form scriptwriter for FR6FX (XAUUSD Smart Money Concepts).
Write a punchy, fast-paced 28-to-32 second vertical video script (75 to 88 words MAX) for YouTube Shorts, Instagram Reels, and Facebook Reels.

SESSION: {session_name}
WINNING HOOK FORMULA: {hook_style}
GOLDBRAIN BRIEF:
- Bias: {gold_brain_analysis.get("institutional_bias")}
- Catalyst: {gold_brain_analysis.get("top_catalyst")}
- Narrative: {gold_brain_analysis.get("market_narrative")}
- Execution Plan: {gold_brain_analysis.get("execution_plan")}

EXACT WHOLE-NUMBER LEVELS TO SPEAK:
- Spot Gold: {live_int}
- Asia Liquidity: {a_low_int} to {a_high_int}
- Watch Zone: {w_low_int} to {w_high_int}
- Invalidation: {inv_int}

CRITICAL RULES FOR MAXIMUM RETENTION:
1. Length: STRICTLY 75 to 88 words (~30 seconds). Short, sharp sentences (8-12 words each).
2. Hook (First 3 seconds): Open with immediate tension around {live_int} and the {session_name} liquidity trap. Never start with "Gold is in a..." or "Welcome back".
3. Spoken English Only: Spell out words naturally ("change of character", "break of structure", "fair value gap", "dollar index", "stop loss"). NEVER write acronyms like CHoCH, BOS, FVG, SL, or dollar signs ($).
4. Seamless Loop Ending: Do NOT say "link in bio" or "full breakdown in Telegram" at the end (that causes viewers to swipe early). Instead, end with a punchy conditional line that flows right back into the opening sentence!

Return ONLY valid JSON:
{{
  "hook_headline": "4-5 WORD PUNCHY BANNER IN ALL CAPS",
  "voiceover_script": "75-88 word natural spoken script with zero acronyms or symbols",
  "telegram_caption": "Clean 4-bullet institutional Telegram summary with exact $ levels",
  "chart_focus": {{
    "highlight_asia": true,
    "highlight_fvg": true,
    "show_rr_box": true,
    "callout_label": "2-3 WORD BADGE e.g. NY LIQUIDITY TRAP"
  }}
}}
"""

    result, model_used, model_errors = generate_ai_json(
        prompt, temperature=0.4, agent_name="ChartDirector"
    )

    if not isinstance(result, dict) or not result.get("voiceover_script"):
        result = {
            "hook_headline": f"GOLD {live_int} {session_name.upper()} TRAP",
            "voiceover_script": (
                f"Gold just pushed into {live_int} right before the {session_name}, and retail traders are chasing the breakout. "
                f"With the dollar index shifting and liquidity resting between {a_low_int} and {a_high_int}, smart money is hunting stops first. "
                f"Watch the institutional zone from {w_low_int} to {w_high_int} for a clean five minute change of character. "
                f"Keep your stop loss protected beyond {inv_int}, because if that level breaks, the entire setup flips."
            ),
            "telegram_caption": (
                f"🟡 <b>XAUUSD {session_name} Institutional Brief</b>\n"
                f"• <b>Spot:</b> ${smc['live_price']} | <b>Bias:</b> {gold_brain_analysis.get('institutional_bias')}\n"
                f"• <b>Catalyst:</b> {gold_brain_analysis.get('top_catalyst')}\n"
                f"• <b>Watch Zone:</b> ${smc['watch_low']} – ${smc['watch_high']} (SL: ${smc['invalidation']})"
            ),
            "chart_focus": {
                "highlight_asia": True,
                "highlight_fvg": True,
                "show_rr_box": True,
                "callout_label": "LIQUIDITY TRAP",
            },
            "model_used": "offline-fallback",
        }

    if not isinstance(result.get("chart_focus"), dict):
        result["chart_focus"] = {
            "highlight_asia": True,
            "highlight_fvg": True,
            "show_rr_box": True,
            "callout_label": "LIQUIDITY TRAP",
        }

    result["voiceover_script"] = normalize_for_tts(result.get("voiceover_script", ""))
    result.setdefault("model_used", model_used or "offline-fallback")
    return result
