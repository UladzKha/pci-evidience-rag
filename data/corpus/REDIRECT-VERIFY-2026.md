---
doc_id: REDIRECT-VERIFY-2026
business_unit: ecommerce
doc_type: ticket
document_date: 2026-04-13
status: approved
title: Payment Page Redirect Verification — Ticket
---

Ticket: QA-2026-118
Title: Quarterly verification — checkout redirects fully to
NorthStar Pay domain, no card fields rendered on merchant page
Status: Closed, Verified
Tester: QA team
Result: Confirmed. Browser network trace shows all card-entry form
fields are served from checkout.northstarpay.example within an
iframe; no PAN data touches fictitiousgoods.example origin at any
point in the flow.
