"""Render the TikTok videos: python marketing/tiktok/make.py [slug ...] [--seconds N] [--preview s1 s2 ...]

Uses the Kiara Video Studio engine (voice, captions, soundtrack, render) with this folder's template, where Kiara is
the particle sphere. Output: marketing/tiktok/out/<slug>.mp4
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from app.video_studio.engine import narrate, preview_frames, render  # noqa: E402


def log(stage: str, value: float, message: str) -> None:
    print(f"  [{stage}] {message}", flush=True)


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser()
    parser.add_argument("slugs", nargs="*")
    parser.add_argument("--seconds", type=float, default=0)
    parser.add_argument("--preview", nargs="*", type=float)
    args = parser.parse_args()
    slugs = args.slugs or sorted(p.name for p in (HERE / "videos").iterdir() if (p / "script.json").is_file())
    for slug in slugs:
        project = HERE / "videos" / slug
        images = project / "images"
        images.mkdir(exist_ok=True)
        for screen in (HERE / "screens").glob("*.png"):
            shutil.copyfile(screen, images / screen.name)
        print(f"{slug}:", flush=True)
        timeline = narrate(project, progress=log)
        for warning in timeline["warnings"]:
            print("   !", warning)
        print(f"  duração: {timeline['duration']:.1f}s", flush=True)
        for name in ("template.html", "kiara_particles.js"):
            shutil.copyfile(HERE / name, project / "build" / ("composition.html" if name == "template.html" else name))
        if args.preview is not None:
            for path in preview_frames(project, args.preview or [1.0], project / "build" / "preview"):
                print("  ", path)
            continue
        output = render(project, HERE / "out" / f"{slug}.mp4", seconds=args.seconds, progress=log)
        print(f"  pronto: {output}", flush=True)


if __name__ == "__main__":
    main()
