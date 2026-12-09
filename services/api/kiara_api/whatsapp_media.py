"""What a customer sent that is not text, on the official WhatsApp: voice notes become words, photos a description.

Brazilian customers answer by voice a lot. Without this the attendant only sees "[áudio]" and cannot answer.
- Voice notes: downloaded from Meta with the client's token and transcribed on the Kiara server (open Whisper,
  nothing paid, nothing kept). The message reads "[áudio] what the person said".
- Photos: read by the chat's vision chain in one or two sentences (product, receipt with amount and date, document,
  print of a conversation). The message reads "[imagem] what it shows", plus the caption if there was one.
Failures keep the plain label: the conversation never waits on a media download.
"""
from __future__ import annotations

import asyncio
import base64
import time
import urllib.error
import urllib.request
from typing import Any, Awaitable, Callable
from urllib.parse import urlsplit

from .server_gateway import _opener
from .whatsapp_cloud import GraphError, graph, platform_settings

AUDIO_KINDS = {"audio", "voice"}
IMAGE_KINDS = {"image"}
MAX_IMAGE_BYTES = 4_000_000
MEDIA_BUDGET_SECONDS = 12.0      # Meta waits ~20 s for the webhook; the reply still needs its share
MAX_MEDIA_PER_EVENT = 3

IMAGE_PROMPT = """Um cliente mandou esta imagem no WhatsApp de uma empresa. Diga em português, em no máximo 2 frases curtas,
o que ela mostra e o que importa para atender: produto ou peça (nome, cor, modelo), comprovante de pagamento (valor,
data, quem pagou), documento, endereço, print de conversa ou de site (o texto principal). Sem comentários, sem
markdown. Se não der para entender, diga só "imagem sem detalhes legíveis"."""


def media_reference(message: dict[str, Any]) -> dict[str, str] | None:
    """The Meta media id of a voice note or photo in a webhook message, or None."""
    kind = str(message.get("type") or "")
    media = message.get(kind) if isinstance(message.get(kind), dict) else {}
    identifier = str(media.get("id") or "")
    if kind not in AUDIO_KINDS | IMAGE_KINDS or not identifier.isdigit():
        return None
    return {"id": identifier[:40], "kind": kind, "mime": str(media.get("mime_type") or "")[:80],
            "caption": str(media.get("caption") or "")[:1000]}


def _allowed_download(url: str) -> bool:
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    return parts.scheme == "https" and (host.endswith(".fbsbx.com") or host.endswith(".facebook.com") or host.endswith(".fbcdn.net"))


def download(credentials: dict[str, str], media_id: str, limit: int, graph_call=graph, timeout: float = 8) -> tuple[bytes, str] | None:
    """The file behind a Meta media id (the client's token), bounded in size. None when it cannot be fetched."""
    try:
        info = graph_call("GET", media_id, version=platform_settings()["graph_version"], token=credentials["access_token"], timeout=timeout)
    except GraphError:
        return None
    url, mime = str(info.get("url") or ""), str(info.get("mime_type") or "")
    size = info.get("file_size")
    if not _allowed_download(url) or (isinstance(size, int) and size > limit):
        return None
    request = urllib.request.Request(url, headers={"Authorization": f"Bearer {credentials['access_token']}", "User-Agent": "Kiara"})
    try:
        with _opener.open(request, timeout=timeout) as response:
            raw = response.read(limit + 1)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return None
    if not raw or len(raw) > limit:
        return None
    return raw, mime


async def describe_image(raw: bytes, mime: str) -> str:
    from .presencial import default_vision

    data_url = f"data:{mime or 'image/jpeg'};base64,{base64.b64encode(raw).decode()}"
    text = await default_vision(data_url, IMAGE_PROMPT)
    return " ".join(str(text or "").replace("*", "").split())[:500]


Transcriber = Callable[[bytes, str], Awaitable[str]]
Describer = Callable[[bytes, str], Awaitable[str]]


async def _default_transcribe(raw: bytes, mime: str, timeout: float) -> str:
    from .transcription import transcribe

    return await transcribe(raw, mime or "audio/ogg", timeout=timeout)


async def understand(credentials: dict[str, str], reference: dict[str, str], *, deadline: float,
                     graph_call=graph, transcriber=None, describer: Describer | None = None) -> str:
    """The message text for one voice note or photo ("[áudio] ...", "[imagem] ..."), or "" when it was not understood."""
    from .transcription import MAX_AUDIO_BYTES

    remaining = deadline - time.monotonic()
    if remaining < 3:
        return ""
    audio = reference["kind"] in AUDIO_KINDS
    fetched = await asyncio.to_thread(download, credentials, reference["id"], MAX_AUDIO_BYTES if audio else MAX_IMAGE_BYTES,
                                      graph_call, min(8.0, remaining - 1))
    if not fetched:
        return ""
    raw, mime = fetched
    mime = mime or reference.get("mime", "")
    remaining = deadline - time.monotonic()
    if remaining < 2:
        return ""
    try:
        if audio:
            run = transcriber or (lambda data, kind: _default_transcribe(data, kind, max(2.0, remaining - 0.5)))
            words = await asyncio.wait_for(run(raw, mime), timeout=max(2.0, remaining))
            return f"[áudio] {words}" if words else ""
        seen = await asyncio.wait_for((describer or describe_image)(raw, mime), timeout=max(2.0, remaining))
    except (asyncio.TimeoutError, Exception):  # noqa: BLE001 - the label stays; never fail the webhook
        return ""
    if not seen:
        return ""
    caption = reference.get("caption", "")
    return f"[imagem] {seen}" + (f"\nLegenda: {caption}" if caption else "")
