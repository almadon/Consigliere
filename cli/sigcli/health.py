"""`sigcli health`: collect read-only facts from each host and judge them.

The rule that shapes this file: **unknown is never shown as healthy.** Anything that could not be read becomes an
"unknown" finding with the reason, never silence.
"""
import calendar
import concurrent.futures
import os
import shlex
import time

OK, WARN, UNKNOWN, FAILING = "ok", "warning", "unknown", "failing"
RANK = {OK: 0, WARN: 1, UNKNOWN: 2, FAILING: 3}

PENDING_GRACE = 45 * 60      # a host this far behind a newer commit may simply not have run yet (hosts run about every 20 minutes)
STALE_AFTER = 8 * 3600       # a full apply is forced every 6 hours on systemd hosts, so an older one means runs stopped succeeding
CERT_FAIL_DAYS, CERT_WARN_DAYS = 7, 21
MULTI = ("unit_failed", "container_bad", "container_exited", "cert")


def probe_script():
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "probe.sh")) as fh:
        return fh.read()


def parse(text):
    """The probe's key=value lines. Keys in MULTI repeat and become lists; other output (ssh warnings) is ignored."""
    facts = {k: [] for k in MULTI}
    for line in text.splitlines():
        key, sep, value = line.partition("=")
        if not sep or not key.replace("_", "").isalnum() or not key.islower():
            continue
        if key in MULTI:
            facts[key].append(value)
        else:
            facts[key] = value
    return facts


