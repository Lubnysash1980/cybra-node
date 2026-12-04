# CYBRA on Android / Termux

This is the Android runtime path; GitHub Pages is optional and is not required for the node or local read-only catalog.

## Install once
1. In Termux: `pkg update && pkg install git nodejs python tar coreutils`
2. Clone the repository to `$HOME/CYBRA` (or set `CYBRA_HOME`).
3. Check out the branch configured in `CYBRA_BRANCH` (default: `feature/cybra-readonly-contract-catalog-20261128`).
4. Run: `bash ~/CYBRA/termux/install-termux.sh`

## What it configures
- PM2 process `cybra-github-sync`: checks GitHub every 900 seconds.
- Safe updater: makes a timestamped backup first, fetches the configured branch, and only fast-forwards. It refuses dirty or diverged worktrees; it never runs `git reset --hard`.
- PM2 process `cybra-web`: serves the static catalog locally at `http://127.0.0.1:8787`.
- PM2 state: saved with `pm2 save`.
- Termux:Boot hook: restores PM2 after Android boot and re-registers the updater.

## Android boot requirement
Install the separate **Termux:Boot** Android app from the same trusted Termux distribution source, open it once, then reboot. Android may still restrict background activity; exempt Termux from battery optimization if the OS stops it.

## Interactive menu
Run `bash ~/CYBRA/termux/cybra-menu.sh` to open the Termux menu. It provides PM2 status, manual GitHub sync, dashboard launch, sync logs, Git status, and dashboard restart. The menu is a local shell script; it does not depend on GitHub being online to display.

## Commands
- `pm2 status`
- `pm2 logs cybra-github-sync`
- `bash ~/CYBRA/termux/cybra-sync.sh`
- `pm2 restart cybra-web`
- `pm2 save`

## Safety
The updater will not overwrite uncommitted local edits. If the working tree is dirty, it creates a backup and stops. It does not upload secrets, wallet files, `.env`, or device state to GitHub. Never commit private keys or tokens.
