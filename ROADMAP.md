# Roadmap

Full roadmap: [`docs/product/roadmap.md`](docs/product/roadmap.md). This file is a short index; no calendar dates are invented.

## Now (v0.2 four domains + v0.3 stages 0–3 + v0.4 stage 4 + v0.5 stage 5 + v0.6 stage 6 + v0.7 stage 7)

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
- [x] v0.3 stage 3: speaking attempts, feature extraction, four-dimension scoring baseline, feedback throttle, self-assess/compare
- [x] v0.4 stage 4: real-data reading pipeline + faithful/clean/written annotations, fold trees, corrections/events APIs, three-layer comparison UI
- [x] v0.5 stage 5: guidance sessions with frozen context, three-layer rule-based explanations, sourced 28-entry knowledge base, proactive hints, feedback/events, listening/reading/speaking sidebar
- [x] v0.6 stage 6: writing/output MVP with rule-generated tasks, cross-module learned-item workbench, versioned drafts, explainable metrics, 1–2 rule feedback items, source jumps and writing events
- [x] v0.7 stage 7: multi-language foundation with language pack registry, learner language repertoire, per-key fallback chain, content language tags, assessment adapter registry, language settings page and guidance explanation language
- [x] Append-only `core.activity_events` with module-scoped idempotency
- [ ] Database RLS defense-in-depth (P2-11)
- [ ] License/privacy/terms/copyright review (drafts ready; blocked: user + counsel)

## Next iteration

- [ ] Guidance LLM adapter behind the deterministic snapshot seam (opt-in, cost-capped)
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
