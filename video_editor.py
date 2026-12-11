import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import UTC, datetime

import edge_tts
from faster_whisper import WhisperModel
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from config import load_env
from tts_text import normalize_for_tts

load_env()


FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def load_font(path, size):
    for candidate in (path, "C:/Windows/Fonts/arialbd.ttf", "arialbd.ttf"):
        try:
            return ImageFont.truetype(candidate, size)
        except Exception:
            continue
    return ImageFont.load_default()


def get_audio_duration(audio_path):
    cmd = (
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        audio_path,
    )
    return float(subprocess.check_output(cmd).decode().strip())


def prepare_tts_text(text):
    return normalize_for_tts(text)


def run_ffmpeg(args):
    """Run ffmpeg and surface the real error (stderr used to be thrown away)."""
    proc = subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", *args],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg failed ({proc.returncode}): {proc.stderr.strip()[-600:]}")


async def generate_voiceover(text, out_mp3):
    tts_text = prepare_tts_text(text)
    voices = ("en-US-ChristopherNeural", "en-US-AndrewNeural", "en-GB-RyanNeural")
    for v in voices:
        try:
            communicate = edge_tts.Communicate(tts_text, voice=v, rate="+14%")
            await communicate.save(out_mp3)
            if os.path.exists(out_mp3) and os.path.getsize(out_mp3) > 2048:
                print(f"✅ Voiceover saved ({v}): {out_mp3}")
                return
        except Exception as e:
            print(f"⚠️ Edge-TTS {v} failed: {e}")
            await asyncio.sleep(1)

    from gtts import gTTS

    gTTS(text=tts_text, lang="en", tld="com", slow=False).save(out_mp3)


# Whisper mishears trading jargon; fixed here because captions are shown to viewers.
_WORD_FIXES = {"bayside": "buy-side", "buyside": "buy-side", "sellside": "sell-side"}
_PAIR_FIXES = {("by", "side"): "buy-side", ("bay", "side"): "buy-side", ("buy", "side"): "buy-side",
               ("cell", "side"): "sell-side", ("sell", "side"): "sell-side"}
_WHISPER_HINT = (
    "FR6FX XAUUSD gold analysis. Buy-side liquidity, sell-side liquidity, order block, fair value gap, "
    "break of structure, change of character, stop loss, take profit, risk to reward, five minute, one hour."
)


def _merge_price(words, i):
    """Join a spoken price that Whisper split ("3"+"790", "37"+"90") into "$3790".

    Returns (text, tokens_consumed) or None. Only 4-digit values starting 2-4 are joined, so
    ordinary numbers ("15 minutes", "1 to 2") are left alone.
    """
    if i + 1 >= len(words):
        return None
    a, b = words[i]["word"], words[i + 1]["word"]
    if not (re.fullmatch(r"\d+", a) and re.fullmatch(r"\d+", b)):
        return None
    if (len(a), len(b)) in ((2, 2), (1, 3)) and a[0] in "234":
        return f"${a}{b}", 2
    return None


