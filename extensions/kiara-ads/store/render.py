"""Renders the Chrome Web Store images (screenshot 1280x800, small promo tile 440x280) from HTML."""
from pathlib import Path
from playwright.sync_api import sync_playwright

HERE = Path(__file__).parent
import base64
ICON = "data:image/png;base64," + base64.b64encode((HERE.parent / "icons" / "icon-128.png").read_bytes()).decode()


def pointer(name, color, x, y, typing=False):
    return f"""<div style="position:absolute;left:{x}px;top:{y}px"><svg width="26" height="30" viewBox="0 0 26 30" style="filter:drop-shadow(0 2px 3px rgba(0,0,0,.35))">
<path d="M2 2 L2 24 L8 18 L12.5 28 L16.5 26.2 L12 16.5 L20.5 16.5 Z" fill="{color}" stroke="#fff" stroke-width="2" stroke-linejoin="round"/></svg>
<span style="position:absolute;left:20px;top:24px;white-space:nowrap;padding:5px 12px;border-radius:999px;background:{color};color:#fff;
font:800 15px Inter,Segoe UI,sans-serif;box-shadow:0 4px 12px rgba(0,0,0,.25);border:2px solid rgba(255,255,255,.85)">{name}{" digitando…" if typing else ""}</span></div>"""


FIELD = "border:1px solid #cbd5e1;border-radius:8px;padding:11px 12px;font-size:15px;background:#fff;color:#0f172a"
SHOT = f"""<html><body style="margin:0;width:1280px;height:800px;font-family:Inter,Segoe UI,sans-serif;background:#0b0718;display:flex">
<div style="width:430px;padding:34px 30px;color:#fff;background:radial-gradient(circle at 30% 20%,#3b1a7a,#0b0718 70%)">
 <div style="display:flex;align-items:center;gap:12px"><img src="{ICON}" width="44"><b style="font-size:24px">Kiara</b></div>
 <h1 style="font-size:34px;line-height:1.15;margin:34px 0 12px">Sua campanha montada ao vivo, por uma equipe de especialistas</h1>
 <p style="opacity:.8;font-size:16px;line-height:1.5">Você aprova uma vez na Kiara. Cada especialista preenche a sua parte no Google Ads e na Meta, no seu Chrome, e você só clica em Publicar.</p>
 <div style="display:flex;flex-wrap:wrap;gap:8px;margin-top:24px">
  {''.join(f'<span style="padding:5px 12px;border-radius:999px;background:{c};font-weight:700;font-size:13px">{n}</span>' for n, c in [("Estratégia","#e11d48"),("Orçamento","#f59e0b"),("Público","#16a34a"),("Criativo","#c026d3"),("Texto","#9f1239"),("Títulos","#db2777"),("CTA","#65a30d"),("Revisão","#475569")])}
 </div>
 <p style="margin-top:28px;font-size:14px;opacity:.75">✓ Nunca publica nem mexe em pagamento<br>✓ Usa a sua própria sessão, sem senha<br>✓ Pausar e Parar a qualquer momento</p>
</div>
<div style="flex:1;position:relative;background:#f8fafc;padding:34px 40px;color:#0f172a">
 <div style="font-size:13px;color:#64748b">Nova campanha · Demonstração</div>
 <h2 style="margin:6px 0 18px;font-size:26px">Orçamento e anúncio</h2>
 <div style="display:grid;gap:14px;max-width:640px">
  <div><div style="font-weight:700;margin-bottom:6px">Orçamento diário</div><div style="{FIELD}">R$ 25,50</div></div>
  <div><div style="font-weight:700;margin-bottom:6px">Localização</div><div style="{FIELD}">Porto Alegre, RS · raio de 5 km</div></div>
  <div><div style="font-weight:700;margin-bottom:6px">Palavras-chave</div><div style="{FIELD};height:58px">dentista porto alegre<br>clareamento dental</div></div>
  <div><div style="font-weight:700;margin-bottom:6px">Título</div><div style="{FIELD}">Avaliação gratuita esta sem|</div></div>
  <div><div style="font-weight:700;margin-bottom:6px">Chamada para ação</div><div style="{FIELD}">Enviar mensagem pelo WhatsApp</div></div>
 </div>
 {pointer("Orçamento", "#f59e0b", 200, 140)}
 {pointer("Público", "#16a34a", 330, 222)}
 {pointer("Palavras-chave", "#0284c7", 250, 318)}
 {pointer("Títulos", "#db2777", 300, 420, typing=True)}
 {pointer("CTA", "#65a30d", 380, 500)}
 {pointer("Revisão", "#475569", 640, 600)}
 <div style="position:absolute;left:50%;bottom:26px;transform:translateX(-50%);background:rgba(17,24,39,.94);color:#fff;border-radius:16px;padding:12px 16px;
  display:flex;gap:14px;align-items:center;font-size:14px;box-shadow:0 10px 30px rgba(0,0,0,.35)">
  <span style="width:10px;height:10px;border-radius:50%;background:#a855f7;box-shadow:0 0 12px #a855f7"></span>
  <div style="white-space:nowrap"><b>Kiara montando: Campanha de Natal</b><div style="opacity:.8">Títulos: escrevendo o título 3</div></div>
  <span style="opacity:.7">9/14</span><span style="padding:6px 10px;border-radius:10px;background:#374151">Pausar</span>
  <span style="padding:6px 10px;border-radius:10px;background:#7f1d1d">Parar</span></div>
</div></body></html>"""

TILE = f"""<html><body style="margin:0;width:440px;height:280px;overflow:hidden;font-family:Inter,Segoe UI,sans-serif;color:#fff;
background:radial-gradient(circle at 25% 20%,#5b21b6,#0b0718 72%);position:relative">
<div style="position:absolute;left:26px;top:26px;display:flex;align-items:center;gap:10px"><img src="{ICON}" width="40"><b style="font-size:22px">Kiara Ads</b></div>
<div style="position:absolute;left:26px;top:86px;width:250px;font-size:23px;font-weight:800;line-height:1.2">Especialistas montando seus anúncios ao vivo</div>
<div style="position:absolute;left:26px;bottom:24px;font-size:12px;opacity:.8">Google Ads e Meta · você só clica em Publicar</div>
<div style="position:absolute;left:250px;top:40px;transform:scale(.8);transform-origin:0 0">
 {pointer("Estratégia", "#e11d48", 40, 0)}{pointer("Público", "#16a34a", 0, 70)}{pointer("Criativo", "#c026d3", 60, 140)}{pointer("CTA", "#65a30d", 20, 210)}
</div></body></html>"""

with sync_playwright() as p:
    browser = p.chromium.launch()
    for name, html, size in (("screenshot-1280x800.png", SHOT, (1280, 800)), ("promo-440x280.png", TILE, (440, 280))):
        page = browser.new_page(viewport={"width": size[0], "height": size[1]}, device_scale_factor=1)
        page.set_content(html)
        page.wait_for_timeout(300)
        page.screenshot(path=str(HERE / name))
    browser.close()
print("ok")
