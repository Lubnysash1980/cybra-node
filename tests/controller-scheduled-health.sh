#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
ctl="$root/cybra-controller-v2.sh"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
export CYBRA_HOME="$tmp"
bash -n "$ctl"
for level in {1..7}; do
  plan=$(bash "$ctl" --plan-level "$level")
  enabled=$(sed -n 's/^enabled=//p' <<<"$plan")
  disabled=$(sed -n 's/^disabled=//p' <<<"$plan")
  [[ " $enabled " == *" cybra-api "* ]]
  for p in $disabled; do [[ " $enabled " != *" $p "* ]]; done
  if ((level <= 4)); then [[ " $disabled " == *" cybra-autogit "* ]]; fi
done
if bash "$ctl" --plan-level 8; then exit 1; fi
[[ ! -e "$tmp/.ctl.flock" ]]
mkdir -p "$tmp/bin" "$tmp/state"
export PATH="$tmp/bin:$PATH" PM2_TEST_LOG="$tmp/pm2.log"
cat > "$tmp/bin/pm2" <<'MOCK'
#!/usr/bin/env bash
printf '%s\n' "$*" >> "$PM2_TEST_LOG"
case "$1" in
jlist) printf '%s\n' '[{"name":"cybra-api","pm2_env":{"status":"online"}},{"name":"taxi-events","pm2_env":{"status":"online"}},{"name":"cybra-autogit","pm2_env":{"status":"stopped"}}]' ;;
stop) [[ "$2" == taxi-events ]] ;;
*) exit 90 ;;
esac
MOCK
chmod +x "$tmp/bin/pm2"
bash "$ctl" --force-level 1
grep -Fx 'stop taxi-events' "$PM2_TEST_LOG"
if grep -Eq '^restart |^start ' "$PM2_TEST_LOG"; then exit 1; fi
[[ $(cat "$tmp/.ctl.state") == 1 ]]
(
  flock -n 8
  set +e
  bash "$ctl" --force-level 2
  code=$?
  set -e
  [[ "$code" == 75 ]]
) 8>>"$tmp/.ctl.flock"
if bash "$ctl" --health; then exit 1; fi
node -e 'require("fs").writeFileSync(process.argv[1],JSON.stringify({generated_at:new Date().toISOString(),overall:{percent:100},health:{openid:{ok:true}},items:{"pm2:cybra-api":{color:"green"}}}))' "$tmp/state/manifest.json"
bash "$ctl" --health
node -e 'const fs=require("fs"),p=process.argv[1],m=JSON.parse(fs.readFileSync(p));m.generated_at="2000-01-01T00:00:00Z";fs.writeFileSync(p,JSON.stringify(m))' "$tmp/state/manifest.json"
if bash "$ctl" --health; then exit 1; fi
echo "Controller regression checks passed"
