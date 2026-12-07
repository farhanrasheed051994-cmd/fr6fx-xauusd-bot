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
    txt = str(text or "")
    # Convert $3,636.66 -> 3636 so TTS speaks clean whole numbers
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
    for pattern, spoken in replacements:
        txt = re.sub(pattern, spoken, txt, flags=re.IGNORECASE)

    txt = txt.replace("$", "").replace("%", " percent")
    txt = re.sub(r"\s+", " ", txt)
    return txt.strip()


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


def extract_word_captions(audio_path):
    import wave

    import numpy as np

    wav_path = "assets/voiceover_16k.wav"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-i",
            audio_path,
            "-ar",
            "16000",
            "-ac",
            "1",
            "-f",
            "wav",
            wav_path,
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=True,
    )
    with wave.open(wav_path, "rb") as wf:
        audio_np = (
            np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16).astype(
                np.float32
            )
            / 32768.0
        )

    model = WhisperModel("base.en", device="cpu", compute_type="int8")
    segments, _ = model.transcribe(audio_np, word_timestamps=True)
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

        # Merge split 4-digit Gold prices (e.g. "36" + "35" -> "$3635")
        cur_digits = re.sub(r"[^\d]", "", cur)
        if i + 1 < len(raw_words):
            nxt_digits = re.sub(r"[^\d]", "", raw_words[i + 1]["word"])
            if len(cur_digits) == 2 and len(nxt_digits) == 2:
                merged.append(
                    {
                        "word": f"${cur_digits}{nxt_digits}",
                        "start": raw_words[i]["start"],
                        "end": raw_words[i + 1]["end"],
                    }
                )
                i += 2
                continue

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
        elif cur in ("5", "five") and "minute" in nxt and t4 + 0.8 <= st <= total_dur - 2.5:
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
    """Renders a clean 1040x1100 15m candlestick chart with Supply/Demand/Watch zones for Telegram."""
    with open("data/mt5_data.json", "r", encoding="utf-8") as f:
        bars = json.load(f).get("xau_m15", [])[-48:]

    w, h = 1040, 1100
    img = Image.new("RGB", (w, h), (19, 23, 34))
    draw = ImageDraw.Draw(img, "RGBA")
    f_lbl = load_font(FONT_BOLD, 18)

    if not bars:
        img.save(out_png)
        return

    highs = [float(b["high"]) for b in bars]
    lows = [float(b["low"]) for b in bars]
    hi = max(max(highs), float(smc["supply_high"]), float(smc["invalidation"])) + 2.0
    lo = min(min(lows), float(smc["demand_low"]), float(smc["invalidation"])) - 2.0
    span = max(hi - lo, 5.0)

    def py(price):
        return int(40 + ((hi - float(price)) / span) * (h - 90))

    # Draw Supply, Demand & Watch zones
    sup_y1, sup_y2 = py(smc["supply_high"]), py(smc["supply_low"])
    draw.rectangle((40, min(sup_y1, sup_y2), w - 95, max(sup_y1, sup_y2)), fill=(242, 54, 69, 55), outline=(242, 54, 69, 220), width=2)
    draw.text((52, min(sup_y1, sup_y2) + 6), f"SUPPLY OB ({smc['supply_zone']})", fill=(254, 202, 202, 255), font=f_lbl)

    dem_y1, dem_y2 = py(smc["demand_high"]), py(smc["demand_low"])
    draw.rectangle((40, min(dem_y1, dem_y2), w - 95, max(dem_y1, dem_y2)), fill=(8, 153, 129, 55), outline=(8, 153, 129, 220), width=2)
    draw.text((52, min(dem_y1, dem_y2) + 6), f"DEMAND OB ({smc['demand_zone']})", fill=(167, 243, 208, 255), font=f_lbl)

    wz_y1, wz_y2 = py(smc["watch_high"]), py(smc["watch_low"])
    draw.rectangle((380, min(wz_y1, wz_y2), w - 95, max(wz_y1, wz_y2)), fill=(250, 204, 21, 65), outline=(250, 204, 21, 240), width=3)
    draw.text((392, min(wz_y1, wz_y2) + 6), f"WATCH ZONE (${smc['watch_low']} - ${smc['watch_high']})", fill=(253, 224, 71, 255), font=f_lbl)

    # Draw Candlesticks
    plot_w = w - 150
    step = plot_w / max(len(bars), 1)
    cw = max(int(step * 0.62), 6)
    for idx, b in enumerate(bars):
        cx = int(50 + idx * step + step / 2)
        oy, cy, hy, ly = py(b["open"]), py(b["close"]), py(b["high"]), py(b["low"])
        bull = float(b["close"]) >= float(b["open"])
        col = (8, 153, 129, 255) if bull else (242, 54, 69, 255)
        draw.line((cx, hy, cx, ly), fill=col, width=2)
        draw.rectangle((cx - cw // 2, min(oy, cy), cx + cw // 2, max(oy, cy, min(oy, cy) + 2)), fill=col)

    # Asia Liquidity Box
    if smc.get("asia_high") and smc.get("asia_low"):
        ah_y, al_y = py(smc["asia_high"]), py(smc["asia_low"])
        draw.rectangle((48, min(ah_y, al_y), 370, max(ah_y, al_y)), fill=(99, 102, 241, 38), outline=(129, 140, 248, 210), width=2)
        draw.text((56, min(ah_y, al_y) + 5), f"ASIA H/L (${smc['asia_low']}-${smc['asia_high']})", fill=(199, 210, 254, 255), font=f_lbl)

    # Entry, SL & TP horizontal dashed/solid markers
    setup = smc.get("trade_setup", {})
    for lvl_key, lbl_txt, line_col in (
        ("entry", f"ENTRY ${setup.get('entry')}", (56, 189, 248, 235)),
        ("sl", f"SL ${setup.get('sl')}", (242, 54, 69, 235)),
        ("tp", f"TP ${setup.get('tp')} (1:{setup.get('rr')} R:R)", (8, 153, 129, 235)),
    ):
        val = setup.get(lvl_key)
        if val is not None:
            yy = py(val)
            draw.line((420, yy, w - 95, yy), fill=line_col, width=2)
            draw.text((430, yy - 22), lbl_txt, fill=line_col, font=f_lbl)

    # Right price axis labels
    for p_val, p_col in (
        (smc["supply_high"], (252, 165, 165, 255)),
        (smc["live_price"], (56, 189, 248, 255)),
        (setup.get("sl", smc["invalidation"]), (251, 113, 133, 255)),
        (setup.get("tp", smc["demand_low"]), (110, 231, 183, 255)),
    ):
        yy = py(p_val)
        draw.text((w - 90, yy - 10), f"{float(p_val):.1f}", fill=p_col, font=f_lbl)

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
        subprocess.run(
            ["ffmpeg", "-y", "-i", voice_mp3, "-filter_complex", ";".join(filter_parts), "-map", "[out]", "-b:a", "192k", out_mp3],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=True,
        )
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

    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-i",
            raw_remotion,
            "-c:v",
            "libx264",
            "-crf",
            "18",
            "-preset",
            "slow",
            "-profile:v",
            "high",
            "-level",
            "4.1",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-ar",
            "48000",
            out_mp4,
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=True,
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

    subprocess.run(
        ["ffmpeg", "-y", "-ss", "0.45", "-i", "assets/final_reel.mp4", "-vframes", "1", "-q:v", "2", "assets/thumbnail.jpg"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=True,
    )
    shutil.copyfile("assets/final_reel.mp4", "assets/xauusd_reel.mp4")
    shutil.copyfile("assets/telegram_chart.png", "assets/xauusd_chart.png")
    shutil.copyfile("assets/analysis_output.json", "assets/analysis.json")


if __name__ == "__main__":
    main()
