"""One-off migration: add YAML front-matter (ingestion.py's schema) to the
real corpus/ documents, which currently have none.

Not part of the pipeline — run once, review the TODOs it prints, hand-fix
the flagged documents, done.

Rule followed throughout: document_date and status are only set from what
a document EXPLICITLY states about itself in its own body text (a
"Verified closed: 2025-10-01" line, an explicit "DRAFT" marker, etc).
Where a document doesn't state its own date, this script does NOT infer
one from the filename or guess — it writes the placeholder sentinel
1970-01-01 with a TODO(Ulad) comment instead. Silently inventing dates
would feed directly into verify_gates()'s date-window gate (§4.2) and
could quietly contradict the ground-truth labels already hand-authored
against these same documents. Better to surface the gap loudly.

Similarly, several documents describe legacy/closed/superseded contexts
(MEDIA-DISPOSAL-2021, PHYSEC-POL-2022) without explicitly marking
themselves draft or stale — that reads like exactly the kind of
currency/applicability judgment call §12 reserves for hand-labelling, so
this script leaves their status as "approved" (no contrary marker in the
text) and flags the ambiguity in a comment rather than deciding it.

doc_type additions beyond IDEA.md §9's original 7: "contract" and
"record" — the real corpus has a hosting agreement and a couple of
inventory/completion-report documents that don't fit cleanly into
policy/procedure/scan_report/ticket/config/attestation/log. Added to
ingestion.VALID_DOC_TYPES.
"""

from __future__ import annotations

from pathlib import Path

SRC_DIR = Path("/tmp/real_corpus")
DST_DIR = Path("/tmp/real_corpus_frontmatter")

# (doc_type, document_date_or_None, status, title, note)
# document_date=None -> written as the 1970-01-01 sentinel + TODO comment.
DOC_META: dict[str, tuple[str, str | None, str, str, str]] = {
    "ACCESS-POL-009": (
        "policy", None, "approved", "Access Control Policy",
        "No date/version stated in body text.",
    ),
    "CHG-2025-441": (
        "ticket", "2025-10-01", "approved", "Change Log — Pentest Remediation",
        "Explicit: 'Verified closed: 2025-10-01'.",
    ),
    "DEVICE-INV-2026": (
        "record", None, "approved", "Company-Issued Device Inventory",
        "Only 'Q2 2026' stated — not a specific date, left as TODO rather than guessing a day.",
    ),
    "FIREWALL-DIAG-2024": (
        "config", None, "approved", "Corporate Office Network Diagram",
        "No date in body text (only in filename).",
    ),
    "GOV-2026-004": (
        "ticket", "2026-02-09", "approved", "Governance Tracker Ticket — InfoSec Policy Annual Review",
        "Explicit: 'Closed: 2026-02-09'.",
    ),
    "HOSTING-AGREEMENT-2025": (
        "contract", None, "approved", "Cloud Hosting Provider Service Agreement (Excerpt)",
        "No date in body text (only in filename).",
    ),
    "INCIDENT-PLAN-005": (
        "procedure", None, "approved", "Incident Response Plan",
        "No date stated in body text.",
    ),
    "IT-GENERAL-POL-002": (
        "policy", None, "approved", "General IT Acceptable Use Policy",
        "No date stated in body text.",
    ),
    "LOG-RETENTION-2026": (
        "policy", None, "approved", "Log Retention Standard",
        "No date in body text (only in filename).",
    ),
    "MALWARE-POL-OLD": (
        "policy", None, "draft", "Anti-Malware Standard (Draft, Unapproved)",
        "Explicit: 'Status: DRAFT — never approved, never published.'",
    ),
    "MEDIA-DISPOSAL-2021": (
        "procedure", None, "approved", "Media Disposal Procedure",
        "No explicit date. Describes a 'now-closed' legacy server room — currency is "
        "questionable but not self-declared stale/draft; left for hand-review rather "
        "than assigning status unilaterally.",
    ),
    "PENTEST-2025-018": (
        "scan_report", "2025-09-05", "approved", "Annual Penetration Test Summary — Storefront",
        "Explicit test window '2025-08-25 to 2025-09-05' — used the end date.",
    ),
    "PHYSEC-POL-2022": (
        "policy", None, "approved", "Physical Security Policy — Legacy Office",
        "No document date stated (office 'closed in 2023' is about the office, not the "
        "doc's own date). Same note as MEDIA-DISPOSAL-2021: currency is questionable, "
        "not self-declared — left for hand-review.",
    ),
    "PW-POL-2025": (
        "policy", None, "approved", "Password and Authentication Policy",
        "No date in body text (only in filename).",
    ),
    "REDIRECT-VERIFY-2026": (
        "ticket", None, "approved", "Payment Page Redirect Verification — Ticket",
        "'Status: Closed, Verified' but no specific close date stated.",
    ),
    "SCAN-2025-Q3-011": (
        "scan_report", "2025-08-20", "stale", "External Vulnerability Scan Report (ASV) — Q3 2025",
        "Explicit: 'Scan date: 2025-08-20'. Status=stale is explicit in the doc's own "
        "text: 'this report is more than 12 months old and does not satisfy a "
        "current-evidence check.' This is the deliberately-stale document per IDEA.md §2.",
    ),
    "SEC-POL-001": (
        "policy", "2026-02-10", "approved", "Information Security Policy v3.2",
        "Explicit: 'Effective 2026-02-10'.",
    ),
    "TPSP-MGMT-007": (
        "policy", None, "approved", "Third-Party Service Provider Management Policy",
        "No date stated in body text.",
    ),
    "TRAIN-2026-002": (
        "record", None, "approved", "Security Awareness Training Completion Records — H1 2026",
        "Only 'Period: H1 2026' stated — not a specific date, left as TODO.",
    ),
    "VEND-AOC-014": (
        "attestation", "2025-11-01", "approved", "Payment Gateway Attestation of Compliance (Third-Party)",
        "Explicit AOC period '2025-11-01 to 2026-11-01' — used the start (issuance) date. "
        "Expiry (2026-11-01) is not captured in the current schema; add an "
        "`expiry_date` front-matter field later if the date-window gate needs it "
        "for attestations specifically.",
    ),
}

