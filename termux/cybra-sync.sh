#!/data/data/com.termux/files/usr/bin/bash
# CYBRA Termux sync — safe fast-forward updates only.
set -Eeuo pipefail
ROOT="${CYBRA_HOME:-$HOME/CYBRA}"
BRANCH="${CYBRA_BRANCH:-feature/cybra-readonly-contract-catalog-20261128}"
REMOTE="${CYBRA_REMOTE:-origin}"
STATE="$HOME/.cybra"
LOG="$STATE/logs/github-sync.log"
BACKUPS="$HOME/CYBRA_BACKUPS/pre-git-update"
mkdir -p "$(dirname "$LOG")" "$BACKUPS"
log(){ printf '[%s] %s\n' "$(date -u +%FT%TZ)" "$*" | tee -a "$LOG"; }
fail(){ log "ERROR: $*"; exit 1; }
command -v git >/dev/null || fail "git missing; run: pkg install git"
command -v tar >/dev/null || fail "tar missing"
git -C "$ROOT" rev-parse --is-inside-work-tree >/dev/null 2>&1 || fail "Not a git checkout: $ROOT"
cd "$ROOT"
CURRENT="$(git branch --show-current)"
[ "$CURRENT" = "$BRANCH" ] || fail "Current branch is '$CURRENT', expected '$BRANCH'. Set CYBRA_BRANCH or checkout the expected branch."
# Preserve the working tree before touching Git. Never reset or force-push.
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
ARCHIVE="$BACKUPS/cybra-before-update-$STAMP.tar.gz"
tar -czf "$ARCHIVE" --exclude='./.git' --exclude='./node_modules' --exclude='./backups' --exclude='./logs' -C "$ROOT" . 2>>"$LOG" || fail "Backup failed; update cancelled."
sha256sum "$ARCHIVE" > "$ARCHIVE.sha256"
log "Backup created: $ARCHIVE"
if [ -n "$(git status --porcelain)" ]; then
  fail "Working tree has local changes. Backup exists; commit/stash changes before updating. No files changed."
fi
git remote get-url "$REMOTE" >/dev/null 2>&1 || fail "Remote '$REMOTE' is missing"
git fetch --prune "$REMOTE" "$BRANCH" >>"$LOG" 2>&1 || fail "git fetch failed"
LOCAL="$(git rev-parse HEAD)"
UPSTREAM="$(git rev-parse "$REMOTE/$BRANCH")"
if [ "$LOCAL" = "$UPSTREAM" ]; then log "Already up to date ($LOCAL)"; exit 0; fi
git merge-base --is-ancestor "$LOCAL" "$UPSTREAM" || fail "Branches diverged; refusing automatic merge/reset."
git merge --ff-only "$UPSTREAM" >>"$LOG" 2>&1 || fail "Fast-forward failed"
NEW="$(git rev-parse HEAD)"
log "UPDATED $LOCAL -> $NEW"
# Restart only the local read-only catalog server if it is managed by PM2.
if command -v pm2 >/dev/null 2>&1 && pm2 describe cybra-web >/dev/null 2>&1; then
  pm2 restart cybra-web >>"$LOG" 2>&1 || log "WARN: cybra-web restart failed; inspect pm2 logs cybra-web"
fi
exit 0
