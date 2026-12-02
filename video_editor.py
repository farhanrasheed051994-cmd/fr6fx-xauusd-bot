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
from gtts import gTTS
from PIL import Image, ImageDraw, ImageFont

from chart_renderer import render_progressive_stages, render_telegram_chart

FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
VOICE_ID = "en-US-AndrewNeural"


def load_font(size):
    for p in [FONT_BOLD, "C:/Windows/Fonts/arialbd.ttf", "arialbd.ttf", "arial.ttf"]:
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def clean_tts_script(text):
    txt = re.sub(r"\$(\d+(?:\.\d+)?)", lambda m: str(round(float(m.group(1)))), text)
    txt = re.sub(r"\b(\d{3,5})\.\d+\b", r"\1", txt)
    txt = txt.replace("$", "").replace("XAUUSD", "Gold").replace("xauusd", "Gold")
    replacements = [
        (r"\bCHoCH\b", "change of character"),
        (r"\bBOS\b", "break of structure"),
        (r"\bMSS\b", "market structure shift"),
        (r"\bFVG\b", "fair value gap"),
        (r"\bSL\b", "stop loss"),
        (r"\bTP\b", "take profit"),
        (r"\bR:R\b", "risk to reward"),
        (r"\bATH\b", "all time high"),
    ]
    for pattern, spoken in replacements:
        txt = re.sub(pattern, spoken, txt, flags=re.IGNORECASE)
    return txt.strip()


async def _edge_tts_save(text, out_mp3):
    comm = edge_tts.Communicate(text, VOICE_ID, rate="+4%")
    await comm.save(out_mp3)


def generate_voiceover(script_text, out_mp3="assets/voiceover.mp3"):
    os.makedirs(os.path.dirname(out_mp3), exist_ok=True)
    cleaned = clean_tts_script(script_text)
    try:
        asyncio.run(_edge_tts_save(cleaned, out_mp3))
        if os.path.exists(out_mp3) and os.path.getsize(out_mp3) > 1000:
            return out_mp3
    except Exception as e:
        print(f"⚠️ Edge-TTS fallback triggered: {e}")

    tts = gTTS(text=cleaned, lang="en", slow=False)
    tts.save(out_mp3)
    return out_mp3


def get_audio_duration(mp3_path):
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        mp3_path,
    ]
    out = subprocess.check_output(cmd).decode().strip()
    return float(out)


def extract_word_captions(mp3_path):
    model = WhisperModel("base.en", device="cpu", compute_type="int8")
    segments, _ = model.transcribe(mp3_path, word_timestamps=True)
    raw_words = []
    for seg in segments:
        if not seg.words:
            continue
        for w in seg.words:
            clean = w.word.strip()
            if clean:
                raw_words.append(
                    {"word": clean, "start": float(w.start), "end": float(w.end)}
                )

    # Merge split 4-digit Gold prices like "36" + "35" -> "3635"
    merged = []
    i = 0
    while i < len(raw_words):
        curr = raw_words[i]
        curr_digits = re.sub(r"[^\d]", "", curr["word"])
        if i + 1 < len(raw_words):
            nxt = raw_words[i + 1]
            nxt_digits = re.sub(r"[^\d]", "", nxt["word"])
            if (
                len(curr_digits) == 2
                and len(nxt_digits) == 2
                and curr_digits.startswith(("2", "3", "4"))
            ):
                merged.append(
                    {
                        "word": f"{curr_digits}{nxt_digits}",
                        "start": curr["start"],
                        "end": nxt["end"],
                    }
                )
                i += 2
                continue
        merged.append(
            {
                "word": curr["word"].replace("$", ""),
                "start": curr["start"],
                "end": curr["end"],
            }
        )
        i += 1
    return merged


