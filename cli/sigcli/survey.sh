# Read-only inventory of one host for `sigcli survey`. POSIX sh. It changes nothing, and it never reads environment values or file contents that could hold a secret.
# One fact per line, fields separated by "|". A section that could not be read says so ("error|<section>"), so the report never takes silence for "nothing there".
echo "survey|1"
if [ -f /etc/unraid-version ]; then echo "unsupported|unraid"; echo "end|1"; exit 0; fi
if ! command -v systemctl >/dev/null 2>&1 || ! command -v apt-get >/dev/null 2>&1; then echo "unsupported|not a Debian or Ubuntu systemd host"; echo "end|1"; exit 0; fi
( . /etc/os-release && echo "os|$ID|${VERSION_ID:-}" )
[ -e /var/run/reboot-required ] && echo "reboot|waiting"

# Pending upgrades as of the last `apt update` the host did by itself; nothing is refreshed here.
if out=$(apt-get -s -o Debug::NoLocking=true upgrade 2>/dev/null); then
  echo "pending|$(printf '%s\n' "$out" | grep -c '^Inst ')|$(printf '%s\n' "$out" | grep '^Inst ' | grep -ci security)"
else
  echo "error|packages"
fi
stamp=$(stat -c %Y /var/lib/apt/periodic/update-success-stamp /var/lib/apt/lists 2>/dev/null | sort -rn | head -n 1)
[ -n "$stamp" ] && echo "lists_age_hours|$(( ($(date +%s) - stamp) / 3600 ))"
if apt-config dump 2>/dev/null | grep -q 'APT::Periodic::Unattended-Upgrade "1"' && dpkg-query -W -f='${Status}' unattended-upgrades 2>/dev/null | grep -q 'ok installed'; then
  echo "auto_updates|on"
else
  echo "auto_updates|off"
fi

if out=$(systemctl list-units --type=service --state=running,failed --no-legend --plain 2>/dev/null); then
  printf '%s\n' "$out" | awk 'NF {print "service|" $1 "|" $3}'
else
  echo "error|services"
fi
if out=$(systemctl list-timers --all --no-legend --plain 2>/dev/null); then
  printf '%s\n' "$out" | awk 'NF {for (i = 1; i <= NF; i++) if ($i ~ /\.timer$/) print "timer|" $i}'
else
  echo "error|timers"
fi
for f in /etc/cron.d/* /etc/cron.daily/* /etc/cron.weekly/* /etc/cron.monthly/*; do [ -f "$f" ] && echo "cron|$f"; done
if command -v crontab >/dev/null 2>&1; then
  n=$(crontab -l 2>/dev/null | grep -cvE '^[[:space:]]*(#|$)')
  [ "$n" -gt 0 ] && echo "cron|root's crontab ($n lines)"
fi

if command -v ss >/dev/null 2>&1 && out=$(ss -H -tulnp 2>/dev/null); then
  printf '%s\n' "$out" | awk '{p = ""; if (match($0, /\(\("[^"]+"/)) p = substr($0, RSTART + 3, RLENGTH - 4); print "listen|" $1 "|" $5 "|" p}'
else
  echo "error|ports"
fi

if command -v docker >/dev/null 2>&1; then
  if ids=$(docker ps -aq 2>/dev/null); then
    for id in $ids; do
      # Only these fields are asked for: never .Config.Env.
      docker inspect -f 'container|{{.Name}}|{{.Config.Image}}|{{.State.Status}}|{{.HostConfig.RestartPolicy.Name}}|{{if .State.Health}}{{.State.Health.Status}}{{end}}|{{index .Config.Labels "com.docker.compose.project"}}|{{index .Config.Labels "com.docker.compose.project.working_dir"}}' "$id" 2>/dev/null || echo "error|containers"
      docker inspect -f '{{$n := .Name}}{{range .Mounts}}mount|{{$n}}|{{.Type}}|{{if .Name}}{{.Name}}{{else}}{{.Source}}{{end}}|{{.RW}}{{println}}{{end}}' "$id" 2>/dev/null || echo "error|mounts"
    done
  else
    echo "error|containers"
  fi
fi
echo "end|1"