def extract_word_captions(audio_path):
    import wave

    import numpy as np

    wav_path = "assets/voiceover_16k.wav"
    run_ffmpeg(["-i", audio_path, "-ar", "16000", "-ac", "1", "-f", "wav", wav_path])
    with wave.open(wav_path, "rb") as wf:
        audio_np = (
            np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16).astype(
                np.float32
            )
            / 32768.0
        )

    model = WhisperModel("base.en", device="cpu", compute_type="int8")
    segments, _ = model.transcribe(audio_np, word_timestamps=True, initial_prompt=_WHISPER_HINT)
    raw_words = []
    for seg in segments:
        for w in seg.words or ():
            clean_w = w.word.strip().replace(",", "").replace("$", "")
            clean_w = re.sub(r"^\.+|\.+$", "", clean_w)
            if clean_w:
                raw_words.append(
                    {"word": clean_w, "start": float(w.start), "end": float(w.end)}
                )

    merged = []
    i = 0
    brand_start = {"F", "ARE", "FR", "FR6", "FR6FX"}
    brand_cont = {"F", "R", "6", "FX", "6FX", "FR6", "FR6FX"}
    while i < len(raw_words):
        cur = raw_words[i]["word"]
        cur_up = cur.upper()

        # "five" + "-minute" / "stop" + "-loss": glue hyphenated fragments back together
        if cur.startswith("-") and len(cur) > 1 and merged:
            merged[-1]["word"] += cur
            merged[-1]["end"] = raw_words[i]["end"]
            i += 1
            continue

        # Mis-heard jargon ("bayside" -> "buy-side", "by side" -> "buy-side")
        if cur.lower() in _WORD_FIXES:
            merged.append({"word": _WORD_FIXES[cur.lower()], "start": raw_words[i]["start"], "end": raw_words[i]["end"]})
            i += 1
            continue
        if i + 1 < len(raw_words):
            pair = (cur.lower(), raw_words[i + 1]["word"].lower())
            if pair in _PAIR_FIXES:
                merged.append({"word": _PAIR_FIXES[pair], "start": raw_words[i]["start"], "end": raw_words[i + 1]["end"]})
                i += 2
                continue

        if (
            cur_up in brand_start
            and i + 1 < len(raw_words)
            and raw_words[i + 1]["word"].upper() in brand_cont
        ):
            end_t = raw_words[i + 1]["end"]
            j = i + 1
            while j < len(raw_words) and raw_words[j]["word"].upper() in brand_cont:
                end_t = raw_words[j]["end"]
                j += 1
            merged.append(
                {"word": "FR6 FX", "start": raw_words[i]["start"], "end": end_t}
            )
            i = j
            continue

        if cur_up in ("FR6FX", "6FX"):
            merged.append(
                {
                    "word": "FR6 FX",
                    "start": raw_words[i]["start"],
                    "end": raw_words[i]["end"],
                }
            )
            i += 1
            continue

        # Merge split 4-digit Gold prices ("36"+"35" or "3"+"790" -> "$3635" / "$3790")
        price = _merge_price(raw_words, i)
        if price:
            text, used = price
            merged.append({"word": text, "start": raw_words[i]["start"], "end": raw_words[i + used - 1]["end"]})
            i += used
            continue
        cur_digits = re.sub(r"[^\d]", "", cur)

        if len(cur_digits) == 4 and not cur.startswith("$"):
            cur = f"${cur}"

        merged.append(
            {"word": cur, "start": raw_words[i]["start"], "end": raw_words[i]["end"]}
        )
        i += 1
    return merged


def detect_stage_timestamps(words, total_dur):
    t2 = round(total_dur * 0.16, 2)
    t3 = round(total_dur * 0.32, 2)
    t4 = round(total_dur * 0.48, 2)
    t5 = round(total_dur * 0.62, 2)  # 5m execution switch
    t6 = round(total_dur * 0.76, 2)  # R:R entry/SL/TP box

    for i, w in enumerate(words):
        cur = w["word"].lower().strip(".,!?")
        nxt = words[i + 1]["word"].lower().strip(".,!?") if i + 1 < len(words) else ""
        st = float(w["start"])
        if ("resist" in cur or "supply" in cur) and 1.2 <= st <= total_dur * 0.38:
            t2 = round(st, 2)
        elif ("support" in cur or "demand" in cur) and t2 + 1.0 <= st <= total_dur * 0.52:
            t3 = round(st, 2)
        elif cur == "watch" and t3 + 1.0 <= st <= total_dur * 0.68:
            t4 = round(st, 2)
        elif cur.split("-")[0] in ("5", "five") and ("minute" in cur or "minute" in nxt) and t4 + 0.8 <= st <= total_dur - 2.5:
            t5 = round(st, 2)
        elif ("target" in cur or "stop" in cur or "invalidation" in cur) and t5 + 0.8 <= st <= total_dur - 1.2:
            t6 = round(st, 2)

    t2 = max(1.6, min(t2, total_dur - 6.5))
    t3 = max(t2 + 1.2, min(t3, total_dur - 5.2))
    t4 = max(t3 + 1.2, min(t4, total_dur - 3.8))
    t5 = max(t4 + 1.0, min(t5, total_dur - 2.4))
    t6 = max(t5 + 1.0, min(t6, total_dur - 1.2))
    return (t2, t3, t4, t5, t6)



