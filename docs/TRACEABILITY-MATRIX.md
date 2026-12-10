# TRACEABILITY MATRIX — TripMind Data Platform

- **Project:** TripMind Data Platform — Tourism Data Lakehouse, Gold Data API & Thin AI Consumer
- **Document ID:** `RTM-TRIPMIND-001`
- **Version:** `2.0.0-draft`
- **Status:** `READY FOR APPROVAL`
- **Phase:** Phase C — Data Engineering-First Architecture
- **Single Source of Truth:** [SRS.md](file:///home/nguyen-son-minh/Downloads/TripMind%20AI/docs/SRS.md)
- **Last Updated:** `2026-12-10`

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
| `BG-003`, `BG-006`, `BG-007` | `BRL-TRN-003`, `005`, `BRL-API-002` | `FR-API-002` | `UC-008`, `UC-009` | `FR-API-002` AC, `TC-NAT-001..003` | MVP (Serving) |
| `BG-004`, `BG-007` | `BRL-ING-003`, `BRL-API-002` | `FR-API-003` | `UC-003`, `UC-008` | `FR-API-003` AC, `TC-DE-007` | MVP (Serving) |
| `BG-006`, `BG-007` | `BRL-API-002`, `BRL-DEMO-001` | `FR-API-004` | `UC-010` | `FR-API-004` AC, `TC-DE-008` | MVP (Thin Demo) |
| `BG-005` | `BRL-OBS-001`, `BRL-TRN-004` | `FR-UI-001` | `UC-007` | `FR-UI-001` AC (E2E Smoke) | MVP (Thin UI) |
| `BG-006` | `BRL-TRN-003`, `BRL-DEMO-001` | `FR-UI-002` | `UC-009`, `UC-010` | `FR-UI-002` AC (E2E Smoke) | MVP (Thin UI) |
