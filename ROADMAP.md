# Roadmap

Full roadmap: [`docs/product/roadmap.md`](docs/product/roadmap.md). This file is a short index; no calendar dates are invented.

## Now (v0.2 four domains + v0.3 stages 0–2)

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
- [x] v0.3 stage 0: module/subtitle/language/event contracts frozen; research fields reserved
- [x] v0.3 stage 1: backend module registry + ports/context; frontend ModuleHost/Slot; six-module navigation
- [x] v0.3 stage 2: independent `@langlab/subtitles` package; listening token seek/fold/layers; reading three-layer placeholder
- [x] Append-only `core.activity_events` with module-scoped idempotency
- [ ] Database RLS defense-in-depth (P2-11)
- [ ] License/privacy/terms/copyright review (drafts ready; blocked: user + counsel)

## Next iteration

- [ ] v0.3 stage 3: guidance context/assistant MVP (local degradation, no paid LLM)
- [ ] v0.3 stage 4: speaking reverse playback/recording/scoring adapter (not in stages 0–2)
- [ ] v0.3 stage 5: persisted reading document pipeline and annotations
- [ ] Research/evidence module reading the reserved event fields (metrics deferred)
- [ ] Alignment review UI + automated pipeline for new segments
- [ ] Server-side quiz grading (remove `answer_index` from player payload)
- [ ] Derived learning metrics (per-unit loops, speed/subtitle preferences, preview effectiveness)
- [ ] Event retention/archival job + export/delete API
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
