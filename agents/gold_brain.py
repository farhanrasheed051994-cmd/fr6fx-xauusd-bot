import os
import re
import sys
import json
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
import requests
from google import genai
from google.genai import types

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import load_env, get_gemini_model_candidates, generate_ai_json, scrub_secrets

load_env()

SUPABASE_URL = os.environ.get("SUPABASE_URL", "").rstrip("/").removesuffix("/rest/v1")
SUPABASE_KEY = os.environ.get("SUPABASE_KEY", "").strip()
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
# Internal co-pilot alerts must never fall back to the public channel.
PRIVATE_CHAT_ID = os.environ.get("PRIVATE_TELEGRAM_ID", "").strip()


def clean_tg_token(raw_tok):
    tok = re.sub(r"[\r\n\t\"']", "", str(raw_tok or "")).strip()
    tok = re.sub(r"^(?:https?://)?[^/]+/bot", "", tok)
    tok = re.sub(r"^bot(?=\d+:)", "", tok)
    return tok


def fetch_usd_economic_calendar():
    """Fetch this week's ForexFactory calendar JSON and keep today's USD events."""
    url = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
    today = datetime.now(timezone.utc).date()
    events = []
    try:
        resp = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=12)
        if resp.status_code == 200:
            for item in resp.json():
                if (item.get("country") or "").strip() != "USD":
                    continue
                if (item.get("impact") or "").strip() not in ("High", "Medium"):
                    continue
                raw_date = (item.get("date") or "").strip()
                try:
                    ev_dt = datetime.fromisoformat(raw_date.replace("Z", "+00:00"))
                    if ev_dt.tzinfo is not None:
                        ev_dt = ev_dt.astimezone(timezone.utc)
                    ev_date = ev_dt.date()
                except Exception:
                    continue
                if ev_date != today:
                    continue
                title = (item.get("title") or "").strip()
                ev_time = (item.get("time") or "").strip()
                forecast = (item.get("forecast") or "N/A").strip() or "N/A"
                previous = (item.get("previous") or "N/A").strip() or "N/A"
                events.append(
                    f"[{item.get('impact')}] {ev_time}: {title} "
                    f"(Forecast: {forecast}, Prev: {previous})"
                )
    except Exception as e:
        print("⚠️ Economic calendar fetch failed:", scrub_secrets(str(e)))
    return events[:6]


def fetch_gold_macro_headlines():
    rss_url = (
        "https://news.google.com/rss/search?"
        "q=gold+price+OR+XAUUSD+when:1d&hl=en-US&gl=US&ceid=US:en"
    )
    headlines = []
    try:
        resp = requests.get(rss_url, headers={"User-Agent": "Mozilla/5.0"}, timeout=12)
        if resp.status_code == 200 and resp.text.lstrip().startswith("<"):
            root = ET.fromstring(resp.text)
            for item in root.findall(".//item")[:5]:
                title = (item.findtext("title") or "").strip()
                if title:
                    headlines.append(title)
    except Exception as e:
        print("⚠️ Macro headline fetch failed:", scrub_secrets(str(e)))
    return headlines


def retrieve_trained_rules(client, query_text, top_k=4):
    if not SUPABASE_URL or not SUPABASE_KEY or not client:
        return []
    try:
        emb_res = client.models.embed_content(
            model="gemini-embedding-001",
            contents=query_text,
            config=types.EmbedContentConfig(output_dimensionality=768),
        )
        query_vec = emb_res.embeddings[0].values

        rpc_url = f"{SUPABASE_URL}/rest/v1/rpc/match_gold_knowledge"
        headers = {
            "apikey": SUPABASE_KEY,
            "Authorization": f"Bearer {SUPABASE_KEY}",
            "Content-Type": "application/json",
        }
        resp = requests.post(
            rpc_url,
            headers=headers,
            json={"query_embedding": query_vec, "match_threshold": 0.50, "match_count": top_k},
            timeout=15,
        )
        if resp.status_code == 200:
            rows = resp.json()
            return [f"[{r.get('title', 'Rule')}]: {r.get('content', '')}" for r in rows]
        print(f"⚠️ Supabase RAG lookup returned HTTP {resp.status_code}: {resp.text[:180]}")
    except Exception as e:
        print("⚠️ Supabase RAG lookup failed:", scrub_secrets(str(e)))
    return []
