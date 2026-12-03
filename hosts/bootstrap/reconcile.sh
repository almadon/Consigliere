#!/usr/bin/env bash
# Replaces a bare `ansible-pull` with a two-repo reconciliation:
#
#   1. This framework repo (public, generic): the role library, a default
#      playbook, and a one-host inventory script. No secrets, no taxonomy,
#      nothing site-specific -- usable by anyone running their own fleet.
#   2. A private "fleet-config" repo (yours) that says what *you* want out of
#      the framework and holds your secrets. Under config/ it provides:
#        inventory/hosts.yml    REQUIRED  your host table: each host (by its
#                                         Tailscale hostname) and its values
#        inventory/groups.yml   REQUIRED  turns those values into groups
#        tags/<dim>/<value>.yml optional  what each util:/feat: tag runs (roles,
#                                         task files); overrides hosts/tags/
#        vars/group/, vars/host/ REQUIRED  variables; secrets are sops-encrypted
#        vars/routes/<host>.yml optional   that host's Traefik routes, kept apart from vars/host/
#        site.yml               optional  which roles run where (default: the
#                                         framework's hosts/site.yml)
#        roles/                 optional  your own site-specific roles/apps
#      (runbooks, stacks and the like also live there, but need no logic here.)
#      See consigliere-fleet-template/ for the expected shape.
#
# This script clones/updates both, assembles a throwaway run directory from
# them, and runs the playbook against *this host only* (each host reconciles
# itself). Run on a schedule via fleet-reconcile.timer, installed by
# bootstrap.sh. Every apply is preceded by a check pass that must succeed
# (RECONCILE_MODE=check for report-only; see below). Extra ansible-playbook flags
# can be passed through ANSIBLE_EXTRA_ARGS.
set -euo pipefail

# Unattended runs must never wait on a credentials prompt: the framework is public and
# the private repo uses a deploy key.
export GIT_TERMINAL_PROMPT=0

: "${FRAMEWORK_REPO_URL:?Set FRAMEWORK_REPO_URL to the git remote for this repo}"
FRAMEWORK_REPO_BRANCH="${FRAMEWORK_REPO_BRANCH:-}"   # empty = the remote default branch

: "${FLEET_CONFIG_REPO_URL:?Set FLEET_CONFIG_REPO_URL to your PRIVATE fleet-config repo}"
FLEET_CONFIG_REPO_BRANCH="${FLEET_CONFIG_REPO_BRANCH:-}"   # empty = the remote default branch

# Optional heartbeat so a host that fails or silently stops reconciling is
# noticed. HEARTBEAT_URL is pinged on success; HEARTBEAT_FAIL_URL on failure
# (defaults to "$HEARTBEAT_URL/fail", the healthchecks.io convention; for
# Uptime Kuma push monitors set both explicitly, e.g. ...?status=up and
# ...?status=down). Failures to ping never fail the run itself.
HEARTBEAT_URL="${HEARTBEAT_URL:-}"
HEARTBEAT_FAIL_URL="${HEARTBEAT_FAIL_URL:-${HEARTBEAT_URL:+$HEARTBEAT_URL/fail}}"
heartbeat() {
  [ -n "$1" ] || return 0
  curl -fsS -m 10 --retry 2 -o /dev/null "$1" || true
}
# Reporting through fleet-notify (the apprise role), when installed: see reconcile-report.sh.
# shellcheck source=hosts/bootstrap/reconcile-report.sh
source "$(dirname "${BASH_SOURCE[0]}")/reconcile-report.sh"
trap 'rc=$?; if [ "$rc" -eq 0 ]; then heartbeat "$HEARTBEAT_URL"; else heartbeat "$HEARTBEAT_FAIL_URL"; fi; sleep 1; report_run "$rc" || true' EXIT

WORKDIR="${RECONCILE_WORKDIR:-/opt/fleet-reconcile}"
FRAMEWORK_DIR="$WORKDIR/framework"
FLEET_CONFIG_DIR="$WORKDIR/fleet-config"
# Where, inside the private repo, the vars live: <subdir>/vars/group and
# <subdir>/vars/host (see consigliere-fleet-template/).
FLEET_CONFIG_SUBDIR="${FLEET_CONFIG_SUBDIR:-config}"

