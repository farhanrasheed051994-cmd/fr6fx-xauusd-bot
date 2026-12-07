import json
import os
from datetime import UTC, datetime

from config import load_env

load_env()

from agents.chart_director import run_chart_director
from agents.gold_brain import run_gold_brain
from agents.reach_boost import run_reach_boost
from smc_engine import get_smc_market_data


def detect_session():
    now_utc = datetime.now(UTC)
    hr = now_utc.hour
    if 6 <= hr < 11:
        return "London Session"
    elif 11 <= hr < 16:
        return "New York Session"
    elif 16 <= hr < 21:
        return "US Session Close"
    else:
        return "Asian Session"


def generate_ai_analysis():
    smc = get_smc_market_data()
    session = detect_session()

    # 1. Agent 1: GoldBrain (SMC + Fundamental + Supabase RAG Analyst)
    brain = run_gold_brain(smc, session, monitor_only=False)

    # 2. Agent 2: ChartDirector (Punchy 30s Retention Script & Visual Choreographer)
    script_pkg = run_chart_director(smc, session, brain)

    # 3. Agent 3: ReachBoost (Live Google Autocomplete + Platform-Native SEO)
    seo_pkg = run_reach_boost(
        topic_title=script_pkg.get("hook_headline", f"XAUUSD {session}"),
        session_name=session,
        bias_label=brain.get("institutional_bias", smc["bias_label"]),
        catalyst=brain.get("top_catalyst", ""),
        live_price=f"${smc['live_price']}",
        smc=smc,
    )

    final_hook = (
        seo_pkg.get("varied_hook_headline")
        or script_pkg.get("hook_headline")
        or f"GOLD {session.upper()} TRAP"
    )

    os.makedirs("assets", exist_ok=True)
    os.makedirs("data", exist_ok=True)

    output = {
        "session": session,
        "timestamp_utc": datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S"),
        "smc": smc,
        "gold_brain": brain,
        "hook_headline": final_hook,
        "hook_title": final_hook,
        "voiceover_script": script_pkg.get("voiceover_script", ""),
        "telegram_caption": script_pkg.get("telegram_caption", ""),
        "chart_focus": script_pkg.get("chart_focus", {}),
        "seo": seo_pkg,
        "is_weekend": False,
    }

    with open("assets/analysis_output.json", "w", encoding="utf-8") as f:
        json.dump(output, f, indent=2)
    with open("data/seo_package.json", "w", encoding="utf-8") as f:
        json.dump(seo_pkg, f, indent=2)

    print(
        f"✅ Full 3-Agent Session Analysis + SEO saved for {session} (${smc['live_price']})"
    )
    return output


if __name__ == "__main__":
    generate_ai_analysis()
