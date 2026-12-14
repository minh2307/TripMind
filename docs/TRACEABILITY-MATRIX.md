# TRACEABILITY MATRIX — TripMind Data Platform

- **Project:** TripMind — National-Scale Tourism Data Lakehouse, Local Guide Hub, Trip Finance (M6/M8), AI RAG (M9) & Affiliate Platform
- **Document ID:** `RTM-TRIPMIND-001`
- **Version:** `2.2.1-draft`
- **Status:** `READY FOR APPROVAL`
- **Phase:** Phase C — Data Lakehouse, Guide, Trip Finance, AI RAG & Affiliate Architecture
- **Single Source of Truth:** [SRS.md](SRS.md)
- **Last Updated:** `2026-12-11`

---

| Business Goal | Business Rules | Functional Requirement | Use Case | Acceptance / Verification | Scope |
|---|---|---|---|---|---|
| `BG-003` | `BRL-TRN-005` | `FR-ING-001` | `UC-001` | `FR-ING-001` AC, `TC-NAT-001..003` | MVP (Core DE) |
| `BG-001`, `BG-004` | `BRL-ING-001`, `002`, `BRL-TRN-001` | `FR-ING-002` | `UC-002` | `FR-ING-002` AC, `TC-DE-001` | MVP (Core DE) |
| `BG-004` | `BRL-ING-003`, `BRL-API-002` | `FR-ING-003` | `UC-003` | `FR-ING-003` AC, `TC-DE-002` | MVP (Core DE) |
| `BG-001`, `BG-002` | `BRL-TRN-001`, `003`, `004` | `FR-TRN-001` | `UC-004` | `FR-TRN-001` AC, `TC-DE-003` | MVP (Core DE) |
| `BG-002` | `BRL-TRN-002`, `003` | `FR-TRN-002` | `UC-004` | `FR-TRN-002` AC, `TC-DE-004` | MVP (Core DE) |
| `BG-001`, `BG-003`, `BG-005` | `BRL-TRN-001`, `005`, `BRL-OBS-001` | `FR-TRN-003` | `UC-005` | `FR-TRN-003` AC, `TC-DE-005` | MVP (Core DE) |
| `BG-001`, `BG-004` | `BRL-ING-002`, `BRL-TRN-001` | `FR-OBS-001` | `UC-001..006` | `FR-OBS-001` AC (Airflow E2E) | MVP (Core DE) |
| `BG-001`, `BG-005` | `BRL-TRN-004`, `BRL-OBS-001` | `FR-OBS-002` | `UC-007` | `FR-OBS-002` AC (Lineage/Freshness) | MVP (Core DE) |
| `BG-002`, `BG-005` | `BRL-OBS-001` | `FR-OBS-003` | `UC-006`, `UC-007` | `FR-OBS-003` AC, `TC-DE-006` | MVP (Core DE) |
| `BG-006` | `BRL-API-001` | `FR-API-001` | `UC-006` | `FR-API-001` AC (PostGIS/Redis) | MVP (Serving) |
| `BG-003`, `BG-006` | `BRL-TRN-003`, `005`, `BRL-API-002` | `FR-API-002` | `UC-008`, `UC-009` | `FR-API-002` AC, `TC-NAT-001..003` | MVP (Serving) |
| `BG-004`, `BG-006` | `BRL-ING-003`, `BRL-API-002` | `FR-API-003` | `UC-003`, `UC-008` | `FR-API-003` AC, `TC-DE-007` | MVP (Serving) |
| `BG-006`, `BG-007` | `BRL-API-002`, `BRL-APP-001` | `FR-API-004` | `UC-009`, `UC-015` | `FR-API-004` AC, `TC-DE-008`, `TC-APP-005` | MVP (Thin App) |
| `BG-004`, `BG-007` | `BRL-AFF-001`, `BRL-AFF-002` | `FR-API-005` | `UC-011`, `UC-012` | `FR-API-005` AC, `TC-APP-001` | MVP (Affiliate/Guide) |
| `BG-006`, `BG-007` | `BRL-GUIDE-001` | `FR-API-006` | `UC-008`, `UC-010` | `FR-API-006` AC, `TC-APP-002` | MVP (Tour Guide Hub) |
| `BG-005` | `BRL-OBS-001`, `BRL-TRN-004` | `FR-UI-001` | `UC-007` | `FR-UI-001` AC (E2E Smoke) | MVP (Thin UI) |
| `BG-006` | `BRL-TRN-003`, `BRL-APP-001`, `BRL-AFF-001` | `FR-UI-002` | `UC-009`, `UC-011` | `FR-UI-002` AC (E2E Smoke) | MVP (Thin UI) |
| `BG-006`, `BG-007` | `BRL-AFF-002`, `BRL-GUIDE-001` | `FR-UI-003` | `UC-008`, `UC-010`, `UC-012` | `FR-UI-003` AC (Guide Studio Smoke) | MVP (Tour Guide Hub) |
| `BG-006` | `BRL-FIN-001` | `FR-FIN-001` | `UC-013` | `FR-FIN-001` AC, `TC-APP-003` | MVP (Trip Finance) |
| `BG-006` | `BRL-FIN-002` | `FR-FIN-002` | `UC-013` | `FR-FIN-002` AC, `TC-APP-003` | MVP (Trip Finance) |
| `BG-006` | `BRL-RAG-001` | `FR-AI-005` | `UC-014` | `FR-AI-005` AC, `TC-APP-004` | MVP (AI RAG) |
| `BG-006` | `BRL-FIN-001`, `BRL-FIN-002`, `BRL-RAG-001` | `FR-UI-004` | `UC-013`, `UC-014` | `FR-UI-004` AC (Finance & RAG UI) | MVP (Web UI) |
| `BG-006` | `BRL-API-002`, `BRL-APP-001` | `FR-UI-005` | `UC-015` | `FR-UI-005` AC, `TC-APP-005` (Sitemap & Custom Trips) | MVP (Web UI) |
