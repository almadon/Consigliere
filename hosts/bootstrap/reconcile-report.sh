#!/usr/bin/env bash
# Reports the outcome of a reconcile run: as a syslog line when RECONCILE_SYSLOG is set (hosts with no journal, i.e. Unraid), and through fleet-notify (the apprise role), when it is installed. Sourced by
# reconcile.sh; every function is best-effort and never changes the run's exit status.
#
# Messages are short on purpose: they are read on a phone. The full output stays in the run's log on the host.
#
#   FAILED run     -> a notification (tag alert): the failing task and the start of its error. The same failure is reported
#                     again only after RECONCILE_NOTIFY_REPEAT_SECS (default 6 hours).
#   repo host unreachable ("UNREACHABLE: <host>" in the log, from reconcile.sh) -> nothing until RECONCILE_NOTIFY_UNREACHABLE_AFTER runs in a row
#                     (default 2) could not connect, then "can't fetch updates" (tag alert), repeated like any failure.
# Only failures are sent unless a host asks for more (decision: an alert that needs no action trains people to ignore alerts):
#   run that fixes a reported failure -> "recovered" (tag info), only with RECONCILE_NOTIFY_RECOVERY=1
#   applied run that changed something -> how many changes and in which roles (tag info), only with RECONCILE_NOTIFY_CHANGES=1
#
# Needs: RUN_LOG (the run's captured output), RECONCILE_MODE, and a state directory (RECONCILE_STATE_DIR, default WORKDIR).

_notify() {  # _notify <tag> <title> <body>
  FLEET_NOTIFY_TAG="$1" timeout 30 fleet-notify "$2" "$(printf '%s' "$3" | cut -c1-900)" >/dev/null 2>&1 || echo "ALERT NOT SENT (fleet-notify failed): $2" >&2
}

# Where to send the run summary as syslog (host:port, TCP), for hosts with no journal for the log collector to read (Unraid): RECONCILE_SYSLOG in the environment, or
# a line RECONCILE_SYSLOG=192.0.2.10:1514 in the host's reconcile.env (re-read at every run, so changing it needs no container restart). Empty = nothing is sent.
_syslog_target() {
  local t="${RECONCILE_SYSLOG:-}" f
  if [ -z "$t" ]; then
    for f in "${CRED_DIR:+$(dirname "$CRED_DIR")/reconcile.env}" /etc/fleet-reconcile/reconcile.env; do
      [ -n "$f" ] && [ -r "$f" ] || continue
      t="$(sed -n 's/^RECONCILE_SYSLOG=//p' "$f" | tail -1 | tr -d "\"'")"
      [ -n "$t" ] && break
    done
  fi
  printf '%s' "$t"
}

# The run's "PLAY RECAP" line as one RFC 3164 syslog message, program fleet-reconcile, host name = this host's own (--uts host gives the Unraid container the server's name):
# in Loki it is {host_name="spire", unit="fleet-reconcile"}, which is what cmdr's reconcile status reads. A run that died before any recap is sent as failed=1.
syslog_recap() {  # syslog_recap <exit status>
  local rc="$1" log="${RUN_LOG:-}" t host line sev
  [ "${RECONCILE_MODE:-apply}" = check ] && return 0
  t="$(_syslog_target)"; [ -n "$t" ] || return 0
  host="$(hostname -s 2>/dev/null | tr '[:upper:]' '[:lower:]')"; [ -n "$host" ] || return 0
  line=""
  [ -f "$log" ] && line="$(sed 's/\x1b\[[0-9;]*m//g' "$log" | grep -E 'ok=[0-9]+ +changed=[0-9]+ +unreachable=[0-9]+ +failed=[0-9]+' | tail -1)"
  sev=14
  if [ "$rc" -ne 0 ]; then
    sev=11
    [ -n "$line" ] || line="$host : ok=0 changed=0 unreachable=0 failed=1 (no recap, exit status $rc)"
  fi
  [ -n "$line" ] || return 0
  local sh_timeout=(); command -v timeout >/dev/null 2>&1 && sh_timeout=(timeout 8)
  "${sh_timeout[@]}" bash -c 'exec 3<>"/dev/tcp/$0/$1" && printf "%s\n" "$2" >&3' "${t%:*}" "${t##*:}" \
    "<$sev>$(date '+%b %e %H:%M:%S') $host fleet-reconcile: $line" >/dev/null 2>&1 || true
}