def render_with_remotion(
    smc, session, hook_title, duration, stage_times, captions, chart_focus, out_mp4
):
    remotion_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "remotion")
    pkg_json = os.path.join(remotion_dir, "package.json")
    npx_bin = shutil.which("npx")
    if not os.path.exists(pkg_json) or not npx_bin:
        return False

    candles_15m = smc.get("candles_15m") or []
    candles_5m = smc.get("candles_5m") or []
    if len(candles_15m) < 15:
        return False

    try:
        if not os.path.exists(os.path.join(remotion_dir, "node_modules")):
            print("📦 Installing Remotion dependencies...")
            subprocess.run(
                [npx_bin.replace("npx", "npm"), "install", "--no-audit", "--no-fund"],
                cwd=remotion_dir,
                check=True,
                timeout=240,
            )

        public_dir = os.path.join(remotion_dir, "public")
        os.makedirs(public_dir, exist_ok=True)
        shutil.copy2("assets/voiceover.mp3", os.path.join(public_dir, "voiceover.mp3"))

        props = {
            "session": session,
            "hookTitle": hook_title,
            "durationSec": round(duration, 2),
            "stageTimes": [round(x, 2) for x in stage_times],
            "smc": {
                k: v for k, v in smc.items() if k not in ("candles_15m", "candles_5m")
            },
            "chartFocus": chart_focus or {},
            "candles15m": candles_15m,
            "candles5m": candles_5m,
            "captions": captions,
        }
        props_path = os.path.join(remotion_dir, "render_props.json")
        with open(props_path, "w", encoding="utf-8") as f:
            json.dump(props, f)

        abs_out = os.path.abspath(out_mp4)
        print("🎬 Rendering 60fps TradingView Lightweight-Charts Reel via Remotion...")
        subprocess.run(
            [
                npx_bin,
                "remotion",
                "render",
                "src/index.ts",
                "TradingViewReel",
                abs_out,
                "--props=render_props.json",
                "--codec=h264",
                "--crf=18",
            ],
            cwd=remotion_dir,
            check=True,
            timeout=900,
        )
        return os.path.exists(abs_out) and os.path.getsize(abs_out) > 50000
    except Exception as e:
        print(f"⚠️ Remotion render fallback to FFmpeg progressive engine: {e}")
        return False


