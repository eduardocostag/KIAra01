"""Narration for the live tours: Kiara's own voice (the same as the presentation videos), made once and served as files.

For every step of apps/web/src/components/tour/tours/*.json this writes
    apps/web/public/tour/<tour>/<step>.mp3
and one apps/web/public/tour/<tour>/voice.json with each step's duration and word timings (for the live captions).
A step whose text did not change is not synthesized again.

    .venv/Scripts/python.exe scripts/build_tour_voice.py
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.voice.kiara_style import RATE, VOICE, spoken  # noqa: E402 - Kiara's voice, pace and pronunciation

TOURS = ROOT / "apps" / "web" / "src" / "components" / "tour" / "tours"
OUT = ROOT / "apps" / "web" / "public" / "tour"


async def synthesize(text: str, target: Path) -> list[dict]:
    import edge_tts

    audio, words = bytearray(), []
    async for chunk in edge_tts.Communicate(text, VOICE, rate=RATE, boundary="WordBoundary").stream():
        if chunk["type"] == "audio":
            audio.extend(chunk["data"])
        elif chunk["type"] == "WordBoundary":
            start = chunk["offset"] / 10_000_000
            words.append({"w": chunk["text"], "s": round(start, 3), "e": round(start + chunk["duration"] / 10_000_000, 3)})
    if not audio:
        raise RuntimeError(f"sem áudio para: {text[:60]}")
    target.write_bytes(bytes(audio))
    return words


def mp3_seconds(path: Path) -> float:
    """Duration from the file itself (edge-tts writes 24 kHz 48 kbit/s mono MP3)."""
    import subprocess

    from app.video_studio.engine import find_ffmpeg

    probe = Path(find_ffmpeg()).with_name("ffprobe.exe" if sys.platform == "win32" else "ffprobe")
    result = subprocess.run([str(probe), "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                            capture_output=True, text=True, check=True)
    return round(float(result.stdout.strip()), 3)


async def build(tour_file: Path) -> None:
    tour = json.loads(tour_file.read_text(encoding="utf-8"))
    folder = OUT / tour["id"]
    folder.mkdir(parents=True, exist_ok=True)
    index_path = folder / "voice.json"
    old = json.loads(index_path.read_text(encoding="utf-8")) if index_path.exists() else {}
    index: dict[str, dict] = {}
    for step in tour["steps"]:
        text = (step.get("say") or "").strip()
        if not text:
            continue
        voice_text = spoken(text)
        digest = hashlib.sha256(f"{VOICE}|{RATE}|{voice_text}".encode()).hexdigest()[:16]
        target = folder / f"{step['id']}.mp3"
        if old.get(step["id"], {}).get("hash") == digest and target.exists():
            index[step["id"]] = old[step["id"]]
            continue
        words = await synthesize(voice_text, target)
        index[step["id"]] = {"hash": digest, "src": f"/tour/{tour['id']}/{step['id']}.mp3", "duration": mp3_seconds(target), "words": words}
        print(f"  {tour['id']}/{step['id']}: {index[step['id']]['duration']:.1f}s")
    for stale in folder.glob("*.mp3"):
        if stale.stem not in index:
            stale.unlink()
    index_path.write_text(json.dumps(index, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{tour['id']}: {len(index)} falas, {sum(item['duration'] for item in index.values()):.0f}s no total")


async def main() -> None:
    for tour_file in sorted(TOURS.glob("*.json")):
        await build(tour_file)


if __name__ == "__main__":
    asyncio.run(main())
