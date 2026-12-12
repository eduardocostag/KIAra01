"""Extra phone screens for videos 06-11 (demo data only). Requires `npx next dev -p 3100` in apps/web.

python marketing/tiktok/capture_new.py   -> screens/<name>.png (same phone frame as capture.py)
"""
from __future__ import annotations

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
import importlib.util  # noqa: E402

_spec = importlib.util.spec_from_file_location("tiktok_capture", HERE / "capture.py")
_capture = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_capture)
PREVIEW, RAW, SCREENS, framed, settle = _capture.PREVIEW, _capture.RAW, _capture.SCREENS, _capture.framed, _capture.settle

SHOTS = [  # name, ui-verification workspace, phone tilt, scroll after load
    ("campanha", "campaign", -6, 0),
    ("campanha-anuncios", "campaign", 6, 1500),
    ("disparos", "broadcasts", -7, 0),
    ("funil", "pipeline", 7, 0),
    ("anuncios", "marketing-ads", -6, 0),
    ("resultados", "resultados", 6, 0),
]


def main() -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    only = set(sys.argv[1:])
    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=3, color_scheme="dark",
                                      locale="pt-BR", is_mobile=True, has_touch=True)
        page = context.new_page()
        done = []
        for name, workspace, ry, scroll in SHOTS:
            if only and name not in only:
                continue
            page.goto(f"{PREVIEW}?workspace={workspace}", wait_until="load", timeout=180000)
            settle(page, 5000)
            if scroll:
                page.evaluate(f"""() => {{ const box = [...document.querySelectorAll('main, main *')].find(e => e.scrollHeight > e.clientHeight + 40
                    && getComputedStyle(e).overflowY !== 'visible'); (box || document.scrollingElement).scrollTop = {scroll} }}""")
                page.wait_for_timeout(600)
            page.screenshot(path=str(RAW / f"{name}.png"))
            done.append((name, ry))
            print("tela:", name, flush=True)
        context.close()
        for name, ry in done:
            framed(browser, RAW / f"{name}.png", SCREENS / f"{name}.png", ry)
        browser.close()


if __name__ == "__main__":
    main()
