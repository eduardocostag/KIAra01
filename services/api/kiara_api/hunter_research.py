"""Evidence-based Hunter constraints and public contact extraction.

Missing data is not evidence of a missing website. Only an inspected Maps
business detail can satisfy ``without_website``; the claim remains scoped to
that listing. A phone is never upgraded to WhatsApp without a public link.
"""
from __future__ import annotations

import html
import re
import unicodedata
from datetime import date
from typing import Any
from urllib.parse import parse_qs, parse_qsl, unquote, urlencode, urlsplit, urlunsplit


def folded(value: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", value.lower())
                   if unicodedata.category(c) != "Mn")


_NO_SITE = re.compile(
    r"\b(?:(?:que\s+)?nao\s+(?:tem|tenham|tenha|possui|possuem|possuam)|sem)"
    r"\s+(?:(?:um|uma|o|a)\s+)?(?:site(?:\s+proprio)?|website|pagina\s+web)\b"
)
_HAS_SITE = re.compile(
    r"\b(?:(?:que\s+)?(?:tem|tenham|tenha|possui|possuem|possuam)|com)"
    r"\s+(?:(?:um|uma|o|a)\s+)?(?:site(?:\s+proprio)?|website|pagina\s+web)\b"
)
_WHATSAPP = re.compile(
    r"\b(?:(?:com|(?:que\s+)?(?:tem|tenham)|(?:somente|apenas)(?:\s+o)?)\s+)"
    r"(?:(?:numero|contato)(?:\s+de)?\s+)?whats(?:app)?\b"
)
_PHONE = re.compile(
    r"\b(?:com|(?:que\s+)?(?:tem|tenham)|somente|apenas)\s+"
    r"(?:(?:numero|contato)\s+de\s+)?(?:telefone|celular)\b"
)
_NO_EMAIL = re.compile(
    r"\b(?:(?:que\s+)?nao\s+(?:tem|tenham|tenha|possui|possuem|possuam)|sem)\s+"
    r"(?:(?:um|uma|o|a)\s+)?(?:e-?mail|correio eletronico)\b"
)
_WEAK_WEBSITE = re.compile(
    r"\b(?:site|website|pagina)\s+(?:feio|ruim|fraco|antigo|desatualizado|lento|precario|amador)\b|"
    r"\b(?:site|website)\s+(?:que\s+)?(?:nao\s+)?(?:e\s+)?(?:bonito|moderno|responsivo|profissional)\b"
)
_CRITERION_HINT = re.compile(r"\b(?:sem|com|que|apenas|somente|aceita|aceitem|atendem|atendam)\b")


def _strip_spans(value: str, patterns: list[re.Pattern[str]]) -> str:
    """Match accent-folded text but retain the user's original spelling."""
    positions: list[int] = []
    normalized = ""
    for index, char in enumerate(value):
        fragment = folded(char)
        normalized += fragment
        positions.extend([index] * len(fragment))
    remove: set[int] = set()
    for pattern in patterns:
        for match in pattern.finditer(normalized):
            remove.update(positions[match.start():match.end()])
    text = "".join(" " if index in remove else char for index, char in enumerate(value))
    return re.sub(r"\s+", " ", text).strip(" ,.;-")


def research_options(search: dict[str, Any]) -> dict[str, Any]:
    objective = (search.get("objective") or "").strip() if search.get("research_mode") == "focused" else ""
    query = search.get("query") or ""
    combined = folded(f"{query} {objective}")
    website = search.get("website_filter", "any")
    contact = search.get("contact_filter", "any")
    if _NO_SITE.search(combined):
        website = "without_website"
    elif website == "any" and _HAS_SITE.search(combined):
        website = "with_website"
    if _WHATSAPP.search(combined):
        contact = "whatsapp"
    elif contact == "any" and _PHONE.search(combined):
        contact = "phone"
    email = "without_email" if _NO_EMAIL.search(combined) else "any"
    website_quality = "opportunity" if _WEAK_WEBSITE.search(combined) else "any"
    patterns = [_NO_SITE, _HAS_SITE, _WHATSAPP, _PHONE, _NO_EMAIL, _WEAK_WEBSITE]
    niche = _strip_spans(query, patterns)
    remainder = _strip_spans(objective, patterns)
    # Connectors left after supported criteria are not a new requirement.
    if re.fullmatch(r"(?:(?:e|ou|que|com)[\s,.;-]*)*", folded(remainder)):
        remainder = ""
    unsupported = bool(remainder or _CRITERION_HINT.search(folded(niche)))
    return {"website_filter": website, "contact_filter": contact,
            "email_filter": email, "website_quality_filter": website_quality,
            "provider_query": niche or query, "remaining_objective": remainder,
            "unsupported_criterion": unsupported, "objective": objective}


