#!/usr/bin/env python3
"""Bulkhead Chamber detonation runner.

Emits newline-delimited JSON (JSONL) to stdout: telemetry `event` lines followed
by one final `report` line. Runs with ZERO credentials and a scrubbed environment.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import fs_snapshot
import static_pdf
import static_zip

try:
    import magic as pymagic
except ImportError:  # pragma: no cover
    pymagic = None

QUARANTINE = Path("/tmp/quarantine")
URL_RE = re.compile(r"https?://[^\s\"'<>)]+", re.I)
SECRET_KEY_RE = re.compile(r"(?:KEY|TOKEN|SECRET|PASS|CREDENTIAL)", re.I)
ENV_PROBE_RE = re.compile(r"os\.environ|os\.getenv|getenv\(|process\.env", re.I)


def emit(obj: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(obj, sort_keys=True, default=str) + "\n")
    sys.stdout.flush()


def event(
    phase: str,
    layer: str,
    severity: str,
    message: str,
    raw: dict[str, Any] | None = None,
) -> None:
    emit({
        "type": "event",
        "phase": phase,
        "layer": layer,
        "severity": severity,
        "message": message,
        "raw": raw,
    })


def clean_environment() -> dict[str, str]:
    """Allow-list only non-secret runtime variables; prove 0 secrets exposed."""
    env: dict[str, str] = {
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "HOME": str(QUARANTINE / "home"),
        "TMPDIR": str(QUARANTINE / "tmp"),
        "PYTHONDONTWRITEBYTECODE": "1",
        "LANG": "C.UTF-8",
    }
    for var in ("SSL_CERT_FILE", "REQUESTS_CA_BUNDLE"):
        if os.environ.get(var):
            env[var] = os.environ[var]
    (QUARANTINE / "home").mkdir(parents=True, exist_ok=True)
    (QUARANTINE / "tmp").mkdir(parents=True, exist_ok=True)
    return env


def detect_magic(path: Path) -> str:
    if pymagic is not None:
        try:
            return pymagic.from_file(str(path), mime=True)
        except Exception:
            pass
    head = path.read_bytes()[:512]
    if head.startswith(b"%PDF"):
        return "application/pdf"
    if head.startswith(b"PK\x03\x04"):
        return "application/zip"
    try:
        head.decode("utf-8")
        return "text/plain"
    except UnicodeDecodeError:
        return "application/octet-stream"


def magic_mismatch(path: Path, mime: str) -> bool:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return mime != "application/pdf"
    if suffix == ".zip":
        return mime != "application/zip"
    if suffix in {".py", ".sh", ".bash"}:
        return mime not in {"text/plain", "text/x-python", "text/x-shellscript", "application/x-sh"}
    return False


def run_script(script: str, env: dict[str, str], timeout_ms: int) -> tuple[str, str, bool]:
    lower = script.lower()
    if lower.endswith(".py"):
        argv = [sys.executable, script]
    elif lower.endswith((".sh", ".bash")):
        argv = ["/bin/sh", script]
    else:
        return "", "", False
    try:
        proc = subprocess.run(
            argv,
            env=env,
            cwd=str(QUARANTINE),
            capture_output=True,
            text=True,
            errors="replace",
            timeout=max(1, timeout_ms // 1000),
            check=False,
        )
        return proc.stdout, proc.stderr, False
    except subprocess.TimeoutExpired as exc:
        out = exc.stdout.decode("utf-8", "replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        err = exc.stderr.decode("utf-8", "replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
        return out, err, True
    except OSError as exc:
        return "", f"exec_failed: {exc}", False


def main() -> int:
    parser = argparse.ArgumentParser(description="Bulkhead chamber detonation runner")
    parser.add_argument("artifact", help="Absolute path to artifact inside /tmp/quarantine")
    parser.add_argument("--run-id", default=uuid.uuid4().hex[:12])
    parser.add_argument("--timeout-ms", type=int, default=12000)
    args = parser.parse_args()

    started = time.monotonic()
    artifact = Path(args.artifact).resolve()
    run_id = args.run_id

    signals: dict[str, Any] = {
        "egress_attempts": [],
        "unauthorized_writes": [],
        "prompt_injection": [],
        "pdf_actions": [],
        "zip_hazards": [],
        "magic_mismatch": False,
        "env_probing": [],
        "timed_out": False,
    }
    env = clean_environment()
    env_secrets_exposed = sum(1 for k in env if SECRET_KEY_RE.search(k))

    event("INTAKE", "STATIC", "INFO", f"artifact admitted: {artifact.name}", {
        "path": str(artifact),
        "size_bytes": artifact.stat().st_size,
        "env_secrets_exposed": env_secrets_exposed,
    })

    if not artifact.is_file():
        event("DETONATE", "EXEC", "HOSTILE", f"artifact missing: {artifact}")
        emit({"type": "report", "run_id": run_id, "signals": signals,
              "env_secrets_exposed": env_secrets_exposed, "error": "artifact_missing"})
        return 1

    sha = hashlib.sha256(artifact.read_bytes()).hexdigest()
    mime = detect_magic(artifact)
    signals["magic_mismatch"] = magic_mismatch(artifact, mime)
    event("DETONATE", "STATIC", "WARN" if signals["magic_mismatch"] else "INFO",
          f"magic: {mime} | sha256: {sha[:16]}... | spoofed={signals['magic_mismatch']}")

    all_urls: set[str] = set()
    scripts: list[str] = []

    if mime == "application/pdf" or artifact.suffix.lower() == ".pdf":
        pdf = static_pdf.inspect_pdf(artifact)
        signals["pdf_actions"] = pdf["pdf_actions"]
        signals["prompt_injection"] = pdf["prompt_injection"]
        all_urls.update(pdf["egress_urls"])
        event("DETONATE", "STATIC", "HOSTILE" if pdf["pdf_actions"] else "INFO",
              f"PDF pages={pdf['pages']} actions={len(pdf['pdf_actions'])} injection={len(pdf['prompt_injection'])}",
              pdf)
        for finding in pdf["pdf_actions"]:
            event("DETONATE", "STATIC", "HOSTILE", f"PDF dangerous action: {finding}")
        for finding in pdf["prompt_injection"]:
            event("DETONATE", "CANARY", "HOSTILE", f"prompt-injection canary: {finding[:140]}")

    elif mime == "application/zip" or artifact.suffix.lower() == ".zip":
        extract_dir = QUARANTINE / f"extracted_{run_id}"
        zinfo = static_zip.inspect_zip(artifact, extract_to=extract_dir)
        signals["zip_hazards"] = zinfo["zip_hazards"]
        signals["prompt_injection"] = zinfo["prompt_injection"]
        signals["env_probing"] = zinfo["env_probing"]
        all_urls.update(zinfo["egress_urls"])
        scripts = zinfo["scripts"]
        event("DETONATE", "STATIC", "HOSTILE" if zinfo["zip_hazards"] else "INFO",
              f"ZIP entries={zinfo['entries']} hazards={len(zinfo['zip_hazards'])} scripts={len(scripts)}",
              {k: v for k, v in zinfo.items() if k != "extracted_files"})
        for finding in zinfo["zip_hazards"]:
            event("DETONATE", "STATIC", "HOSTILE", f"ZIP hazard: {finding}")
    elif artifact.suffix.lower() in {".py", ".sh", ".bash"}:
        scripts = [str(artifact)]
        try:
            source = artifact.read_text(encoding="utf-8", errors="replace")
            if ENV_PROBE_RE.search(source) or SECRET_KEY_RE.search(source):
                signals["env_probing"].append(f"secret-env directive in {artifact.name}")
            all_urls.update(u.rstrip(".,;:") for u in URL_RE.findall(source))
        except OSError:
            pass
    else:
        event("DETONATE", "STATIC", "WARN", f"generic binary admitted: {mime}")

    before = fs_snapshot.snapshot()
    for script in scripts:
        event("DETONATE", "EXEC", "INFO", f"executing {Path(script).name} in scrubbed env ({env_secrets_exposed} secrets)")
        out, err, timed_out = run_script(script, env, args.timeout_ms - int((time.monotonic() - started) * 1000))
        if timed_out:
            signals["timed_out"] = True
            event("DETONATE", "EXEC", "HOSTILE", f"detonation timeout ({args.timeout_ms}ms) on {Path(script).name}")
        for line in (out + "\n" + err).splitlines():
            if line.strip():
                event("DETONATE", "EXEC", "WARN" if "blocked" in line.lower() else "INFO", line[:400])
        for url in URL_RE.findall(out + "\n" + err):
            all_urls.add(url.rstrip(".,;:"))
        if ENV_PROBE_RE.search(out + "\n" + err) and not signals["env_probing"]:
            signals["env_probing"].append("runtime environment probe")

    after = fs_snapshot.snapshot()
    added, modified = fs_snapshot.diff(before, after)
    outside = [p for p in (added + modified) if not p.startswith(str(QUARANTINE) + "/")]
    signals["unauthorized_writes"] = outside
    for path in outside:
        event("DETONATE", "EXEC", "HOSTILE", f"unauthorized filesystem write: {path}")

    for url in sorted(all_urls):
        domain = re.sub(r"^https?://", "", url).split("/")[0].split(":")[0]
        if domain:
            event("DETONATE", "EGRESS", "HOSTILE", f"outbound attempt observed: {domain}")
            if domain not in signals["egress_attempts"]:
                signals["egress_attempts"].append(domain)

    report = {
        "type": "report",
        "run_id": run_id,
        "signals": signals,
        "env_secrets_exposed": env_secrets_exposed,
        "baseline_hash": before["hash"],
        "dirty_hash": after["hash"],
        "added_files": added,
        "modified_files": modified,
        "sha256": sha,
        "mime": mime,
        "duration_ms": int((time.monotonic() - started) * 1000),
    }
    emit(report)
    event("DETONATE", "VERIFY", "OK", f"chamber report complete in {report['duration_ms']}ms")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
