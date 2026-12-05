# CYBRA ecosystem integration — verified inventory (2026-12-05)

This branch is a staging area, **not** a production deployment. Do not merge draft modules or enable payments without reviewing their dependencies and tests.

| Component | Source PR | State in main at branch creation | Integration acceptance criteria |
| --- | --- | --- | --- |
| Taxi | #15, codex/taxi-web-dashboard | Not integrated | Link from app/main menu; real-device deep-link/browser test; API, Termux, Chromium CI |
| Chat | #13, feature/cybra-chat-20261201 | Not integrated | Menu entry; health check; chat integration and access controls |
| CYBRAFIX / NEURO | #18, neuro/smart-dump-01 | Not integrated | Permission and task map guard tests; no autonomous unapproved patches |
| HAB | #19, feature/cybra-hab-local-mvp | Not integrated | Storage tests and authorized repository access |
| Ledger | No verified implementation branch | Not integrated | Design encrypted local ledger, export/backup, reconciliation, recovery tests |
| Ads board | No verified implementation branch | Not integrated | Listing CRUD, country/language, delivery-provider discovery, moderation and tests |
| CYBRA Clip | No verified implementation branch | Not integrated | Video upload, playback, permissions, moderation, storage quotas and tests |

## Integration dependency mapping

1. Core navigation and access control -> Taxi, Chat, Ads, Clip, HAB, Ledger.
2. Shared identity, roles and permissions -> all user-facing modules.
3. Task scheduler + Smart Dump map guard -> CI/queue status; must not bypass authorization.
4. Ledger storage + reconciliation -> payment *records* only until payment and escrow integrations are independently audited.
5. Ads -> Chat, delivery discovery, optional payment records.
6. Taxi -> mobile app/deep link, maps provider, driver/client roles, trip lifecycle.
7. Clip -> video storage, upload limits, playback and moderation.

## Confirmed baseline

- Four open PRs: #13 (Chat, draft), #15 (Taxi), #18 (CYBRAFIX, draft), #19 (HAB, draft).
- All four PR heads have successful GitHub Actions runs individually.
- Taxi PR #15 head c4926b23c67380ba903aa72b9d714aeddc93b76a: CI run 47571072261 completed successfully, including API, Termux launcher, Chromium, Python and Bash checks.
- The main-branch barmenu/menu.json at inventory time contained four items and did not include Taxi, Chat or HAB.
- No end-to-end ecosystem integration test, Android device test or Oracle production deployment has been confirmed.

## Queue and status conventions

Each task has: id, component, dependency ids, executor role, resource locks, acceptance test, status and evidence link.
Allowed statuses: planned, in_progress, blocked, test_failed, verified. A successful isolated PR CI is **not** equivalent to integrated/production verified.
Priorities: P0 core menu/identity, P1 Taxi/Chat, P2 Ads/Ledger/HAB, P3 Clip. Resolve dependency conflicts before dispatching parallel tasks.
