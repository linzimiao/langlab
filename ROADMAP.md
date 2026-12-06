# Roadmap

Full roadmap: [`docs/product/roadmap.md`](docs/product/roadmap.md). This file is a short index; no calendar dates are invented.

## Now (governance baseline)

- [x] Git + ignore rules + neutral initial commit (no remote)
- [x] Product/architecture/engineering/operations/process docs
- [x] Alembic baseline + pytest + CI + healthcheck
- [x] API hardening baseline (no auth yet)
- [x] Backup/restore + runbook + incident response
- [ ] Authentication/authorization/RLS (blocked: identity decision)
- [ ] License/privacy/terms/copyright review (blocked: user + counsel)

## Next iteration

- [ ] Split API routers (P2-01)
- [ ] Parameterize seed input (P2-02)
- [ ] `ENABLE_DEMO_WRITES` default off (P2-03)
- [ ] OpenAPI contract tests + Playwright E2E in CI (P2-04)
- [ ] Coverage threshold + type checks (P2-08)
- [ ] Performance baseline (P2-05)

## After decisions

- [ ] Multi-user auth + RLS + audit_log (P0-05/P2-09)
- [ ] PII export/delete + legal texts (P2-10)
- [ ] Staging/prod + IaC + observability (P2-07)
- [ ] Object storage lifecycle (P2-06)

## Milestones

| Milestone | Criteria |
| --- | --- |
| M0 Handover-ready | `make health` passes; onboarding works; non-blocked P0/P1 closed |
| M1 Internal trial | minimal auth; backup drill; P1 closed |
| M2 Public | legal/deploy/security review; key P2 done; incident drill |

> Blocked items are not “done”. See `docs/audit/remediation-plan.md` for evidence and decision points.
