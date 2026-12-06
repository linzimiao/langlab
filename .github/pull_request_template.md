# Pull request

## What changed

<!-- One paragraph: the problem, the change, and why this is the smallest correct change. -->

## Scope

- [ ] Documentation only
- [ ] Database schema / migration
- [ ] API contract (`api/openapi.json` updated if paths/models changed)
- [ ] Seed / data quality
- [ ] Engineering skeleton / CI
- [ ] Security / governance
- [ ] Media or generated artefacts

## Verification

Paste the commands you ran and their result:

- [ ] `make lint`
- [ ] `make test`
- [ ] `make verify` (database/migration/seed)
- [ ] `make health` (writes `docs/health/health-snapshot.json`)
- [ ] Manual UI check, if the change affects an HTML deliverable

```text
# command output summary
```

## Definition of Done

- [ ] Behaviour is covered by a test or a health check, or the reason it cannot be is written below.
- [ ] No secrets, cookies, signed URLs or `.env` values are included.
- [ ] `MANIFEST.yaml` updated for new/deleted/renamed files, then `make build-ledger`.
- [ ] `docs/audit/findings.json` status updated if this closes a finding.
- [ ] `CHANGELOG.md` updated for user-visible changes.
- [ ] No unrelated refactors or generated noise in the diff.

## Risks / follow-ups

<!-- Known limitations, blocked decisions, rollback plan. Write "none" if genuinely none. -->