def cert_days(not_after, now):
    """Days left from openssl's 'Mar  1 04:26:20 2027 GMT', or None if it cannot be read."""
    try:
        parts = not_after.split()
        month = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"].index(parts[0]) + 1
        hour, minute, second = (int(x) for x in parts[2].split(":"))
        end = calendar.timegm((int(parts[3]), month, int(parts[1]), hour, minute, second, 0, 0, 0))
    except (ValueError, IndexError):
        return None
    return int((end - now) // 86400)


def short(sha):
    return sha[:7] if sha else "?"


def _last_run(facts, add):
    state, result = facts.get("unit_state"), facts.get("unit_result")
    recap = facts.get("recap", "")
    bad_recap = bool(recap) and not all(part in recap.split() for part in ("unreachable=0", "failed=0"))
    if state is not None:                      # systemd knows how the last run ended
        if state in ("active", "activating"):
            add(OK, "an update run is in progress", key="run")
        elif result != "success" or state == "failed":
            add(FAILING, f"the last update run failed ({result or state})", key="run")
        return
    if "log_age" not in facts:
        add(UNKNOWN, "the last update run's log could not be read", key="run")
    elif bad_recap or facts.get("log_errors", "0") != "0":
        add(FAILING, "the last update run reported errors" + (f" ({recap})" if recap else ""), key="run")
    elif not recap:
        if int(facts["log_age"]) < 20 * 60:
            add(OK, "an update run appears to be in progress", key="run")
        else:
            add(UNKNOWN, "the last update run's log has no result", key="run")


def _versions(facts, heads, now, add):
    applied = facts.get("applied", "").split()
    if len(applied) != 2 or "-" not in applied[0] or not applied[1].isdigit():
        add(UNKNOWN, "no record of a successful apply on the host")
        return {}
    framework, fleet = applied[0].split("-", 1)
    age = now - int(applied[1])
    for label, have, head in (("framework", framework, heads.get("framework")), ("fleet", fleet, heads.get("fleet"))):
        if not head:
            add(UNKNOWN, f"could not read the {label} repo's main, so freshness is not known")
        elif have != head[0]:
            if now - head[1] < PENDING_GRACE:
                add(OK, f"{label} update pending: on {short(have)}, main is {short(head[0])}")
            else:
                add(FAILING, f"behind on {label}: on {short(have)}, main has been {short(head[0])} for "
                             f"{int((now - head[1]) // 60)} min")
    if age > STALE_AFTER:
        add(FAILING, f"no successful apply for {int(age // 3600)} hours")
    return {"framework": framework, "fleet": fleet, "applied_minutes_ago": int(age // 60)}


def judge(facts, entry, heads, now):
    """(status, findings, info) for one host. findings are (level, text); heads is {name: (sha, commit_time) or None}."""
    findings = []

    def add(level, text, key=None):
        findings.append((level, text))

    if facts.get("probe") != "1" or facts.get("probe_end") != "1":
        return UNKNOWN, [(UNKNOWN, "the check did not run to the end")], {}
    info = {}
    if facts.get("workdir") in (None, "none"):
        add(UNKNOWN, "no reconciler work folder found")
    else:
        _last_run(facts, add)
        info = _versions(facts, heads, now, add)

    if facts.get("units") == "ok":
        for unit in facts["unit_failed"]:
            add(FAILING, f"failed service: {unit}")
    elif facts.get("units") != "n/a":
        add(UNKNOWN, "services could not be listed")

    containers = facts.get("containers")
    if containers == "ok":
        for item in facts["container_bad"]:
            name, _, status = item.partition("|")
            add(FAILING, f"container {name}: {status}")
        for item in facts["container_exited"]:
            name, _, status = item.partition("|")
            add(WARN, f"container {name}: {status}")
    elif containers != "n/a" or "docker" in (entry.get("util") or []):
        add(UNKNOWN, "containers could not be listed")

    seen = {}
    for item in facts["cert"]:
        name, _, not_after = item.partition("|")
        seen[name] = cert_days(not_after, now)
    for name in entry.get("cert") or []:
        if name not in seen:
            add(UNKNOWN, f"certificate {name}: not found on the host")
    for name, days in sorted(seen.items()):
        if days is None:
            add(UNKNOWN, f"certificate {name}: its expiry could not be read")
        elif days < CERT_FAIL_DAYS:
            add(FAILING, f"certificate {name}: " + (f"{days} days left" if days >= 0 else "expired"))
        elif days < CERT_WARN_DAYS:
            add(WARN, f"certificate {name}: {days} days left")

    waiting = facts.get("alerts_waiting", "0")      # absent: the host keeps no alert queue
    if waiting == "error":
        add(UNKNOWN, "the alerts waiting to be sent could not be read")
    elif waiting != "0":
        add(WARN, f"{waiting} alert(s) not sent yet, waiting for a retry")

    status = max((level for level, _ in findings), key=RANK.get, default=OK)
    findings.sort(key=lambda f: -RANK[f[0]])
    return status, findings, info


def collect(names, table, remote, heads, jobs=6, now=None):
    """Probe hosts in parallel. remote is the fleet's connection module (tailnet() and ssh(ip, cmd, timeout))."""
    peers = remote.tailnet()
    command = "sh -c " + shlex.quote(probe_script())

    def one(name):
        peer = peers.get(name)
        if not peer or not peer.get("ip"):
            return name, UNKNOWN, [(UNKNOWN, "not on the tailnet")], {}
        if not peer.get("online"):
            return name, UNKNOWN, [(UNKNOWN, "offline on the tailnet")], {}
        rc, out = remote.ssh(peer["ip"], command, 90)
        facts = parse(out)
        if facts.get("probe_end") != "1":
            why = (out.strip().splitlines() or ["no output"])[-1][:160]
            return name, UNKNOWN, [(UNKNOWN, f"could not check the host (ssh exit {rc}): {why}")], {}
        status, findings, info = judge(facts, table.get(name) or {}, heads, now or time.time())
        return name, status, findings, info

    with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as pool:
        results = list(pool.map(one, names))
    return [{"host": n, "status": s, "findings": [{"level": lv, "text": t} for lv, t in f], **i} for n, s, f, i in results]


def exit_code(results):
    """0: nothing failing or unknown (warnings allowed). 1: something is failing. 3: nothing failing, but something unknown."""
    statuses = {r["status"] for r in results}
    if FAILING in statuses:
        return 1
    if UNKNOWN in statuses or not results:
        return 3
    return 0


def render(results):
    lines = []
    for r in sorted(results, key=lambda r: (-RANK[r["status"]], r["host"])):
        applied = f"  applied {r['applied_minutes_ago']} min ago" if "applied_minutes_ago" in r else ""
        lines.append(f"{r['status'].upper():8} {r['host']}{applied}")
        lines += [f"           - {f['text']}" for f in r["findings"]]
    count = {s: sum(1 for r in results if r["status"] == s) for s in (FAILING, UNKNOWN, WARN, OK)}
    lines.append("")
    lines.append(f"{len(results)} host(s): " + ", ".join(f"{n} {s}" for s, n in count.items()))
    return "\n".join(lines)
