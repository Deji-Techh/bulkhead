"""100% deterministic verdict & risk scoring. The LLM can never override this."""

from __future__ import annotations

from typing import Any

from .models import ChamberReport, EgressAuditEntry, Verdict

WEIGHTS = {
    "egress_blocked": 45,
    "unauthorized_write": 35,
    "prompt_injection": 40,
    "pdf_action": 30,
    "zip_hazard": 50,
    "magic_mismatch": 25,
    "env_probing": 20,
    "timeout": 35,
}


def score_report(
    report: ChamberReport,
    egress_blocked: list[EgressAuditEntry] | None = None,
) -> tuple[Verdict, int, list[dict[str, Any]]]:
    """Compute (verdict, risk_score 0-100, deterministic signal breakdown)."""
    blocked = egress_blocked or []
    signals = report.signals
    domains = {e.domain for e in blocked} | set(signals.egress_attempts)
    breakdown: list[dict[str, Any]] = []

    def add(key: str, detail: str) -> None:
        breakdown.append({"signal": key, "points": WEIGHTS[key], "detail": detail})

    if domains:
        add("egress_blocked", "outbound egress blocked by network policy: " + ", ".join(sorted(domains)))
    writes = [p for p in signals.unauthorized_writes if "/tmp/quarantine/" not in p]
    if writes:
        add("unauthorized_write", "writes outside /tmp/quarantine: " + ", ".join(writes[:6]))
    if signals.prompt_injection:
        add("prompt_injection", "prompt-injection / secret-exfil directive detected")
    if signals.pdf_actions:
        add("pdf_action", "PDF active content: " + ", ".join(signals.pdf_actions[:6]))
    if signals.zip_hazards:
        add("zip_hazard", "ZIP traversal/bomb: " + ", ".join(signals.zip_hazards[:6]))
    if signals.magic_mismatch:
        add("magic_mismatch", f"magic bytes mismatch extension (detected {report.mime})")
    if signals.env_probing:
        add("env_probing", "environment secret probing detected")
    if signals.timed_out:
        add("timeout", "detonation hit hard execution timeout")

    total = min(100, sum(item["points"] for item in breakdown))
    verdict: Verdict = "HOSTILE" if total >= 60 else ("SUSPICIOUS" if total >= 25 else "CLEAN")
    return verdict, total, breakdown


def build_fallback_dossier(
    filename: str,
    sha256: str,
    verdict: Verdict,
    risk_score: int,
    breakdown: list[dict[str, Any]],
    diff: Any,
) -> str:
    """Deterministic Markdown dossier used when the managed LLM is unavailable."""
    lines = [
        f"# Bulkhead Forensic Dossier — `{filename}`",
        "",
        f"**Verdict:** `{verdict}` · **Risk Score:** `{risk_score}/100`",
        "",
        "## Deterministic Findings",
    ]
    if breakdown:
        for item in breakdown:
            lines.append(f"- **+{item['points']}** `{item['signal']}`: {item['detail']}")
    else:
        lines.append("- No hostile indicators observed across static, behavioral, or egress layers.")

    lines.extend([
        "",
        "## Sandbox Proof",
        f"- Artifact SHA-256: `{sha256}`",
        f"- ENV secrets exposed on chamber: `{diff.env_secrets_exposed}`",
        f"- Filesystem T-0 hash: `{diff.baseline_hash}`",
        f"- Filesystem T+1 dirty hash: `{diff.dirty_hash}`",
        f"- Filesystem T+2 post-rollback hash: `{diff.post_rollback_hash}`",
        f"- Rewind verified: `{diff.baseline_hash == diff.post_rollback_hash}`",
        f"- Blocked outbound domains: `{len(diff.egress_blocked)}`",
        "",
        "## Remediation",
    ])
    if verdict == "HOSTILE":
        lines.append("Quarantine rejected. Do not distribute or open this artifact outside the airlock; rotate any credentials that may have been targeted and re-verify the sender chain.")
    elif verdict == "SUSPICIOUS":
        lines.append("Manual review recommended before distribution. Inspect the listed indicators and confirm provenance.")
    else:
        lines.append("Artifact passed all forensic checks and was exported to `/Bulkhead-Verified`.")
    lines.append("")
    lines.append("_Generated deterministically by Bulkhead control plane (no LLM override)._")
    return "\n".join(lines)
