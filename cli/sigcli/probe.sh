# Read-only facts about one host for `sigcli health`. POSIX sh (also Alpine's and Unraid's). It changes nothing.
# Every section either reports its facts or says it could not: the judge never treats a missing answer as healthy.
echo "probe=1"
work=""
for d in /opt/fleet-reconcile /opt/consigliere/work /mnt/user/appdata/consigliere/work; do
  [ -d "$d/fleet-config" ] && { work="$d"; break; }
done
echo "workdir=${work:-none}"
if [ -n "$work" ]; then
  [ -r "$work/last-applied" ] && echo "applied=$(head -n 1 "$work/last-applied")"
  if [ -r "$work/last-run.log" ]; then
    mt=$(stat -c %Y "$work/last-run.log" 2>/dev/null) && echo "log_age=$(( $(date +%s) - mt ))"
    recap=$(grep -E 'ok=[0-9]+ +changed=[0-9]+ +unreachable=[0-9]+ +failed=[0-9]+' "$work/last-run.log" | tail -n 1)
    [ -n "$recap" ] && echo "recap=$(printf '%s' "$recap" | sed -E 's/.*(ok=[0-9]+ +changed=[0-9]+ +unreachable=[0-9]+ +failed=[0-9]+).*/\1/')"
    echo "log_errors=$(grep -c '^ERROR:' "$work/last-run.log")"
  fi
fi
if command -v systemctl >/dev/null 2>&1 && systemctl cat fleet-reconcile.service >/dev/null 2>&1; then
  echo "unit_state=$(systemctl show fleet-reconcile -p ActiveState --value)"
  echo "unit_result=$(systemctl show fleet-reconcile -p Result --value)"
fi

if command -v systemctl >/dev/null 2>&1; then
  if out=$(systemctl --failed --no-legend --plain 2>/dev/null); then
    echo "units=ok"
    printf '%s\n' "$out" | awk 'NF {print "unit_failed=" $1}'
  else
    echo "units=error"
  fi
else
  echo "units=n/a"
fi

if command -v docker >/dev/null 2>&1; then
  if out=$(docker ps -a --format '{{.Names}}|{{.Status}}' 2>/dev/null); then
    echo "containers=ok"
    printf '%s\n' "$out" | awk -F'|' '
      $2 ~ /^Restarting|\(unhealthy\)|^Dead/ {print "container_bad=" $1 "|" $2; next}
      $2 ~ /^Exited/ && $2 !~ /^Exited \(0\)/ {print "container_exited=" $1 "|" $2}'
  else
    echo "containers=error"
  fi
else
  echo "containers=n/a"
fi

# Certificates this host was given (the framework's certwarden_agent writes <dir>/<name>/fullchain.pem).
for f in /opt/common/certs/*/fullchain.pem; do
  [ -r "$f" ] || continue
  n=$(basename "$(dirname "$f")")
  if command -v openssl >/dev/null 2>&1 && end=$(openssl x509 -enddate -noout -in "$f" 2>/dev/null); then
    echo "cert=$n|${end#notAfter=}"
  else
    echo "cert=$n|unreadable"
  fi
done
# Alerts that fleet-notify could not send and is retrying.
if [ -d /var/spool/fleet-notify ]; then
  if n=$(find /var/spool/fleet-notify -mindepth 1 -maxdepth 1 -type d -name 'm.*' 2>/dev/null); then
    echo "alerts_waiting=$(printf '%s' "$n" | grep -c .)"
  else
    echo "alerts_waiting=error"
  fi
fi
echo "probe_end=1"
