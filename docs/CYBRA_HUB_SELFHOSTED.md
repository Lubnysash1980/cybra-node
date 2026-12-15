# CYBRA Hub — self-hosted Ledger / Smart Dump 10-minute supervisor

This module makes **local device/Oracle/Termux** the scheduler for the
Ledger checks. It does **not** run GitHub Actions, use billing minutes,
activate financial settlement, or modify live data. Hardware, Internet
and cloud hosting still have resource and availability limits.

## Install / start (operator-controlled, nothing auto-started by this PR)

From your trusted `cybra-node` clone, with Python 3 installed:

```sh
cp ops/hub-runtime.env.example ops/hub-runtime.env
chmod 600 ops/hub-runtime.env
bash ops/hub-ctl.sh once
bash ops/hub-ctl.sh status
bash ops/hub-ctl.sh verify
```

The example .env contains only allowlisted nonsecret settings:

```dotenv
CYBRA_HUB_INTERVAL_SECONDS=600
CYBRA_HUB_FULL_QA_EVERY=6
CYBRA_HUB_STATE_DIR=runtime/hub
CYBRA_HUB_RUNNER=manual
CYBRA_HUB_PANEL_PORT=8765
```

**Exactly one production scheduler, choose either mode:**

- **PM2** (for an existing PM2/Node host): `bash ops/hub-ctl.sh
  pm2-start`, then `pm2 status cybra-hub-ledger`; stop using
  `bash ops/hub-ctl.sh pm2-stop`. This uses the separate
  `ops/ecosystem.hub.config.cjs`, not the existing monolith.
- **nohup** (for a minimal Linux/Oracle/Termux host): `bash
  ops/hub-ctl.sh nohup-start`, then inspect status with
  `bash ops/hub-ctl.sh status`; stop using `bash ops/hub-ctl.sh
  nohup-stop`. No infinite stdout log is written.

Do not start PM2 and nohup concurrently. Both Python modes acquire
a nonblocking exclusive filesystem lock to prevent duplicate runs.
The commands additionally launch a **second** process, the read-only local
CYBRA Hub panel (`ops/cybra_hub_local_panel.py`). Open
`http://127.0.0.1:8765/` in a browser **on the same device** to inspect
sanitized status. It refreshes every 30 seconds. JSON is at
`http://127.0.0.1:8765/api/status`. No login secrets are served.
For Oracle, arrange OS-level service startup only **after** a verified
manual rehearsal. PM2 startup and `pm2 save`, Termux:Boot or systemd
are separately owner-controlled environment setup tasks, not actions
taken by this commit.

## Cadence / actual work

- Every **600 seconds** (the original 10-minute requirement): run
  `qa/verify_ledger_inventory.py`, the authoritative read-only
  50-scenario mapping/reference inventory.
- On the **first cycle and every sixth cycle** by default (about hourly):
  run `qa/ledger_coverage.py`. That complete suite includes the actual
  Ledger SQLite/escrow/QR mock, signed-source validation, recovery and
  synthetic Golden Smart Dump fixtures. An hourly QA skip is explicitly
  `skipped` and does **not** claim newly verified green. You may change
  `CYBRA_HUB_FULL_QA_EVERY` within 1..144 locally for resource needs.
- Any failed command or corrupt/missing QA report marks the Hub Ledger
  status **failed**. The service never patches or merges source code.
  Only a real completed full QA can claim the numeric test count and
  50/50 mapping.
- A local, sanitized `runtime/hub/status.json` can be imported in the
  CYBRA Hub page to show last observed module statuses; it contains
  **no access token, private key, order title or authenticated user ID**.
  A copy of this file **is not remotely authenticated or a live CI proof**.
- `runtime/hub/stack-dump.json` retains exactly the most recent
  **50 hash-linked cycle events** and a hash anchor for earlier events.
  `bash ops/hub-ctl.sh verify` verifies the retained history. Tampering
  with history is detectable unless an attacker rewrites the history
  and its independently stored anchor; the owner should pin the
  `head_sha256` externally for a stronger audit.
- `runtime/hub/qa-results/results.json` holds the last full test
  report, **outside Git**. No subprocess stdout/stderr is stored in
  the Hub status, reducing credential leakage risk. The child process
  receives an allowlisted environment, never imported banking/Wallet
  secrets from your interactive session.

## Security / release gates

Do not put live bearer credentials, Ed25519 signing secrets,
AES cold-storage vault keys, seed phrases, bank API passwords or
customer exports in `ops/hub-runtime.env`; its parser actively
rejects unknown variables, shell substitutions, quotes and duplicate
definitions. The file is gitignored and mode 0600 is required. The
runtime state is mode 0700; JSON output mode 0600.

This is a **process supervisor**, not a public hosted API. Neither
PM2 nor nohup magically provides a domain, TLS, remote device
availability, truly unlimited compute, or a production Golden Smart
Dump. Keep the Hub status file private unless you intentionally import
it through the browser file picker.

GitHub Actions **push/PR** CI should remain mandatory before
merging. After the self-hosted cycle has actually been installed,
run continuously and inspected on the owner's hardware, the two
redundant 10-minute **private GitHub Actions schedules** can be
considered for migration to reduce billed runner usage. They are
**not disabled by this PR**; the owner must explicitly approve the
scheduling migration and verify equivalent monitoring first.


## Local Hub dashboard trust boundary

The dashboard binds **only** to IPv4 loopback `127.0.0.1`,
never `0.0.0.0`, and rejects unknown Host headers to reduce
DNS-rebinding exposure. It exposes two **GET-only** paths `/` and
`/api/status`, no file browsing, no write API, no CORS and no
customer exports. It escapes every module label and never displays
raw environment variables, private keys or hidden JSON fields.
The served status is locally generated operational information, NOT
a cryptographically authenticated production attestation.

To open a dashboard on an Oracle/remote host from your phone, first
establish a separate authenticated encrypted tunnel (e.g. an SSH
local port forward). Do NOT open the raw dashboard port through a
public firewall or proxy. On Termux, the device browser can open its
own `http://127.0.0.1:8765/` directly if the process is running.

The existing CYBRA Board `/hub` page also supports importing the
sanitized `runtime/hub/status.json` via a local file picker; it
does not scrape `127.0.0.1` from a remote browser. This prevents
untrusted page content from automatically probing local services.
