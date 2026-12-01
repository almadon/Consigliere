"""`sigcli doctor`: is this admin machine ready? Looks for tools, files and repos; reads no secret."""
import os
import shutil
import subprocess

from . import fleet as F

GOOD, MISSING, OPTIONAL = "ok", "missing", "optional"
TOOLS = (("git", True, "version control"), ("sops", True, "secrets"), ("age-keygen", True, "keys"), ("ssh", True, "reaching hosts"),
         ("tailscale", True, "finding hosts"), ("curl", True, "testing certificate keys"), ("ansible", True, "the fleet scripts use its Python"),
         ("gh", False, "opening pull requests"))


def admin_key_path():
    return os.environ.get("SOPS_AGE_KEY_FILE") or os.path.expanduser("~/.config/sops/age/keys.txt")


def checks(fleet_path, fleet_problem=None, which=shutil.which, run=subprocess.run):
    out = []

    def add(state, name, detail=""):
        out.append({"state": state, "check": name, "detail": detail})

    for tool, required, why in TOOLS:
        add(GOOD if which(tool) else (MISSING if required else OPTIONAL), tool, "" if which(tool) else why)
    key = admin_key_path()
    add(GOOD if os.path.isfile(key) else MISSING, "admin age key file",
        "" if os.path.isfile(key) else f"not at {key} (only needed to change secrets; set SOPS_AGE_KEY_FILE if it is elsewhere)")
    if not fleet_path:
        add(MISSING, "fleet repo", fleet_problem or "")
        return out
    add(GOOD, "fleet repo", fleet_path)
    framework = F.framework_dir(fleet_path)
    resolver = os.path.join(framework, "hosts", "roles", "fleet_plan", "lookup_plugins", "fleet_roles.py")
    add(GOOD if os.path.isfile(resolver) else MISSING, "framework checkout",
        framework if os.path.isfile(resolver) else f"not found at {framework} (framework_dir in config/access.yml)")
    try:
        hooks = run(["git", "-C", fleet_path, "config", "core.hooksPath"], capture_output=True, text=True, timeout=15).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        hooks = ""
    add(GOOD if hooks == ".githooks" else OPTIONAL, "commit checks",
        "" if hooks == ".githooks" else "off: git config core.hooksPath .githooks")
    return out


def render(results):
    lines = [f"{r['state'].upper() if r['state'] != GOOD else 'ok':8} {r['check']}" + (f": {r['detail']}" if r["detail"] else "") for r in results]
    missing = sum(1 for r in results if r["state"] == MISSING)
    lines += ["", "Ready." if not missing else f"{missing} thing(s) missing."]
    return "\n".join(lines)
