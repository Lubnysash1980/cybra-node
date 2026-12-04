# CYBRA controller: PM2, cron and GitHub Actions

Use the existing controller, not a second service manager. PM2 is the primary owner of the controller. Do not start the same services independently through nohup or cron. The controller's `.ctl.flock` lock is shared by daemon and manual force-level mode. A competing invocation exits 75. Stop any legacy controller before switching to the new lock protocol.

## Read-only checks

From the repository root, with Node.js installed:

```bash
bash tests/controller-scheduled-health.sh
bash cybra-controller-v2.sh --plan-level 1
bash cybra-controller-v2.sh --health
```

The last command checks the existing Core manifest, not a live endpoint directly. It fails when the manifest is absent, stale (older than two minutes), or its recorded required services or API health are not green. A fresh manifest is not proof of every service being healthy.

Set CYBRA_HOME to the actual checkout path in the environment of PM2 and cron. The existing Core currently writes its manifest under ~/CYBRA; use that path until Core path configuration is reconciled. Keep actual .env secrets off Git and out of CI logs. CI uses fixtures only.

For local cron, after checking the local paths and PATH, use a read-only health check every ten minutes, not a restart command. Example for Termux (adjust the checkout and binary paths if needed):

```cron
*/10 * * * * CYBRA_HOME="$HOME/CYBRA" PATH="$PREFIX/bin:/data/data/com.termux/files/usr/bin" /data/data/com.termux/files/usr/bin/bash "$HOME/CYBRA/cybra-controller-v2.sh" --health
```

No cron entry is installed automatically. nohup is a manual fallback only after the PM2 controller is stopped and all required gates are checked; do not use it as a second always-on supervisor. Do not enable unattended financial, wallet, contract, deployment or repository mutation operations through this change.

GitHub Actions runs isolated regressions on push and pull request, and hourly at minute 17 UTC once the workflow is on the default branch. Hosted runners are temporary and cannot host the live PM2 process. No Oracle access, SSH credentials, or self-hosted runner is required for these tests.

Device acceptance: verify PM2 inventory, telemetry on the actual Android device, lock contention, health manifest freshness, cron PATH and supervisor handoff before production activation. Memory limits remain those defined by the existing PM2 configuration; this change deliberately avoids restarting all services to adjust limits.
