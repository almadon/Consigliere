"""`sigcli survey`: what runs on each host, and what stands out about it (docs/fleet-adoption.md). Read-only.

Everything it finds is only *discovered*; the flags are a first assessment. As in health, **unknown is never shown as fine**: a host or a section that could
not be read is reported as such.
"""
import concurrent.futures
import os
import shlex

MOVING = ("latest", "next", "edge", "dev", "nightly", "main", "master", "stable", "beta")
SECTIONS = ("service", "timer", "cron", "listen", "container", "mount", "error")
LOCAL = ("127.", "[::1]", "::1", "[::ffff:127.")


def script():
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "survey.sh")) as fh:
        return fh.read()


def parse(text):
    facts = {k: [] for k in SECTIONS}
    for line in text.splitlines():
        key, sep, rest = line.partition("|")
        if not sep:
            continue
        if key in SECTIONS:
            facts[key].append(rest.split("|"))
        elif key in ("survey", "unsupported", "os", "reboot", "pending", "lists_age_hours", "auto_updates", "end"):
            facts[key] = rest.split("|")
    return facts


def image_pin(image):
    """'digest', 'version', or 'moving' (no tag, or a tag that is expected to change under the same name)."""
    if "@sha256:" in image or image.startswith("sha256:"):
        return "digest"
    last = image.rsplit("/", 1)[-1]
    tag = last.partition(":")[2]
    if not tag or tag.split("-")[0] in MOVING:
        return "moving"
    return "version"


def exposed(address):
    """Listening beyond this machine and not only on the tailnet (100.64.0.0/10 or Tailscale's IPv6 range)."""
    host = address.rsplit(":", 1)[0]
    if host.startswith(LOCAL) or "%lo" in host or host.lower().startswith("[fd7a:115c:a1e0"):
        return False
    parts = host.split(".")
    if len(parts) == 4 and parts[0] == "100" and parts[1].isdigit() and 64 <= int(parts[1]) <= 127:
        return False
    return True


def report(facts):
    """{status, containers, ports, flags, ...} from parsed facts."""
    if facts.get("end") != ["1"] or facts.get("survey") != ["1"]:
        return {"status": "unknown", "flags": ["the survey did not run to the end"]}
    if "unsupported" in facts:
        return {"status": "not surveyed", "flags": [f"not surveyed yet: {facts['unsupported'][0]}"]}
    flags = [f"could not read: {name}" for name in sorted({e[0] for e in facts["error"]})]
    containers = []
    for row in facts["container"]:
        if len(row) != 7:
            flags.append("could not read: a container")
            continue
        name, image, state, restart, health_state, project, folder = row
        item = {"name": name.lstrip("/"), "image": image, "state": state, "restart": restart or "no", "health": health_state,
                "pin": image_pin(image), "compose_project": project, "compose_dir": folder}
        containers.append(item)
    running = [c for c in containers if c["state"] == "running"]

    def names(items):
        return ", ".join(sorted(c["name"] for c in items))

    for label, items in (
        ("images on a moving tag", [c for c in containers if c["pin"] == "moving"]),
        ("running with no restart policy", [c for c in running if c["restart"] == "no"]),
        ("started outside Compose", [c for c in containers if not c["compose_project"]]),
        ("unhealthy or restarting", [c for c in containers if c["health"] == "unhealthy" or c["state"] == "restarting"]),
    ):
        if items:
            flags.append(f"{label}: {names(items)}")
    unpinned = sum(1 for c in containers if c["pin"] != "digest")
    if unpinned:
        flags.append(f"{unpinned} of {len(containers)} images are not pinned by digest")
    if containers:
        unchecked = sum(1 for c in running if not c["health"])
        if unchecked:
            flags.append(f"{unchecked} running container(s) have no health check")
    failed = sorted(s[0] for s in facts["service"] if s[-1] == "failed")
    if failed:
        flags.append("failed services: " + ", ".join(failed))
    if "reboot" in facts:
        flags.append("a restart is waiting")
    if facts.get("auto_updates") != ["on"]:
        flags.append("automatic security updates are off")
    pending = facts.get("pending")
    if pending and pending[0] != "0":
        flags.append(f"{pending[0]} package update(s) pending, {pending[1]} from a security source")
    age = facts.get("lists_age_hours")
    if not age or int(age[0]) > 72:
        flags.append("package lists are older than 3 days, so pending updates may be missed")
    ports = sorted({(row[0], row[1], row[2] if len(row) > 2 else "") for row in facts["listen"] if len(row) > 1})
    public = [f"{proto} {address.rsplit(':', 1)[1]} ({program or '?'})" for proto, address, program in ports if exposed(address)]
    if public:
        flags.append("listening on all or public addresses: " + ", ".join(sorted(set(public))))
    return {
        "status": "incomplete" if facts["error"] else "surveyed",
        "os": " ".join(facts.get("os", [])),
        "containers": containers,
        "mounts": [dict(zip(("container", "type", "source", "writable"), [row[0].lstrip("/"), *row[1:]])) for row in facts["mount"] if len(row) == 4],
        "services": sorted(s[0] for s in facts["service"]),
        "timers": sorted(t[0] for t in facts["timer"]),
        "cron": sorted(c[0] for c in facts["cron"]),
        "listening": [{"protocol": p, "address": a, "program": n} for p, a, n in ports],
        "flags": flags,
    }


def collect(names, remote, jobs=6):
    peers = remote.tailnet()
    command = "sh -c " + shlex.quote(script())

    def one(name):
        peer = peers.get(name)
        if not peer or not peer.get("ip"):
            return {"host": name, "status": "unknown", "flags": ["not on the tailnet"]}
        if not peer.get("online"):
            return {"host": name, "status": "unknown", "flags": ["offline on the tailnet"]}
        rc, out = remote.ssh(peer["ip"], command, 180)
        facts = parse(out)
        if facts.get("end") != ["1"]:
            why = (out.strip().splitlines() or ["no output"])[-1][:160]
            return {"host": name, "status": "unknown", "flags": [f"could not survey the host (ssh exit {rc}): {why}"]}
        return {"host": name, **report(facts)}

    with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as pool:
        return list(pool.map(one, names))


def exit_code(results):
    """0: every host was surveyed in full. 3: something could not be read. The flags themselves do not fail the command."""
    return 0 if results and all(r["status"] == "surveyed" for r in results) else 3


def render(results):
    lines = []
    for r in sorted(results, key=lambda r: r["host"]):
        counts = ""
        if "containers" in r:
            counts = f"  {len(r['containers'])} containers, {len(r['services'])} services, {len(r['timers'])} timers"
        lines.append(f"{r['host']}  [{r['status']}]{counts}")
        lines += [f"  - {flag}" for flag in r["flags"]]
    done = sum(1 for r in results if r["status"] == "surveyed")
    lines += ["", f"{len(results)} host(s), {done} surveyed in full. Nothing was changed. --json has every item."]
    return "\n".join(lines)