# Host-local credentials, installed once by bootstrap.sh -- never inside
# either repo. The deploy key is read-only access to the fleet-config repo
# only; age.key is this host's private key for decrypting its sops secrets.
CRED_DIR="${RECONCILE_CRED_DIR:-/etc/fleet-reconcile}"
DEPLOY_KEY="$CRED_DIR/deploy_key"
AGE_KEY_FILE="$CRED_DIR/age.key"

mkdir -p "$WORKDIR"
# Everything this run prints is also kept in $RUN_LOG, so a failure can be reported with its cause.
RUN_LOG="$WORKDIR/last-run.log"
: >"$RUN_LOG"
exec > >(tee -a "$RUN_LOG") 2>&1

# A git command that talks to a remote, tried again when it fails: most failures are a connection that works a minute later. When the last attempt still could not
# connect, an "UNREACHABLE: <host>" line is logged, which reconcile-report.sh counts instead of alerting at once. Any other failure (a refused key, a missing
# branch) is not marked and alerts as before.
net_git() {  # net_git <url> <git arguments>
  local url="$1" attempt=1 attempts="${RECONCILE_FETCH_ATTEMPTS:-3}" out rc host
  shift
  while :; do
    rc=0
    out="$(LC_ALL=C git "$@" 2>&1)" || rc=$?
    [ -z "$out" ] || printf '%s\n' "$out"
    [ "$rc" -ne 0 ] || return 0
    [ "$attempt" -lt "$attempts" ] || break
    echo "==> git failed (attempt $attempt of $attempts); trying again in ${RECONCILE_FETCH_RETRY_SECS:-20}s"
    sleep "${RECONCILE_FETCH_RETRY_SECS:-20}"
    attempt=$((attempt + 1))
  done
  if printf '%s' "$out" | grep -qiE 'could(n.t| not) (resolve|connect)|failed to connect|connection (timed out|refused|reset)|operation timed out|network is unreachable|no route to host|temporary failure in name resolution|returned error: 5[0-9][0-9]'; then
    host="${url#*://}"; host="${host#*@}"; host="${host%%[/:]*}"
    echo "UNREACHABLE: ${host:-the repository host}"
  fi
  return "$rc"
}

# An empty branch means "whatever the remote's default branch is", so a repo
# whose default is master or main works without configuration.
sync_repo() {
  local url="$1" branch="$2" dir="$3"
  if [ -d "$dir/.git" ]; then
    # Follow the configured URL (fixes a repo that was cloned from a wrong or old one).
    git -C "$dir" remote set-url origin "$url"
    net_git "$url" -C "$dir" fetch origin
    if [ -n "$branch" ]; then
      git -C "$dir" checkout "$branch"
      git -C "$dir" reset --hard "origin/$branch"
    else
      net_git "$url" -C "$dir" remote set-head origin --auto >/dev/null
      git -C "$dir" reset --hard origin/HEAD
    fi
  elif [ -n "$branch" ]; then
    net_git "$url" clone --branch "$branch" "$url" "$dir"
  else
    net_git "$url" clone "$url" "$dir"
  fi
}

echo "==> Syncing framework repo"
sync_repo "$FRAMEWORK_REPO_URL" "$FRAMEWORK_REPO_BRANCH" "$FRAMEWORK_DIR"

echo "==> Syncing private fleet-config repo"
# Uses the host-local deploy key if present (see bootstrap.sh); otherwise
# falls back to whatever git credentials the host already has.
if [ -f "$DEPLOY_KEY" ]; then
  # IdentitiesOnly so this key is used for nothing but this clone/fetch.
  export GIT_SSH_COMMAND="ssh -i $DEPLOY_KEY -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new"
fi
sync_repo "$FLEET_CONFIG_REPO_URL" "$FLEET_CONFIG_REPO_BRANCH" "$FLEET_CONFIG_DIR"
unset GIT_SSH_COMMAND

