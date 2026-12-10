# CYBRA Site Builder — mapping v1
Status: SPECIFICATION ONLY. No claim of live deployment, site editor access, or payment readiness.
Owner repository: Lubnysash1980/cybra-node
Targets:
- Primary portal: https://cybra-private.outstandingsandpiper4.chatgpt.site/
- Board: https://misto-doshka-ua.outstandingsandpiper4.chatgpt.site/
Constraint: ChatGPT Sites is a separately managed publishing surface. A Git push cannot update either existing chatgpt.site URL without a supported publishing API or authorized editor integration. Never claim automatic publication without an end-to-end verified adapter.

## Architecture
```
GitHub (source of truth) <-> working device (Termux / desktop)
          |                         |
          v                         v
     CI / quality gate       local build / preview
          |                         |
          +----> signed build artifact (manifest + SHA-256)
                         |
                  deploy adapter
                    /        \
       supported Sites API   independent web host
       (only if available)   (new URL / custom domain)
                         |
              health / rollback / audit
```

## Modules and paths (proposed)
- `site-builder/core/`: config schema, route registry, module contracts, deterministic static build.
- `site-builder/ui/`: responsive shell, navigation, accessibility, UA/EN/PL/DE.
- `site-builder/adapters/git/`: fetch by pinned commit, clean-tree checks, authenticated push, PR workflow.
- `site-builder/adapters/device/`: Android Termux, Windows and web preview; no systemd requirement on Termux.
- `site-builder/adapters/publish/`: `sites` (capability-detected; disabled by default), `static` (GitHub Pages/other), `preview`.
- `site-builder/modules/ledger/`: read-only Ledger status, integrity and pool display; sandbox QR examples. No real funds, keys or transfers until separately audited and authorized.
- `site-builder/modules/hub/`: CYBRA Hub links, repository/CI statuses.
- `site-builder/modules/ads/`: board entry and navigation to primary portal.
- `site-builder/runtime/`: build manifest, health endpoint, release version and rollback.
- `site-builder/tests/`: unit, contract, browser, security, deployment and rollback suites.
- `site-builder/docs/`: operator runbook, access matrix, environment setup, incident response.

## Integration contract
1. Primary CYBRA Private hosts Ledger UI and CYBRA Hub.
2. Ads board contains a visible `Ledger` navigation item pointing to primary portal.
3. Shared route/config manifest is versioned in Git; both UIs display a release SHA.
4. No secrets or wallet signing keys in static assets; read-only backend requires authentication, authorization, TLS and audit logs.
5. Ledger service and UI communicate via versioned read-only API; unavailable service shows explicit degraded state, not invented balances.

## Build / update pipeline
1. Trigger: PR, main push, or explicit local CLI action; optional cron only where supported.
2. Fetch pinned revision, verify clean tree, dependency lockfile, licenses and source integrity.
3. Deterministic build and isolated tests; generate manifest (commit SHA, build ID, hashes, timestamp).
4. Gate: lint, type/syntax, unit, integration, browser, security, accessibility, links and smoke tests. Fail closed.
5. Publish to staging using an available adapter; verify URLs, routes, headers, asset hashes and Ledger navigation.
6. Manual production approval for initial deployment; later auto-deploy only after explicit authorization and proven rollback.
7. Health checks, error monitoring, release log and automatic rollback to last verified artifact on failure.
8. Never overwrite existing chatgpt.site content without verified editor/API permissions. If unsupported, stop with `PUBLISH_ADAPTER_UNAVAILABLE` and provide a separate hosting option; do not silently switch URLs.

## Test matrix / acceptance gates
| ID | Requirement | Required evidence |
|---|---|---|
| SB-01 | Git sync | pinned SHA, clean working tree, conflict detection |
| SB-02 | Device | Termux no-systemd test; Windows build; browser preview |
| SB-03 | Determinism | identical input produces identical asset hashes |
| SB-04 | Navigation | primary Ledger and board Ledger link browser tests |
| SB-05 | Ledger | read-only API contract, offline/error/auth states |
| SB-06 | Smart Dump | SHA-256 integrity, sandbox restore, regression gate |
| SB-07 | Publish | staging deploy + external HTTP smoke; fail if no adapter |
| SB-08 | Auto-update | main push -> staging -> tests -> authorized publish |
| SB-09 | Rollback | broken release reverts to last verified build |
| SB-10 | Security | no secrets in bundle; authz, CSP, XSS and dependency scans |
| SB-11 | Reliability | restart/retry idempotence, logs, alerts and health probes |
| SB-12 | Compatibility | responsive mobile, accessibility, UA/EN/PL/DE |

## Delivery milestones
- M0 Inventory: locate actual site source, editor permissions, hosting/API capability and Ledger API. Record evidence.
- M1 Skeleton: builder CLI, route registry, config schema, local preview and deterministic build tests.
- M2 Integrations: Ledger read-only panel, Hub, board link and API contract tests.
- M3 Git/device: Termux and desktop runners, PR/CI mapping, artifact hashes.
- M4 Publish: staging adapter, browser smoke, controlled production cutover and rollback.
- M5 Auto-update: guarded trigger, deploy monitor, alerts and operational handover.

## Definition of done
All SB-01..SB-12 pass in CI and target runtime; deployed URLs are externally verified; release SHA is visible; rollback tested; no outstanding critical security issues; site editor/API access verified. No percentage completion claims without evidence.
