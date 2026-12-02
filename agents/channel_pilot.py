import os
import re
import sys
import json
import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import load_env, scrub_secrets

load_env()

TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "").strip()


def _tg_url(method):
    clean_tok = re.sub(r"[\r\n\t\"']", "", TELEGRAM_BOT_TOKEN).strip()
    clean_tok = re.sub(r"^(?:https?://)?[^/]+/bot", "", clean_tok)
    clean_tok = re.sub(r"^bot(?=\d+:)", "", clean_tok)
    return f"https://api.telegram.org/bot{clean_tok}/{method}"


def _clip_html(text, limit=1020):
    """Trim HTML captions without cutting a tag in half (Telegram returns 400 otherwise)."""
    text = str(text or "")
    if len(text) <= limit:
        return text
    cut = text[:limit]
    if cut.rfind("<") > cut.rfind(">"):
        cut = cut[: cut.rfind("<")]
    return cut


def _send_telegram(method, data, files=None, timeout=30):
    response = requests.post(
        _tg_url(method),
        data=data,
        files=files,
        timeout=timeout,
    )
    response.raise_for_status()
    payload = response.json()
    if not payload.get("ok"):
        raise RuntimeError(f"Telegram {method} failed: {payload.get('description', 'unknown API error')}")
    return payload


def post_channel_update(video_path, chart_path, analysis_data, yt_url="", previous_results=None):
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        print("⚠️ Telegram credentials missing; skipping ChannelPilot.")
        return None

    smc = analysis_data.get("smc", {})
    brain = analysis_data.get("gold_brain", {})
    session = analysis_data.get("session", "XAUUSD Update")
    is_weekend = analysis_data.get("is_weekend", False)

    yt_line = f"\n🎬 <b>Watch HD Breakdown:</b> <a href='{yt_url}'>YouTube Shorts</a>" if yt_url else ""
    news_line = (
        f"\n⚠️ <i>{brain['news_risk_warning']}</i>"
        if brain.get("news_risk_warning") and brain["news_risk_warning"] != "Clear macro window"
        else ""
    )

    if is_weekend:
        caption = (
            f"📚 <b>FR6FX {session.upper()}</b>\n\n"
            f"{analysis_data.get('telegram_caption', '')}\n"
            f"{yt_line}\n\n"
            f"📌 <i>Prepare your charts before Monday's Asian session open.</i>"
        )
    else:
        caption = (
            f"🟡 <b>FR6FX {session.upper()} — XAUUSD DESK</b>\n\n"
            f"💰 <b>Spot Gold:</b> <code>${smc.get('live_price')}</code> ({smc.get('pct_change')}%)\n"
            f"🧭 <b>Institutional Bias:</b> {brain.get('institutional_bias', smc.get('bias_label'))}\n"
            f"📰 <b>Macro Catalyst:</b> {brain.get('top_catalyst', 'Technical liquidity rotation')}\n\n"
            f"{analysis_data.get('telegram_caption', '')}\n"
            f"{news_line}"
            f"{yt_line}"
        )

    previous_actions = (
        previous_results.get("actions", {})
        if isinstance(previous_results, dict) and isinstance(previous_results.get("actions"), dict)
        else {}
    )
    actions = {}

    if os.path.exists(chart_path):
        previous = previous_actions.get("photo")
        if isinstance(previous, dict) and previous.get("status") == "OK":
            actions["photo"] = previous
        else:
            try:
                with open(chart_path, "rb") as img:
                    response = _send_telegram(
                        "sendPhoto",
                        {"chat_id": TELEGRAM_CHAT_ID, "caption": _clip_html(caption), "parse_mode": "HTML"},
                        files={"photo": img},
                        timeout=30,
                    )
                actions["photo"] = {"status": "OK", "message_id": response.get("result", {}).get("message_id")}
                print("✅ ChannelPilot posted annotated chart photo.")
            except Exception as e:
                actions["photo"] = {"status": "ERROR", "detail": scrub_secrets(str(e))}
                print("⚠️ ChannelPilot photo failed:", actions["photo"]["detail"])
    else:
        actions["photo"] = {"status": "ERROR", "detail": f"Missing chart: {chart_path}"}
        print(f"⚠️ ChannelPilot chart missing: {chart_path}")

    if os.path.exists(video_path):
        previous = previous_actions.get("video")
        if isinstance(previous, dict) and previous.get("status") == "OK":
            actions["video"] = previous
        else:
            try:
                with open(video_path, "rb") as vid:
                    response = _send_telegram(
                        "sendVideo",
                        {
                            "chat_id": TELEGRAM_CHAT_ID,
                            "caption": _clip_html(f"🎥 <b>{analysis_data.get('hook_headline', 'XAUUSD Reel')}</b>{yt_line}"),
                            "parse_mode": "HTML",
                            "supports_streaming": True,
                        },
                        files={"video": vid},
                        timeout=60,
                    )
                actions["video"] = {"status": "OK", "message_id": response.get("result", {}).get("message_id")}
                print("✅ ChannelPilot posted Reel video.")
            except Exception as e:
                actions["video"] = {"status": "ERROR", "detail": scrub_secrets(str(e))}
                print("⚠️ ChannelPilot video failed:", actions["video"]["detail"])
    else:
        actions["video"] = {"status": "ERROR", "detail": f"Missing video: {video_path}"}
        print(f"⚠️ ChannelPilot video missing: {video_path}")

    if is_weekend:
        previous = previous_actions.get("poll")
        if isinstance(previous, dict) and previous.get("status") == "OK":
            actions["poll"] = previous
        else:
            try:
                response = _send_telegram(
                    "sendPoll",
                    {
                        "chat_id": TELEGRAM_CHAT_ID,
                        "question": f"📊 FR6FX Community Poll: What is your XAUUSD bias for Monday's Open (Gold @ ${smc.get('live_price')})?",
                        "options": json.dumps([
                            "🟢 Bullish (Sweep Lows & Rally)",
                            "🔴 Bearish (Reject Supply & Drop)",
                            "⏳ Waiting for London Killzone",
                        ]),
                        "is_anonymous": True,
                    },
                    timeout=15,
                )
                actions["poll"] = {"status": "OK", "message_id": response.get("result", {}).get("message_id")}
                print("📊 ChannelPilot posted weekend community poll!")
            except Exception as e:
                actions["poll"] = {"status": "ERROR", "detail": scrub_secrets(str(e))}
                print("⚠️ ChannelPilot poll failed:", actions["poll"]["detail"])

    failed = any(action.get("status") == "ERROR" for action in actions.values())
    succeeded = any(action.get("status") == "OK" for action in actions.values())
    return {"status": "ERROR" if failed else ("OK" if succeeded else "SKIPPED"), "actions": actions}