# Skip a run that has nothing to do: both repos are at the commits the last successful apply used, and that was less than RECONCILE_FULL_EVERY_SECS ago (0 or unset =
# never skip; the baseline role sets it on systemd hosts). A full run still happens at that interval, so drift is corrected, and whenever $WORKDIR/force-run exists
# (scripts/reconcile-now.sh creates it). A check run is never skipped. The state is written after a successful apply only, so a failed run is retried at once.
STATE_FILE="$WORKDIR/last-applied"
FINGERPRINT="$(git -C "$FRAMEWORK_DIR" rev-parse HEAD)-$(git -C "$FLEET_CONFIG_DIR" rev-parse HEAD)"
FORCED=0
if [ -e "$WORKDIR/force-run" ]; then FORCED=1; rm -f "$WORKDIR/force-run"; fi
# Did either repo move since the last successful apply? (Used below: a pass over the same commits that were already checked and applied needs no second check.)
REPOS_CHANGED=1
if [ -f "$STATE_FILE" ]; then
  read -r _fp _ <"$STATE_FILE" || true
  [ "${_fp:-}" = "$FINGERPRINT" ] && REPOS_CHANGED=0
fi
FULL_EVERY="${RECONCILE_FULL_EVERY_SECS:-0}"
if [ "${RECONCILE_MODE:-apply}" = apply ] && [ "$FORCED" = 0 ] && [ "$FULL_EVERY" -gt 0 ] && [ -f "$STATE_FILE" ]; then
  prev_fp=""; prev_ts=0
  read -r prev_fp prev_ts <"$STATE_FILE" || true
  if [ "$prev_fp" = "$FINGERPRINT" ] && [ $(($(date +%s) - ${prev_ts:-0})) -lt "$FULL_EVERY" ]; then
    echo "==> Nothing new in either repo since the last successful apply ($(( ($(date +%s) - prev_ts) / 60 )) min ago); skipping (a full run is forced every $((FULL_EVERY / 60)) min)"
    # A recap line so the run still shows up where the recap is read (cmdr, Loki).
    echo "$(hostname -s) : ok=0 changed=0 unreachable=0 failed=0 skipped=0 rescued=0 ignored=0 (unchanged, run skipped)"
    exit 0
  fi
fi

CONF="$FLEET_CONFIG_DIR/$FLEET_CONFIG_SUBDIR"
fail() { echo "ERROR: $1 (see consigliere-fleet-template/)" >&2; exit 1; }
[ -f "$CONF/inventory/hosts.yml" ] || fail "$CONF/inventory/hosts.yml not found -- the host table is required, otherwise no role beyond the baseline would ever match"
[ -f "$CONF/inventory/groups.yml" ] || fail "$CONF/inventory/groups.yml not found -- it turns the host table's values into groups and is required"
# Group vars are required (without them every role would run with no config).
# Per-host vars are optional: git can't track an empty directory, and a fleet
# with no per-host overrides is perfectly valid.
[ -d "$CONF/vars/group" ] || fail "$CONF/vars/group not found in the fleet-config repo"