def build_caption_overlay(words, idx, out_png):
    img = Image.new("RGBA", (1080, 1920), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    font = load_font(54)

    chunk_start = (idx // 3) * 3
    chunk = words[chunk_start : chunk_start + 3]
    if not chunk:
        img.save(out_png)
        return out_png

    widths = [draw.textbbox((0, 0), w["word"].upper(), font=font)[2] for w in chunk]
    gap = 20
    total_w = sum(widths) + gap * (len(chunk) - 1)
    box_w = min(980, total_w + 68)
    box_x0 = (1080 - box_w) // 2
    box_y0 = 1235

    draw.rounded_rectangle(
        [box_x0, box_y0, box_x0 + box_w, box_y0 + 104],
        radius=22,
        fill=(10, 14, 23, 240),
    )
    draw.rounded_rectangle(
        [box_x0, box_y0, box_x0 + box_w, box_y0 + 104],
        radius=22,
        outline=(250, 204, 21, 230),
        width=3,
    )

    cur_x = (1080 - total_w) // 2
    for j, w in enumerate(chunk):
        is_active = (chunk_start + j) == idx
        color = (250, 204, 21, 255) if is_active else (255, 255, 255, 255)
        draw.text((cur_x, box_y0 + 22), w["word"].upper(), font=font, fill=color)
        cur_x += widths[j] + gap

    img.save(out_png)
    return out_png


def render_progressive_reel(
    stage_pngs, mp3_path, words, out_mp4="assets/xauusd_reel.mp4"
):
    duration = get_audio_duration(mp3_path)
    t2 = duration * 0.22
    t3 = duration * 0.44
    t4 = duration * 0.66
    t5 = duration * 0.84

    caps_dir = "assets/caps"
    if os.path.exists(caps_dir):
        shutil.rmtree(caps_dir, ignore_errors=True)
    os.makedirs(caps_dir, exist_ok=True)

    concat_lines = []
    if not words:
        blank = os.path.abspath(f"{caps_dir}/blank.png")
        Image.new("RGBA", (1080, 1920), (0, 0, 0, 0)).save(blank)
        concat_lines.append(f"file '{blank}'\nduration {duration:.3f}")
    else:
        for i, w in enumerate(words):
            cap_png = os.path.abspath(f"{caps_dir}/cap_{i:03d}.png")
            build_caption_overlay(words, i, cap_png)
            next_start = words[i + 1]["start"] if i + 1 < len(words) else duration
            seg_dur = max(0.06, next_start - w["start"])
            if i == 0 and w["start"] > 0:
                blank = os.path.abspath(f"{caps_dir}/blank.png")
                Image.new("RGBA", (1080, 1920), (0, 0, 0, 0)).save(blank)
                concat_lines.append(f"file '{blank}'\nduration {w['start']:.3f}")
            concat_lines.append(f"file '{cap_png}'\nduration {seg_dur:.3f}")
        last_png = os.path.abspath(f"{caps_dir}/cap_{len(words) - 1:03d}.png")
        concat_lines.append(f"file '{last_png}'")

    concat_txt = f"{caps_dir}/caps.txt"
    with open(concat_txt, "w", encoding="utf-8") as f:
        f.write("\n".join(concat_lines))

    filter_complex = (
        f"[0:v]scale=1080:1920[s1];"
        f"[1:v]scale=1080:1920[s2];"
        f"[2:v]scale=1080:1920[s3];"
        f"[3:v]scale=1080:1920[s4];"
        f"[4:v]scale=1080:1920[s5];"
        f"[s1][s2]xfade=transition=wipeleft:duration=0.45:offset={t2:.2f}[v12];"
        f"[v12][s3]xfade=transition=wiperight:duration=0.45:offset={t3:.2f}[v23];"
        f"[v23][s4]xfade=transition=wipeleft:duration=0.45:offset={t4:.2f}[v34];"
        f"[v34][s5]xfade=transition=fade:duration=0.40:offset={t5:.2f}[vchart];"
        f"[vchart][5:v]overlay=0:0:shortest=1[vout]"
    )

    cmd = [
        "ffmpeg",
        "-y",
        "-loop",
        "1",
        "-t",
        f"{duration:.2f}",
        "-i",
        stage_pngs[0],
        "-loop",
        "1",
        "-t",
        f"{duration:.2f}",
        "-i",
        stage_pngs[1],
        "-loop",
        "1",
        "-t",
        f"{duration:.2f}",
        "-i",
        stage_pngs[2],
        "-loop",
        "1",
        "-t",
        f"{duration:.2f}",
        "-i",
        stage_pngs[3],
        "-loop",
        "1",
        "-t",
        f"{duration:.2f}",
        "-i",
        stage_pngs[4],
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        concat_txt,
        "-i",
        mp3_path,
        "-filter_complex",
        filter_complex,
        "-map",
        "[vout]",
        "-map",
        "6:a",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-r",
        "30",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-shortest",
        out_mp4,
    ]
    subprocess.run(cmd, check=True)
    return out_mp4


def main():
    is_weekend = "--weekend" in sys.argv or (
        "--weekday" not in sys.argv and datetime.now(UTC).weekday() >= 5
    )

    with open("assets/analysis.json", "r", encoding="utf-8") as f:
        data = json.load(f)

    smc = data["smc"]
    session = data["session"]
    hook_title = data.get("hook_title", f"GOLD {session}")
    chart_focus = data.get("chart_focus") or {}

    mp3 = generate_voiceover(data["voiceover_script"], "assets/voiceover.mp3")
    duration = get_audio_duration(mp3)
    stage_times = [duration * 0.22, duration * 0.44, duration * 0.66, duration * 0.84]
    words = extract_word_captions(mp3)

    remotion_ok = render_with_remotion(
        smc=smc,
        session=session,
        hook_title=hook_title,
        duration=duration,
        stage_times=stage_times,
        captions=words,
        chart_focus=chart_focus,
        out_mp4="assets/xauusd_reel.mp4",
    )

    if not remotion_ok:
        stage_pngs = render_progressive_stages(
            smc, session, hook_title, out_dir="assets/stages"
        )
        render_progressive_reel(
            stage_pngs, mp3, words, out_mp4="assets/xauusd_reel.mp4"
        )

    render_telegram_chart(
        smc, session, out_png="assets/xauusd_chart.png", is_weekend=is_weekend
    )
    print("✅ Video & Telegram chart rendering completed successfully!")


if __name__ == "__main__":
    main()