def safe_public_url(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    value = html.unescape(value.strip()).rstrip(".,;")
    try:
        parts = urlsplit(value)
        if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username or parts.password:
            return None
        _ = parts.port
    except ValueError:
        return None
    return value[:3000]


def canonical_public_identity(value: Any) -> str | None:
    """Keep resource identity at every deduplication stage, dropping tracking only."""
    safe = safe_public_url(value)
    if not safe:
        return None
    parts = urlsplit(safe)
    host = (parts.hostname or "").lower().removeprefix("www.")
    if ":" in host:
        host = f"[{host}]"
    port = f":{parts.port}" if parts.port and parts.port not in {80, 443} else ""
    query = urlencode(sorted((key, item) for key, item in parse_qsl(parts.query, keep_blank_values=True)
                             if not key.lower().startswith("utm_")
                             and key.lower() not in {"fbclid", "gclid", "ref", "hl", "authuser", "entry", "g_ep"}))
    return urlunsplit(("https", host + port, parts.path.rstrip("/") or "/", query, ""))


def clean_summary(value: Any, limit: int = 500) -> str:
    """Produce a compact plain-language excerpt, never raw crawl Markdown."""
    if not isinstance(value, str):
        return ""
    text = html.unescape(value)
    text = re.sub(r"!\[[^\]]*\]\([^\n]*?\)", " ", text)
    text = re.sub(r"\[([^\]]+)\]\([^\s)]+\)", r"\1", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"https?://[^\s<>)\]]+", " ", text)
    text = re.sub(r"(?im)^\s*(?:ir para o conte[uú]do|skip to content|menu|in[ií]cio)\s*$", " ", text)
    text = re.sub(r"[\[\]#*_`|]", " ", text)
    text = re.sub(r"\s+", " ", text).strip(" -()")
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + "…"


def phone_number(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    value = html.unescape(value).strip()
    is_link = value[:4].lower() == "tel:"
    value = unquote(value[4:] if is_link else value)
    if is_link:
        # RFC 3966 parameters are not part of the subscriber number. Never
        # concatenate an extension or phone-context into a different phone.
        value = value.split(";", 1)[0]
    value = value.strip()
    if not re.fullmatch(r"\+?[0-9(][0-9\s().-]*", value):
        return None
    digits = re.sub(r"[^0-9]", "", value)
    if not 10 <= len(digits) <= 15 or len(set(digits)) < 3:
        return None
    # Preserve the observed national number; never infer a country code.
    return ("+" if value.startswith("+") else "") + digits


def whatsapp_link(value: Any) -> str | None:
    safe = safe_public_url(value)
    if not safe:
        return None
    parts = urlsplit(safe)
    hostname = (parts.hostname or "").lower().removeprefix("www.")
    if hostname == "wa.me":
        number = parts.path.strip("/")
    elif hostname in {"api.whatsapp.com", "web.whatsapp.com"} and parts.path.rstrip("/") == "/send":
        number = (parse_qs(parts.query).get("phone") or [""])[0]
    else:
        return None
    # wa.me needs an international-format number. Do not invent +55.
    digits = re.sub(r"[+ ()-]", "", number)
    return f"https://wa.me/{digits}" if re.fullmatch(r"[1-9]\d{9,14}", digits) else None


_FILE_EXTENSIONS = frozenset({"png", "jpg", "jpeg", "gif", "webp", "svg", "avif", "ico", "bmp", "css", "js", "pdf", "mp4", "woff", "woff2"})


_EMAIL = re.compile(r"(?<![\w.+-])([\w.+-]{1,64}@[\w-]+(?:\.[\w-]+)*\.[a-zA-Z]{2,24})(?![\w-])(?!\.[\w-])")
_AT = r"\s*(?:\[\s*(?:at|arroba)\s*\]|\(\s*(?:at|arroba)\s*\)|\{\s*(?:at|arroba)\s*\}|\sarroba\s)\s*"
_DOT = r"\s*(?:\[\s*(?:dot|ponto)\s*\]|\(\s*(?:dot|ponto)\s*\)|\{\s*(?:dot|ponto)\s*\}|\.)\s*"
# "contato [at] clinica [dot] com [dot] br", "contato(arroba)clinica.com.br": addresses written to dodge robots.
_SPELLED_EMAIL = re.compile(r"(?<![\w.+-])([\w.+-]{1,64})" + _AT + r"([\w-]+(?:" + _DOT + r"[\w-]+)*" + _DOT + r"[a-zA-Z]{2,24})(?![\w-])",
                            re.IGNORECASE)


def decode_cfemail(value: str) -> str | None:
    """Cloudflare's email protection: the first byte is the key XORed into every following byte."""
    try:
        raw = bytes.fromhex(value.strip())
    except ValueError:
        return None
    if len(raw) < 6:
        return None
    try:
        decoded = bytes(byte ^ raw[0] for byte in raw[1:]).decode("utf-8")
    except UnicodeDecodeError:
        return None
    match = _EMAIL.fullmatch(decoded)
    return match.group(1).lower() if match else None


def _valid_email(value: str) -> str | None:
    match = _EMAIL.fullmatch(value.strip())
    if not match or match.group(1).rsplit(".", 1)[-1].lower() in _FILE_EXTENSIONS:
        return None
    return match.group(1).lower()


def hidden_emails(text: str, links: list[str]) -> list[str]:
    """E-mails a page publishes in a way plain text search misses: mailto links, Cloudflare-protected
    addresses and spelled-out ones. Never derived from names or guessed."""
    found: list[str] = []
    for link in links:
        if link[:7].lower() == "mailto:":
            address = _valid_email(unquote(link[7:].split("?", 1)[0]))
        elif "/cdn-cgi/l/email-protection#" in link:
            address = decode_cfemail(link.rsplit("#", 1)[1])
        else:
            continue
        if address:
            found.append(address)
    for match in _SPELLED_EMAIL.finditer(html.unescape(text)):
        domain = re.sub(_DOT, ".", match.group(2), flags=re.IGNORECASE)
        if address := _valid_email(f"{match.group(1)}@{domain}"):
            found.append(address)
    return list(dict.fromkeys(found))


# ---------------------------------------------------------------- buying signals read from the site's own HTML
# Pseudo-links carry them from the HTML parser to the enrichment step (like mailto: carries hidden e-mails).
SIGNAL_PREFIX = "kiara-signal:"
_META_PIXEL = re.compile(r"connect\.facebook\.net/[^\"'\s]*fbevents\.js|fbq\(\s*['\"]init", re.IGNORECASE)
_GOOGLE_ADS = re.compile(r"googleadservices\.com|gtag/js\?id=AW-|['\"]AW-\d{6,}|google_conversion_id", re.IGNORECASE)
_BOOKING = re.compile(r"https?://(?:[\w-]+\.)?(?:calendly\.com|doctoralia\.com\.br|trinks\.com|booksy\.com|simplesagenda\.com\.br|"
                      r"agendor\.com\.br|appbarber\.com\.br|cal\.com|reservio\.com|tuagenda\.com)\b", re.IGNORECASE)
_PLATFORMS = (("WordPress", re.compile(r"/wp-content/|/wp-includes/", re.IGNORECASE)),
              ("Wix", re.compile(r"static\.wixstatic\.com|wix\.com/", re.IGNORECASE)),
              ("Nuvemshop", re.compile(r"nuvemshop|tiendanube", re.IGNORECASE)),
              ("Loja Integrada", re.compile(r"lojaintegrada", re.IGNORECASE)),
              ("Shopify", re.compile(r"cdn\.shopify\.com", re.IGNORECASE)))
# Only an explicit credit counts: "Desenvolvido por X". A bare link in the footer could be anything.
_AGENCY = re.compile(r"\b(?:desenvolvido|criado|produzido|feito)\s+(?:com\s+\S+\s+)?por\s*:?\s*(?:<[^>]{0,300}>\s*)*"
                     r"([A-Za-zÀ-ÿ0-9][\wÀ-ÿ&.' -]{1,40}?)\s*(?:<|\||-|–|\.\s|$)|"
                     r"\b(?:site|website|design)\s+(?:by|por)\s*:?\s*(?:<[^>]{0,300}>\s*)*([A-Za-zÀ-ÿ0-9][\wÀ-ÿ&.' -]{1,40}?)\s*(?:<|\||-|–|\.\s|$)",
                     re.IGNORECASE)
_NOT_AGENCY = re.compile(r"^(?:wordpress|wix|elementor|nuvemshop|loja integrada|shopify|google|amor|carinho|voc[eê]|n[oó]s|nossa equipe)\b", re.IGNORECASE)


_VIEWPORT = re.compile(r"<meta[^>]+name\s*=\s*[\"']?viewport", re.IGNORECASE)
_TITLE = re.compile(r"<title[^>]*>\s*([^<]{3,})</title>", re.IGNORECASE)
_DESCRIPTION = re.compile(r"<meta[^>]+(?:name\s*=\s*[\"']?description[\"']?[^>]+content\s*=\s*[\"']\s*[^\"'\s]|"
                          r"content\s*=\s*[\"']\s*[^\"'\s][^>]+name\s*=\s*[\"']?description)", re.IGNORECASE)
_SCRIPT = re.compile(r"<script\b", re.IGNORECASE)
SLOW_PAGE_SECONDS = 4.0


def page_audit_markers(raw_html: str) -> list[str]:
    """Technical checks anyone can repeat on the page's own code: works on a phone, shows up well on Google, weight."""
    page = raw_html[:2_000_000]
    if len(page) < 500 or "<html" not in page[:5000].lower():
        return []  # not a full page: nothing fair to say
    found: list[str] = []
    if not _VIEWPORT.search(page):
        found.append(SIGNAL_PREFIX + "no_mobile")
    if not _TITLE.search(page[:200000]):
        found.append(SIGNAL_PREFIX + "no_title")
    if not _DESCRIPTION.search(page[:200000]):
        found.append(SIGNAL_PREFIX + "no_description")
    if len(page) > 1_500_000 or len(_SCRIPT.findall(page)) > 60:
        found.append(SIGNAL_PREFIX + "heavy_page")
    return found


_AUDIT_KEYS = ("no_mobile", "no_title", "no_description", "heavy_page", "slow")


def is_page_audit_marker(link: object) -> bool:
    return isinstance(link, str) and link.startswith(SIGNAL_PREFIX) and link[len(SIGNAL_PREFIX):].split(":", 1)[0] in _AUDIT_KEYS


def slow_marker(seconds: float) -> list[str]:
    """How long the page itself took to arrive, kept only when it is clearly slow."""
    return [f"{SIGNAL_PREFIX}slow:{seconds:.1f}"] if seconds >= SLOW_PAGE_SECONDS else []


def site_markers(raw_html: str) -> list[str]:
    """What the page's own code says about the business, as pseudo-links: ads it already pays for (Meta pixel,
    Google Ads tag), an online booking tool, its platform and the agency it credits. Read only from the HTML in hand."""
    page = raw_html[:2_000_000]
    found: list[str] = []
    if _META_PIXEL.search(page):
        found.append(SIGNAL_PREFIX + "meta_ads")
    if _GOOGLE_ADS.search(page):
        found.append(SIGNAL_PREFIX + "google_ads")
    if _BOOKING.search(page):
        found.append(SIGNAL_PREFIX + "online_booking")
    platform = next((name for name, pattern in _PLATFORMS if pattern.search(page)), None)
    if platform:
        found.append(SIGNAL_PREFIX + "platform:" + platform)
    for match in _AGENCY.finditer(page[-60000:]):  # the credit lives in the footer
        name = " ".join((match.group(1) or match.group(2) or "").split()).strip(" .-")
        if 2 <= len(name) <= 40 and not _NOT_AGENCY.search(name):
            found.append(SIGNAL_PREFIX + "agency:" + name)
            break
    return found + page_audit_markers(page)


def buying_signals(links: list[str] | None) -> dict[str, Any]:
    """The markers above, back from the links list, as stored on the lead."""
    signals: dict[str, Any] = {}
    for link in links or []:
        if not isinstance(link, str) or not link.startswith(SIGNAL_PREFIX):
            continue
        key, _, value = link[len(SIGNAL_PREFIX):].partition(":")
        if key in {"meta_ads", "google_ads", "online_booking"}:
            signals[key] = True
        elif key in {"platform", "agency"} and value and key not in signals:
            signals[key] = value[:60]
    return signals


_WHATSAPP_TEXT = re.compile(r"whats\s*(?:app|zap)?[^\d+\n]{0,15}(\+?[\d(][\d ()\-.]{8,22}\d)", re.IGNORECASE)
# A Brazilian mobile written anywhere in a short bio (no label needed there: a bio is the business talking).
BIO_MOBILE = re.compile(r"(?<!\d)(?:\+?55[\s.-]?)?\(?\d{2}\)?[\s.-]?9[\s.-]?\d{4}[\s.-]?\d{4}(?!\d)")


def extract_contacts(text: str, links: list[str] | None = None) -> dict[str, Any]:
    links = [link for link in links or [] if isinstance(link, str)]
    candidates = links + re.findall(r"https?://[^\s<>\]\)\"']+", html.unescape(text))
    whatsapp = next((match for link in candidates if (match := whatsapp_link(link))), None)
    tel = next((phone_number(link) for link in links if link[:4].lower() == "tel:" and phone_number(link)), None)
    # Only context-labelled phone numbers, not unrelated dates/IDs in a page.
    match = re.search(r"(?:telefone|phone|celular|tel\.?|whatsapp)\s*[:\-]?\s*(\+?[\d (][\d ()\-]{8,22}\d)", text, re.IGNORECASE)
    tel = tel or (phone_number(match.group(1)) if match else None)
    # "WhatsApp: (51) 99999-9999" written as text (no wa.me button) is the business publishing its WhatsApp.
    if not whatsapp:
        for labeled in _WHATSAPP_TEXT.finditer(text):
            digits = national_phone(labeled.group(1))
            if digits and phone_kind(digits) == "celular":
                whatsapp = f"https://wa.me/55{digits}"
                break
    if whatsapp and phone_kind(tel) != "celular":
        tel = "+" + urlsplit(whatsapp).path.strip("/")
    # A sentence may end right after the address ("contato@clinica.com.br."); retina image names
    # ("logo@2x.png") look like addresses but end in a file extension.
    email = next((match.group(1).lower() for match in re.finditer(
        r"(?<![\w.+-])([\w.+-]{1,64}@[\w-]+(?:\.[\w-]+)*\.[a-zA-Z]{2,24})(?![\w-])(?!\.[\w-])", html.unescape(text))
        if match.group(1).rsplit(".", 1)[-1].lower() not in _FILE_EXTENSIONS), None)
    result = {"phone": tel, "whatsapp_url": whatsapp}
    email = email or next(iter(hidden_emails(text, links)), None)
    if email:
        result["email"] = email
    result.update(social_profile_links(links))
    return result


_SOCIAL_RESERVED = frozenset({
    "p", "reel", "reels", "tv", "explore", "stories", "accounts", "direct", "about", "legal", "developer",
    "sharer", "sharer.php", "share", "share.php", "plugins", "tr", "dialog", "login", "watch", "events", "groups",
    "hashtag", "help", "policies", "privacy", "pages", "people", "photo", "photo.php", "story.php", "home.php",
})


def social_profile_links(links: list[str] | None) -> dict[str, str]:
    """The business's own Instagram and Facebook profiles, from links on its site or Maps panel.

    Only a profile address counts (instagram.com/handle, facebook.com/page or profile.php?id=); share
    buttons, posts and embeds are not a profile.
    """
    found: dict[str, str] = {}
    for link in links or []:
        if not isinstance(link, str) or not link.lower().startswith(("http://", "https://")):
            continue
        parts = urlsplit(link.strip())
        host = (parts.hostname or "").lower().removeprefix("www.").removeprefix("m.").removeprefix("pt-br.")
        segments = [segment for segment in parts.path.split("/") if segment]
        if host == "instagram.com" and "instagram_url" not in found and len(segments) == 1:
            handle = segments[0]
            if re.fullmatch(r"[A-Za-z0-9_.]{1,30}", handle) and handle.lower() not in _SOCIAL_RESERVED:
                found["instagram_url"] = f"https://www.instagram.com/{handle}/"
        elif host in {"facebook.com", "fb.com"} and "facebook_url" not in found:
            if segments == ["profile.php"]:
                page_id = (parse_qs(parts.query).get("id") or [""])[0]
                if page_id.isdigit():
                    found["facebook_url"] = f"https://www.facebook.com/profile.php?id={page_id}"
            elif len(segments) == 1 and re.fullmatch(r"[A-Za-z0-9_.-]{2,60}", segments[0]) \
                    and segments[0].lower() not in _SOCIAL_RESERVED:
                found["facebook_url"] = f"https://www.facebook.com/{segments[0]}"
    return found


def merge_public_contacts(data: dict[str, Any], contacts: dict[str, Any]) -> None:
    """Fill missing contacts without erasing facts observed in another source."""
    for key, value in contacts.items():
        existing = data.get(key)
        if key == "phone":
            existing = phone_number(existing)
        elif key == "whatsapp_url":
            existing = whatsapp_link(existing)
        if value and not existing:
            data[key] = value
        elif (key == "phone" and value and phone_kind(existing) == "fixo" and phone_kind(value) == "celular"
              and national_phone(value) != national_phone(existing)):
            # A mobile reaches WhatsApp; the landline stays on the lead as a second number to call.
            data["landline_phone"] = existing
            data[key] = value


def extract_public_address(text: str, source_url: str) -> dict[str, Any]:
    """Extract a complete visible Brazilian street address, preserving its source.

    A street number plus an observed state or postcode is required. Search-query
    locations and indexed snippets must never be passed as inspected page text.
    """
    source = safe_public_url(source_url)
    if not source:
        return {}
    visible = re.sub(r"\s+", " ", html.unescape(text))
    street = re.compile(
        r"\b(?:Rua|R\.|Avenida|Av\.|Alameda|Travessa|Estrada|Rodovia|Praça)\s+"
        r"[\wÀ-ÿ .'-]{2,100}?,?\s+(?:n[º°o.]?\s*)?\d{1,6}\b",
        re.IGNORECASE,
    )
    state = r"(?:AC|AL|AP|AM|BA|CE|DF|ES|GO|MA|MT|MS|MG|PA|PB|PR|PE|PI|RJ|RN|RS|RO|RR|SC|SP|SE|TO)"
    ending = re.compile(
        rf"(?:\bCEP\s*[:\-]?\s*\d{{5}}-?\d{{3}}\b|\b\d{{5}}-\d{{3}}\b|"
        rf"[\-/–,]\s*{state}\b|\b[A-ZÀ-Ý][\wÀ-ÿ'-]+(?:\s+[A-ZÀ-Ý][\wÀ-ÿ'-]+){{0,4}}\s+{state}\b)"
    )
    for match in street.finditer(visible):
        tail = visible[match.end():match.start() + 300]
        # Do not borrow location evidence from a later contact/marketing block.
        tail = re.split(r"\b(?:telefone|whatsapp|e-?mail|copyright|todos os direitos)\b", tail, maxsplit=1, flags=re.IGNORECASE)[0]
        tail = re.split(r"[.!?](?:\s|$)", tail, maxsplit=1)[0]
        end = ending.search(tail)
        if end:
            address = visible[match.start():match.end()] + tail[:end.end()]
            return {"address": address, "address_evidence": "verified_public_page",
                    "address_source_url": source, "address_evidence_text": address}
    return {}


def website_opportunity(url: str, content: str, links: list[str]) -> tuple[int, list[str]]:
    """Score observable homepage signals; never claim subjective visual quality."""
    score, signals = 100, []
    if urlsplit(url).scheme != "https":
        # Chrome shows "Não seguro" on every page of a site without HTTPS: a weak site by any measure.
        score -= 45; signals.append("Site sem HTTPS")
    words = len(clean_summary(content, 5000).split())
    if words < 80:
        score -= 30; signals.append("Pouco conteúdo público na página analisada")
    contacts = extract_contacts(content, links)
    if not any(contacts.values()):
        score -= 25; signals.append("Nenhum telefone, WhatsApp ou e-mail identificado no site")
    internal = [link for link in links if safe_public_url(link) and urlsplit(link).hostname == urlsplit(url).hostname]
    if len(internal) < 2:
        score -= 20; signals.append("Estrutura de navegação pública limitada")
    host = (urlsplit(url).hostname or "").lower()
    builder = next((domain for domain in _FREE_BUILDERS if host == domain or host.endswith("." + domain)), None)
    if builder:
        score -= 30; signals.append(f"Site em subdomínio gratuito ({builder})")
    years = [int(year) for year in re.findall(r"(?:©|&copy;|\(c\)|copyright)\s*(?:\d{4}\s*[-–]\s*)?((?:19|20)\d{2})", content, re.IGNORECASE)]
    if years and max(years) <= date.today().year - 3:
        score -= 25; signals.append(f"Rodapé com ano {max(years)}: site possivelmente desatualizado")
    if not contacts.get("whatsapp_url"):
        score -= 10; signals.append("Sem botão ou link de WhatsApp no site")
    audit = audit_findings(links)
    for points, text in audit:
        score -= points; signals.append(text)
    return max(0, score), signals


def audit_findings(links: list[str] | None) -> list[tuple[int, str]]:
    """The page checks, from the markers of the first page read (the home page), in plain words."""
    first: dict[str, str] = {}
    for link in links or []:
        if isinstance(link, str) and link.startswith(SIGNAL_PREFIX):
            key, _, value = link[len(SIGNAL_PREFIX):].partition(":")
            first.setdefault(key, value)
    found: list[tuple[int, str]] = []
    if "no_mobile" in first:
        found.append((30, "Site não se adapta ao celular"))
    if "slow" in first:
        found.append((15, f"Site lento: levou {first['slow'].replace('.', ',')} s para abrir"))
    elif "heavy_page" in first:
        found.append((10, "Página pesada, tende a abrir devagar no celular"))
    if "no_title" in first and "no_description" in first:
        found.append((15, "Sem título e descrição para aparecer no Google"))
    elif "no_description" in first:
        found.append((8, "Sem descrição para o resultado do Google"))
    elif "no_title" in first:
        found.append((10, "Sem título para o resultado do Google"))
    return found


# Free site builders: a business site on their subdomain is a verifiable digital gap.
_FREE_BUILDERS = ("wixsite.com", "negocio.site", "business.site", "blogspot.com", "wordpress.com", "webnode.page",
                  "webnode.com.br", "site123.me", "ueniweb.com", "godaddysites.com", "weebly.com", "jimdosite.com",
                  "sites.google.com", "carrd.co", "squarespace.com", "netlify.app", "vercel.app")


def brazilian_mobile(value: Any) -> bool:
    """A Brazilian mobile number (DDD + 9 digits starting with 9): WhatsApp is likely, not proven."""
    digits = re.sub(r"\D", "", str(value or ""))
    if digits.startswith("55") and len(digits) == 13:
        digits = digits[2:]
    digits = digits.lstrip("0")
    return len(digits) == 11 and digits[2] == "9" and digits[:2] not in {"00", "10"}


_PROFILE_DOMAINS = {
    "instagram.com", "facebook.com", "linkedin.com", "tiktok.com", "youtube.com",
    "google.com", "google.com.br", "maps.app.goo.gl", "wa.me", "whatsapp.com",
    "doctoralia.com.br", "vittude.com", "zenklub.com.br", "psicologiaviva.com.br",
    "yelp.com", "tripadvisor.com", "tripadvisor.com.br", "guiafacil.com", "apontador.com.br",
    "telelistas.net", "solutudo.com.br", "linktr.ee",
}


def is_profile_url(value: str) -> bool:
    host = (urlsplit(value).hostname or "").lower()
    return any(host == item or host.endswith("." + item) for item in _PROFILE_DOMAINS)


def normalize_result(item: dict[str, Any]) -> dict[str, Any]:
    data = dict(item.get("public_data") or {})
    if item.get("source") == "web":
        # Preserve the source title: a readable label is not a verified name.
        raw_title = data.get("source_title") or item.get("title") or ""
        raw_title = raw_title if isinstance(raw_title, str) else ""
        data["source_title"] = raw_title[:500]
        data["name_status"] = "source_title"
        data["display_name"] = web_source_name(raw_title, str(item.get("url") or ""))
    if item.get("source") == "instagram":
        profile_url = safe_public_url(item.get("url"))
        parts = urlsplit(profile_url) if profile_url else None
        host = (parts.hostname or "").lower().removeprefix("www.") if parts else ""
        segments = parts.path.strip("/").split("/") if parts else []
        if host == "instagram.com" and len(segments) == 1 and re.fullmatch(r"[A-Za-z0-9_.]{1,30}", segments[0]):
            data["profile_handle"] = segments[0]
            data["content_kind"] = "profile"
        elif host == "instagram.com" and len(segments) == 2 and segments[0].lower() in {"p", "reel", "tv"}:
            data["content_kind"] = "publication"
    elif item.get("source") == "facebook":
        profile_url = safe_public_url(item.get("url"))
        parts = urlsplit(profile_url) if profile_url else None
        host = (parts.hostname or "").lower().removeprefix("www.") if parts else ""
        segments = parts.path.strip("/").split("/") if parts else []
        if host in {"facebook.com", "fb.com"}:
            first = segments[0].lower() if segments else ""
            if (
                first in {"posts", "photos", "videos", "watch", "events", "share", "sharer", "story.php", "permalink.php"}
                or (len(segments) >= 2 and segments[1].lower() in {"posts", "photos", "videos"})
            ):
                data["content_kind"] = "publication"
            elif first == "profile.php":
                uid = (parse_qs(parts.query).get("id") or [""])[0]
                if uid.isdigit():
                    data["profile_handle"] = uid
                    data["content_kind"] = "profile"
            elif len(segments) == 1 and re.fullmatch(r"[A-Za-z0-9_.-]{1,60}", segments[0]):
                data["profile_handle"] = segments[0]
                data["content_kind"] = "profile"
            elif first in {"pages", "people"} and len(segments) >= 2:
                data["profile_handle"] = segments[1]
                data["content_kind"] = "profile"
    text = " ".join(str(value or "") for value in (data.pop("content", None), item.get("summary")))
    # User notes are not a verified source of public contact information.
    contacts = {"phone": None, "whatsapp_url": None, "email": None} if data.get("manual_import") else extract_contacts(text)
    if not contacts["phone"] and item.get("source") in {"instagram", "facebook"} and not data.get("manual_import"):
        bio = BIO_MOBILE.search(" ".join(str(value or "") for value in (data.get("profile_bio"), text)))
        contacts["phone"] = phone_number(bio.group()) if bio else None
    data["phone"] = phone_number(data.get("phone")) or contacts["phone"]
    data["whatsapp_url"] = whatsapp_link(data.get("whatsapp_url")) or contacts["whatsapp_url"]
    data["email"] = (str(data.get("email") or "").strip().lower() or contacts.get("email"))
    data["source_url"] = safe_public_url(item.get("url"))
    data["website_url"] = safe_public_url(data.get("website_url"))
    if data["website_url"]:
        data["website_status"] = "present"
    elif (item.get("source") == "google_maps" and data.get("detail_inspected") is True
          and data.get("website_status") == "not_listed"):
        data["website_status"] = "not_listed"
    elif item.get("source") == "web" and data["source_url"] and not is_profile_url(data["source_url"]):
        data["website_status"] = "present"
        data["website_url"] = data["source_url"]
        data["website_evidence"] = "Página web encontrada como fonte; vínculo comercial não verificado."
    else:
        data["website_status"] = "unknown"
    data["address"] = clean_summary(data.get("address"), 300) or None
    return {**item, "title": clean_summary(item.get("title"), 300) or "Contato público",
            "summary": clean_summary(text), "public_data": data}


def web_source_name(title: str, url: str) -> str:
    """Shorten a delimited title only when the segment matches the source host."""
    fallback = clean_summary(title, 300) or "Página sem nome"
    safe = safe_public_url(url)
    if not safe:
        return fallback
    host = re.sub(r"[^a-z0-9]", "", folded(urlsplit(safe).hostname or ""))
    generic = {"clinica", "clinicas", "odontologia", "odontologica", "dentista", "dentistas",
               "medica", "medicas", "saude", "site", "oficial", "home", "inicio", "contato", "blog", "rede"}
    candidates = []
    parts = re.split(r"\s*[|•·]\s*|\s+[-–—]\s+", html.unescape(title))
    if len(parts) < 2:
        return fallback
    for part in parts:
        label = clean_summary(part, 300)
        tokens = {token for token in re.findall(r"[a-z0-9]+", folded(label))
                  if len(token) >= 4 and token not in generic}
        matches = sum(token in host for token in tokens)
        if matches and 2 <= len(label) <= 120:
            candidates.append((matches, -len(label), label))
    return max(candidates)[2] if candidates else fallback


_BRAZIL_STATES = {
    "ac": "acre", "al": "alagoas", "ap": "amapa", "am": "amazonas", "ba": "bahia",
    "ce": "ceara", "df": "distrito federal", "es": "espirito santo", "go": "goias",
    "ma": "maranhao", "mt": "mato grosso", "ms": "mato grosso do sul", "mg": "minas gerais",
    "pa": "para", "pb": "paraiba", "pr": "parana", "pe": "pernambuco", "pi": "piaui",
    "rj": "rio de janeiro", "rn": "rio grande do norte", "rs": "rio grande do sul",
    "ro": "rondonia", "rr": "roraima", "sc": "santa catarina", "sp": "sao paulo",
    "se": "sergipe", "to": "tocantins",
}


def split_locations(location: str | None) -> list[str]:
    """"Tabaí, Lajeado e Estrela" -> three cities; "Porto Alegre, RS" stays one city with its state."""
    if not location or not location.strip():
        return []
    pieces = [piece.strip(" .-") for piece in re.split(r"[;,/|\n]|\s+e\s+", location) if piece.strip(" .-")]
    cities: list[str] = []
    for piece in pieces:
        key = folded(piece).strip()
        if cities and (key in _BRAZIL_STATES or key in _BRAZIL_STATES.values() or key in {"brasil", "brazil"}):
            if key not in {"brasil", "brazil"}:
                cities[-1] = f"{cities[-1]} {piece}"
            continue
        if key and key not in {folded(city) for city in cities}:
            cities.append(piece)
    # "Centro, Curitiba, PR" / "Zona Sul, Porto Alegre": neighborhood + city is one place, not two cities.
    first = folded(cities[0]).strip() if cities else ""
    has_state = len(pieces) > len(cities)
    if len(cities) <= 1 or len(cities) == 2 and (has_state or first == "centro" or first.startswith(("zona ", "bairro "))):
        return [location.strip()]
    return cities[:10]


def national_phone(value: Any) -> str | None:
    """Brazilian number as DDD + number (10 or 11 digits), without the 0 trunk prefix or 55."""
    digits = re.sub(r"\D", "", str(value or ""))
    if digits.startswith("55") and len(digits) in (12, 13):
        digits = digits[2:]
    digits = digits.lstrip("0")
    return digits if len(digits) in (10, 11) and digits[:2] not in {"00", "10"} else None


def phone_kind(value: Any) -> str:
    """celular (WhatsApp likely), fixo (call only) or "" when it is not a Brazilian number."""
    digits = national_phone(value)
    if not digits:
        return ""
    return "celular" if len(digits) == 11 and digits[2] == "9" else "fixo" if len(digits) == 10 else ""


def lead_identities(item: dict[str, Any]) -> set[str]:
    """Keys that identify the same business across searches: Maps place, phone and own website."""
    data = item.get("public_data") or {}
    keys: set[str] = set()
    if data.get("place_id"):
        keys.add(f"place:{str(data['place_id']).lower()}")
    for field in ("phone", "whatsapp_url", "landline_phone"):
        digits = national_phone(re.sub(r"^https?://wa\.me/", "", str(data.get(field) or "")))
        if digits:
            keys.add(f"phone:{digits}")
    site = safe_public_url(data.get("website_url"))
    host = (urlsplit(site).hostname or "").lower().removeprefix("www.") if site else ""
    if host and not any(host == shared or host.endswith("." + shared) for shared in _PROFILE_DOMAINS):
        keys.add(f"site:{host}")
    return keys


def address_matches_location(address: str, location: str | None) -> bool:
    """Require the requested city/region in observed locality, never infer from UF/CEP."""
    if not location or not location.strip():
        return True
    cities = split_locations(location)
    if len(cities) > 1:  # several cities requested: being in any one of them is a match
        return any(address_matches_location(address, city) for city in cities)

    def words(value: str) -> str:
        return re.sub(r"[^a-z0-9]+", " ", folded(value)).strip()

    requested = words(location)
    requested_locality = folded(location)
    observed = address
    # A street called Curitiba does not prove that the business is in Curitiba.
    if re.match(r"\s*(?:rua|r\.|avenida|av\.|alameda|travessa|estrada|rodovia|praça)\s", address, re.IGNORECASE):
        numbered = re.search(r"\b\d{1,6}\b", address)
        if numbered:
            observed = address[numbered.end():]
    locality_address = observed
    observed = " " + words(observed) + " "
    region = None
    # Prefer the longest names, e.g. Mato Grosso do Sul before Mato Grosso.
    for abbreviation, name in sorted(_BRAZIL_STATES.items(), key=lambda pair: len(pair[1]), reverse=True):
        for suffix in (name, abbreviation):
            if requested == suffix and suffix in {"sao paulo", "rio de janeiro"}:
                continue  # Ambiguous capital/state names alone mean the requested city.
            if requested == suffix or requested.endswith(" " + suffix):
                region = (abbreviation, name)
                requested = requested[:-len(suffix)].strip()
                requested_locality = re.sub(re.escape(suffix) + r"$", "", requested_locality).strip(" ,;/–-")
                break
        if region:
            break
    if region and not any(" " + value + " " in observed for value in region):
        return False
    # Compare complete locality components: São Paulo de Olivença is not São Paulo.
    locality_parts = [words(part) for part in re.split(r"[,;/–-]", requested_locality)]
    observed_parts = {words(part) for part in re.split(r"[,;/–-]", locality_address)}
    for part in tuple(observed_parts):
        for abbreviation, name in _BRAZIL_STATES.items():
            for suffix in (abbreviation, name):
                if part.endswith(" " + suffix):
                    observed_parts.add(part[:-len(suffix)].strip())
    return all(part in observed_parts for part in locality_parts if part)


def lead_requirement_gaps(item: dict[str, Any], search: dict[str, Any]) -> list[str]:
    """Return missing evidence for the minimum fields required of a Hunter lead."""
    data = item.get("public_data") or {}
    title = str(item.get("title") or "").strip()
    has_name = bool(title and title.lower() not in {
        "contato público", "contato publico", "resultado sem nome", "empresa no google maps",
        "resultado público", "resultado publico", "perfil público", "perfil publico",
    })
    if item.get("source") in {"instagram", "facebook"} and data.get("profile_handle"):
        has_name = True
    label = data.get("display_name") or title
    if len(str(label)) > 140:
        has_name = False
    missing = [] if has_name else ["name"]
    # A professional Instagram profile confirmed through Meta's official API is itself a way to reach the
    # business: the person sends the prepared message by direct.
    official_profile = (item.get("source") == "instagram" and data.get("official_profile") is True
                        and data.get("bio_status") == "verified_public_profile" and bool(data.get("profile_handle")))
    if not phone_number(data.get("phone")) and not whatsapp_link(data.get("whatsapp_url")) and not official_profile:
        missing.append("phone_or_whatsapp")

    address = clean_summary(data.get("address"), 300)
    verified_source_address = bool(address) and (
        item.get("source") == "google_maps" and data.get("detail_inspected") is True
        or item.get("source") in {"web", "instagram"} and data.get("address_evidence") == "verified_public_page"
    )
    if verified_source_address:
        verified_source_address = address_matches_location(address, search.get("location"))
    verified_social_profile = (
        item.get("source") == "instagram"
        and data.get("bio_status") == "verified_public_profile"
        or item.get("source") == "facebook"
        and data.get("page_status") == "verified_public_page"
    )
    verified_social_location = (
        verified_social_profile
        and data.get("bio_location_evidence") is True
        and bool(data.get("profile_bio"))
        and bool(search.get("location"))
        and not data.get("manual_import")
    )
    if not verified_source_address and not verified_social_location:
        missing.append("verified_location")

    if not safe_public_url(data.get("source_url") or item.get("url")):
        missing.append("source_url")
    return missing


def result_niche_matches(item: dict[str, Any], search: dict[str, Any]) -> bool:
    """A provider ranking is not evidence that a business serves the niche (see niche_match)."""
    from .niche_match import matches_niche

    query = research_options(search)["provider_query"]
    data = item.get("public_data") or {}
    observed = " ".join(str(value or "") for value in (
        item.get("title"), item.get("summary"), data.get("profile_bio"), data.get("category"),
    ))
    return matches_niche(query, observed)


def is_editorial_or_post(item: dict[str, Any]) -> bool:
    """Obvious articles and posts are sources, not CRM contact identities."""
    url = safe_public_url(item.get("url"))
    if not url:
        return True
    path = urlsplit(url).path.lower()
    if item.get("source") == "instagram":
        if (urlsplit(url).hostname or "").lower().removeprefix("www.") != "instagram.com":
            return True
        segments = path.strip("/").split("/")
        if len(segments) == 1 and re.fullmatch(r"[a-z0-9_.]{1,30}", segments[0]) and segments[0] not in {"p", "reel", "reels", "explore", "stories", "accounts", "direct", "about"}:
            return False
        return not (len(segments) == 2 and segments[0] in {"p", "reel", "tv"}
                    and re.fullmatch(r"[a-z0-9_-]{5,80}", segments[1]))
    if item.get("source") == "facebook":
        if (urlsplit(url).hostname or "").lower().removeprefix("www.") not in {"facebook.com", "fb.com"}:
            return True
        segments = path.strip("/").split("/")
        if not segments or segments == [""]:
            return True
        first = segments[0].lower()
        if first in {"groups", "events", "watch", "share", "sharer", "help", "login", "marketplace", "about", "policies", "recover", "settings"}:
            return True
        if len(segments) == 1 and re.fullmatch(r"[a-z0-9_.-]{1,60}", segments[0]) and first not in {
            "p", "posts", "photos", "videos", "watch", "groups", "events", "share", "sharer", "story.php", "permalink.php", "login", "pages", "help", "marketplace", "about", "policies", "recover", "settings"
        }:
            return False
        if first in {"pages", "people"} and len(segments) >= 2:
            return False
        if first == "profile.php" and "id=" in urlsplit(url).query.lower():
            return False
        return not ((len(segments) == 2 and first in {"posts", "photos", "videos", "p"})
                    or (len(segments) >= 3 and segments[1].lower() in {"posts", "photos", "videos"}))
    if item.get("source") == "web":
        title = folded(str(item.get("title") or ""))
        host = (urlsplit(url).hostname or "").lower().removeprefix("www.")
        # An aggregator's contact page belongs to the directory, not to every
        # business listed there. Do not import its footer phone as a prospect.
        directory_hosts = {"doctoralia.com.br", "locaisdobrasil.com.br", "maisnobairro.com.br",
                           "dentmap.com.br", "gyms1.com", "telelistas.net", "guiamais.com.br",
                           "apontador.com.br", "solutudo.com.br", "cylex.com.br", "oggo.com.br", "cidades.io",
                           "dembli.com", "autos1000.com", "infoisinfo-br.com", "exa.ai", "econodata.com.br",
                           "cnpj.biz", "casadosdados.com.br", "empresaqui.com.br", "guiamais.com", "brasilnaweb.com.br"}
        return bool(
            is_profile_url(url)
            or any(host == domain or host.endswith("." + domain) for domain in directory_hosts)
            or host in {"drive.google.com", "docs.google.com"}
            or re.search(r"\b(?:dicionario|significado|sinonimos|enciclopedia)\b", title)
            # Directory listings: "Dentistas perto de você", "Encontre um advogado", "Guia de restaurantes".
            or re.search(r"\b(?:perto de (?:voce|mim)|encontre (?:o|a|os|as|um|uma|seu|sua)\b|lista de|guia de|catalogo de)", title)
            or re.search(r"/(?:equipe|equipe-tecnica|team|profissionais)(?:/|$)", path)
            or re.search(r"/(?:blog|artigos?|noticias?|news|posts?|search|maps/search)(?:/|$)", path)
            or re.match(
                r"^(?:(?:\d+\s+)?(?:melhores|principais|top)\b|"
                r"(?:os|as)\s+(?:\d+\s+)?(?:melhores|principais|top)\b|"
                r"(?:pesquisar|search)\s+(?:locais|places|no google maps)\b|"
                r"como\s+(?:escolher|encontrar|contratar|abrir|criar|saber|funciona|atrair|conseguir)|"
                r"o que\s+(?:e|sao|faz))",
                title,
            )
        )
    return False


def specialty_terms(search: dict[str, Any]) -> list[str]:
    """What the search asks for beyond the kind of business: "previdenciário" in "advogado previdenciário",
    "implante" in "dentista implante dentário", "24h" in "clínica veterinária 24 horas"."""
    from .niche_match import SYNONYMS, STOPWORDS, TYPES, _phrase_present, words

    query_words = words(research_options(search)["provider_query"])
    family: set[str] = set()
    for group in SYNONYMS:
        if any(_phrase_present(member, query_words) for member in group):
            family.update(word for member in group for word in words(member))
    family.update(word for options in TYPES.values() for option in options for word in words(option))
    terms = [word for word in query_words if len(word) >= 4 and word not in STOPWORDS and word not in family
             and word not in {"horas", "hora", "clinica", "clinicas", "loja", "lojas", "empresa", "empresas"}]
    if "24" in query_words or "24h" in query_words:
        terms.append("24h")
    return list(dict.fromkeys(terms))


def specialty_match(item: dict[str, Any], terms: list[str]) -> bool:
    if not terms:
        return False
    data = item.get("public_data") or {}
    text = " ".join(str(value or "") for value in (item.get("title"), item.get("summary"), data.get("category"),
                                                   data.get("profile_bio")))
    observed = re.findall(r"[a-z0-9]+", folded(text))
    for term in terms:
        if term == "24h":
            if re.search(r"\b24\s*h|\b24\s*horas", folded(text)):
                return True
            continue
        root = term[:max(5, len(term) - 3)]
        if any(word.startswith(root) or len(word) >= 4 and root.startswith(word) for word in observed):
            return True
    return False


MAPS_TITLE_SUFFIX = re.compile(r"\s*[-–|·]\s*Google\s*Maps?\s*$", re.IGNORECASE)
ADDRESS_AS_NAME = re.compile(r"^(?:av\.?|avenida|rua|r\.|rod\.?|rodovia|estrada|travessa|tv\.|alameda|al\.)\s+[^,]{2,80},?\s*\d", re.IGNORECASE)


def filter_results(items: list[dict[str, Any]], search: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, int]]:
    options = research_options(search)
    specialty = specialty_terms(search)
    accepted: list[dict[str, Any]] = []
    counts = {"checked": len(items), "accepted": 0, "excluded": 0, "unknown": 0,
              "incomplete": 0, "source_failures": 0, "confirmed": 0, "probable": 0, "to_review": 0}
    partial: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw in items:
        item = normalize_result(raw)
        data = item["public_data"]
        # Leads that could not be fully confirmed are kept with a lower tier instead of discarded:
        # "probable" has a direct contact, "to_review" has only the business and its public source.
        tier = "confirmed"
        item["title"] = MAPS_TITLE_SUFFIX.sub("", str(item.get("title") or "")).strip()
        if ADDRESS_AS_NAME.match(item["title"]):
            counts["excluded"] += 1  # an address is not a business name ("Av. Ipiranga, 6681 - Partenon")
            continue
        if item["source"] == "google_maps" and data.get("detail_inspected") is not True:
            # A Maps place whose panel could not be read is only worth showing when it brings a way to reach it or
            # an address to place it; index snippets ("X - Google Maps") without either are not leads.
            if ("/maps/place/" not in (data.get("source_url") or item.get("url") or "")
                    or data.get("provider") == "maps_public_index" or not (data.get("phone") or data.get("address"))):
                counts["excluded"] += 1
                continue
            tier = "to_review"
        if item["source"] in {"instagram", "facebook"} and not data.get("manual_import"):
            has_relevant_profile = (
                data.get("content_kind") == "profile"
                and data.get("bio_status") == "verified_public_profile"
                and data.get("bio_niche_evidence") is True
                and (
                    not search.get("location")
                    or data.get("bio_location_evidence") is True
                )
            )
            if not has_relevant_profile:
                if data.get("content_kind") == "publication" or not result_niche_matches(item, search):
                    counts["excluded"] += 1
                    continue
                tier = "to_review"
        # Identity query parameters (Facebook id, Maps cid/place_id, etc.)
        # distinguish real businesses. Drop tracking only; path-only keys used
        # to collapse unrelated profiles into a single result.
        normalized_source = canonical_public_identity(data["source_url"]) or ""
        identities = {f"url:{normalized_source}"} if normalized_source else set()
        if data.get("place_id"):
            identities.add(f"place:{str(data['place_id']).lower()}")
        if data.get("phone"):
            identities.add(f"phone:{re.sub(r'\D', '', str(data['phone']))}:{folded(item['title'])}")
        website_url = safe_public_url(data.get("website_url"))
        if website_url and data.get("address"):
            website_host = (urlsplit(website_url).hostname or "").lower().removeprefix("www.")
            identities.add(f"business:{website_host}:{folded(str(data['address']))}:{folded(item['title'])}")
        if not data["source_url"]:
            counts["excluded"] += 1
            counts["incomplete"] += 1
            continue
        if identities & seen or is_editorial_or_post(item):
            counts["excluded"] += 1
            continue
        gaps = lead_requirement_gaps(item, search)
        if "name" in gaps or "source_url" in gaps or _verified_elsewhere(item, search):
            counts["excluded"] += 1
            counts["incomplete"] += 1
            continue
        if gaps:
            tier = "probable" if "phone_or_whatsapp" not in gaps or data.get("email") else "to_review"
            # A web page with no contact at all is almost always a guide or listing ("Onde comer em…"),
            # not a business: only Maps places and social profiles may be shown without a contact.
            if tier == "to_review" and item["source"] == "web":
                counts["excluded"] += 1
                continue
            if tier == "probable" and "verified_location" in gaps and item["source"] == "google_maps" and data.get("detail_inspected") is not True:
                tier = "to_review"
        if not result_niche_matches(item, search):
            counts["excluded"] += 1
            continue
        website = options["website_filter"]
        contact = options["contact_filter"]
        unknown = False
        rejected = False
        if website == "without_website":
            rejected = data["website_status"] == "present"
            unknown = not rejected and not (item["source"] == "google_maps"
                and data.get("detail_inspected") is True and data["website_status"] == "not_listed")
        elif website == "with_website":
            rejected = data["website_status"] == "not_listed"
            unknown = data["website_status"] == "unknown"
        if contact == "whatsapp" and not data["whatsapp_url"]:
            # A mobile number usually has WhatsApp, but only a public link proves it: shown as Provável.
            if brazilian_mobile(data.get("phone")):
                tier = "probable" if tier == "confirmed" else tier
                data["whatsapp_probable"] = True
            else:
                unknown = True
        if contact == "phone" and not data["phone"]:
            unknown = True
        if options["email_filter"] == "without_email":
            rejected = rejected or bool(data["email"])
            unknown = unknown or (not data["email"] and data.get("enrichment") != "completed" and item["source"] != "google_maps")
        if options["website_quality_filter"] == "opportunity":
            rejected = rejected or data.get("website_quality_score", 100) > 55
            unknown = unknown or data.get("website_quality_score") is None
        # Filters the user chose explicitly stay strict: a lead that does not prove them is not shown.
        if rejected or unknown:
            counts["excluded"] += 1
            counts["unknown"] += int(unknown and not rejected)
            continue
        seen.update(identities)
        is_social_publication = (item["source"] in {"instagram", "facebook"} and data.get("content_kind") == "publication")
        is_social_missing_evidence = (
            item["source"] in {"instagram", "facebook"}
            and (
                data.get("bio_status") not in {"verified_public_profile", "verified_public_page"}
                or not data.get("bio_niche_evidence")
                or (search.get("location") and not data.get("bio_location_evidence")
                    and not (data.get("address_evidence") == "verified_public_page"
                             and address_matches_location(str(data.get("address") or ""), search.get("location"))))
            )
        )
        data["criterion_status"] = ("not_verified" if options["unsupported_criterion"] or is_social_publication or is_social_missing_evidence else
                                    "verified" if website != "any" or contact != "any" or options["email_filter"] != "any" or options["website_quality_filter"] != "any" else "not_requested")
        reasons = []
        if website == "without_website": reasons.append("Site não informado no perfil inspecionado")
        if options["email_filter"] == "without_email": reasons.append("E-mail não encontrado nas fontes inspecionadas")
        if options["website_quality_filter"] == "opportunity": reasons.extend(data.get("website_quality_signals") or [])
        if contact == "phone": reasons.append("Telefone público confirmado")
        if contact == "whatsapp":
            reasons.append("Celular informado; WhatsApp ainda não confirmado" if data.get("whatsapp_probable") else "WhatsApp público confirmado")
        data["match_reasons"] = list(dict.fromkeys(reasons))
        data["research_objective"] = options["objective"]
        data["verification_version"] = 1
        apply_lead_tier(item, tier, specialty)
        counts[tier] += 1
        counts["incomplete"] += int(tier != "confirmed")
        (accepted if tier == "confirmed" else partial).append(item)
    rank = {"probable": 0, "to_review": 1}
    partial.sort(key=lambda row: (rank[row["public_data"]["lead_tier"]], -row["public_data"]["lead_score"]))
    accepted.sort(key=lambda row: -row["public_data"]["lead_score"])
    accepted.extend(partial)
    counts["accepted"] = len(accepted)
    return accepted, counts


TIER_LABELS = {"confirmed": "Confirmado", "probable": "Provável", "to_review": "A conferir"}
TIER_PENALTY = {"confirmed": 0, "probable": 8, "to_review": 22}


def assign_relative_temperature(results: list[dict[str, Any]]) -> None:
    """Hot / warm / cold relative to this search, so the card always says where to start.

    The strongest third (by lead score) is hot, the next third warm, the rest cold. Absolute floors
    still apply: a weak lead (score < 30, e.g. no contact) is never above cold, and only leads with
    score >= 50 can be hot.
    """
    ranked = sorted((row for row in results if row.get("public_data", {}).get("lead_score") is not None),
                    key=lambda row: -row["public_data"]["lead_score"])
    total = len(ranked)
    for position, row in enumerate(ranked):
        data = row["public_data"]
        share = position / total
        temperature = "hot" if share < 1 / 3 else "warm" if share < 2 / 3 else "cold"
        if data["lead_score"] < 30:
            temperature = "cold"
        elif temperature == "hot" and data["lead_score"] < 50:
            temperature = "warm"
        data["temperature"] = temperature


def _verified_elsewhere(item: dict[str, Any], search: dict[str, Any]) -> bool:
    """A verified address in another city is a different market, not a weaker lead."""
    data = item["public_data"]
    address = clean_summary(data.get("address"), 300)
    verified = bool(address) and (
        item.get("source") == "google_maps" and data.get("detail_inspected") is True
        or item.get("source") == "web" and data.get("address_evidence") == "verified_public_page"
    )
    return bool(verified and search.get("location") and not address_matches_location(address, search.get("location")))


def apply_lead_tier(item: dict[str, Any], tier: str, specialty: list[str] | None = None) -> None:
    """Confidence tier plus a hot/warm/cold temperature with its reasons, for the result card."""
    from .company_data import lead_fit

    data = item["public_data"]
    fit = lead_fit({key: data.get(key) for key in ("phone", "email", "whatsapp_url", "website_status",
                                                   "website_quality_score", "rating", "user_rating_count", "buying_signals")})
    # The specialty the user asked for, seen in the business's own name or description, matters more
    # to a salesperson than another review: "Advocacia Previdenciária" beats a generic law firm.
    focused = specialty_match(item, specialty or [])
    # An Instagram profile that posts and has an audience is a business that invests in being seen.
    days, followers = data.get("days_since_post"), data.get("followers_count") or 0
    active = (8 if isinstance(days, int) and days <= 31 else 0) + (5 if followers >= 1000 else 0)
    score = max(0, min(100, fit["score"] + 20 - TIER_PENALTY[tier] + (25 if focused else 0) + active))
    temperature = "hot" if score >= 55 else "warm" if score >= 30 else "cold"
    reasons = [*(data.get("profile_signals") or [])[:2],
               *[reason["text"] for reason in fit["reasons"] if reason["points"] > 0][:3]]
    if focused:
        reasons.insert(0, "Especialidade pedida aparece no nome ou na descrição")
    data["specialty_match"] = focused
    # Kiara's own model (lead_model), once it proved better than these rules on real replies, adjusts the score.
    from .lead_model import adjust

    seen = {**data, "lead_tier": tier, "phone_kind": data.get("phone_kind") or phone_kind(data.get("phone"))}
    data["rule_score"] = score  # kept apart: the model is always judged against the rules alone
    score, learned_reason = adjust(seen, str(item.get("source") or ""), score)
    if learned_reason:
        reasons.insert(0, learned_reason)
    temperature = "hot" if score >= 55 else "warm" if score >= 30 else "cold"
    if tier == "probable":
        reasons.append("Endereço ou critério ainda não confirmado")
    elif tier == "to_review":
        reasons.append("Contato ainda não encontrado: confira a fonte")
    data.update({"lead_tier": tier, "lead_tier_label": TIER_LABELS[tier], "lead_score": score,
                 "temperature": temperature, "temperature_reasons": reasons})


def maps_detail_result(item: dict[str, Any], detail: dict[str, Any]) -> dict[str, Any]:
    """Pure transformation of a fully rendered business detail snapshot."""
    expected_title = re.sub(r"\W+", " ", folded(item.get("title") or "")).strip()
    observed_title = re.sub(r"\W+", " ", folded(detail.get("title") or "")).strip()
    if expected_title and observed_title and expected_title != observed_title:
        detail = {}  # Never attach another listing's contacts to this URL.
        observed_title = ""
    inspected = bool(observed_title and detail.get("loaded") and (not expected_title or observed_title == expected_title))
    listed_link = safe_public_url(detail.get("website"))
    whatsapp_website = whatsapp_link(listed_link)
    profile_website = bool(listed_link and is_profile_url(listed_link) and not whatsapp_website)
    website = listed_link if not whatsapp_website and not profile_website else None
    # A labelled website button whose URL could not be read means unknown.
    state = "present" if website else "not_listed" if inspected and (whatsapp_website or not detail.get("website_button")) and not profile_website else "unknown"
    contacts = extract_contacts(str(detail.get("phone") or ""), [*(detail.get("links") or []), *([listed_link] if listed_link else [])])
    contacts["phone"] = phone_number(detail.get("phone")) or contacts["phone"]
    public_data = {**contacts, "address": detail.get("address"),
                   "address_evidence": "verified_maps_detail" if inspected and detail.get("address") else None,
                   "website_url": website,
                   "website_status": state, "detail_inspected": inspected,
                   "website_evidence": ("O campo Site do Google Maps aponta para WhatsApp; nenhum site comercial foi listado nesse campo."
                    if whatsapp_website and inspected else "O campo Site aponta para um perfil ou diretório; site comercial não verificado."
                    if profile_website and inspected else "Link de site informado no perfil do Google Maps inspecionado."
                    if website and inspected else "Página de detalhes do Google Maps inspecionada; ausência limitada ao campo Site desta fonte."
                    if inspected else "Detalhes do Google Maps não puderam ser verificados."),
                   "source_url": item["url"]}
    place = re.search(r"!1s([^!/?]+)", unquote(item["url"]))
    if place:
        public_data["place_id"] = place.group(1)
    # Google reputation shown on the business panel ("4,7" and "(1.234)" / "1.234 avaliações").
    rating = re.search(r"\d+(?:[.,]\d)?", str(detail.get("rating") or ""))
    if inspected and rating and 0 < float(rating.group().replace(",", ".")) <= 5:
        public_data["rating"] = float(rating.group().replace(",", "."))
        reviews = re.search(r"(\d[\d.\s]*)\s*(?:avaliaç|avaliac|review)", str(detail.get("reviews") or ""), re.IGNORECASE)
        if reviews:
            public_data["user_rating_count"] = int(re.sub(r"\D", "", reviews.group(1)))
    return {"source": "google_maps", "title": detail.get("title") or item.get("title") or "Empresa no Google Maps",
            "url": item["url"], "summary": clean_summary(detail.get("category")) or "Perfil empresarial público no Google Maps.",
            "public_data": public_data}
