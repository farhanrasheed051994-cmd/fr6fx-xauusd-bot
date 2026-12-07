import html
import json
import os
import re
import sys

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


def _sanitize_telegram_html(text):
    """Escape raw <, >, & while keeping safe Telegram HTML tags intact."""
    text = str(text or "")
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
    placeholders = []

    def _stash(match):
        placeholders.append(match.group(0))
        return f"__TG_TAG_{len(placeholders) - 1}__"

    tag_pattern = re.compile(
        r"</?(?:b|strong|i|em|u|ins|s|strike|del|code|pre)\b[^>]*>|<a\s+href=['\"][^'\"]+['\"]>|</a>",
        re.IGNORECASE,
    )
    stashed = tag_pattern.sub(_stash, text)
    escaped = html.escape(stashed, quote=False)
    for idx, tag in enumerate(placeholders):
        escaped = escaped.replace(f"__TG_TAG_{idx}__", tag)
    return escaped


def _clip_html(text, limit=1020):
    """Sanitize, trim HTML captions safely, and auto-close any open tags."""
    text = _sanitize_telegram_html(text)
    if len(text) <= limit:
        return text

    # Leave room for closing tags
    cut = text[: limit - 32]
    if cut.rfind("<") > cut.rfind(">"):
        cut = cut[: cut.rfind("<")]

    # Auto-close any unclosed formatting tags so Telegram never throws HTTP 400
    for tag in ("code", "pre", "i", "em", "b", "strong", "u", "s"):
        opens = len(re.findall(rf"<{tag}\b[^>]*>", cut, flags=re.IGNORECASE))
        closes = len(re.findall(rf"</{tag}>", cut, flags=re.IGNORECASE))
        if opens > closes:
            cut += f"</{tag}>" * (opens - closes)

    return cut + "..."


def _send_telegram(method, data, files=None, timeout=30):
    response = requests.post(
        _tg_url(method),
        data=data,
        files=files,
        timeout=timeout,
    )
    if not response.ok:
        raise RuntimeError(
            f"Telegram {method} HTTP {response.status_code}: {response.text[:250]}"
        )
    payload = response.json()
    if not payload.get("ok"):
        raise RuntimeError(
            f"Telegram {method} failed: {payload.get('description', 'unknown API error')}"
        )
    return payload


