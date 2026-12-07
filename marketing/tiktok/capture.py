"""Phone screens of the Kiara app for the TikTok videos (demo data only, nothing real is shown or sent).

Requires `npx next dev -p 3100` in apps/web. Each screen is captured at phone size and placed in a 1080x1920
frame (a phone on Kiara's purple background), saved to screens/<name>.png.
"""
from __future__ import annotations

import base64
import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "demo-video"))
from capture import HUNTER_JOB, WA_CONFIG, WA_EVENTS  # noqa: E402  (same fictitious data as the demo video)

SCREENS = ROOT / "screens"
RAW = SCREENS / "raw"
PREVIEW = "http://localhost:3100/ui-verification"
HIDE = "nextjs-portal, [data-nextjs-toast], [data-next-badge-root] { display: none !important; }"

FRAME = """<!doctype html><html><head><meta charset="utf-8"><style>
html,body{margin:0;width:1080px;height:1920px;overflow:hidden;background:#07040f}
.bg{position:absolute;inset:0;background:radial-gradient(80% 50% at 50% 42%,#3b1d7a 0%,#160a33 55%,#07040f 100%)}
.grid{position:absolute;inset:0;background-image:linear-gradient(rgb(167 139 250 / .07) 1px,transparent 1px),linear-gradient(90deg,rgb(167 139 250 / .07) 1px,transparent 1px);background-size:72px 72px;mask-image:radial-gradient(70% 55% at 50% 45%,black,transparent)}
.glow{position:absolute;left:50%;top:52%;width:900px;height:900px;transform:translate(-50%,-50%);background:radial-gradient(circle,rgb(139 92 246 / .55),transparent 62%);filter:blur(30px)}
.stage{position:absolute;inset:0;perspective:2200px}
.phone{position:absolute;left:50%;top:%(top)spx;width:610px;height:1300px;margin-left:-305px;border-radius:78px;background:#0d0b14;padding:16px;box-sizing:border-box;
  box-shadow:0 0 0 2px rgb(196 161 255 / .35),0 60px 140px -20px rgb(0 0 0 / .9),0 0 120px rgb(124 77 255 / .45);transform:rotateY(%(ry)sdeg) rotateX(3deg)}
.phone img{display:block;width:100%%;height:100%%;object-fit:cover;object-position:top;border-radius:62px}
.notch{position:absolute;left:50%%;top:30px;width:150px;height:38px;margin-left:-75px;border-radius:20px;background:#000}
</style></head><body><div class="bg"></div><div class="grid"></div><div class="glow"></div>
<div class="stage"><div class="phone"><img src="data:image/png;base64,%(img)s"><div class="notch"></div></div></div></body></html>"""


def route_json(page, pattern, body):
    page.route(pattern, lambda route: route.fulfill(status=200, content_type="application/json", body=json.dumps(body)))


def settle(page, ms=3000):
    page.add_style_tag(content=HIDE)
    page.wait_for_timeout(ms)
    for label in ("Pular", "Fechar", "Entendi"):
        button = page.get_by_role("button", name=label)
        if button.count():
            try:
                button.first.click(timeout=800)
            except Exception:  # noqa: BLE001 - optional tour buttons
                pass
    page.wait_for_timeout(500)


def framed(browser, raw: Path, target: Path, ry: float) -> None:
    page = browser.new_page(viewport={"width": 1080, "height": 1920})
    html = FRAME.replace("%(top)s", "300").replace("%(ry)s", str(ry)).replace("%(img)s", base64.b64encode(raw.read_bytes()).decode()).replace("%%", "%")
    page.set_content(html)
    page.wait_for_timeout(300)
    page.screenshot(path=str(target))
    page.close()


def main() -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=3, color_scheme="dark",
                                      locale="pt-BR", is_mobile=True, has_touch=True)
        page = context.new_page()
        shots: list[tuple[str, float]] = []

        def grab(name: str, workspace: str, *, ry: float = -7, before=None, after=None, ms=3000):
            if before:
                before(page)
            page.goto(f"{PREVIEW}?workspace={workspace}", wait_until="load", timeout=180000)
            settle(page, ms)
            if after:
                after(page)
            page.screenshot(path=str(RAW / f"{name}.png"))
            shots.append((name, ry))
            print("tela:", name, flush=True)

        grab("home", "leads", ry=-6)
        grab("contatos", "contacts", ry=7)
        grab("dossie", "lead", ry=-7)
        grab("primeiro-contato", "fila", ry=6)
        grab("presencial", "presencial", ry=-6)
        grab("niche", "atendimento", ry=7)
        grab("fluxos", "attendance-home", ry=-7, ms=6000)

        def hunter_mock(pg):
            route_json(pg, "**/api/hunter/searches", {"items": [HUNTER_JOB]})

        def hunter_results(pg):
            try:
                pg.get_by_text("Clínica Sorriso Vivo").first.scroll_into_view_if_needed(timeout=5000)
                pg.mouse.wheel(0, -160)
                pg.wait_for_timeout(500)
            except Exception:  # noqa: BLE001 - keep the top of the page if results did not render
                pass

        grab("busca", "hunter", ry=-6, before=hunter_mock, after=hunter_results)

        def wa_mock(pg):
            route_json(pg, "**/api/whatsapp-web/config", WA_CONFIG)
            route_json(pg, "**/api/whatsapp-web/events", WA_EVENTS)

        grab("whatsapp", "whatsapp", ry=7, before=wa_mock)
        context.close()
        for name, ry in shots:
            framed(browser, RAW / f"{name}.png", SCREENS / f"{name}.png", ry)
        browser.close()


if __name__ == "__main__":
    main()
