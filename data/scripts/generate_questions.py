"""
Reference SAQ A questionnaire — iteration 1.

IMPORTANT — scope of authorship (IDEA.md §12):
This file defines the QUESTIONS and a reference sub-claim DECOMPOSITION. It
is a structural artefact (what the questionnaire asks, atomised the way the
Decomposer step is expected to atomise it) — it is NOT the ground-truth
verdict for any question. It does not say what is MET/NOT_MET/N/A/NEEDS_HUMAN.
That determination belongs to the human reviewer alone; see
labels/ground_truth_template.csv and docs/LABELING_GUIDE.md.

The questions below are original paraphrases in the spirit of PCI DSS v4.0.1
SAQ A control areas for a merchant using a fully outsourced (redirect/iframe)
payment page. They are NOT a reproduction of the official PCI SSC SAQ A
document text.

`design_intent` is the corpus author's (agent's) working assumption used only
to build a self-consistent synthetic corpus with deliberate defects. It is
explicitly a draft signal, not a label — see labels/DRAFT_suggested_answers.csv
and the disclaimer there.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT_PATH = ROOT / "questions.json"


@dataclass
class SubClaim:
    id: str
    text: str


@dataclass
class Question:
    id: str
    text: str
    control_area: str
    sub_claims: list[SubClaim]
    design_intent: str  # none_expected | met_expected | partial_expected | stale_expected | not_applicable_expected


def q(id, text, control_area, sub_claims, design_intent):
    return Question(id=id, text=text, control_area=control_area,
                     sub_claims=[SubClaim(*sc) for sc in sub_claims],
                     design_intent=design_intent)


QUESTIONS: list[Question] = [
    q("SAQA-01", "Is there a formal information security policy covering the ecommerce environment, "
                 "documented, reviewed at least annually, and assigned to an owner?",
      "governance",
      [("SAQA-01-policy-exists", "A formal information security policy exists for the ecommerce environment."),
       ("SAQA-01-documented", "The policy is written down and version-controlled."),
       ("SAQA-01-reviewed-annually", "The policy has been reviewed within the last 12 months."),
       ("SAQA-01-owner-assigned", "The policy has a named, current owner.")],
      "met_expected"),

    q("SAQA-02", "Does the merchant avoid storing cardholder data on any merchant-controlled system?",
      "scope",
      [("SAQA-02-no-cardholder-data-storage", "No cardholder data is stored, processed, or transmitted "
                                               "on merchant-controlled systems.")],
      "met_expected"),

    q("SAQA-03", "Is payment card acceptance fully outsourced to a PCI-validated third party via redirect or iframe?",
      "scope",
      [("SAQA-03-outsourced-payment-page", "All card-data entry occurs on a third-party page/iframe, "
                                            "not on merchant-controlled infrastructure.")],
      "met_expected"),

    q("SAQA-04", "Are external vulnerability scans performed at least quarterly by an Approved Scanning Vendor?",
      "vuln_mgmt",
      [("SAQA-04-quarterly-external-scans", "A passing ASV scan exists within the last 3 months.")],
      "stale_expected"),

    q("SAQA-05", "Is an annual penetration test performed against the storefront and public perimeter?",
      "vuln_mgmt",
      [("SAQA-05-annual-pentest", "A penetration test was performed within the last 12 months with findings "
                                   "tracked to closure.")],
      "met_expected"),

    q("SAQA-06", "Are third-party service providers with access to, or influence over, cardholder data security "
                 "identified, confirmed PCI-DSS compliant, and monitored?",
      "vendor_mgmt",
      [("SAQA-06-tpsp-pci-compliant", "Each relevant TPSP has a current Attestation of Compliance on file."),
       ("SAQA-06-tpsp-monitored", "TPSP compliance status is actively tracked, with renewal monitoring.")],
      "met_expected"),

    q("SAQA-07", "Is administrative access to the ecommerce platform restricted to least privilege, tied to "
                 "unique IDs, and periodically reviewed?",
      "access_control",
      [("SAQA-07-unique-ids", "Every administrative user has a unique, non-shared credential."),
       ("SAQA-07-least-privilege", "Access grants follow least privilege and require approval."),
       ("SAQA-07-periodic-access-review", "Administrative access is periodically reviewed and revoked when "
                                           "no longer needed.")],
      "partial_expected"),

    q("SAQA-08", "Do personnel with access to ecommerce systems complete security awareness training?",
      "training",
      [("SAQA-08-security-awareness-training", "Training completion is tracked and current for in-scope staff.")],
      "met_expected"),

    q("SAQA-09", "Is there a documented incident response plan covering suspected compromise, including "
                 "TPSP-reported incidents?",
      "incident_response",
      [("SAQA-09-incident-response-plan", "A current incident response plan exists with defined roles and "
                                           "a TPSP notification path.")],
      "met_expected"),

    q("SAQA-10", "Is there a current inventory of devices with access to the order management dashboard?",
      "asset_mgmt",
      [("SAQA-10-device-inventory", "All devices (including mobile) with dashboard access are inventoried "
                                     "and managed.")],
      "partial_expected"),

    q("SAQA-11", "Is multi-factor authentication required for administrative access, with a defined minimum "
                 "password standard?",
      "access_control",
      [("SAQA-11-mfa-admin-access", "MFA is enforced for administrative access."),
       ("SAQA-11-password-requirements", "A minimum password standard is defined and enforced.")],
      "met_expected"),

    q("SAQA-12", "Are access and application logs for the order management dashboard retained and access-restricted?",
      "logging",
      [("SAQA-12-log-retention", "Logs are retained for a defined period and access to them is restricted.")],
      "met_expected"),

    q("SAQA-13", "Is anti-malware protection deployed and kept current on merchant-controlled systems commonly "
                 "affected by malicious software?",
      "malware",
      [("SAQA-13-malware-protection-deployed", "Anti-malware software is deployed on in-scope systems."),
       ("SAQA-13-malware-updates-current", "Anti-malware signatures/engines are kept current.")],
      "none_expected"),

    q("SAQA-14", "Is there a current, followed procedure for secure disposal of any physical media that might "
                 "contain sensitive data?",
      "physical",
      [("SAQA-14-media-disposal-procedure-current", "A current, applicable media disposal procedure exists."),
       ("SAQA-14-media-disposal-evidence", "There is evidence the procedure has actually been followed.")],
      "none_expected"),

    q("SAQA-15", "Is strong encryption enforced end-to-end for any page involved in redirecting the customer "
                 "to the payment page, with certificates kept current?",
      "crypto",
      [("SAQA-15-tls-enforced", "TLS is enforced on the redirecting page."),
       ("SAQA-15-certificate-current", "The TLS certificate is current and validly configured.")],
      "partial_expected"),

    q("SAQA-16", "Is the network supporting the cardholder data environment segmented from the general "
                 "corporate network, with segmentation documented?",
      "network",
      [("SAQA-16-network-segmentation-documented", "Segmentation between the CDE-adjacent environment and "
                                                     "the general corporate network is documented and current.")],
      "not_applicable_expected"),

    q("SAQA-17", "Are default vendor-supplied passwords and security parameters changed on systems that store, "
                 "process, or transmit cardholder data?",
      "config_mgmt",
      [("SAQA-17-default-credentials-changed", "Default credentials are changed on any in-scope system.")],
      "not_applicable_expected"),

    q("SAQA-18", "Is stored cardholder data rendered unreadable via encryption, truncation, tokenization, "
                 "or hashing?",
      "crypto",
      [("SAQA-18-stored-data-protected", "Stored cardholder data is protected using an approved method.")],
      "not_applicable_expected"),

    q("SAQA-19", "Are strong cryptographic controls applied whenever PAN is transmitted over open, public "
                 "networks by merchant-controlled systems?",
      "crypto",
      [("SAQA-19-pan-transmission-protected", "PAN transmitted by merchant systems over public networks "
                                                "is protected with strong cryptography.")],
      "not_applicable_expected"),

    q("SAQA-20", "Is access to cardholder data restricted to individuals whose job requires it (need to know)?",
      "access_control",
      [("SAQA-20-need-to-know-access", "Access to cardholder data is restricted on a need-to-know basis.")],
      "not_applicable_expected"),

    q("SAQA-21", "Is physical access to any system storing, processing, or transmitting cardholder data "
                 "appropriately restricted?",
      "physical",
      [("SAQA-21-physical-access-restricted", "Physical access to in-scope systems is restricted "
                                                "and monitored.")],
      "not_applicable_expected"),

    q("SAQA-22", "Are default accounts removed or disabled, and unnecessary services/ports disabled, prior "
                 "to a system being placed into the production environment?",
      "config_mgmt",
      [("SAQA-22-secure-configuration-standard", "A secure configuration standard is applied prior to "
                                                   "production deployment, including on hosting-provider-managed "
                                                   "infrastructure.")],
      "not_applicable_expected"),

    q("SAQA-23", "Are critical security patches applied to merchant-controlled systems within an appropriate "
                 "timeframe, per a defined patch management process?",
      "vuln_mgmt",
      [("SAQA-23-patch-management-process", "A patch management process exists and is followed, beyond "
                                             "one-off remediation tickets.")],
      "partial_expected"),

    q("SAQA-24", "Is remote administrative access to any system that could affect the security of the "
                 "cardholder data environment appropriately restricted, e.g. via MFA?",
      "access_control",
      [("SAQA-24-remote-access-restricted", "Remote administrative access to CDE-adjacent systems is "
                                             "restricted and requires MFA.")],
      "not_applicable_expected"),

    q("SAQA-25", "Is a documented, at-least-annual risk assessment process in place to identify threats and "
                 "vulnerabilities affecting the ecommerce environment?",
      "governance",
      [("SAQA-25-risk-assessment-process", "A formal risk assessment has been performed within the last "
                                            "12 months.")],
      "none_expected"),

    q("SAQA-26", "For payment pages loaded on the consumer's browser, is there a current inventory of "
                 "payment-page scripts with each script's necessity and authorization confirmed?",
      "payment_page_integrity",
      [("SAQA-26-script-inventory-maintained", "An inventory of scripts that could affect the payment page "
                                                 "exists and is current."),
       ("SAQA-26-script-authorization-confirmed", "Each script's necessity and authorization has been "
                                                    "confirmed.")],
      "none_expected"),

    q("SAQA-27", "Is a mechanism in place to detect and alert on unauthorized modification of the payment page, "
                 "including the redirect/iframe mechanism itself, at least weekly or via automated tamper "
                 "detection?",
      "payment_page_integrity",
      [("SAQA-27-tamper-detection-mechanism", "A change-and-tamper-detection mechanism for the payment page "
                                                "is deployed and actively monitored.")],
      "none_expected"),
]


def write_questions() -> None:
    payload = []
    for question in QUESTIONS:
        payload.append({
            "id": question.id,
            "text": question.text,
            "control_area": question.control_area,
            "design_intent": question.design_intent,
            "sub_claims": [{"id": sc.id, "text": sc.text} for sc in question.sub_claims],
        })
    OUT_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    n_subclaims = sum(len(qq.sub_claims) for qq in QUESTIONS)
    print(f"Wrote {len(QUESTIONS)} questions ({n_subclaims} reference sub-claims) to {OUT_PATH}")


if __name__ == "__main__":
    write_questions()
