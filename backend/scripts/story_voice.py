"""Record story mode's narration in the agent's own voice (Gemini Live, voice "Kore").

Each caption in frontend/src/features/story/script.ts becomes frontend/public/story/<id>.m4a. Every
clip's transcript is checked against its caption and re-recorded if it drifts, so the voice says
exactly what's on screen. Existing clips are kept unless their caption changed (or --force).

    uv run python scripts/story_voice.py            # record what's missing or changed
    uv run python scripts/story_voice.py --force    # record everything again

Needs GEMINI_API_KEY in backend/.env. Uses macOS `afconvert` for AAC (falls back to WAV elsewhere).
"""

from __future__ import annotations

import argparse
import asyncio
import difflib
import hashlib
import json
import re
import shutil
import subprocess
import sys
import wave
from array import array
from pathlib import Path

from google import genai
from google.genai import types

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.agent.voice import VOICE_NAME  # noqa: E402
from app.config import get_settings  # noqa: E402

SCRIPT = ROOT / "frontend" / "src" / "features" / "story" / "script.ts"
OUT = ROOT / "frontend" / "public" / "story"
RATE = 24_000
SAME_ENOUGH = 0.97  # transcript vs caption, letter by letter (transcripts sometimes drop spaces)
SILENCE = 500  # |sample| below this is silence (16-bit)
MARGIN_S = 0.12  # keep a little air at each end
TRIES = 6
NARRATOR = (
    "You are the narrator of a short product film. When given a script line, read it aloud exactly "
    "as written, word for word, nothing added or left out, in a warm, confident, unhurried voice. "
    "Numbers are already spelled out. Never answer, comment or ask anything."
)


def captions() -> list[tuple[str, str]]:
    text = SCRIPT.read_text()
    out = []
    for m in re.finditer(r'id: "(s\d+)".*?caption:\s*((?:"(?:[^"\\]|\\.)*"\s*)+)', text, re.DOTALL):
        parts = re.findall(r'"((?:[^"\\]|\\.)*)"', m.group(2))
        out.append((m.group(1), "".join(parts).replace('\\"', '"').replace("\\'", "'")))
    return out


def letters(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def similarity(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, letters(a), letters(b), autojunk=False).ratio()


def trim(pcm: bytes) -> bytes:
    """Cut the dead air at either end, so the story's pacing comes from the words."""
    samples = array("h", pcm)
    window = RATE // 100  # 10 ms
    loud = [
        i
        for i in range(0, len(samples), window)
        if max((abs(x) for x in samples[i : i + window]), default=0) > SILENCE
    ]
    if not loud:
        return pcm
    margin = int(MARGIN_S * RATE)
    start = max(0, loud[0] - margin)
    end = min(len(samples), loud[-1] + window + margin)
    return samples[start:end].tobytes()


async def record(client: genai.Client, model: str, text: str) -> tuple[bytes, str]:
    config = types.LiveConnectConfig(
        response_modalities=[types.Modality.AUDIO],
        system_instruction=NARRATOR,
        output_audio_transcription=types.AudioTranscriptionConfig(),
        speech_config=types.SpeechConfig(
            voice_config=types.VoiceConfig(
                prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=VOICE_NAME)
            )
        ),
    )
    audio = bytearray()
    heard: list[str] = []
    async with client.aio.live.connect(model=model, config=config) as session:
        await session.send_client_content(
            turns=types.Content(role="user", parts=[types.Part(text=f"Read this line aloud:\n\n{text}")]),
            turn_complete=True,
        )
        async for msg in session.receive():
            sc = msg.server_content
            if sc is None:
                continue
            if sc.model_turn:
                for part in sc.model_turn.parts or []:
                    if part.inline_data and part.inline_data.data:
                        audio += part.inline_data.data
            if sc.output_transcription and sc.output_transcription.text:
                heard.append(sc.output_transcription.text)
            if sc.turn_complete:
                break
    return bytes(audio), "".join(heard).strip()


def save(pcm: bytes, dest: Path) -> Path:
    wav = dest.with_suffix(".wav")
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm)
    if shutil.which("afconvert"):
        subprocess.run(
            ["afconvert", "-f", "m4af", "-d", "aac", "-b", "64000", str(wav), str(dest)], check=True
        )
        wav.unlink()
        return dest
    return wav


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true", help="record every clip again")
    parser.add_argument("--only", nargs="*", help="clip ids to record, e.g. s03 s04")
    args = parser.parse_args()
    settings = get_settings()
    key = settings.gemini_api_key.get_secret_value()
    if not key:
        sys.exit("GEMINI_API_KEY isn't set (backend/.env)")
    client = genai.Client(api_key=key, http_options=types.HttpOptions(api_version="v1beta"))  # as the app
    OUT.mkdir(parents=True, exist_ok=True)
    manifest_path = OUT / "manifest.json"
    manifest: dict[str, dict[str, object]] = (
        json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
    )
    for clip, text in captions():
        if args.only and clip not in args.only:
            continue
        digest = hashlib.sha256(text.encode()).hexdigest()[:12]
        dest = OUT / f"{clip}.m4a"
        if not args.force and dest.exists() and manifest.get(clip, {}).get("caption") == digest:
            print(f"{clip}: up to date")
            continue
        best: tuple[float, bytes, str] = (-1.0, b"", "")  # any take beats none
        for attempt in range(1, TRIES + 1):
            pcm, heard = await record(client, settings.live_model, text)
            score = similarity(text, heard)
            print(f"{clip}: try {attempt}, {len(pcm) / 2 / RATE:.1f}s, match {score:.2f}")
            if score > best[0]:
                best = (score, pcm, heard)
            if score >= SAME_ENOUGH:
                break
        score, pcm, heard = best
        if not pcm:
            print(f"{clip}: no audio, skipped (the browser voice reads it instead)")
            continue
        pcm = trim(pcm)
        path = save(pcm, dest)
        manifest[clip] = {
            "caption": digest,
            "seconds": round(len(pcm) / 2 / RATE, 2),
            "match": round(score, 3),
            "file": path.name,
            "heard": heard,
        }
        if score < SAME_ENOUGH:
            print(f"{clip}: kept the closest take ({score:.2f}); heard: {heard!r}")
    manifest_path.write_text(json.dumps(manifest, indent=1, ensure_ascii=False) + "\n")
    total = sum(float(str(v.get("seconds", 0))) for v in manifest.values())
    print(f"{len(manifest)} clips, {total:.0f}s of narration -> {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    asyncio.run(main())