# The failure in one line: "<task>: <the start of its error>", from the lines report_run picks out of the log.
_short_failure() {  # _short_failure <detail lines>
  local task msg
  task="$(printf '%s\n' "$1" | sed -n 's/^TASK \[\(.*\)\][ *]*$/\1/p' | head -n 1)"
  msg="$(printf '%s\n' "$1" | grep -m 1 -E 'fatal:|FAILED!|^ERROR' || true)"
  case "$msg" in
    *'"msg": "'*) msg="${msg#*\"msg\": \"}"; msg="${msg%%\", \"*}"; msg="${msg%\"\}}" ;;
  esac
  [ -n "$msg" ] || msg="$(printf '%s\n' "$1" | head -n 1)"
  [ "${#msg}" -le 160 ] || msg="${msg:0:157}..."
  printf '%s%s' "${task:+$task: }" "$msg"
}

# The roles named in a list of task names ("role : task"), at most three, then how many more.
_changed_areas() {  # _changed_areas <task names, one per line>
  printf '%s\n' "$1" | awk '
    NF { n = index($0, " : "); area = n ? substr($0, 1, n - 1) : $0
         if (area ~ /^(safe_apply|platform|load_secrets)$/) { helper[area] = 1; next }
         if (!(area in seen)) { seen[area] = 1; list[++count] = area } }
    END { if (!count) for (a in helper) list[++count] = a
          out = list[1]; for (i = 2; i <= count && i <= 3; i++) out = out ", " list[i]
          if (count > 3) out = out " and " count - 3 " more"; print out }'
}

report_run() {  # report_run <exit status>
  local rc="$1" log="${RUN_LOG:-}" state="${RECONCILE_STATE_DIR:-${WORKDIR:-/tmp}}/notify-state"
  syslog_recap "$rc" || true
  if ! command -v fleet-notify >/dev/null 2>&1; then
    [ "$rc" -eq 0 ] || echo "ALERT NOT SENT (fleet-notify is not installed): reconcile failed with exit status $rc" >&2
    return 0
  fi
  local now sig prev_sig prev_ts detail changed names unreachable="" misses=0 count="$state-unreachable"
  now="$(date +%s)"
  [ "$rc" -eq 0 ] || [ ! -f "$log" ] || unreachable="$(sed -n 's/^UNREACHABLE: //p' "$log" | tail -1)"
  if [ -n "$unreachable" ]; then
    [ ! -f "$count" ] || read -r misses <"$count" 2>/dev/null || true
    case "$misses" in '' | *[!0-9]*) misses=0 ;; esac
    misses=$((misses + 1))
    printf '%s\n' "$misses" >"$count" 2>/dev/null || true
    [ "$misses" -ge "${RECONCILE_NOTIFY_UNREACHABLE_AFTER:-2}" ] || return 0
  else
    rm -f "$count"
  fi
  if [ "$rc" -ne 0 ]; then
    detail="$(
      { [ -f "$log" ] && awk '/^TASK \[/{t=$0} /fatal:|FAILED!/{print t; print $0; exit} /^ERROR/{e=$0} END{if(e!="")print e}' "$log"; } 2>/dev/null |
        sed 's/\x1b\[[0-9;]*m//g' | head -4
    )"
    [ -n "$detail" ] || detail="exit status $rc (see the run log on the host)"
    [ -z "$unreachable" ] || detail="unreachable: $unreachable"
    sig="$(printf '%s' "$detail" | sha256sum | cut -c1-16)"
    prev_sig=""; prev_ts=0
    [ -f "$state" ] && read -r prev_sig prev_ts <"$state" 2>/dev/null || true
    if [ "$sig" = "$prev_sig" ] && [ $((now - ${prev_ts:-0})) -lt "${RECONCILE_NOTIFY_REPEAT_SECS:-21600}" ]; then
      return 0
    fi
    if [ -n "$unreachable" ]; then
      _notify alert "can't fetch updates" "Could not reach $unreachable, $misses run(s) in a row. Nothing was changed."
    else
      _notify alert "update FAILED" "$(_short_failure "$detail")"
    fi
    printf '%s %s\n' "$sig" "$now" >"$state" 2>/dev/null || true
    return 0
  fi
  if [ -f "$state" ]; then
    rm -f "$state"
    [ "${RECONCILE_NOTIFY_RECOVERY:-0}" != 1 ] || _notify info "update recovered" "The last run succeeded."
  fi
  [ "${RECONCILE_NOTIFY_CHANGES:-0}" = 1 ] || return 0
  [ "${RECONCILE_MODE:-apply}" = apply ] || return 0
  [ -f "$log" ] || return 0
  changed="$(sed -n 's/.*changed=\([0-9][0-9]*\).*/\1/p' "$log" | tail -1)"
  if [ "${changed:-0}" -gt 0 ]; then
    names="$(awk '/^==> Applying/{f=1} f&&/^TASK \[/{t=$0} f&&/^changed: /{print t}' "$log" |
      sed 's/\x1b\[[0-9;]*m//g; s/^TASK \[//; s/\][ *]*$//' | sort -u)"
    _notify info "$changed change(s) applied" "$([ -n "$names" ] && _changed_areas "$names" || echo "see the run log on the host")"
  fi
  return 0
}
