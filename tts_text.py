"""Single source of truth for turning trading text into speakable text.

Used by agents/gold_brain.py (script generation) and video_editor.py (voice-over).
The function is idempotent: running it twice gives the same result.
"""
import re

_REPLACEMENTS = [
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
    (r"\b(?:M5|5M)\b", "five minute"),
    (r"\bSL\b", "stop loss"),
    (r"\bTP\b", "take profit"),
    (r"\bR:R\b", "risk to reward"),
    (r"\bATH\b", "all time high"),
]


def normalize_for_tts(text):
    txt = str(text or "")
    # $3,636.66 -> 3636 so TTS speaks clean whole numbers
    txt = re.sub(r"\$\s?([\d,]+)(?:\.\d+)?", lambda m: m.group(1).replace(",", ""), txt)
    txt = re.sub(r"\b(\d{3,5})\.\d+\b", r"\1", txt)
    for pattern, spoken in _REPLACEMENTS:
        txt = re.sub(pattern, spoken, txt, flags=re.IGNORECASE)
    txt = txt.replace("$", "").replace("%", " percent")
    return re.sub(r"\s+", " ", txt).strip()