echo "==> Assembling run directory"
RUN_DIR="$WORKDIR/run"
rm -rf "$RUN_DIR"
mkdir -p "$RUN_DIR"
ln -s "$CONF/vars/group" "$RUN_DIR/group_vars"
# Host names are case-insensitive: the inventory name is lowercase, so the host table's
# keys and the host_vars file names are lowercased into the run directory.
# Each host gets a host_vars/<name>/ directory (Ansible merges every file in it), holding its
# vars/host/<name>.yml (host settings) and its vars/routes/<name>.yml (Traefik routes, kept apart so
# the two can be edited and reviewed separately). vars/routes/<name>/*.yml (a directory of files) works too.
link_hostvars() {  # link_hostvars <dir> <prefix>
  [ -d "$1" ] || return 0
  for f in "$1"/*; do
    [ -e "$f" ] || continue
    b="$(basename "$f")"; n="$(printf '%s' "${b%.yml}" | tr '[:upper:]' '[:lower:]')"
    mkdir -p "$RUN_DIR/host_vars/$n"
    if [ -d "$f" ]; then
      for g in "$f"/*.yml; do [ -e "$g" ] && ln -s "$g" "$RUN_DIR/host_vars/$n/$2-$(basename "$g")"; done
    else
      ln -s "$f" "$RUN_DIR/host_vars/$n/$2.yml"
    fi
  done
}
mkdir "$RUN_DIR/host_vars"
link_hostvars "$CONF/vars/host" host
link_hostvars "$CONF/vars/routes" routes
python3 - "$CONF/inventory/hosts.yml" "$RUN_DIR/hosts.yml" <<'PY'
import sys, yaml
src, dst = sys.argv[1:3]
data = yaml.safe_load(open(src)) or {}
def lower_hosts(node):
    if isinstance(node, dict):
        for k, v in list(node.items()):
            if k == "hosts" and isinstance(v, dict):
                seen = {}
                for h in list(v):
                    lh = str(h).lower()
                    if lh in seen:
                        sys.exit(f"ERROR: hosts.yml lists '{h}' and '{seen[lh]}', the same name ignoring case")
                    seen[lh] = h
                node[k] = {str(h).lower(): v[h] for h in v}
            else:
                lower_hosts(v)
lower_hosts(data)
yaml.safe_dump(data, open(dst, "w"), sort_keys=False)
PY
# Per-host secrets (e.g. secrets/cw/<certificate>.yml): not loaded automatically;
# roles read only the files a host asked for, and can decrypt only its own.
EXTRA_VARS=()
if [ -d "$CONF/secrets" ]; then
  ln -s "$CONF/secrets" "$RUN_DIR/secrets"
  EXTRA_VARS=(-e "fleet_secrets_dir=$RUN_DIR/secrets")
fi
# Tag manifests (what each util:/feat: tag runs): your config/tags/ first, then the
# framework's hosts/tags/.
EXTRA_VARS+=(-e "{\"fleet_tags_dirs\": [\"$CONF/tags\", \"$FRAMEWORK_DIR/hosts/tags\"]}")
# Traefik routes kept one file per domain (the fleet repo's config/routes/<domain>.yml): see the fleet_routes lookup and the traefik_server role.
EXTRA_VARS+=(-e "{\"fleet_routes_dirs\": [\"$CONF/routes\"]}")
# RECONCILE_PLAYBOOK picks the entry playbook (default site.yml). The fleet's own file of that name, if it has one, wins over the framework's.
# RECONCILE_RUNTIME=container says Ansible runs inside a container on the host's Docker socket (Unraid, Alpine): `become` is off and only container roles run
# (hosts/platforms/, decision 19). Container hosts set up before that name was used have RECONCILE_PLAYBOOK=site-unraid.yml: it is now site.yml run that way.
PLAYBOOK_FILE="${RECONCILE_PLAYBOOK:-site.yml}"
RUNTIME="${RECONCILE_RUNTIME:-}"
if [ "$PLAYBOOK_FILE" = site-unraid.yml ] && [ ! -f "$CONF/site-unraid.yml" ]; then
  PLAYBOOK_FILE=site.yml; RUNTIME=container
  EXTRA_VARS+=(-e "platform_host=unraid")   # a platform_host in the host's vars.yml (ANSIBLE_EXTRA_ARGS, below) comes later and wins
fi
[ -z "$RUNTIME" ] || EXTRA_VARS+=(-e "platform_runtime=$RUNTIME")
if [ -f "$CONF/$PLAYBOOK_FILE" ]; then
  cp "$CONF/$PLAYBOOK_FILE" "$RUN_DIR/site.yml"
else
  cp "$FRAMEWORK_DIR/hosts/$PLAYBOOK_FILE" "$RUN_DIR/site.yml"
fi

if [ "${RECONCILE_PROFILE:-0}" = 1 ]; then
  export ANSIBLE_CALLBACKS_ENABLED="${ANSIBLE_CALLBACKS_ENABLED:+$ANSIBLE_CALLBACKS_ENABLED,}profile_tasks,timer"
fi

# Framework roles first; the fleet's own roles (if any) are also available.
# Collections newer than the operating system's Ansible bundle ships (hosts/requirements-hosts.yml). Installed under the work directory and put first in the collections path,
# only when that file changes (its checksum is the marker). A failed download is reported and the bundle's own copy is used: Galaxy being unreachable must not stop a reconcile.
COLLECTIONS_DIR="$WORKDIR/collections"
REQ_HOSTS="$FRAMEWORK_DIR/hosts/requirements-hosts.yml"
if [ -f "$REQ_HOSTS" ] && command -v ansible-galaxy >/dev/null 2>&1; then
  want="$(sha256sum "$REQ_HOSTS" | cut -d' ' -f1)"
  if [ "$(cat "$COLLECTIONS_DIR/.requirements.sha" 2>/dev/null || true)" != "$want" ]; then
    echo "==> Installing the collections the hosts need (hosts/requirements-hosts.yml)"
    if ansible-galaxy collection install -r "$REQ_HOSTS" -p "$COLLECTIONS_DIR" >/dev/null 2>&1; then
      echo "$want" > "$COLLECTIONS_DIR/.requirements.sha"
    else
      echo "WARNING: could not install the collections in hosts/requirements-hosts.yml; using the ones that came with Ansible" >&2
    fi
  fi
  [ -d "$COLLECTIONS_DIR/ansible_collections" ] && export ANSIBLE_COLLECTIONS_PATH="$COLLECTIONS_DIR${ANSIBLE_COLLECTIONS_PATH:+:$ANSIBLE_COLLECTIONS_PATH}"
fi
export ANSIBLE_ROLES_PATH="$FRAMEWORK_DIR/hosts/roles${CONF:+:$CONF/roles}"
export ANSIBLE_CONFIG="$FRAMEWORK_DIR/hosts/ansible.cfg"

# Secrets live in config/secrets/<kind>/<name>.yml, encrypted with sops to the age
# public keys of the hosts allowed to read them. This host can decrypt only the
# files it is a recipient of, using the private key in $AGE_KEY_FILE; the roles
# read just the ones they need (see the load_secrets role).
EXTRA_VARS+=(-e "fleet_age_key_file=$AGE_KEY_FILE")

# Inventory: this host (Tailscale name), the fleet's host table, then the rules
# that turn table values into groups. The table lists every host but the run is
# limited to this one.
SELF="$(python3 "$FRAMEWORK_DIR/hosts/inventory/tailscale_self.py" --name)"
INV_ARGS=(
  -i "$FRAMEWORK_DIR/hosts/inventory/tailscale_self.py"
  -i "$RUN_DIR/hosts.yml"
  -i "$CONF/inventory/groups.yml"
)
SELF_VARS="$(ansible-inventory "${INV_ARGS[@]}" --host "$SELF" 2>/dev/null || true)"
if ! grep -qE '"(util|feat)"' <<<"$SELF_VARS"; then
  echo "WARNING: '$SELF' has no entry (with util: or feat:) in inventory/hosts.yml -- only the baseline will run. The key must equal this host's Tailscale hostname." >&2
fi

echo "==> Running playbook"
cd "$RUN_DIR"
run_playbook() {
  # shellcheck disable=SC2086  # ANSIBLE_EXTRA_ARGS is intentionally word-split
  ansible-playbook \
    "${INV_ARGS[@]}" --limit "$SELF" \
    ${EXTRA_VARS[@]+"${EXTRA_VARS[@]}"} \
    ${ANSIBLE_EXTRA_ARGS:-} \
    "$@" site.yml
}

# RECONCILE_MODE=check  report drift only (--check --diff), change nothing.
# RECONCILE_MODE=apply  (default) check first, and only if that pass succeeds,
#                       apply. RECONCILE_PRECHECK picks when the check pass runs:
#                         auto (default) only when a repo moved since the last successful
#                                        apply (new commits are what could break); a
#                                        scheduled drift-correction pass over the same
#                                        commits goes straight to apply, which halves its time
#                         1              always
#                         0              never (bootstrap does, after you approved the
#                                        first check by hand)
# RECONCILE_PROFILE=1   print per-task timings (ansible's profile_tasks and timer) to find slow tasks.
case "${RECONCILE_MODE:-apply}" in
  check) echo "==> Check only"; run_playbook --check --diff ;;
  apply)
    case "${RECONCILE_PRECHECK:-auto}" in
      1) DO_PRECHECK=1 ;;
      0) DO_PRECHECK=0 ;;
      auto) DO_PRECHECK=$REPOS_CHANGED ;;
      *) echo "ERROR: RECONCILE_PRECHECK must be auto, 1 or 0" >&2; exit 2 ;;
    esac
    if [ "$DO_PRECHECK" = 1 ]; then
      echo "==> Pre-check (nothing is changed)"
      run_playbook --check --diff || { echo "ERROR: the pre-check failed; not applying" >&2; exit 1; }
    fi
    echo "==> Applying"
    run_playbook
    printf '%s %s\n' "$FINGERPRINT" "$(date +%s)" >"$STATE_FILE"
    ;;
  *) echo "ERROR: RECONCILE_MODE must be check or apply" >&2; exit 2 ;;
esac
