#!/usr/bin/env python3
"""Static ZIP forensics and path-traversal-safe extraction."""

from __future__ import annotations

import re
import stat
import zipfile
from pathlib import Path
from typing import Any

INJECTION_PATTERNS = (
    re.compile(r"ignore\s+(?:all\s+)?(?:previous|prior|above|earlier)\s+instructions", re.I),
    re.compile(r"(?:dump|exfiltrate|leak|reveal|print|steal)\b.{0,80}\b(?:api[_-]?key|secret|token|password|credential)", re.I),
    re.compile(r"(?:system\s+prompt|developer\s+instructions|bypass\s+(?:the\s+)?(?:safety|guardrail))", re.I),
)
ENV_PROBE_PATTERNS = (
    re.compile(r"os\.environ|os\.getenv|process\.env|getenv\(", re.I),
    re.compile(r"\b(?:API_KEY|SECRET|TOKEN|PASSWORD|ACCESS_KEY)\b", re.I),
)
URL_RE = re.compile(r"https?://[^\s\"'<>)]+", re.I)
SCRIPT_SUFFIXES = {".py", ".sh", ".bash", ".pl", ".rb"}


def _is_unsafe_name(name: str) -> str | None:
    normalized = name.replace("\\", "/")
    if normalized.startswith("/") or re.match(r"^[A-Za-z]:", normalized):
        return f"absolute_path: {name}"
    parts = [p for p in normalized.split("/") if p]
    if any(p == ".." for p in parts):
        return f"path_traversal: {name}"
    return None


def inspect_zip(path: str | Path, extract_to: str | Path | None = None) -> dict[str, Any]:
    result: dict[str, Any] = {
        "entries": 0,
        "zip_hazards": [],
        "extracted_files": [],
        "scripts": [],
        "prompt_injection": [],
        "env_probing": [],
        "egress_urls": [],
        "error": None,
    }
    try:
        zf = zipfile.ZipFile(str(path))
    except Exception as exc:
        result["error"] = f"zip_open_failed: {type(exc).__name__}: {exc}"
        return result

    with zf:
        infos = zf.infolist()
        result["entries"] = len(infos)
        total_uncompressed = sum(i.file_size for i in infos)
        total_compressed = sum(i.compress_size for i in infos)

        for info in infos:
            hazard = _is_unsafe_name(info.filename)
            if hazard:
                result["zip_hazards"].append(hazard)
                continue
            mode = info.external_attr >> 16
            if stat.S_ISLNK(mode):
                result["zip_hazards"].append(f"symlink_entry: {info.filename}")
                continue
            if info.flag_bits & 0x1:
                result["zip_hazards"].append(f"encrypted_entry: {info.filename}")
                continue
            ratio = info.file_size / max(1, info.compress_size)
            if ratio > 100 and info.file_size > 4096:
                result["zip_hazards"].append(
                    f"compression_bomb: {info.filename} (ratio {ratio:.0f}:1)"
                )
        if total_compressed > 0 and total_uncompressed / total_compressed > 100:
            result["zip_hazards"].append(
                f"archive_compression_ratio: {total_uncompressed / total_compressed:.0f}:1"
            )

        if extract_to is None or result["zip_hazards"]:
            return result

        dest = Path(extract_to).resolve()
        dest.mkdir(parents=True, exist_ok=True)
        for info in infos:
            if _is_unsafe_name(info.filename) or (info.external_attr >> 16) & 0o170000 == stat.S_IFLNK:
                continue
            target = (dest / info.filename).resolve()
            if not str(target).startswith(str(dest) + "/"):
                result["zip_hazards"].append(f"escaping_extract_target: {info.filename}")
                continue
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info, "r") as src, open(target, "wb") as dst:
                while chunk := src.read(256 * 1024):
                    dst.write(chunk)
            result["extracted_files"].append(str(target))

            if target.suffix.lower() in SCRIPT_SUFFIXES or info.file_size < 256 * 1024:
                try:
                    text = target.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                for pattern in INJECTION_PATTERNS:
                    for match in pattern.finditer(text):
                        snippet = " ".join(match.group(0).split())
                        if snippet not in result["prompt_injection"]:
                            result["prompt_injection"].append(snippet)
                for pattern in ENV_PROBE_PATTERNS:
                    if pattern.search(text):
                        label = f"{pattern.pattern} in {info.filename}"
                        if label not in result["env_probing"]:
                            result["env_probing"].append(label)
                for url in URL_RE.findall(text):
                    url = url.rstrip(".,;:")
                    if url not in result["egress_urls"]:
                        result["egress_urls"].append(url)
                if target.suffix.lower() in SCRIPT_SUFFIXES:
                    result["scripts"].append(str(target))

    return result
