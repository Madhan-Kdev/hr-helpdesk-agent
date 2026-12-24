# Policy Documents Directory

This directory stores internal HR and IT policy documents indexed by the Phase 2 RAG pipeline.

## Included Sample Policies (Phase 2)

- `hr_leave_policy.md` — Annual leave accrual, carry-over rules, sick leave, and approval workflow.
- `hr_remote_work_policy.md` — Hybrid/remote work eligibility, core hours, and equipment stipends.
- `it_vpn_access_policy.md` — Corporate VPN enrollment, MFA requirements, and troubleshooting.
- `it_security_and_password_policy.md` — Password standards, phishing reporting, and lost device protocol.

Add additional `.md` or `.txt` policy files here and trigger `POST /api/v1/documents/ingest` (or click **Re-index** in the UI) to update the search index.
