#!/usr/bin/env bash
# CYBRA Controller v2 — 7 рівнів
set -u

CYBRA_DIR="${CYBRA_HOME:-$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)}"
STATE_FILE="$CYBRA_DIR/.ctl.state"
LOG_FILE="$CYBRA_DIR/.ctl.log"
SAMPLE_DIR="$CYBRA_DIR/.samples"
LOCK_FILE="$CYBRA_DIR/.ctl.flock"

FAST_INTERVAL=2
SLOW_WINDOW=5
SNAP_THRESHOLD=40
RECOVERY_STEP=10

# Групи процесів (підлаштовано під цей пристрій)
CORE_PROCS="cybra-api cybra-monolith redis"
HIGH_PROCS="taxi-events level-tracker menu-worker parliament"
MED_PROCS="cybra-openid cybra-openid-health cybra-pool cybra-brain cybra-metrics"
LOW_PROCS="cybra-autogit mock-ai"
ALL_PROCS="$CORE_PROCS $HIGH_PROCS $MED_PROCS $LOW_PROCS"



log() { echo "[$(date '+%H:%M:%S')] $*" | tee -a "$LOG_FILE"; }

sampler_ram() {
    while true; do
        free | awk '/Mem:/ {printf "%.0f\n", ($3/$2)*100}' > "$SAMPLE_DIR/ram.$$"
        mv "$SAMPLE_DIR/ram.$$" "$SAMPLE_DIR/ram"; sleep "$FAST_INTERVAL"
    done
}
sampler_cpu() {
    while true; do
        local load=$(awk '{print $1}' /proc/loadavg); local cores=$(nproc)
        awk -v l="$load" -v c="$cores" 'BEGIN {printf "%.2f\n", l/c}' > "$SAMPLE_DIR/cpu.$$"
        mv "$SAMPLE_DIR/cpu.$$" "$SAMPLE_DIR/cpu"; sleep "$FAST_INTERVAL"
    done
}
sampler_io() {
    while true; do
        local iow=$(awk '/^cpu / {print $6}' /proc/stat); sleep 1
        local iow2=$(awk '/^cpu / {print $6}' /proc/stat)
        local t1=$(awk '/^cpu / {s=0; for(i=2;i<=11;i++) s+=$i; print s}' /proc/stat); sleep 1
        local t2=$(awk '/^cpu / {s=0; for(i=2;i<=11;i++) s+=$i; print s}' /proc/stat)
        local dio=$(( iow2 - iow )); local dt=$(( t2 - t1 ))
        [ "$dt" -gt 0 ] && echo "$(( dio * 100 / dt ))" > "$SAMPLE_DIR/io.$$" || echo 0 > "$SAMPLE_DIR/io.$$"
        mv "$SAMPLE_DIR/io.$$" "$SAMPLE_DIR/io"; sleep "$FAST_INTERVAL"
    done
}

push_history() {
    echo "$2" >> "$SAMPLE_DIR/$1.hist"
    tail -n "$SLOW_WINDOW" "$SAMPLE_DIR/$1.hist" > "$SAMPLE_DIR/$1.tmp" && mv "$SAMPLE_DIR/$1.tmp" "$SAMPLE_DIR/$1.hist"
}
avg_history() { awk '{s+=$1; n++} END {if (n>0) printf "%.0f", s/n; else print 0}' "$SAMPLE_DIR/$1.hist"; }

calc_level_from() {
    local ram=$1 cpu=$2 io=$3
    local score=$(( ram + io * 2 + $(awk -v c="$cpu" 'BEGIN{printf "%d", c*30}') ))
    if   [ "$score" -ge 120 ]; then echo 1
    elif [ "$score" -ge 100 ]; then echo 2
    elif [ "$score" -ge 80 ];  then echo 3
    elif [ "$score" -ge 60 ];  then echo 4
    elif [ "$score" -ge 40 ];  then echo 5
    elif [ "$score" -ge 20 ];  then echo 6
    else echo 7; fi
}

groups_for_level() {
    case "$1" in
        1) ENABLED="$CORE_PROCS"; DISABLED="$HIGH_PROCS $MED_PROCS $LOW_PROCS" ;;
        2) ENABLED="$CORE_PROCS $HIGH_PROCS"; DISABLED="$MED_PROCS $LOW_PROCS" ;;
        3|4) ENABLED="$CORE_PROCS $HIGH_PROCS $MED_PROCS"; DISABLED="$LOW_PROCS" ;;
        5|6|7) ENABLED="$ALL_PROCS"; DISABLED="" ;;
        *) return 2 ;;
    esac
}

# Plans are side-effect free and can be tested without PM2 or credentials.
if [ "${1:-}" = "--plan-level" ]; then
    [ "$#" -eq 2 ] && groups_for_level "$2" || exit 2
    printf 'enabled=%s\ndisabled=%s\n' "$ENABLED" "$DISABLED"
    exit 0
fi

# Read-only scheduled check: no PM2 daemon creation, restarts or secret loading.
if [ "${1:-}" = "--health" ]; then
    exec node -e '
      const fs = require("node:fs"), p = require("node:path");
      try {
        const m = JSON.parse(fs.readFileSync(p.join(process.argv[1], "state", "manifest.json"), "utf8"));
        const age = Date.now() - Date.parse(m.generated_at);
        if (!Number.isFinite(age) || age < 0 || age > 120000 ||
            !Number.isFinite(m.overall?.percent) || m.overall.percent < 97 ||
            m.overall.percent > 100 || m.health?.openid?.ok !== true ||
            !Object.entries(m.items || {}).filter(([k]) => k.startsWith("pm2:")).length ||
            Object.entries(m.items || {}).some(([k,v]) => k.startsWith("pm2:") && v?.color !== "green")) throw Error();
        console.log("CYBRA manifest: fresh and required service checks green");
      } catch { console.error("CYBRA health: missing, stale or unhealthy manifest"); process.exitCode = 1; }
    ' "$CYBRA_DIR"
