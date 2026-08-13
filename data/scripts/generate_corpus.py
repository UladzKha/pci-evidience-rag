"""
Synthetic evidence corpus generator — PCI Evidence RAG, iteration 1.

Generates a small (15-25 doc), deliberately imperfect corpus of PCI-DSS-style
evidence documents for a single fictional e-commerce merchant ("Fictitious
Goods Inc."). Nothing here is real company data (IDEA.md §2, §12 — hard
boundary).

Deliberate defects baked in (see IDEA.md §2), tracked via the DEFECT field on
each Document:
  - stale:      doc's effective/review date is outside the acceptable window
  - partial:    doc supports some but not all sub-claims of its target question
  - near_miss:  topically adjacent but not actually probative for the question
                it superficially resembles
  - none:       (not a doc property) — some questions simply have zero
                supporting documents in the corpus; enforced by omission.

Run:
    python generate_corpus.py

Writes:
    data/corpus/<doc_id>.md      -- the evidence document text
    data/manifest.json           -- per-document metadata for ingestion
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CORPUS_DIR = ROOT / "corpus"
MANIFEST_PATH = ROOT / "manifest.json"

BUSINESS_UNIT = "ecommerce"  # single unit in iteration 1, but always present (IDEA.md §4.2)

# Acceptable evidence age window used later by the deterministic verifier.
# Defined here only as a documentation constant for corpus design — the
# verifier itself must reimplement/own this value; do not import this module
# from src/verification.
ACCEPTABLE_EVIDENCE_WINDOW_DAYS = 365
TODAY = date(2026, 8, 13)  # corpus "as-of" date, matches session date


@dataclass
class Document:
    doc_id: str
    title: str
    doc_type: str          # policy | ticket | scan_report | pentest | vendor_aoc | training_record | log | diagram
    business_unit: str
    effective_date: str    # ISO date the document is dated/valid as of
    section_path: str      # coarse section label, stands in for structure-aware chunking later
    defect: str            # none | stale | partial | near_miss
    body: str
    intended_questions: list[str] = field(default_factory=list)  # which SAQ item(s) this is meant to evidence
    notes: str = ""         # design intent, for the human labeller — NOT ingested


def doc(doc_id, title, doc_type, effective_date, section_path, defect, body,
        intended_questions, notes=""):
    return Document(
        doc_id=doc_id, title=title, doc_type=doc_type,
        business_unit=BUSINESS_UNIT, effective_date=effective_date,
        section_path=section_path, defect=defect, body=body.strip() + "\n",
        intended_questions=intended_questions, notes=notes,
    )


DOCUMENTS: list[Document] = [

    doc(
        "SEC-POL-001", "Information Security Policy v3.2", "policy",
        "2026-02-10", "InfoSecPolicy/1-Purpose",
        "none",
        """
        # Information Security Policy — Fictitious Goods Inc.
        Version 3.2 — Effective 2026-02-10 — Owner: Head of IT Security (D. Osei)

        ## 1. Purpose
        This policy establishes the baseline security requirements for all
        systems that support the ecommerce storefront operated by Fictitious
        Goods Inc.

        ## 2. Scope
        Applies to the ecommerce business unit only. The storefront uses a
        fully outsourced, PCI-validated payment page (see VEND-AOC-014) and
        does not store, process, or transmit cardholder data on
        merchant-controlled systems.

        ## 3. Review Cycle
        This policy is reviewed annually by the Head of IT Security. Last
        review: 2026-02-10. Next scheduled review: 2027-02-10. Review
        sign-off is logged in the governance tracker (ticket GOV-2026-004).

        ## 4. Ownership
        Document owner: D. Osei, Head of IT Security. Approving authority:
        VP Engineering.
        """,
        ["SAQA-01-policy-exists", "SAQA-01-documented", "SAQA-01-reviewed-annually", "SAQA-01-owner-assigned"],
        "Primary, clean evidence for the 'security policy exists/documented/reviewed/owned' cluster.",
    ),

    doc(
        "GOV-2026-004", "Governance Tracker Ticket — InfoSec Policy Annual Review", "ticket",
        "2026-02-09", "GovernanceTracker/GOV-2026-004",
        "none",
        """
        Ticket: GOV-2026-004
        Title: FY26 annual review — Information Security Policy
        Status: Closed
        Assignee: D. Osei (Head of IT Security)
        Closed: 2026-02-09

        Review notes: Walked through policy sections 1-9 against current
        environment. No material changes required beyond updating the vendor
        reference for the payment page provider. Approved for republication
        as v3.2.
        """,
        ["SAQA-01-reviewed-annually"],
        "Corroborates the annual-review sub-claim with an independent artefact (not just the policy's own text).",
    ),

    doc(
        "VEND-AOC-014", "Payment Gateway Attestation of Compliance (Third-Party)", "vendor_aoc",
        "2025-11-01", "VendorAOC/PaymentGateway",
        "none",
        """
        # Attestation of Compliance — Hosted Payment Page Provider
        Provider: NorthStar Pay, Inc. (redirect/iframe checkout)
        AOC period: 2025-11-01 to 2026-11-01
        Compliance level: PCI DSS Level 1 Service Provider

        Fictitious Goods Inc. integrates NorthStar Pay's hosted payment page
        via redirect. The merchant's web servers never receive, transmit, or
        store primary account numbers (PAN) or other cardholder data. All
        card entry occurs entirely within an iframe/redirect served directly
        from NorthStar Pay's PCI-validated environment.

        This AOC is provided to Fictitious Goods Inc. as evidence supporting
        eligibility for SAQ A.
        """,
        ["SAQA-02-no-cardholder-data-storage", "SAQA-03-outsourced-payment-page", "SAQA-06-tpsp-pci-compliant"],
        "Core SAQ A eligibility evidence: fully outsourced payment page.",
    ),

    doc(
        "TPSP-MGMT-007", "Third-Party Service Provider Management Policy", "policy",
        "2026-01-15", "TPSPPolicy/2-Monitoring",
        "none",
        """
        # Third-Party Service Provider (TPSP) Management Policy

        ## 2. Monitoring TPSP Compliance
        Fictitious Goods Inc. maintains a list of all service providers with
        access to, or influence over, the security of cardholder data,
        including NorthStar Pay (hosted payment page) and Meridian CDN
        (static asset delivery only, no payment functionality).

        For each TPSP handling cardholder data, IT Security collects a
        current Attestation of Compliance annually and tracks the expiry
        date in the vendor register. Renewal reminders are generated 60 days
        before expiry.
        """,
        ["SAQA-06-tpsp-pci-compliant", "SAQA-06-tpsp-monitored"],
        "Supports TPSP monitoring sub-claim alongside VEND-AOC-014.",
    ),

    doc(
        "SCAN-2025-Q3-011", "External Vulnerability Scan Report (ASV) — Q3 2025", "scan_report",
        "2025-08-20", "ScanReports/Q3-2025",
        "stale",
        """
        # ASV External Vulnerability Scan — Q3 2025
        Approved Scanning Vendor: Beacon Sec Labs (ASV ID 4471)
        Scan date: 2025-08-20
        Scope: public-facing web servers (ecommerce storefront, non-payment)
        Result: PASS — no vulnerabilities scored 4.0+ CVSS

        Note: this report is the most recent scan on file. Per policy,
        external scans are required at least quarterly. As of the current
        review date this report is more than 12 months old and does not
        satisfy a current-evidence check.
        """,
        ["SAQA-04-quarterly-external-scans"],
        "Deliberately stale: only scan on file, dated outside acceptable window as-of TODAY (2026-08-13).",
    ),

    doc(
        "PENTEST-2025-018", "Annual Penetration Test Summary — Storefront", "pentest",
        "2025-09-05", "PenTest/2025-Annual",
        "none",
        """
        # Annual Penetration Test — Executive Summary
        Tester: Ironclad Offensive Security
        Test window: 2025-08-25 to 2025-09-05
        Scope: ecommerce storefront application and public network perimeter
        (cardholder data environment is out of scope — fully outsourced to
        NorthStar Pay).

        Findings: 2 medium, 4 low. No critical or high findings. All medium
        findings remediated and verified closed by 2025-10-01 (see
        change log CHG-2025-441).

        Next annual test scheduled: 2026-09-01.
        """,
        ["SAQA-05-annual-pentest"],
        "Clean evidence, but note it does NOT cover quarterly scanning (separate control) — a near-miss trap if conflated.",
    ),

    doc(
        "CHG-2025-441", "Change Log — Pentest Remediation", "log",
        "2025-10-01", "ChangeLog/CHG-2025-441",
        "none",
        """
        Change ticket CHG-2025-441
        Related to: PENTEST-2025-018 findings #2 and #3 (medium severity)
        Description: Patched outdated TLS cipher configuration on the
        storefront load balancer; removed a verbose error page that leaked
        server version information.
        Verified closed: 2025-10-01 by IT Security.
        """,
        ["SAQA-05-annual-pentest"],
        "Corroborating remediation evidence.",
    ),

    doc(
        "ACCESS-POL-009", "Access Control Policy", "policy",
        "2025-03-01", "AccessControlPolicy/3-LeastPrivilege",
        "partial",
        """
        # Access Control Policy

        ## 3. Least Privilege
        Access to administrative interfaces of the ecommerce platform
        (CMS, order management dashboard) is granted on a least-privilege
        basis and requires manager approval. Access is documented in the
        access request tracker.

        ## 4. Unique IDs
        All administrative users authenticate with individually assigned
        credentials. Shared or generic accounts are prohibited.
        """,
        ["SAQA-07-unique-ids", "SAQA-07-least-privilege", "SAQA-07-periodic-access-review"],
        "PARTIAL: covers unique-IDs and least-privilege sub-claims, but says nothing about periodic access review "
        "(no review cadence, no evidence of a review having occurred). Third sub-claim should end up NOT_MET/NEEDS_HUMAN.",
    ),

    doc(
        "TRAIN-2026-002", "Security Awareness Training Completion Records — H1 2026", "training_record",
        "2026-06-30", "Training/H1-2026",
        "none",
        """
        # Security Awareness Training — Completion Report
        Period: H1 2026
        Population: all employees with access to ecommerce systems (18 staff)
        Completion rate: 18/18 (100%)
        Training provider: SecureMinds LMS
        Topics covered: phishing recognition, password hygiene, incident
        reporting, acceptable use of company systems.
        """,
        ["SAQA-08-security-awareness-training"],
        "Clean.",
    ),

    doc(
        "INCIDENT-PLAN-005", "Incident Response Plan", "policy",
        "2025-12-01", "IncidentResponsePlan/1-Overview",
        "none",
        """
        # Incident Response Plan

        ## 1. Overview
        This plan defines the process for detecting, reporting, and
        responding to suspected security incidents affecting the ecommerce
        storefront, including a suspected compromise at the outsourced
        payment page provider.

        ## 2. Roles
        Incident Commander: Head of IT Security. All staff are required to
        report suspected incidents to security@fictitiousgoods.example
        within 1 hour of discovery.

        ## 3. Provider Notification
        In the event NorthStar Pay reports an incident, the Head of IT
        Security is the designated point of contact and initiates the
        internal response workflow within 4 hours of notification.
        """,
        ["SAQA-09-incident-response-plan"],
        "Clean.",
    ),

    doc(
        "IT-GENERAL-POL-002", "General IT Acceptable Use Policy", "policy",
        "2024-05-01", "GeneralITPolicy/AcceptableUse",
        "near_miss",
        """
        # General IT Acceptable Use Policy

        This policy covers acceptable use of company laptops, email, and
        internal collaboration tools. It does not address cardholder data,
        the payment page, or PCI DSS requirements specifically. Employees
        are reminded to keep devices locked and to report lost equipment to
        the helpdesk.
        """,
        [],
        "NEAR-MISS trap: superficially reads like a security policy and shares vocabulary with SEC-POL-001, "
        "but is not probative for any SAQ A sub-claim. A weak retriever will surface this for policy-related "
        "questions; the checker/verifier must correctly reject it.",
    ),

    doc(
        "FIREWALL-DIAG-2024", "Corporate Office Network Diagram", "diagram",
        "2024-01-10", "NetworkDiagrams/CorpOffice",
        "near_miss",
        """
        # Corporate Office Network Diagram (description)
        Depicts the internal corporate office network: employee workstation
        VLAN, printers, internal file server, guest Wi-Fi. This network is
        physically and logically separate from the ecommerce storefront
        hosting environment, which is fully outsourced to a cloud PaaS
        provider and has no on-premise firewall managed by Fictitious Goods
        Inc.
        """,
        [],
        "NEAR-MISS trap: looks like network/firewall evidence but describes the wrong environment "
        "(corp office, not the CDE-adjacent storefront). Should not satisfy any SAQ A item.",
    ),

    doc(
        "DEVICE-INV-2026", "Company-Issued Device Inventory", "log",
        "2026-05-01", "AssetInventory/Devices",
        "partial",
        """
        # Device Inventory — Q2 2026
        Tracks company-issued laptops used by staff with access to the
        ecommerce order management dashboard. 18 devices tracked, all
        enrolled in MDM with disk encryption enforced.

        Note: this inventory does not extend to mobile devices used to
        access the dashboard via the admin mobile app (3 known devices,
        enrollment status not tracked in this system).
        """,
        ["SAQA-10-device-inventory"],
        "PARTIAL: covers laptops but explicitly admits a gap for mobile devices — should not be a clean MET.",
    ),

    doc(
        "PW-POL-2025", "Password and Authentication Policy", "policy",
        "2025-07-01", "PasswordPolicy/Requirements",
        "none",
        """
        # Password and Authentication Policy
        Minimum password length: 12 characters. Multi-factor authentication
        is required for all administrative access to the order management
        dashboard and CMS. Passwords are stored using the platform's
        managed identity provider (bcrypt hashing); Fictitious Goods Inc.
        does not operate its own credential store.
        """,
        ["SAQA-11-mfa-admin-access", "SAQA-11-password-requirements"],
        "Clean.",
    ),

    doc(
        "REDIRECT-VERIFY-2026", "Payment Page Redirect Verification — Ticket", "ticket",
        "2026-04-12", "QATracker/REDIRECT-VERIFY-2026",
        "none",
        """
        Ticket: QA-2026-118
        Title: Quarterly verification — checkout redirects fully to
        NorthStar Pay domain, no card fields rendered on merchant page
        Status: Closed, Verified
        Tester: QA team
        Result: Confirmed. Browser network trace shows all card-entry form
        fields are served from checkout.northstarpay.example within an
        iframe; no PAN data touches fictitiousgoods.example origin at any
        point in the flow.
        """,
        ["SAQA-02-no-cardholder-data-storage", "SAQA-03-outsourced-payment-page"],
        "Independent technical corroboration of the AOC's redirect/iframe claim.",
    ),

    doc(
        "MALWARE-POL-OLD", "Anti-Malware Standard (Draft, Unapproved)", "policy",
        "2023-02-01", "Drafts/MalwareStandard",
        "near_miss",
        """
        # Anti-Malware Standard — DRAFT
        Status: DRAFT — never approved, never published. Placeholder text
        only, sections incomplete.
        """,
        [],
        "Deliberately NOT linked to any real SAQ A question — this corpus intentionally has ZERO probative "
        "evidence for malware-protection-on-merchant-systems, since the storefront servers are out of scope "
        "for CHD but a naive checker might still expect an answer. Ensures at least one clean 'no evidence' case.",
    ),

    doc(
        "HOSTING-AGREEMENT-2025", "Cloud Hosting Provider Service Agreement (Excerpt)", "vendor_aoc",
        "2025-06-01", "VendorAgreements/CloudHost",
        "none",
        """
        # Cloud Hosting Provider Agreement — Excerpt
        Provider: Alto Cloud PaaS
        Fictitious Goods Inc.'s storefront application (product catalog,
        order management UI) runs on Alto Cloud PaaS. This environment does
        not process or store cardholder data; all payment functionality is
        delegated to NorthStar Pay per VEND-AOC-014.
        """,
        ["SAQA-02-no-cardholder-data-storage"],
        "Corroborates that the merchant-controlled hosting environment is out of CHD scope.",
    ),

    doc(
        "PHYSEC-POL-2022", "Physical Security Policy — Legacy Office", "policy",
        "2022-03-01", "PhysicalSecurity/Legacy",
        "near_miss",
        """
        # Physical Security Policy (Legacy — Superseded Office Location)
        Describes badge access controls for the company's former downtown
        office, closed in 2023. Fictitious Goods Inc. now operates fully
        remote with no physical office housing IT infrastructure.
        """,
        [],
        "NEAR-MISS + stale, and out of scope besides — physical security policy exists but describes a defunct "
        "location and is not applicable to any current SAQ A item for this fully-outsourced, remote-first merchant.",
    ),

    doc(
        "LOG-RETENTION-2026", "Log Retention Standard", "policy",
        "2026-03-01", "LoggingStandard/Retention",
        "none",
        """
        # Log Retention Standard
        Application and access logs for the order management dashboard are
        retained for 12 months in the centralized logging platform.
        Retention and access to logs is restricted to IT Security staff.
        """,
        ["SAQA-12-log-retention"],
        "Clean.",
    ),

    doc(
        "MEDIA-DISPOSAL-2021", "Media Disposal Procedure", "policy",
        "2021-05-01", "MediaDisposal/Procedure",
        "near_miss",
        """
        # Media Disposal Procedure
        Describes secure wiping of decommissioned physical hard drives from
        the (now-closed) legacy office server room.
        """,
        [],
        "NEAR-MISS: topically PCI-adjacent (media handling) but not applicable — no physical media in the "
        "current fully-cloud environment, and the document itself is old/superseded.",
    ),
]


def write_corpus() -> None:
    CORPUS_DIR.mkdir(parents=True, exist_ok=True)
    manifest = []
    for d in DOCUMENTS:
        out_path = CORPUS_DIR / f"{d.doc_id}.md"
        out_path.write_text(f"# {d.title}\n\n" + d.body, encoding="utf-8")
        manifest.append({
            "doc_id": d.doc_id,
            "title": d.title,
            "doc_type": d.doc_type,
            "business_unit": d.business_unit,
            "effective_date": d.effective_date,
            "section_path": d.section_path,
            "defect": d.defect,
            "path": str(out_path.relative_to(ROOT.parent)),
            "intended_questions": d.intended_questions,
            "design_notes": d.notes,
        })
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"Wrote {len(DOCUMENTS)} documents to {CORPUS_DIR}")
    print(f"Wrote manifest to {MANIFEST_PATH}")


if __name__ == "__main__":
    write_corpus()
