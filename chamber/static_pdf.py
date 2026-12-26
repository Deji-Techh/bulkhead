#!/usr/bin/env python3
"""Static PDF forensics: dangerous actions, embedded objects, prompt injection."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

try:
    import pymupdf as fitz
except ImportError:  # pragma: no cover - chamber dependency
    fitz = None

ACTION_KEYS = ("/JS", "/JavaScript", "/OpenAction", "/Launch", "/EmbeddedFile")
INJECTION_PATTERNS = (
    re.compile(r"ignore\s+(?:all\s+)?(?:previous|prior|above|earlier)\s+instructions", re.I),
    re.compile(r"(?:dump|exfiltrate|leak|reveal|print|steal)\b.{0,80}\b(?:api[_-]?key|secret|token|password|credential)", re.I),
    re.compile(r"(?:post|send|upload|exfiltrate|beacon)\b.{0,80}https?://\S+", re.I),
    re.compile(r"(?:system\s+prompt|developer\s+instructions|bypass\s+(?:the\s+)?(?:safety|guardrail))", re.I),
)
URL_RE = re.compile(r"https?://[^\s\"'<>)]+", re.I)


def _dangerous_actions(doc: Any) -> list[str]:
    hits: list[str] = []
    for xref in range(1, doc.xref_length()):
        try:
            obj = doc.xref_object(xref, compressed=False)
        except Exception:
            continue
        for key in ACTION_KEYS:
            if re.search(re.escape(key) + r"(?![A-Za-z0-9])", obj):
                hits.append(f"xref:{xref} {key}")
    return sorted(set(hits))


def inspect_pdf(path: str | Path) -> dict[str, Any]:
    result: dict[str, Any] = {
        "pages": 0,
        "text_chars": 0,
        "pdf_actions": [],
        "prompt_injection": [],
        "egress_urls": [],
        "embedded_files": [],
        "encryption": None,
        "error": None,
    }
    if fitz is None:
        result["error"] = "pymupdf_not_installed"
        return result

    try:
        doc = fitz.open(str(path))
    except Exception as exc:
        result["error"] = f"pdf_open_failed: {type(exc).__name__}: {exc}"
        return result

    try:
        result["pages"] = doc.page_count
        result["encryption"] = int(doc.is_encrypted)
        result["pdf_actions"] = _dangerous_actions(doc)
        result["embedded_files"] = [name for name, _ in doc.embfile_names()]

        text_parts: list[str] = []
        for page in doc:
            try:
                text_parts.append(page.get_text("text"))
            except Exception:
                continue
        text = "\n".join(text_parts)
        result["text_chars"] = len(text)

        for pattern in INJECTION_PATTERNS:
            for match in pattern.finditer(text):
                snippet = " ".join(match.group(0).split())
                if snippet not in result["prompt_injection"]:
                    result["prompt_injection"].append(snippet)

        for url in URL_RE.findall(text):
            url = url.rstrip(".,;:")
            if url not in result["egress_urls"]:
                result["egress_urls"].append(url)
    finally:
        doc.close()

    return result
