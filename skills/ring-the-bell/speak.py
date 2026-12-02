"""Render a sentence to a .wav with Kokoro, a local neural voice (no network, no cost).
Usage: .venv/bin/python speak.py "<text>" <out.wav>  — exits non-zero on failure so ring.sh can fall back to `say`."""
import sys
from pathlib import Path

import soundfile
from kokoro_onnx import Kokoro

VOICE_DIR = Path.home() / ".claude" / "bells" / "voice"  # installed by setup.sh
VOICE = "af_heart"  # warm US-English voice; the highest-rated in Kokoro v1.0

samples, rate = Kokoro(str(VOICE_DIR / "kokoro-v1.0.int8.onnx"), str(VOICE_DIR / "voices-v1.0.bin")).create(
    sys.argv[1], voice=VOICE, speed=1.0, lang="en-us")
soundfile.write(sys.argv[2], samples, rate)
