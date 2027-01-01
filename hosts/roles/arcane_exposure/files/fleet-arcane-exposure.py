#!/usr/bin/env python3
"""Arcane exposure report (Managed by Ansible, hosts/roles/arcane_exposure).

Asks the Arcane manager which container ports every environment (host) publishes, and reports any port that is reachable from outside
(bound to all interfaces, or to a public address) and not declared for that host. New findings are sent with fleet-notify once, repeated
while they persist (repeat_days), and optionally a note is sent when one is gone. Read-only: it only calls GET endpoints.

  fleet-arcane-exposure            run, notify, exit 1 when there are findings
  fleet-arcane-exposure --print    show the findings, no state change, no notification
"""
import ipaddress
import json
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request

CONFIG = "/etc/fleet-arcane-exposure.json"
KEYFILE = "/etc/fleet-arcane-exposure.key"
STATE = "/var/lib/fleet-arcane-exposure/state.json"
TAILSCALE = ipaddress.ip_network("100.64.0.0/10")


def get(base, key, path, query=""):
    req = urllib.request.Request(f"{base}/api{path}{query}", headers={"X-API-Key": key, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise SystemExit(f"the manager answered HTTP {e.code} to GET {path}" + (" (the key is refused or lacks read permission)" if e.code in (401, 403) else ""))
    except (urllib.error.URLError, TimeoutError) as e:
        raise SystemExit(f"could not reach the manager at {base} ({e})")


def pages(base, key, path):
    start, out = 0, []
    while True:
        r = get(base, key, path, f"?start={start}&limit=200")
        out += r.get("data") or []
        pg = r.get("pagination") or {}
        total = pg.get("totalItems", pg.get("total", len(out)))
        if not r.get("data") or len(out) >= total:
            return out
        start = len(out)


def reachable_from_outside(host_ip):
    """True when a published port can be reached from beyond the host: all interfaces, or an address that is not loopback/private/Tailscale."""
    if host_ip in ("", "0.0.0.0", "::", "[::]", None):
        return True
    try:
        ip = ipaddress.ip_address(host_ip.strip("[]"))
    except ValueError:
        return True
    return not (ip.is_loopback or ip.is_private or ip.is_link_local or ip in TAILSCALE)


def notify(title, body):
    exe = shutil.which("fleet-notify")
    if exe:
        subprocess.run([exe, title, body], timeout=60, check=False)


def main():
    cfg = json.load(open(CONFIG))
    key = open(KEYFILE).read().strip()
    base = cfg["manager_url"]
    declared = {}
    for t in cfg["declared"]:
        d = declared.setdefault(t["name"], {"tcp": set(), "udp": set()})
        d["tcp"] |= set(t.get("tcp") or [])
        d["udp"] |= set(t.get("udp") or [])
    findings, skipped = {}, []
    for env in pages(base, key, "/agents"):
        name = env.get("name")
        if cfg["scope"] == "declared" and name not in declared:
            skipped.append(name)
            continue
        if env.get("status") not in (None, "online", "connected") and not env.get("connected"):
            findings[f"{name}|offline"] = f"{name}: Arcane cannot see this host (status {env.get('status')}), so its ports were not checked"
            continue
        allow = declared.get(name, {"tcp": set(), "udp": set()})
        for p in pages(base, key, f"/agents/{env['id']}/ports"):
            if not p.get("isPublished") or not reachable_from_outside(p.get("hostIp")):
                continue
            proto = (p.get("protocol") or "tcp").lower()
            port = p.get("hostPort")
            if port in allow.get(proto, set()):
                continue
            where = p.get("hostIp") or "all interfaces"
            findings[f"{name}|{proto}|{port}"] = (f"{name}: container {p.get('containerName')} publishes {port}/{proto} on {where}, "
                                                  f"and no firewall tag or target declares it")
    if "--print" in sys.argv:
        print("\n".join(sorted(findings.values())) or "no undeclared published ports")
        if skipped:
            print(f"(not judged, no declared public address: {', '.join(sorted(s for s in skipped if s))})")
        return 1 if findings else 0
    try:
        state = json.load(open(STATE))
    except (OSError, ValueError):
        state = {}
    now, repeat = time.time(), cfg["repeat_days"] * 86400
    new_keys = [k for k in findings if k not in state or (repeat and now - state[k] >= repeat)]
    cleared = [k for k in state if k not in findings]
    if new_keys:
        notify("Undeclared container ports", "\n".join(sorted(findings[k] for k in new_keys)))
    if cleared and cfg["notify_cleared"]:
        notify("Container ports: cleared", "\n".join(sorted(cleared)))
    state = {k: (now if k in new_keys else state[k]) for k in findings}
    json.dump(state, open(STATE, "w"))
    print("\n".join(sorted(findings.values())) or "no undeclared published ports")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