fi

if [ "$#" -ne 0 ]; then
    [ "$#" -eq 2 ] && [ "$1" = "--force-level" ] && groups_for_level "$2" || exit 2
fi
command -v flock >/dev/null && command -v pm2 >/dev/null && command -v node >/dev/null || {
    echo "Required tools: flock, pm2, node" >&2; exit 1;
}
umask 077
mkdir -p "$SAMPLE_DIR" || exit 1
# Keep the lock inode; never unlink it. All mutating entrypoints share it.
exec 9>>"$LOCK_FILE" || exit 1
flock -n 9 || { echo "CYBRA controller already owns lock" >&2; exit 75; }

apply_level() {
    local level=$1 p status failed=0 inventory
    groups_for_level "$level" || return 2
    # Only manage services already registered in this PM2 instance.
    inventory=$(pm2 jlist 9>&-) || return 1
    inventory=$(printf '%s' "$inventory" | node -e '
      const fs=require("node:fs");
      try {
        const rows=JSON.parse(fs.readFileSync(0,"utf8"));
        if(!Array.isArray(rows)) throw Error();
        for(const row of rows) {
          const n=row.name, s=row.pm2_env?.status;
          if(typeof n==="string" && /^[a-zA-Z0-9_-]+$/.test(n) &&
             typeof s==="string" && /^[a-zA-Z0-9_-]+$/.test(s))
            console.log(n+" "+s);
        }
      } catch { process.exitCode=1; }
    ' 9>&-) || return 1
    for p in $DISABLED; do
        status=$(printf '%s\n' "$inventory" | awk -v p="$p" '$1==p{print $2;exit}')
        if [ -n "$status" ] && [ "$status" != stopped ]; then
            pm2 stop "$p" 9>&- || failed=1
        fi
    done
    [ "$failed" -eq 0 ] || return 1
    for p in $ENABLED; do
        status=$(printf '%s\n' "$inventory" | awk -v p="$p" '$1==p{print $2;exit}')
        if [ "$status" = stopped ] || [ "$status" = errored ]; then
            pm2 restart "$p" 9>&- || { failed=1; continue; }
            sleep "$RECOVERY_STEP" 9>&-
        elif [ -z "$status" ]; then
            log "Not registered: $p"
        fi
    done
    [ "$failed" -eq 0 ] || return 1
    printf '%s\n' "$level" > "$STATE_FILE.tmp" && mv "$STATE_FILE.tmp" "$STATE_FILE"
}

if [ "${1:-}" = "--force-level" ]; then
    apply_level "$2"
    exit $?
fi
[ -f "$STATE_FILE" ] || echo 4 > "$STATE_FILE"
cleanup() {
    local pid
    for pid in $(jobs -pr); do kill "$pid" 2>/dev/null || true; done
    wait 2>/dev/null || true
    log "CTL v2 stop"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

log "▶️ CTL v2 старт"
sampler_ram 9>&- & sampler_cpu 9>&- & sampler_io 9>&- &

while true; do
    RAM=$(cat "$SAMPLE_DIR/ram" 2>/dev/null || echo 0)
    CPU=$(cat "$SAMPLE_DIR/cpu" 2>/dev/null || echo 0)
    IO=$(cat "$SAMPLE_DIR/io" 2>/dev/null || echo 0)
    push_history ram "$RAM"; push_history cpu "$CPU"; push_history io "$IO"
    AVG_RAM=$(avg_history ram); AVG_CPU=$(avg_history cpu); AVG_IO=$(avg_history io)
    LEVEL_NOW=$(calc_level_from "$RAM" "$CPU" "$IO")
    LEVEL_AVG=$(calc_level_from "$AVG_RAM" "$AVG_CPU" "$AVG_IO")
    LEVEL_CUR=$(cat "$STATE_FILE")
    DELTA_RAM=$(( RAM - AVG_RAM )); [ "$DELTA_RAM" -lt 0 ] && DELTA_RAM=$(( -DELTA_RAM ))
    SNAP=0
    [ "$AVG_RAM" -gt 0 ] && [ $(( DELTA_RAM * 100 / AVG_RAM )) -ge "$SNAP_THRESHOLD" ] && SNAP=1
    if [ "$SNAP" -eq 1 ] && [ "$LEVEL_NOW" != "$LEVEL_CUR" ]; then
        log "⚡ SNAP: RAM ${AVG_RAM}→${RAM}%, L$LEVEL_CUR→L$LEVEL_NOW"
        apply_level "$LEVEL_NOW" || log "Level transition failed"
    elif [ "$LEVEL_AVG" != "$LEVEL_CUR" ]; then
        log "🔀 SMOOTH: L$LEVEL_CUR→L$LEVEL_AVG (ram=$AVG_RAM cpu=$AVG_CPU io=$AVG_IO)"
        apply_level "$LEVEL_AVG" || log "Level transition failed"
    fi
    sleep "$FAST_INTERVAL"
done
