"""Finding the fleet repo and the framework, and reading the fleet's plain (never secret) data."""
import glob
import importlib.util
import os
import subprocess
import sys

import yaml


class Problem(Exception):
    """Something the user can fix; printed without a traceback."""


def is_fleet(path):
    return all(os.path.isfile(os.path.join(path, "config", *p)) for p in (("inventory", "hosts.yml"), ("access.yml",)))


def find(explicit=None, start=None):
    """--fleet, else SIG_FLEET, else this folder or one above it."""
    chosen = explicit or os.environ.get("SIG_FLEET")
    if chosen:
        path = os.path.abspath(os.path.expanduser(chosen))
        if not is_fleet(path):
            raise Problem(f"{path} is not a fleet repo (it needs config/inventory/hosts.yml and config/access.yml)")
        return path
    path = os.path.abspath(start or os.getcwd())
    while True:
        if is_fleet(path):
            return path
        parent = os.path.dirname(path)
        if parent == path:
            raise Problem("no fleet repo here: run this inside it, or use --fleet PATH, or set SIG_FLEET")
        path = parent


def read(path):
    try:
        with open(path) as fh:
            return yaml.safe_load(fh) or {}
    except OSError as e:
        raise Problem(f"cannot read {path}: {e.strerror}") from e
    except yaml.YAMLError as e:
        raise Problem(f"{path} is not valid YAML") from e


def hosts(fleet):
    table = (read(os.path.join(fleet, "config", "inventory", "hosts.yml")).get("all") or {}).get("hosts") or {}
    return {str(k).lower(): (v or {}) for k, v in table.items()}


def framework_dir(fleet):
    chosen = os.environ.get("CONSIGLIERE_DIR") or read(os.path.join(fleet, "config", "access.yml")).get("framework_dir")
    path = chosen or "../consigliere"
    return os.path.normpath(path if os.path.isabs(path) else os.path.join(fleet, path))


def secrets(fleet):
    """Every secret file with who can read it. Only the sops metadata (public keys) is used, never a value."""
    access = read(os.path.join(fleet, "config", "access.yml"))
    names = {}
    for group in ("admins", "hosts"):
        for name, key in (access.get(group) or {}).items():
            names[key] = f"{name} (admin)" if group == "admins" else str(name)
    out = []
    for path in sorted(glob.glob(os.path.join(fleet, "config", "secrets", "*", "*.yml"))):
        scope = f"{os.path.basename(os.path.dirname(path))}.{os.path.basename(path)[:-4]}"
        meta = read(path).get("sops")
        if not isinstance(meta, dict):
            out.append({"name": scope, "encrypted": False, "readers": []})
            continue
        readers = [names.get(r.get("recipient"), "unknown key") for r in meta.get("age") or []]
        out.append({"name": scope, "encrypted": True, "readers": sorted(readers)})
    return out


def remote_module(fleet):
    """The fleet repo's own connection code (admin key, ssh ports, tailnet), so there is one way to reach hosts."""
    scripts = os.path.join(fleet, "scripts")
    path = os.path.join(scripts, "reconcile_now.py")
    if not os.path.isfile(path):
        raise Problem(f"{path} is missing: health connects to hosts through the fleet repo's own script")
    sys.path.insert(0, scripts)
    spec = importlib.util.spec_from_file_location("reconcile_now", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main_head(repo):
    """(sha, commit time) of the default branch on the repo's remote, or None. Fetches; changes no branch or file."""
    def git(*args):
        return subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, timeout=60)

    try:
        remotes = git("remote").stdout.split()
        if not remotes:
            return None
        configured = git("config", "branch.main.remote").stdout.strip()
        remote = configured if configured in remotes else ("origin" if "origin" in remotes else remotes[0])
        if git("fetch", "--quiet", remote, "HEAD").returncode != 0:
            return None
        sha, _, when = git("log", "-1", "--format=%H %ct", "FETCH_HEAD").stdout.strip().partition(" ")
        return (sha, int(when)) if sha and when.isdigit() else None
    except (OSError, subprocess.TimeoutExpired):
        return None