def check_duplicate_alert(bias, key_level):
    if not SUPABASE_URL or not SUPABASE_KEY:
        return False
    try:
        url = f"{SUPABASE_URL}/rest/v1/xauusd_alerts?select=bias,key_level,created_at&order=created_at.desc&limit=1"
        headers = {"apikey": SUPABASE_KEY, "Authorization": f"Bearer {SUPABASE_KEY}"}
        resp = requests.get(url, headers=headers, timeout=10)
        if resp.status_code == 200 and resp.json():
            last = resp.json()[0]
            if last.get("bias") == bias and last.get("key_level") == key_level:
                return True
    except Exception as e:
        print("⚠️ Duplicate-alert lookup failed:", scrub_secrets(str(e)))
    return False


def log_alert_to_supabase(session, bias, key_level, summary):
    if not SUPABASE_URL or not SUPABASE_KEY:
        return
    try:
        url = f"{SUPABASE_URL}/rest/v1/xauusd_alerts"
        headers = {
            "apikey": SUPABASE_KEY,
            "Authorization": f"Bearer {SUPABASE_KEY}",
            "Content-Type": "application/json",
            "Prefer": "return=minimal",
        }
        requests.post(
            url,
            headers=headers,
            json={"session": session, "bias": bias, "key_level": key_level, "summary": summary},
            timeout=10,
        )
    except Exception as e:
        print("⚠️ Supabase alert logging failed:", scrub_secrets(str(e)))


def _telegram_safe_html(text):
    """Telegram's HTML mode does not support <br>, and unknown tags cause HTTP 400."""
    text = str(text or "")
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    return text[:4090]


def send_private_copilot_alert(text):
    clean_tok = clean_tg_token(TELEGRAM_BOT_TOKEN)
    if not clean_tok or not PRIVATE_CHAT_ID:
        return
    url = f"https://api.telegram.org/bot{clean_tok}/sendMessage"
    try:
        requests.post(
            url,
            data={
                "chat_id": PRIVATE_CHAT_ID,
                "text": _telegram_safe_html(text),
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
            },
            timeout=15,
        )
    except Exception as e:
        print("⚠️ Private Telegram alert failed:", scrub_secrets(str(e)))



def load_winning_hook():
    if os.path.exists("state/winning_hooks.json"):
        try:
            with open("state/winning_hooks.json", "r", encoding="utf-8") as f:
                return json.load(f).get("best_hook_formula", "Liquidity Trap Hook + Exact Price Level")
        except Exception:
            pass
    return "Liquidity Trap Hook + Exact Price Level"


def normalize_for_tts(text):
    """Prevents TTS from spelling out trading acronyms or splitting prices."""
    txt = str(text or "")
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
        (r"\bH1\b", "one hour"),
        (r"\bM15\b", "fifteen minute"),
        (r"\bM5\b", "five minute"),
        (r"\bSL\b", "stop loss"),
        (r"\bTP\b", "take profit"),
        (r"\bR:R\b", "risk to reward"),
    ]
    for pattern, repl in replacements:
        txt = re.sub(pattern, repl, txt, flags=re.IGNORECASE)
    txt = txt.replace("$", "").replace("%", " percent")
    return re.sub(r"\s+", " ", txt).strip()


