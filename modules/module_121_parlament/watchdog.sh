#!/data/data/com.termux/files/usr/bin/bash
# CYBRA Parliament watchdog v2 — справжній daemon
HERE="$(cd "$(dirname "$0")" && pwd)"
H="${CYBRA_ROOT:-$(cd "$HERE/../.." && pwd)}"
export CYBRA_ROOT="$H"
D="$H/modules/module_121_parlament"
PID="$H/run/parlament.pid"
LOG="$H/logs/parlament.log"
INTERVAL="${PARLAMENT_INTERVAL:-900}"
REPORT_EVERY="${PARLAMENT_REPORT_EVERY:-8}"
mkdir -p "$H/run" "$H/logs"

running(){ [ -f "$PID" ] && kill -0 "$(cat "$PID" 2>/dev/null)" 2>/dev/null; }

# Функція одного циклу — викликається як окремий bash процес
run_cycle(){
  local i="$1"
  {
    echo "[$(date -u +%Y-%m-%dT%H:%M:%SZ)] цикл $i"
    # Default mode is diagnostic-only. Mutating workflows require explicit opt-in.
    python3 "$D/health.py" check 2>&1
    python3 "$D/controller_gate.py" check 2>&1
    python3 "$D/todo.py" json 2>&1
    if [ "${PARLAMENT_ALLOW_MUTATIONS:-0}" = "1" ]; then
      echo "[WARN] PARLAMENT_ALLOW_MUTATIONS=1 — running legacy automation"
      python3 "$D/executor.py" auto 2>&1
      python3 "$D/executor.py" apply 2>&1
      python3 "$D/progress.py" tick 2>&1
      python3 "$D/orchestrator.py" run 2>&1
      python3 "$D/evolve.py" run 2>&1
      [ -f "$H/modules/module_390_src/src.py" ] && python3 "$H/modules/module_390_src/src.py" cycle 2>&1
      [ -f "$H/modules/module_390_src/cascade.py" ] && python3 "$H/modules/module_390_src/cascade.py" rotate 2>&1
      [ -f "$H/modules/module_330_selfheal/engine.py" ] && python3 "$H/modules/module_330_selfheal/engine.py" cycle 2>&1
      python3 "$D/completion.py" run 2>&1
      python3 "$D/sync.py" sync 2>&1
      if [ $((i % REPORT_EVERY)) -eq 0 ]; then python3 "$D/telegram_report.py" 2>&1; fi
    fi
    if [ $((i % 2)) -eq 0 ]; then
      python3 "$D/self_audit.py" 2>&1
    fi
    echo "── кінець циклу $i ──"
  } >> "$LOG" 2>&1
  # ротація
  if [ -f "$LOG" ] && [ "$(wc -c < "$LOG")" -gt 1000000 ]; then
    tail -2000 "$LOG" > "$LOG.tmp" && mv "$LOG.tmp" "$LOG"
  fi
}

daemon_loop(){
  local i=0
  while :; do
    i=$((i+1))
    run_cycle "$i"
    sleep "$INTERVAL"
  done
}

case "${1:-status}" in
  start)
    if running; then
      echo "вже працює (PID $(cat $PID))"
      exit 0
    fi
    # прямий запуск daemon_loop у фоні
    nohup bash "$0" daemon </dev/null >>"$LOG" 2>&1 &
    echo $! > "$PID"
    sleep 3
    if running; then
      echo "parlament watchdog PID $(cat $PID), інтервал ${INTERVAL}s"
    else
      echo "✗ не запустився"
      tail -20 "$LOG" 2>/dev/null
      rm -f "$PID"
    fi
    ;;
  daemon)
    echo $$ > "$PID"
    # щоб при виході прибрати pid
    trap 'rm -f "$PID"; exit 0' INT TERM EXIT
    daemon_loop
    ;;
  stop)
    if running; then
      target_pid="$(cat "$PID" 2>/dev/null)"
      kill "$target_pid" 2>/dev/null
      for _ in 1 2 3 4 5 6 7 8 9 10; do
        kill -0 "$target_pid" 2>/dev/null || break
        sleep 1
      done
      if kill -0 "$target_pid" 2>/dev/null; then
        kill -9 "$target_pid" 2>/dev/null
      fi
      rm -f "$PID"
      echo "зупинено"
    else
      rm -f "$PID"
      echo "не працював"
    fi
    ;;
  status)
    if running; then
      echo "● працює PID $(cat $PID)"
    else
      echo "○ не працює"
    fi
    ;;
  log)
    tail -${2:-40} "$LOG"
    ;;
  once)
    run_cycle "manual-$(date +%s)"
    echo "цикл виконано, див. $LOG"
    ;;
esac