TODO_SENTINEL = "1970-01-01"


def build_frontmatter(doc_id: str) -> str:
    doc_type, doc_date, status, title, note = DOC_META[doc_id]
    date_line = doc_date or TODO_SENTINEL
    todo_comment = "" if doc_date else "  # TODO(Ulad): no explicit date in body text, see note below"
    lines = [
        "---",
        f"doc_id: {doc_id}",
        "business_unit: ecommerce",
        f"doc_type: {doc_type}",
        f"document_date: {date_line}{todo_comment}",
        f"status: {status}",
        f"title: {title}",
        "---",
        "",
    ]
    return "\n".join(lines)


def migrate() -> None:
    DST_DIR.mkdir(parents=True, exist_ok=True)
    report_lines = ["# Corpus migration report\n"]
    for src_path in sorted(SRC_DIR.glob("*.md")):
        doc_id = src_path.stem
        if doc_id not in DOC_META:
            raise KeyError(f"No metadata mapping for {doc_id} — add it to DOC_META")

        raw = src_path.read_text()
        # Original files have a duplicate leading H1 (doc-management export
        # artifact) followed by the real content — drop the first line only.
        body_lines = raw.split("\n")
        if body_lines and body_lines[0].startswith("# "):
            body = "\n".join(body_lines[1:]).lstrip("\n")
        else:
            body = raw

        fm = build_frontmatter(doc_id)
        (DST_DIR / src_path.name).write_text(fm + body)

        _, doc_date, status, _, note = DOC_META[doc_id]
        flag = "⚠ TODO date" if doc_date is None else "OK"
        report_lines.append(f"- **{doc_id}** [{flag}] status={status} — {note}")

    report_path = DST_DIR.parent / f"{DST_DIR.name}_MIGRATION_REPORT.md"
    report_path.write_text("\n".join(report_lines) + "\n")
    print(f"Migrated {len(DOC_META)} documents to {DST_DIR}")
    print(f"Report: {report_path}")


if __name__ == "__main__":
    migrate()
