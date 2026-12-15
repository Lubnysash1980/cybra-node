# CYBRA Ledger local Actions
Status: offline acceptance runner, not a release or live settlement service.
Use a clean, trusted checkout of this branch on your own device. Requires Bash, Git, Python 3, flock, timeout, sha256sum. PM2 is optional.
Set the same absolute CYBRA_LEDGER_QA_STATE outside the checkout for all launch modes. No credentials are required or read by the allowlisted test subprocesses; the runner is not an OS-level sandbox. Use a dedicated low-privilege test user with no wallet or production access.
## One shot
    bash qa/run-ledger-local.sh
## PM2
    pm2 start ecosystem.ledger-qa.config.cjs
    pm2 save
## Alternative nohup
    nohup bash qa/run-ledger-loop.sh >"$HOME/cybra-ledger-supervisor.log" 2>&1 </dev/null &
## Cron
Use the correct absolute paths and PATH for your device in crontab; example for Linux, adjust for Termux:
    */10 * * * * cd /absolute/path/cybra-node && /bin/bash qa/run-ledger-cron.sh
If PM2 or nohup holds the supervisor lock, Cron skips. Otherwise Cron runs a single pass. PM2/nohup waits 600 seconds between completed passes. Do not use both supervisors.
## Evidence
Each run records commit, exit code, test log and SHA256SUMS in the state directory. A successful run is offline evidence only; verify real adapters, trusted snapshots and recovery before promoting Golden Smart Dump or Ledger V1. No automated merge, deployment, production restore or financial operation. Retention and Hub UI import are pending.