def post_channel_update(
    video_path, chart_path, analysis_data, yt_url="", previous_results=None
):
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        print("⚠️ Telegram credentials missing; skipping ChannelPilot.")
        return None

    smc = analysis_data.get("smc", {})
    brain = analysis_data.get("gold_brain", {})
    session = html.escape(str(analysis_data.get("session", "XAUUSD Update")))
    is_weekend = analysis_data.get("is_weekend", False)

    safe_yt_url = html.escape(yt_url, quote=True) if yt_url else ""
    yt_line = (
        f"\n🎬 <b>Watch HD Breakdown:</b> <a href='{safe_yt_url}'>YouTube Shorts</a>"
        if safe_yt_url
        else ""
    )
    news_warn = str(brain.get("news_risk_warning") or "")
    news_line = (
        f"\n⚠️ <i>{html.escape(news_warn)}</i>"
        if news_warn and news_warn != "Clear macro window"
        else ""
    )

    if is_weekend:
        caption = (
            f"FR6FX {session.upper()}\n\n"
            f"{analysis_data.get('telegram_caption', '')}\n"
            f"{yt_line}"
        )
    else:
        setup = smc.get("trade_setup", {})
        bias_txt = html.escape(
            str(brain.get("institutional_bias", smc.get("bias_label", "")))
        )
        catalyst_txt = html.escape(
            str(brain.get("top_catalyst", "Technical liquidity rotation"))
        )
        h1_txt = html.escape(str(smc.get("h1_structure", "")))
        m15_txt = html.escape(str(smc.get("structure_tag", "")))
        m5_txt = html.escape(str(smc.get("m5_status", "PENDING")))
        sweep_txt = html.escape(str(smc.get("pa_signal", "")))
        dxy_txt = html.escape(str(smc.get("dxy_bias", "")))

        caption = (
            f"?? <b>FR6FX {session.upper()} - INSTITUTIONAL XAUUSD DESK</b>\n\n"
            f"?? <b>Spot:</b> <code>${smc.get('live_price')}</code> ({smc.get('pct_change')}%)  |  ?? <b>DXY:</b> <code>{dxy_txt}</code>\n"
            f"?? <b>Bias:</b> <b>{bias_txt}</b> ({smc.get('bias_score')}/100)\n"
            f"?? <b>MTF Structure:</b> H1 {h1_txt} | M15 {m15_txt}\n"
            f"? <b>5M Trigger:</b> <code>{m5_txt}</code>\n"
            f"?? <b>Liquidity Read:</b> {sweep_txt}\n\n"
            f"?? <b>Execution Plan ({setup.get('direction', 'WAIT')}):</b>\n"
            f"? <b>Watch Zone:</b> <code>${smc.get('watch_low')} - ${smc.get('watch_high')}</code>\n"
            f"? <b>Entry:</b> <code>${setup.get('entry')}</code>  |  <b>SL:</b> <code>${setup.get('sl')}</code>  |  <b>TP:</b> <code>${setup.get('tp')}</code> (<b>1:{setup.get('rr')} R:R</b>)\n"
            f"? <b>Asia Range:</b> <code>${smc.get('asia_low')} - ${smc.get('asia_high')}</code>  |  <b>PDH/PDL:</b> <code>${smc.get('pdh')} / ${smc.get('pdl')}</code>\n\n"
            f"?? <b>Macro Catalyst:</b> {catalyst_txt}"
            f"{news_line}"
            f"{yt_line}"
        )
    previous_actions = (
        previous_results.get("actions", {})
        if isinstance(previous_results, dict)
        and isinstance(previous_results.get("actions"), dict)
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
                        {
                            "chat_id": TELEGRAM_CHAT_ID,
                            "caption": _clip_html(caption),
                            "parse_mode": "HTML",
                        },
                        files={"photo": img},
                        timeout=30,
                    )
                actions["photo"] = {
                    "status": "OK",
                    "message_id": response.get("result", {}).get("message_id"),
                }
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
                hook_txt = html.escape(
                    str(analysis_data.get("hook_headline", "XAUUSD Reel"))
                )
                with open(video_path, "rb") as vid:
                    response = _send_telegram(
                        "sendVideo",
                        {
                            "chat_id": TELEGRAM_CHAT_ID,
                            "caption": _clip_html(f"🎥 <b>{hook_txt}</b>{yt_line}"),
                            "parse_mode": "HTML",
                            "supports_streaming": True,
                        },
                        files={"video": vid},
                        timeout=60,
                    )
                actions["video"] = {
                    "status": "OK",
                    "message_id": response.get("result", {}).get("message_id"),
                }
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
                        "options": json.dumps(
                            [
                                "🟢 Bullish (Sweep Lows & Rally)",
                                "🔴 Bearish (Reject Supply & Drop)",
                                "⏳ Waiting for London Killzone",
                            ]
                        ),
                        "is_anonymous": True,
                    },
                    timeout=15,
                )
                actions["poll"] = {
                    "status": "OK",
                    "message_id": response.get("result", {}).get("message_id"),
                }
                print("📊 ChannelPilot posted weekend community poll!")
            except Exception as e:
                actions["poll"] = {"status": "ERROR", "detail": scrub_secrets(str(e))}
                print("⚠️ ChannelPilot poll failed:", actions["poll"]["detail"])

    failed = any(action.get("status") == "ERROR" for action in actions.values())
    succeeded = any(action.get("status") == "OK" for action in actions.values())
    return {
        "status": "ERROR" if failed else ("OK" if succeeded else "SKIPPED"),
        "actions": actions,
    }