def render_static_candlestick_png(smc, out_png):
    """Renders a 1040x1100 TradingView LuxAlgo SMC dark chart (Premium/Equilibrium/Discount + Bid/Ask tags)."""
    with open("data/mt5_data.json", "r", encoding="utf-8") as f:
        bars = json.load(f).get("xau_m15", [])[-56:]

    w, h = 1040, 1100
    img = Image.new("RGB", (w, h), (15, 18, 24))
    draw = ImageDraw.Draw(img, "RGBA")
    f_lbl = load_font(FONT_BOLD, 16)
    f_tag = load_font(FONT_BOLD, 20)

    if not bars:
        img.save(out_png)
        return

    for gx in range(80, w - 105, 110):
        draw.line((gx, 24, gx, h - 36), fill=(255, 255, 255, 10), width=1)
    for gy in range(60, h - 40, 95):
        draw.line((24, gy, w - 105, gy), fill=(255, 255, 255, 10), width=1)

    highs = [float(b["high"]) for b in bars]
    lows = [float(b["low"]) for b in bars]
    hi = max(max(highs), float(smc["supply_high"]), float(smc["invalidation"])) + 2.5
    lo = min(min(lows), float(smc["demand_low"]), float(smc["invalidation"])) - 2.5
    span = max(hi - lo, 5.0)

    def py(price):
        return int(36 + ((hi - float(price)) / span) * (h - 84))

    right_x = w - 108

    # Top Red Premium / Strong High Band
    sup_y1, sup_y2 = py(smc["supply_high"]), py(smc["supply_low"])
    draw.rectangle((180, min(sup_y1, sup_y2), right_x, max(sup_y1, sup_y2)), fill=(242, 54, 69, 58), outline=(242, 54, 69, 150), width=1)
    draw.text((460, min(sup_y1, sup_y2) - 20), "Premium", fill=(248, 113, 113, 255), font=f_tag)
    draw.text((right_x - 165, min(sup_y1, sup_y2) - 20), f"Strong High ({smc['supply_high']})", fill=(252, 165, 165, 255), font=f_tag)

    # Center Grey Equilibrium Band
    eq_val = smc.get("equilibrium", round((float(smc["supply_high"]) + float(smc["demand_low"])) / 2.0, 2))
    eq_y = py(eq_val)
    draw.rectangle((180, eq_y - 12, right_x, eq_y + 12), fill=(148, 163, 184, 42), outline=(148, 163, 184, 95), width=1)
    draw.text((right_x - 155, eq_y - 9), f"Equilibrium ({eq_val})", fill=(148, 163, 184, 255), font=f_tag)

    # Bottom Green Discount / Weak Low Band
    dem_y1, dem_y2 = py(smc["demand_high"]), py(smc["demand_low"])
    draw.rectangle((180, min(dem_y1, dem_y2), right_x, max(dem_y1, dem_y2)), fill=(8, 153, 129, 58), outline=(8, 153, 129, 150), width=1)
    draw.text((460, max(dem_y1, dem_y2) + 4), "Discount", fill=(52, 211, 153, 255), font=f_tag)
    draw.text((right_x - 155, max(dem_y1, dem_y2) + 4), f"Weak Low ({smc['demand_low']})", fill=(110, 231, 183, 255), font=f_tag)

    # Watch Zone & R:R Levels
    wz_y1, wz_y2 = py(smc["watch_high"]), py(smc["watch_low"])
    draw.rectangle((420, min(wz_y1, wz_y2), right_x, max(wz_y1, wz_y2)), fill=(250, 204, 21, 42), outline=(250, 204, 21, 200), width=2)
    draw.text((430, min(wz_y1, wz_y2) + 4), f"WATCH ZONE (${smc['watch_low']}-${smc['watch_high']})", fill=(253, 224, 71, 255), font=f_tag)

    setup = smc.get("trade_setup", {})
    for lvl_key, lbl_txt, line_col in (
        ("entry", f"ENTRY ${setup.get('entry')}", (56, 189, 248, 225)),
        ("sl", f"SL ${setup.get('sl')}", (242, 54, 69, 225)),
        ("tp", f"TP ${setup.get('tp')} (1:{setup.get('rr')} R:R)", (8, 153, 129, 225)),
    ):
        val = setup.get(lvl_key)
        if val is not None:
            yy = py(val)
            draw.line((460, yy, right_x, yy), fill=line_col, width=2)
            draw.text((470, yy - 20), lbl_txt, fill=line_col, font=f_tag)

    # Candlesticks
    plot_w = right_x - 36
    step = plot_w / max(len(bars), 1)
    cw = max(int(step * 0.62), 6)
    for idx, b in enumerate(bars):
        cx = int(32 + idx * step + step / 2)
        oy, cy, hy, ly = py(b["open"]), py(b["close"]), py(b["high"]), py(b["low"])
        bull = float(b["close"]) >= float(b["open"])
        col = (8, 153, 129, 255) if bull else (242, 54, 69, 255)
        draw.line((cx, hy, cx, ly), fill=col, width=2)
        draw.rectangle((cx - cw // 2, min(oy, cy), cx + cw // 2, max(oy, cy, min(oy, cy) + 2)), fill=col)

    # Right Price Axis + Red Ask / Blue Bid Pills
    draw.line((right_x, 20, right_x, h - 20), fill=(51, 65, 85, 255), width=1)
    for p_val in (smc["supply_high"], eq_val, smc["demand_low"]):
        if p_val is not None:
            draw.text((right_x + 8, py(p_val) - 8), f"{float(p_val):.2f}", fill=(148, 163, 184, 255), font=f_tag)

    bid_p = float(smc["live_price"])
    ask_p = float(smc.get("gold_ask") or bid_p)  # real MT5 ask; never a made-up spread
    bid_y = py(bid_p)
    draw.line((24, bid_y, right_x, bid_y), fill=(41, 98, 255, 190), width=1)
    draw.rounded_rectangle((right_x + 4, bid_y - 24, w - 4, bid_y - 2), radius=4, fill=(242, 54, 69, 255))
    draw.text((right_x + 10, bid_y - 21), f"{ask_p:.2f}", fill=(255, 255, 255, 255), font=f_tag)
    draw.rounded_rectangle((right_x + 4, bid_y + 1, w - 4, bid_y + 23), radius=4, fill=(41, 98, 255, 255))
    draw.text((right_x + 10, bid_y + 4), f"{bid_p:.2f}", fill=(255, 255, 255, 255), font=f_tag)

    draw.text((28, h - 32), "TradingView • LuxAlgo SMC", fill=(148, 163, 184, 190), font=f_lbl)
    img.save(out_png)


def export_telegram_chart_graphic(smc, session_name, date_label, chart_png, out_png):
    canvas = Image.new("RGB", (1080, 1360), (11, 14, 20))
    draw = ImageDraw.Draw(canvas)
    f_title = load_font(FONT_BOLD, 25)
    f_sub = load_font(FONT_BOLD, 19)
    f_card_lbl = load_font(FONT_BOLD, 17)
    f_card_val = load_font(FONT_BOLD, 22)

    bias_l = str(smc.get("bias_label", "NEUTRAL"))
    is_bull = "BULLISH" in bias_l
    bias_col = (
        (8, 153, 129)
        if is_bull
        else ((242, 54, 69) if "BEARISH" in bias_l else (245, 158, 11))
    )

    draw.rounded_rectangle(
        (28, 20, 1052, 118),
        radius=14,
        fill=(19, 23, 34),
        outline=(56, 189, 248),
        width=2,
    )
    draw.text(
        (48, 34),
        f"FR6 FX  |  XAUUSD {session_name}",
        fill=(255, 255, 255),
        font=f_title,
    )
    draw.text(
        (48, 76),
        f"{date_label}  |  SPOT: ${smc['live_price']}  |  DXY: {smc['dxy_now']}",
        fill=(250, 204, 21),
        font=f_sub,
    )

    draw.rounded_rectangle((820, 34, 1032, 74), radius=8, fill=bias_col)
    draw.text((838, 43), bias_l, fill=(255, 255, 255), font=f_card_lbl)

    chart = (
        Image.open(chart_png)
        .convert("RGB")
        .resize((1040, 1100), Image.Resampling.LANCZOS)
    )
    canvas.paste(chart, (20, 132))

    cards = (
        (
            28,
            356,
            "SUPPLY RESISTANCE",
            str(smc["supply_zone"]),
            (242, 54, 69),
            (254, 202, 202),
        ),
        (
            376,
            704,
            "PRIMARY WATCH ZONE",
            f"${smc['watch_low']} – ${smc['watch_high']}",
            (250, 204, 21),
            (253, 230, 138),
        ),
        (
            724,
            1052,
            "DEMAND SUPPORT",
            str(smc["demand_zone"]),
            (8, 153, 129),
            (167, 243, 208),
        ),
    )
    for x1, x2, lbl, val, border_c, val_c in cards:
        draw.rounded_rectangle(
            (x1, 1244, x2, 1344),
            radius=12,
            fill=(19, 23, 34),
            outline=border_c,
            width=2,
        )
        draw.text((x1 + 16, 1258), lbl, fill=(148, 163, 184), font=f_card_lbl)
        draw.text((x1 + 16, 1294), val, fill=val_c, font=f_card_val)

    canvas.save(out_png)


def slice_bars_for_view(bars, view_mode):
    """Slices MT5 bars differently per session/weekend slot so charts never repeat identically."""
    if not bars:
        return []
    if view_mode == "weekly_sweep":
        return bars[-96:]
    if view_mode == "fvg_zoom":
        return bars[-32:]
    if view_mode == "macro_structure":
        return bars[-120:-16] if len(bars) > 136 else bars[-80:]
    if view_mode == "monday_open":
        return bars[-56:]
    return bars[-48:]



def mix_transition_sfx(voice_mp3, stage_times, out_mp3):
    """Mixes subtle -20dB tactile pop pulses at each chart stage reveal."""
    try:
        filter_parts = ["[0:a]aresample=48000[voice]"]
        mix_inputs = "[voice]"
        for idx, ts in enumerate(stage_times, start=1):
            delay_ms = max(0, int(float(ts) * 1000))
            filter_parts.append(
                f"sine=frequency=780:duration=0.045,afade=t=in:st=0:d=0.006,afade=t=out:st=0.015:d=0.03,volume=0.08,adelay={delay_ms}|{delay_ms}[p{idx}]"
            )
            mix_inputs += f"[p{idx}]"
        total_inputs = 1 + len(stage_times)
        filter_parts.append(f"{mix_inputs}amix=inputs={total_inputs}:duration=first:normalize=0[out]")
        run_ffmpeg(["-i", voice_mp3, "-filter_complex", ";".join(filter_parts), "-map", "[out]", "-b:a", "192k", out_mp3])
        return out_mp3
    except Exception:
        shutil.copyfile(voice_mp3, out_mp3)
        return out_mp3


def render_with_remotion_or_fallback(
    smc, session_name, hook_title, spoken_script, out_mp4, chart_focus=None
):
    os.makedirs("assets", exist_ok=True)
    voice_mp3 = "assets/voiceover.mp3"
    asyncio.run(generate_voiceover(spoken_script, voice_mp3))
    voice_dur = get_audio_duration(voice_mp3)
    words = extract_word_captions(voice_mp3)
    total_dur = round(voice_dur + 0.12, 2)
    t2, t3, t4, t5, t6 = detect_stage_timestamps(words, voice_dur)

    chart_focus = chart_focus or {}
    view_mode = chart_focus.get("view_mode", "default")

    if not os.path.exists("remotion/node_modules"):
        raise RuntimeError(
            "remotion/node_modules is missing; cannot render Remotion Reel."
        )

    os.makedirs("remotion/public", exist_ok=True)
    mix_transition_sfx(voice_mp3, [t2, t3, t4, t5, t6], "remotion/public/voiceover.mp3")
    with open("data/mt5_data.json", "r", encoding="utf-8") as f:
        mt5_raw = json.load(f)

    def to_tv_bars(bars, mode="default"):
        sliced = slice_bars_for_view(bars, mode)
        out = []
        for b in sliced:
            ts = int(
                datetime.strptime(b["time"], "%Y-%m-%d %H:%M:%S")
                .replace(tzinfo=UTC)
                .timestamp()
            )
            out.append(
                {
                    "time": ts,
                    "open": b["open"],
                    "high": b["high"],
                    "low": b["low"],
                    "close": b["close"],
                }
            )
        return out

    props = {
        "session": session_name,
        "hookTitle": hook_title,
        "durationSec": total_dur,
        "stageTimes": [t2, t3, t4, t5, t6],
        "smc": smc,
        "chartFocus": chart_focus,
        "candles15m": to_tv_bars(mt5_raw.get("xau_m15", []), view_mode),
        "candles5m": to_tv_bars(mt5_raw.get("xau_m5", []), "default"),
        "captions": words,
    }
    with open("assets/remotion_props.json", "w", encoding="utf-8") as pf:
        json.dump(props, pf)

    raw_remotion = "assets/remotion_raw.mp4"
    npx_bin = shutil.which("npx") or shutil.which("npx.cmd") or "npx"
    subprocess.run(
        [
            npx_bin,
            "remotion",
            "render",
            "src/index.ts",
            "TradingViewReel",
            os.path.abspath(raw_remotion),
            "--props",
            os.path.abspath("assets/remotion_props.json"),
            "--codec=h264",
            "--crf=18",
            "--gl=angle",
            "--angle=swiftshader",
            "--pixel-format=yuv420p",
            "--audio-codec=aac",
            "--concurrency=2",
        ],
        cwd="remotion",
        check=True,
    )

    # Deliberate re-encode: normalises profile/level/pixel format for Instagram + YouTube.
    run_ffmpeg(
        [
            "-i", raw_remotion,
            "-c:v", "libx264", "-crf", "18", "-preset", "slow",
            "-profile:v", "high", "-level", "4.1", "-pix_fmt", "yuv420p",
            "-movflags", "+faststart",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
            out_mp4,
        ]
    )
    print(f"🎬 60fps TradingView Reel rendered via Remotion ({view_mode}): {out_mp4}")


def main():
    with open("assets/analysis_output.json", "r", encoding="utf-8") as f:
        data = json.load(f)

    smc = data["smc"]
    session_name = data.get("session", "LONDON SESSION")
    date_label = data.get("date_label") or datetime.now(UTC).strftime("%d %b %Y")
    hook_title = data.get("hook_headline") or data.get(
        "hook_title", "GOLD LIQUIDITY MAP"
    )
    spoken_script = data.get("voiceover_script") or data.get("spoken_script", "")
    chart_focus = data.get("chart_focus", {})

    render_static_candlestick_png(smc, "assets/stage_5.png")
    export_telegram_chart_graphic(
        smc, session_name, date_label, "assets/stage_5.png", "assets/telegram_chart.png"
    )
    render_with_remotion_or_fallback(
        smc,
        session_name,
        hook_title,
        spoken_script,
        "assets/final_reel.mp4",
        chart_focus=chart_focus,
    )

    run_ffmpeg(["-ss", "0.45", "-i", "assets/final_reel.mp4", "-vframes", "1", "-q:v", "2", "assets/thumbnail.jpg"])
    shutil.copyfile("assets/final_reel.mp4", "assets/xauusd_reel.mp4")
    shutil.copyfile("assets/telegram_chart.png", "assets/xauusd_chart.png")
    shutil.copyfile("assets/analysis_output.json", "assets/analysis.json")


if __name__ == "__main__":
    main()