def run_gold_brain(smc, session_name, monitor_only=False):
    client = genai.Client(api_key=GEMINI_API_KEY) if GEMINI_API_KEY else None

    calendar_events = fetch_usd_economic_calendar()
    headlines = fetch_gold_macro_headlines()

    rag_query = (
        f"XAUUSD {session_name} {smc['bias_label']} {smc['pa_signal']} "
        f"H1 {smc['h1_structure']} M15 {smc['structure_tag']} DXY {smc['dxy_bias']}"
    )
    matched_rules = retrieve_trained_rules(client, rag_query, top_k=4)

    rules_block = "\n".join(matched_rules) if matched_rules else "Standard FR6FX SMC liquidity sweep + M5 CHoCH rules."
    cal_block = "\n".join(calendar_events) if calendar_events else "No high-impact USD news scheduled today."
    news_block = "\n".join(headlines) if headlines else "Normal macro session conditions."

    prompt = f"""
You are GoldBrain, an institutional XAUUSD (Gold) Technical & Fundamental Co-Pilot Analyst.
Analyze the live MT5 Smart Money Concepts data, macro calendar, news, and the trader's trained rules.
Act strictly as an analytical assistant (never auto-trade).

SESSION: {session_name} | UTC: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M')}
LIVE SMC DATA:
- Spot Gold: ${smc['live_price']} ({smc['pct_change']}%) | ATR(15m): {smc['atr_m15']}
- Technical Score: {smc['bias_score']}/100 ({smc['bias_label']})
- H1 Structure: {smc['h1_structure']} | M15 Structure: {smc['structure_tag']}
- Asia Range: ${smc['asia_low']} - ${smc['asia_high']} | Liquidity Read: {smc['pa_signal']}
- EQH Pool: {smc.get('eqh_pool')} | EQL Pool: {smc.get('eql_pool')} | Unmitigated FVG: {smc.get('fvg')}
- Supply OB: {smc['supply_zone']} | Demand OB: {smc['demand_zone']} | 50% EQ: ${smc['equilibrium']}
- 5M Execution Status: {smc.get('m5_status', 'PENDING')} ({smc.get('m5_structure', '')})
- Watch Zone: ${smc['watch_low']} - ${smc['watch_high']} | Invalidation: ${smc['invalidation']}
- R:R Setup: {smc['trade_setup']['direction']} Entry ${smc['trade_setup']['entry']} | SL ${smc['trade_setup']['sl']} | TP ${smc['trade_setup']['tp']} (1:{smc['trade_setup']['rr']})
- DXY: {smc['dxy_bias']}
- Winning Hook Formula: {load_winning_hook()}

TODAY'S USD ECONOMIC CALENDAR:
{cal_block}

LIVE GOLD / MACRO HEADLINES:
{news_block}

TRADER'S TRAINED STRATEGY RULES (FROM KNOWLEDGE BASE):
{rules_block}

Return ONLY valid JSON:
{{
  "institutional_bias": "BULLISH" or "BEARISH" or "NEUTRAL",
  "confidence_score": 1-100,
  "top_catalyst": "1 short sentence summarizing the main fundamental/macro driver right now",
  "news_risk_warning": "Warning if high-impact USD news is near, else 'Clear macro window'",
  "market_narrative": "3-4 sentences explaining true SMC liquidity narrative + DXY/fundamental confluence",
  "execution_plan": "Exact M5 confirmation criteria inside Watch Zone ${smc['watch_low']}-${smc['watch_high']} and invalidation",
  "alert_worthy": true or false,
  "private_alert_html": "Concise HTML alert for the trader's private Telegram if alert_worthy is true",
  "hook_headline": "4-5 WORD PUNCHY BANNER IN ALL CAPS",
  "voiceover_script": "75-88 word natural spoken script (NO acronyms like CHoCH/BOS/FVG/SL or $ signs; use whole numbers only; reflect 5M Execution Status accurately; end with a conditional loop line)",
  "telegram_caption": "Clean 4-bullet institutional Telegram summary with exact $ levels",
  "chart_focus": {{
    "highlight_asia": true,
    "highlight_fvg": true,
    "show_rr_box": true,
    "callout_label": "2-3 WORD BADGE e.g. NY LIQUIDITY TRAP"
  }}
}}
"""

    model_used = None
    model_errors = []
    analysis, model_used, model_errors = generate_ai_json(prompt, temperature=0.35, agent_name="GoldBrain")

    if not isinstance(analysis, dict) or not analysis:
        first_event = calendar_events[0] if calendar_events else "Technical liquidity rotation around Asia range & DXY flow"
        first_warn = calendar_events[0] if calendar_events else "Clear macro window"
        analysis = {
            "institutional_bias": "BULLISH" if "BULLISH" in smc["bias_label"] else ("BEARISH" if "BEARISH" in smc["bias_label"] else "NEUTRAL"),
            "confidence_score": smc["bias_score"],
            "top_catalyst": first_event,
            "news_risk_warning": first_warn,
            "market_narrative": f"Gold is trading at ${smc['live_price']} with {smc['pa_signal']}. DXY sits at {smc['dxy_bias']} while H1 shows {smc['h1_structure']}.",
            "execution_plan": f"Wait for M5 CHoCH inside ${smc['watch_low']}-${smc['watch_high']} with invalidation beyond ${smc['invalidation']}.",
            "alert_worthy": bool(smc.get("volatility_alert")),
            "private_alert_html": f"<b>GoldBrain Co-Pilot ({session_name})</b>\nSpot: <b>${smc['live_price']}</b> | {smc['bias_label']}\n{smc['pa_signal']}\nWatch Zone: <code>${smc['watch_low']}-${smc['watch_high']}</code>",
            "model_used": "offline-fallback",
            "fallback_reason": "No Gemini response; used deterministic SMC fallback.",
        }

    # LLM output can be a list or miss keys; normalise before anything indexes it.
    if not isinstance(analysis, dict):
        analysis = {}
    analysis.setdefault(
        "institutional_bias",
        "BULLISH" if "BULLISH" in smc["bias_label"] else ("BEARISH" if "BEARISH" in smc["bias_label"] else "NEUTRAL"),
    )
    analysis.setdefault("confidence_score", smc["bias_score"])
    analysis.setdefault("top_catalyst", "Technical liquidity rotation around Asia range & DXY flow")
    analysis.setdefault("news_risk_warning", "Clear macro window")
    analysis.setdefault("market_narrative", f"Gold is trading at ${smc['live_price']} with {smc['pa_signal']}.")
    analysis.setdefault(
        "execution_plan",
        f"Wait for M5 CHoCH inside ${smc['watch_low']}-${smc['watch_high']} with invalidation beyond ${smc['invalidation']}.",
    )
    analysis.setdefault("alert_worthy", False)
    live_int = int(round(float(smc["live_price"])))
    w_low_int = int(round(float(smc["watch_low"])))
    w_high_int = int(round(float(smc["watch_high"])))
    inv_int = int(round(float(smc["invalidation"])))
    tp_int = int(round(float(smc["trade_setup"]["tp"])))
    m5_line = "Five minute structure is already confirmed." if smc.get("m5_confirmed") else "Wait for a five minute change of character before entering."

    analysis.setdefault(
        "private_alert_html",
        f"<b>GoldBrain Co-Pilot ({session_name})</b>\nSpot: <b>${smc['live_price']}</b> | {smc['bias_label']}",
    )
    analysis.setdefault("hook_headline", f"GOLD {live_int} {session_name.upper()} TRAP")
    analysis.setdefault(
        "voiceover_script",
        f"Gold just hit {live_int} in the {session_name}, and retail traders are chasing the move. {smc['pa_signal']}. "
        f"Watch the zone between {w_low_int} and {w_high_int}. {m5_line} "
        f"Target {tp_int} with your stop loss protected at {inv_int}, because if {inv_int} breaks, the setup is invalid.",
    )
    analysis["voiceover_script"] = normalize_for_tts(analysis["voiceover_script"])
    analysis.setdefault(
        "telegram_caption",
        f"?? <b>XAUUSD {session_name} Institutional Brief</b>\n"
        f"? <b>Spot:</b> ${smc['live_price']} | <b>Bias:</b> {analysis['institutional_bias']}\n"
        f"? <b>5M Status:</b> {smc.get('m5_status', 'PENDING')}\n"
        f"? <b>Watch Zone:</b> ${smc['watch_low']} - ${smc['watch_high']} (SL: ${smc['invalidation']} | TP: ${smc['trade_setup']['tp']})",
    )
    if not isinstance(analysis.get("chart_focus"), dict):
        analysis["chart_focus"] = {"highlight_asia": True, "highlight_fvg": True, "show_rr_box": True, "callout_label": "LIQUIDITY TRAP"}
    analysis.setdefault("model_used", model_used or "offline-fallback")
    if model_errors and analysis.get("model_used") == "offline-fallback":
        analysis.setdefault("fallback_reason", "All Gemini model candidates failed.")
        analysis.setdefault("model_errors", model_errors[:5])

    os.makedirs("data", exist_ok=True)
    with open("data/session_analysis.json", "w", encoding="utf-8") as f:
        json.dump(analysis, f, indent=2)

    research_ctx = {
        "updated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
        "top_catalyst": analysis.get("top_catalyst", ""),
        "news_risk_warning": analysis.get("news_risk_warning", ""),
        "calendar_events": calendar_events,
    }
    with open("data/research_context.json", "w", encoding="utf-8") as f:
        json.dump(research_ctx, f, indent=2)

    key_lvl = f"{smc['watch_low']}-{smc['watch_high']}"
    if monitor_only and analysis.get("alert_worthy"):
        bias = analysis.get("institutional_bias", "NEUTRAL")
        if not check_duplicate_alert(bias, key_lvl):
            send_private_copilot_alert(analysis.get("private_alert_html", ""))
            log_alert_to_supabase(session_name, bias, key_lvl, analysis.get("top_catalyst", ""))
            print("📲 Private GoldBrain co-pilot alert sent!")

    return analysis


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from smc_engine import get_smc_market_data
    from analyze_session import detect_session

    smc_data = get_smc_market_data()
    sess = detect_session()
    run_gold_brain(smc_data, sess, monitor_only="--monitor" in sys.argv)
