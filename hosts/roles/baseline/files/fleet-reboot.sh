#!/bin/sh
# Managed by Ansible (hosts/roles/baseline) -- edits here get overwritten on the next reconciliation run.
# Run by fleet-reboot.timer: restarts this host when an installed update is waiting for a restart, and not otherwise. It waits for a reconcile run or an apt run to
# finish, and does not restart a host whose package database is half done. Only a restart it had to skip is reported.
set -u

REQUIRED="${REBOOT_REQUIRED_FILE:-/var/run/reboot-required}"
WAIT="${REBOOT_WAIT_SECS:-30}"
TRIES="${REBOOT_WAIT_TRIES:-120}"      # 120 x 30 s: an hour

skip() {
  echo "not rebooting: $1" >&2
  if command -v fleet-notify >/dev/null 2>&1; then
    FLEET_NOTIFY_TAG=alert fleet-notify "reboot skipped" "$1" || echo "ALERT NOT SENT (fleet-notify failed): reboot skipped" >&2
  fi
  exit 1
}

busy() {  # the first of these that is running; a oneshot service that is running reports "activating"
  for unit in fleet-reconcile.service apt-daily.service apt-daily-upgrade.service; do
    case "$(systemctl show "$unit" -p ActiveState --value 2>/dev/null)" in
      active | activating) echo "$unit"; return 0 ;;
    esac
  done
  return 1
}

[ -e "$REQUIRED" ] || { echo "no update is waiting for a restart"; exit 0; }
n=0
while unit="$(busy)"; do
  [ "$n" -lt "$TRIES" ] || skip "$unit was still running after waiting"
  sleep "$WAIT"
  n=$((n + 1))
done
audit="$(dpkg --audit 2>&1)" || skip "the package database could not be checked"
[ -z "$audit" ] || skip "dpkg reports unfinished packages (see: dpkg --audit)"
echo "an update is waiting for a restart: rebooting"
systemctl reboot || skip "systemctl reboot failed"
