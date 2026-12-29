"""Deterministic resume parsing (PRD §8.4): text extraction and rule-based fields.

Runs before the LLM and decides what the LLM may see: names, emails, phones and links are
found here and replaced with placeholders first (CLAUDE.md, SOURCING_AI_SPEC §8.1).
"""

import io
import re
import shutil
import unicodedata
import zipfile
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Literal

import phonenumbers
from langdetect import DetectorFactory, LangDetectException, detect

Kind = Literal["pdf", "docx", "image"]
MAX_PAGES = 10
LANGUAGES = {"en", "hi", "ar", "fr", "de", "es"}  # launch languages (PRD §8.4)
_OCR_LANGS = ["eng", "hin", "ara", "fra", "deu", "spa"]
DetectorFactory.seed = 0  # langdetect is random otherwise

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_URL = re.compile(r"(?:https?://|www\.)\S+|\b(?:linkedin\.com|github\.com)/\S+", re.I)
_HEADERS = {"resume", "curriculum vitae", "cv", "profile", "biodata", "résumé"}


class ParseError(Exception):
    """A short code the review screen turns into text (unsupported_type, no_text...)."""


def kind_of(data: bytes) -> Kind | None:
    """The file's real type from its first bytes; the browser's MIME type isn't trusted."""
    if data.startswith(b"%PDF"):
        return "pdf"
    if data.startswith(b"PK\x03\x04"):
        try:
            names = zipfile.ZipFile(io.BytesIO(data)).namelist()
        except zipfile.BadZipFile:
            return None
        return "docx" if "word/document.xml" in names else None
    if data[:3] == b"\xff\xd8\xff" or data.startswith(b"\x89PNG") or data[8:12] == b"WEBP":
        return "image"
    return None


@cache
def tesseract() -> str | None:
    """Path to the Tesseract binary, or None when OCR isn't installed here."""
    found = shutil.which("tesseract")
    default = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")
    return found or (str(default) if default.exists() else None)


def _ocr(images: list[bytes]) -> str:
    import pytesseract
    from PIL import Image

    cmd = tesseract()
    if cmd is None:
        raise ParseError("ocr_unavailable")
    pytesseract.pytesseract.tesseract_cmd = cmd
    have = set(pytesseract.get_languages())
    langs = "+".join(lang for lang in _OCR_LANGS if lang in have) or "eng"
    return "\n".join(pytesseract.image_to_string(Image.open(io.BytesIO(b)), lang=langs)
                     for b in images)


def extract_text(kind: Kind, data: bytes) -> str:
    if kind == "pdf":
        import pymupdf

        with pymupdf.open(stream=data, filetype="pdf") as doc:
            pages = list(doc)[:MAX_PAGES]
            body = "\n".join(str(p.get_text()) for p in pages)
            if len(body.strip()) < 50:  # a scan: no text layer, so read the page images
                body = _ocr([p.get_pixmap(dpi=200).tobytes("png") for p in pages])
    elif kind == "docx":
        import docx

        d = docx.Document(io.BytesIO(data))
        cells = [c.text for t in d.tables for r in t.rows for c in r.cells]
        body = "\n".join([p.text for p in d.paragraphs] + cells)
    else:
        body = _ocr([data])
    body = unicodedata.normalize("NFC", body).replace("\x00", "")
    if len(body.strip()) < 30:
        raise ParseError("no_text")
    return body


@dataclass
class Rules:
    name: str | None = None
    name_sure: bool = False  # the very first line, and it looks like a name
    emails: list[str] = field(default_factory=list)
    phones: list[str] = field(default_factory=list)  # E.164
    links: list[str] = field(default_factory=list)


def _looks_like_name(line: str) -> bool:
    words = line.split()
    if not 2 <= len(words) <= 4 or len(line) > 40 or line.lower() in _HEADERS:
        return False
    return all(all(ch.isalpha() or ch in ".-'’" for ch in w) for w in words)


def rules(body: str, region: str) -> Rules:
    r = Rules()
    r.emails = list(dict.fromkeys(m.lower() for m in _EMAIL.findall(body)))[:3]
    r.phones = list(dict.fromkeys(
        phonenumbers.format_number(m.number, phonenumbers.PhoneNumberFormat.E164)
        for m in phonenumbers.PhoneNumberMatcher(body, _country(region))
        if phonenumbers.is_valid_number(m.number)))[:3]
    r.links = list(dict.fromkeys(u.rstrip(".,;)") for u in _URL.findall(body)
                                 if "@" not in u))[:10]
    lines = [ln.strip() for ln in body.splitlines() if ln.strip()][:6]
    for i, line in enumerate(lines):
        if _looks_like_name(line):
            r.name, r.name_sure = line.title() if line.isupper() else line, i == 0
            break
    return r


def _country(region: str) -> str | None:
    return region.upper() if len(region) == 2 else None


def redact(body: str, r: Rules, region: str) -> str:
    """The text the LLM may see: no name, email, phone or link."""
    out = _EMAIL.sub("[email]", body)
    out = _URL.sub("[link]", out)
    for m in reversed(list(phonenumbers.PhoneNumberMatcher(out, _country(region)))):
        out = out[: m.start] + "[phone]" + out[m.end:]
    if r.name:
        for part in {r.name, *r.name.split()}:
            if len(part) > 2:
                out = re.sub(rf"\b{re.escape(part)}\b", "[name]", out, flags=re.I)
    return out


def language(body: str) -> str | None:
    try:
        lang = detect(body[:3000])
    except LangDetectException:
        return None
    return lang if lang in LANGUAGES else None


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", s)).strip().casefold()


def grounded(value: str | None, body: str) -> bool:
    """The LLM's answer appears in the resume text (SOURCING_AI_SPEC §7.4): no invented facts."""
    return bool(value) and _norm(value or "") in _norm(body)

