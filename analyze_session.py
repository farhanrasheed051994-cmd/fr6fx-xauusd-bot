import json
import os
from datetime import UTC, datetime

from config import load_env

load_env()

from agents.gold_brain import run_gold_brain
from seo_engine import build_seo_package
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


def assert_fresh(smc):
    """Refuse to publish a 'live' reel built from an old MT5 snapshot."""
    limit = float(os.environ.get("MAX_DATA_AGE_MINS", "45") or 45)
    age = float(smc.get("mt5_age_mins") or 0)
    if age > limit and os.environ.get("ALLOW_STALE_DATA") != "1":
        raise RuntimeError(
            f"MT5 snapshot is {age:.0f} min old (limit {limit:.0f}). "
            "Run mt5_push.py for fresh data, or set ALLOW_STALE_DATA=1 to override."
        )


def generate_ai_analysis():
    smc = get_smc_market_data()
    assert_fresh(smc)
    session = detect_session()

    # 1. Unified Analyst & Scriptwriter (GoldBrain + 5M Execution + RAG)
    brain = run_gold_brain(smc, session, monitor_only=False)

    # 2. Unified Platform-Native SEO (YouTube + Instagram + Facebook)
    seo_pkg = build_seo_package(smc, session, brain)

    final_hook = (
        seo_pkg.get("varied_hook_headline")
        or brain.get("hook_headline")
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
        "voiceover_script": brain.get("voiceover_script", ""),
        "telegram_caption": brain.get("telegram_caption", ""),
        "chart_focus": brain.get("chart_focus", {}),
        "seo": seo_pkg,
        "is_weekend": bool(smc.get("is_weekend", False)),
    }

    with open("assets/analysis_output.json", "w", encoding="utf-8") as f:
        json.dump(output, f, indent=2)
    with open("data/seo_package.json", "w", encoding="utf-8") as f:
        json.dump(seo_pkg, f, indent=2)

    print(f"✅ Streamlined Analysis + SEO saved for {session} (${smc['live_price']})")
    return output


if __name__ == "__main__":
    generate_ai_analysis()
