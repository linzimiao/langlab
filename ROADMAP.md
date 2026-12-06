# Roadmap

Full roadmap: [`docs/product/roadmap.md`](docs/product/roadmap.md). This file is a short index; no calendar dates are invented.

## Now (governance baseline + v0.2 four domains)

- [x] Git + ignore rules + neutral initial commit (no remote)
- [x] Product/architecture/engineering/operations/process docs
- [x] Alembic baseline + pytest + CI + healthcheck
- [x] API hardening baseline
- [x] Magic-link auth + sessions/CSRF + A/B isolation (RLS/OIDC later)
- [x] Split API routers (`api/domains/{listening,speaking,reading,writing}`)
- [x] Four-domain schemas + anti-corruption views (12 tables + 7 views)
- [x] Listening MVP: sync player, four alignment levels, loops, dual subtitles
- [x] Comprehension preview + skip reasons + telemetry (19 event types, idempotent)
- [x] React/Vite web app with four domain pages + Vitest
- [ ] Database RLS defense-in-depth (P2-11)
- [ ] License/privacy/terms/copyright review (drafts ready; blocked: user + counsel)

## Next iteration

- [ ] Alignment review UI + automated pipeline for new segments
- [ ] Server-side quiz grading (remove `answer_index` from player payload)
- [ ] Derived learning metrics (per-unit loops, speed/subtitle preferences, preview effectiveness)
- [ ] Event retention/archival job + export/delete API
- [ ] Speaking phase 2: recording upload, scoring adapter, pronunciation events
- [ ] Reading/writing phase 2: timed reading, submission + rubric feedback
- [ ] OpenAPI contract tests + Playwright E2E in CI (P2-04)
- [ ] Coverage threshold + type checks (P2-08)
- [ ] Performance baseline with real concurrency (P2-05)

## After decisions

- [ ] RLS + general audit_log (P2-11/P2-09)
- [ ] PII export/delete + legal texts (P2-10)
- [ ] Staging/prod + IaC + observability (P2-07)
- [ ] Object storage lifecycle + signed URLs (P2-06)
- [ ] Recommendation loop / spaced repetition (needs real usage data)

## Milestones

| Milestone | Criteria |
| --- | --- |
| M0 Handover-ready | `make health` passes; onboarding works; non-legal P0/P1 closed |
| M1 Internal trial | auth ready (done); listening demo ready (done); backup drill; legal drafts reviewed; P1 closed |
| M2 Public | legal/deploy/security review; key P2 done; incident drill |

> Blocked items are not “done”. See `docs/audit/remediation-plan.md` for evidence and decision points.
