"""Reaching a fleet's hosts over SSH on the tailnet.

A host may be compromised, or may be one you do not trust at all. So a connection never lends it anything: no agent, X11 or port forwarding, whatever your own
SSH configuration says. What a host sends back is data; print it only through fleet.clean().

The fleet repo is only read for its values (host table, admin public key). No code from it is run here.
"""
import atexit
import json
import os
import shlex
import subprocess
import tempfile

from . import fleet as F

# ssh keeps the first value it is given for an option, so these come before anything the admin or their ssh_config adds.
SAFE = ["-o", "ForwardAgent=no", "-o", "ForwardX11=no", "-o", "ClearAllForwardings=yes", "-o", "PermitLocalCommand=no"]


class Remote:
    def __init__(self, fleet):
        self.fleet = fleet
        self._opts = None
        self._ports = None

    def tailnet(self):
        try:
            out = subprocess.run(["tailscale", "status", "--json"], capture_output=True, text=True, timeout=15)
            data = json.loads(out.stdout)
        except (OSError, ValueError, subprocess.TimeoutExpired) as e:
            raise F.Problem(f"could not read the tailnet (tailscale status --json): {e}") from e
        peers = {}
        for peer in list((data.get("Peer") or {}).values()) + [data.get("Self") or {}]:
            ips = [i for i in peer.get("TailscaleIPs") or [] if ":" not in i]
            peers[str(peer.get("HostName", "")).lower()] = {"ip": ips[0] if ips else "", "online": peer.get("Online")}
        return peers

    def default_options(self):
        """Offer the fleet's admin key (the first baseline_admin_ssh_keys entry), so the SSH agent supplies the matching private key. [] when none is set."""
        try:
            keys = F.read(os.path.join(self.fleet, "config", "vars", "group", "all.yml")).get("baseline_admin_ssh_keys") or []
        except F.Problem:
            return []
        key = next((str(k) for k in keys if str(k).startswith("ssh-")), None)
        if not key:
            return []
        fd, path = tempfile.mkstemp(prefix="fleet-admin-", suffix=".pub")
        with os.fdopen(fd, "w") as fh:
            fh.write(key.strip() + "\n")
        atexit.register(lambda: os.path.exists(path) and os.remove(path))
        # One authenticated connection per host is reused for a few minutes, so an agent that asks for approval asks once per host.
        sockets = os.path.join(os.path.expanduser("~"), ".cache", "fleet-ssh")
        os.makedirs(sockets, mode=0o700, exist_ok=True)
        return ["-o", "IdentitiesOnly=yes", "-i", path, "-o", "ControlMaster=auto", "-o", f"ControlPath={sockets}/%C", "-o", "ControlPersist=5m"]

    def options(self):
        if self._opts is None:
            env = os.environ.get("RECONCILE_SSH_OPTS") or os.environ.get("AUDIT_SSH_OPTS")
            self._opts = shlex.split(env) if env else self.default_options()
        return self._opts

    def port(self, ip):
        """The host's ssh_port in the host table, found by its tailnet address; None for the default."""
        if self._ports is None:
            custom = {n: h["ssh_port"] for n, h in F.hosts(self.fleet).items() if h.get("ssh_port")}
            peers = self.tailnet() if custom else {}
            self._ports = {peers[n]["ip"]: str(p) for n, p in custom.items() if n in peers and peers[n]["ip"]}
        return self._ports.get(ip)

    def command(self, ip, cmd):
        port = self.port(ip)
        return ["ssh", "-n", *SAFE, "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", "-o", "StrictHostKeyChecking=accept-new",
                *self.options(), *(["-p", port] if port else []), f"root@{ip}", cmd]

    def ssh(self, ip, cmd, timeout=90):
        """(exit status, output). A connection that cannot be made is status 255 with the reason, never an exception."""
        try:
            done = subprocess.run(self.command(ip, cmd), capture_output=True, text=True, errors="replace", timeout=timeout)
        except (OSError, subprocess.TimeoutExpired) as e:
            return 255, str(e)
        return done.returncode, (done.stdout + done.stderr).strip()
