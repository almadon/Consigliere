"""`sigcli reconcile`: ask hosts to update now instead of waiting for their timer, and say how it went.

The same rule as health: **a run whose result cannot be read is never reported as a success.** Everything a host sends is data; sigcli cleans it before printing.
"""
import concurrent.futures
import re
import shlex
import time

OK, FAILED, UNKNOWN, STARTED = "ok", "failed", "unknown", "started"

# Platforms reconciled by a long-lived container rather than systemd; mirrors the framework's hosts/platforms/ profiles.
CONTAINER_OS = {"unraid", "alpine"}
RECONCILER = "/opt/fleet-reconcile/framework/hosts/bootstrap/reconcile.sh"
RECAP = re.compile(r"ok=(\d+)\s+changed=(\d+)\s+unreachable=(\d+)\s+failed=(\d+)")
POLL = 8


def container_reconciled(entry):
    return str(entry.get("type", "")) == "unraid" or str(entry.get("os", "")).lower() in CONTAINER_OS


def keeping_status(command, lines):
    """A shell line that prints the last lines of command's output and exits with command's own status. A plain `command | tail` would exit with tail's."""
    return f"out=$({command} 2>&1); rc=$?; printf '%s\\n' \"$out\" | tail -n {int(lines)}; exit $rc"


def summarize(text):
    """(recap or None as {ok, changed, unreachable, failed}, names of changed tasks) from a run's output."""
    found = None
    for found in RECAP.finditer(text):
        pass
    recap = dict(zip(("ok", "changed", "unreachable", "failed"), map(int, found.groups()))) if found else None
    names, task = [], ""
    for line in text.splitlines():
        if line.startswith("TASK ["):
            task = re.sub(r"\][ *]*$", "", line[6:])
        elif line.startswith("changed: ") and task and task not in names:
            names.append(task)
    return recap, names


def judge(succeeded, text, check):
    """(state, note, changed task names) for a finished run. succeeded is what the host said about the exit status."""
    recap, names = summarize(text)
    counts = f"ok={recap['ok']} changed={recap['changed']} failed={recap['failed']}" if recap else "no recap found"
    if not succeeded or (recap and (recap["failed"] or recap["unreachable"])):
        return FAILED, counts, names
    if "(unchanged, run skipped)" in text:      # reconcile.sh says so when neither repo has moved
        return OK, "nothing new to apply", names
    if not recap:
        return UNKNOWN, "finished, but its output has no result", names
    return OK, ("check done: " if check else "") + counts, names


def one(entry, peer, remote, check, wait, timeout, sleep=time.sleep, clock=time.time):
    if not peer or not peer.get("ip"):
        return UNKNOWN, "not on the tailnet", []
    if not peer.get("online"):
        return UNKNOWN, "offline", []
    ip = peer["ip"]

    def started(rc, out):
        return (STARTED, "started, not waited for", []) if rc == 0 else (FAILED, f"could not start: {out[-120:]}", [])

    def finished(rc, out):
        if rc == 255:
            return UNKNOWN, f"could not read the result: {out[-120:]}", []
        return judge(rc == 0, out, check)

    if container_reconciled(entry):
        run = f"docker exec -e RECONCILE_MODE={'check' if check else 'apply'} consigliere-reconcile consigliere-loop once"
        if not wait:
            return started(*remote.ssh(ip, f"nohup sh -c {shlex.quote(run)} >/dev/null 2>&1 & echo started", timeout=90))
        return finished(*remote.ssh(ip, keeping_status(run, 5000), timeout=timeout))

    if check:
        # A check changes nothing, so it runs in this connection rather than through the service.
        run = f"env RECONCILE_MODE=check {RECONCILER}"
        line = f"set -a; . /etc/fleet-reconcile.env; set +a; {keeping_status(run, 5000)}"
        if not wait:
            return started(*remote.ssh(ip, f"nohup sh -c {shlex.quote(line)} >/dev/null 2>&1 & echo started", timeout=90))
        return finished(*remote.ssh(ip, line, timeout=timeout))

    # The host's own clock marks the start: journalctl reads a time in the host's time zone, not the admin's.
    rc, out = remote.ssh(ip, "date +%s; touch /opt/fleet-reconcile/force-run; systemctl start --no-block fleet-reconcile", timeout=90)
    first = out.splitlines()[0].strip() if out else ""
    if rc != 0 or not first.isdigit():
        return FAILED, f"could not start: {out[-120:]}", []
    if not wait:
        return STARTED, "started, not waited for", []
    deadline = clock() + timeout
    sleep(4)
    while clock() < deadline:
        rc, out = remote.ssh(ip, "systemctl is-active fleet-reconcile", timeout=60)
        if rc != 255 and out.strip() not in ("active", "activating"):      # 255: the connection failed, so ask again
            break
        sleep(POLL)
    else:
        return UNKNOWN, f"not seen to finish within {timeout}s", []
    rc, out = remote.ssh(ip, "systemctl show fleet-reconcile -p Result --value; "
                             f"journalctl -u fleet-reconcile --since @{first} --no-pager -o cat 2>/dev/null | tail -n 5000", timeout=240)
    if rc != 0:
        return UNKNOWN, f"finished, but its result could not be read: {out[-120:]}", []
    result, _, log = out.partition("\n")
    return judge(result.strip() == "success", log, check)


def collect(names, table, remote, check=False, wait=True, timeout=900, jobs=6, report=None):
    """Run hosts in parallel. report(result) is called as each finishes."""
    peers = remote.tailnet()

    def run(name):
        state, note, changed = one(table.get(name) or {}, peers.get(name), remote, check, wait, timeout)
        return {"host": name, "state": state, "note": note, "changed": changed}

    results = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as pool:
        for future in concurrent.futures.as_completed([pool.submit(run, n) for n in names]):
            result = future.result()
            results[result["host"]] = result
            if report:
                report(result)
    return [results[n] for n in names]


def exit_code(results):
    """0: every host succeeded or was started. 1: a run failed. 3: no failure, but a result is unknown."""
    states = {r["state"] for r in results}
    return 1 if FAILED in states else 3 if UNKNOWN in states or not results else 0


def line(result, check):
    text = f"  {result['host']:12} {result['state'].upper() if result['state'] != OK else 'ok':8} {result['note']}"
    if result["changed"]:
        text += f"\n               {'would change' if check else 'changed'}: " + "; ".join(result["changed"][:6])
    return text
