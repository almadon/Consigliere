"""sigcli's command line. No command here changes the fleet repo. The only one that changes a host is reconcile, and it asks first."""
import json
import os
import subprocess
import sys

import yaml

from . import doctor, health, reconcile, survey
from . import fleet as F
from .remote import Remote

HELP = """sigcli: set up and run a Consigliere fleet from your admin machine.

USAGE
  sigcli <command> [arguments] [options]

LOOK (changes nothing in your fleet or on your hosts)
  doctor                      is this machine ready? tools, keys, repos
  check [--strict]            run the fleet repo's checks
  health [HOST...]            are hosts up to date and their runs succeeding?
  survey [HOST...]            what runs on hosts, and what stands out
  host list                   the host table
  host show HOST              one host's entry and the secrets it can read
  route list [HOST]           routes and the files that define them
  secret list                 secret names and who can read them, never values
  tui                         the same views on screen; also: sigtui

ACT ON HOSTS (asks first)
  reconcile HOST...|all       update now instead of waiting for the timer

NOT BUILT YET (use the fleet repo's scripts/ for now)
  changes: init, host, cert, route, feature and secret commands
  on hosts: run (today: fleet-run.sh)
  setting up and changing a fleet in sigtui, with step-by-step screens.
  Today sigtui only shows things; it will be the guided way to set up.

OPTIONS
  --fleet PATH    fleet repo (default: SIG_FLEET, else found from this folder)
  --json          machine-readable output (all but check, route and tui)
  --help          this text, or help for a command

EXAMPLES
  sigcli doctor
  sigcli health
  sigcli health web1 db1
  sigcli reconcile web1 --check
  sigcli host show web1
  sigtui
"""

COMMANDS = {
    "doctor": "sigcli doctor [--json]\n\nLooks for the tools, the admin key file, the fleet repo and the framework checkout.\n"
              "Exit 0 when nothing required is missing, else 1.\n\nExample: sigcli doctor",
    "check": "sigcli check [--strict]\n\nRuns the fleet repo's scripts/preflight.sh: secrets encrypted, hosts able to read what they\nneed, "
             "routes consistent, placeholders. --strict also fails on placeholders. Exit status is preflight's.\n\nExample: sigcli check --strict",
    "health": "sigcli health [HOST...] [--json]\n\nConnects to each host over the tailnet and reports: the framework and fleet versions it last applied,\n"
              "against main; the last update run; failed services; containers restarting, unhealthy or exited with\nan error; certificates "
              "close to expiry. It changes nothing on hosts. It fetches from both repos' remotes to\nlearn what main is. Anything it cannot "
              "read is 'unknown', never healthy.\n\nExit 0: nothing failing or unknown (warnings allowed). 1: something is failing.\n"
              "3: nothing failing, but something unknown. 2: sigcli could not run.\n\nExample: sigcli health web1",
    "survey": "sigcli survey [HOST...] [--json]\n\nLists what runs on each host (containers, services, timers, cron, listening ports) and flags what stands out:\n"
              "moving image tags, no restart policy, failed services, pending updates, public listeners. Debian and Ubuntu\n"
              "hosts only so far. It changes nothing and never reads environment values. The result describes your fleet:\n"
              "keep it out of public places.\n\nExit 0: every host surveyed in full. 3: something could not be read. 2: sigcli could not run.\n\nExample: sigcli survey web1 --json",
    "reconcile": "sigcli reconcile HOST...|all [--check] [--dry-run] [--yes] [--no-wait]\n"
                 "                              [--timeout SECONDS] [--json]\n\n"
                 "Asks hosts to update now instead of waiting for their timer, and reports each result.\n"
                 "It shows the hosts and asks before applying; --yes skips the question (a script needs it).\n\n"
                 "  --check     report what would change, changing nothing (no question asked)\n"
                 "  --dry-run   say which hosts would be asked, and contact none of them\n"
                 "  --no-wait   start the runs and return\n"
                 "  --timeout   how long to wait for one host (default 900)\n\n"
                 "Exit 0: every host succeeded. 1: a run failed. 3: no failure, but a result is unknown\n"
                 "(offline hosts count). 2: sigcli could not run, or you did not confirm.\n\nExample: sigcli reconcile web1 --check",
    "host": "sigcli host list [--json]\nsigcli host show HOST [--json]\n\nReads config/inventory/hosts.yml.\n\nExample: sigcli host show web1",
    "route": "sigcli route list [HOST]\n\nRuns the fleet repo's scripts/routes.sh.\n\nExample: sigcli route list web1",
    "tui": "sigcli tui   (or: sigtui)\n\nThe terminal interface: health, hosts, routes, secret names and setup checks. In this version it only\n"
           "shows things. Hosts are contacted only when you press r. Keys: 1 to 5 switch tabs, r refreshes,\n"
           "c runs the fleet repo's checks, q quits. It needs the tui extra (see cli/README.md).\n\nExample: sigtui",
    "secret": "sigcli secret list [--json]\n\nSecret names and who can read each, from public data in the encrypted files. It never decrypts.\n\n"
              "Example: sigcli secret list",
}

NOT_BUILT = ("init", "run", "cert", "feature", "template")


class Usage(Exception):
    pass


def take(args, flag, value=False):
    """Remove a flag (and its value) from args; return the value, or True/False."""
    if flag not in args:
        return None if value else False
    i = args.index(flag)
    if not value:
        del args[i]
        return True
    if i + 1 >= len(args) or args[i + 1].startswith("-"):
        raise Usage(f"{flag} needs a value")
    found = args[i + 1]
    del args[i:i + 2]
    return found


def emit(data, as_json, text):
    # Text can hold what a host sent, so it is cleaned. JSON output escapes control characters itself.
    print(json.dumps(data, indent=2, default=str) if as_json else F.clean(text))


def fleet_script(path, name, args):
    script = os.path.join(path, "scripts", name)
    if not os.path.isfile(script):
        raise F.Problem(f"{script} is missing from the fleet repo")
    return subprocess.run([script, *args], cwd=path).returncode


def cmd_tui(path):
    try:
        from . import tui
    except ImportError as e:
        if (e.name or "").split(".")[0] not in ("textual", "rich"):
            raise
        raise F.Problem("sigtui needs the tui extra: uv tool install --editable './cli[tui]' from the framework checkout") from e
    return tui.run(path)


def cmd_doctor(args, fleet_arg, as_json):
    try:
        path, why = F.find(fleet_arg), None
    except F.Problem as e:
        path, why = None, str(e)
    results = doctor.checks(path, why)
    emit(results, as_json, doctor.render(results))
    return 1 if any(r["state"] == doctor.MISSING for r in results) else 0


def cmd_health(args, path, as_json):
    table = F.hosts(path)
    names = [a.lower() for a in args] or list(table)
    unknown = [n for n in names if n not in table]
    if unknown:
        raise Usage(f"not in the host table: {', '.join(unknown)}")
    heads = {"framework": F.main_head(F.framework_dir(path)), "fleet": F.main_head(path)}
    remote = Remote(path)
    results = health.collect(names, table, remote, heads)
    emit(results, as_json, health.render(results))
    return health.exit_code(results)


def cmd_survey(args, path, as_json):
    table = F.hosts(path)
    names = [a.lower() for a in args] or list(table)
    unknown = [n for n in names if n not in table]
    if unknown:
        raise Usage(f"not in the host table: {', '.join(unknown)}")
    results = survey.collect(names, Remote(path))
    emit(results, as_json, survey.render(results))
    return survey.exit_code(results)


def confirmed(question):
    """True only for a typed yes. Without a terminal there is nobody to ask."""
    if not sys.stdin.isatty():
        return False
    print(question + " [y/N] ", end="", file=sys.stderr, flush=True)
    return sys.stdin.readline().strip().lower() in ("y", "yes")


def cmd_reconcile(args, path, as_json):
    check, dry, yes, no_wait = (take(args, f) for f in ("--check", "--dry-run", "--yes", "--no-wait"))
    timeout = take(args, "--timeout", value=True)
    if timeout is not None and not (timeout.isdigit() and int(timeout) > 0):
        raise Usage("--timeout needs a number of seconds")
    flags = [a for a in args if a.startswith("-")]
    if flags:
        raise Usage(f"unknown option for reconcile: {flags[0]}")
    if not args:
        raise Usage("name the hosts, or 'all'")
    table = F.hosts(path)
    names = list(table) if args == ["all"] else list(dict.fromkeys(a.lower() for a in args))
    unknown = [n for n in names if n not in table]
    if unknown:
        raise Usage(f"not in the host table: {', '.join(unknown)}")
    plan = f"{'Check' if check else 'APPLY the current configuration on'} {len(names)} host(s): {', '.join(names)}"
    print(F.clean(plan), file=sys.stderr)
    if dry:
        print("Dry run: no host was contacted.", file=sys.stderr)
        return 0
    if not check and not yes and not confirmed("Go ahead?"):
        print("Not confirmed, nothing was started. --yes runs without asking.", file=sys.stderr)
        return 2

    def progress(result):
        if not as_json:
            print(F.clean(reconcile.line(result, check)), flush=True)

    results = reconcile.collect(names, table, Remote(path), check=check, wait=not no_wait, timeout=int(timeout or 900), report=progress)
    if as_json:
        print(json.dumps(results, indent=2))
    return reconcile.exit_code(results)


def cmd_host(args, path, as_json):
    table = F.hosts(path)
    if args[:1] == ["list"] and len(args) == 1:
        rows = [{"host": n, "type": e.get("type", ""), "os": e.get("os", ""), "site": e.get("site", ""),
                 "certificates": e.get("cert") or []} for n, e in table.items()]
        text = "\n".join([f"{'HOST':14} {'TYPE':8} {'OS':8} {'SITE':14} CERTIFICATES"]
                         + [f"{r['host']:14} {r['type']:8} {r['os']:8} {r['site']:14} {len(r['certificates'])}" for r in rows])
        emit(rows, as_json, text)
        return 0
    if args[:1] == ["show"] and len(args) == 2:
        name = args[1].lower()
        if name not in table:
            raise Usage(f"not in the host table: {name}")
        reads = [s["name"] for s in F.secrets(path) if name in [r.lower() for r in s["readers"]]]
        text = (yaml.safe_dump({name: table[name]}, sort_keys=False).rstrip()
                + "\n\nCan read these secrets: " + (", ".join(reads) or "none"))
        emit({"host": name, "entry": table[name], "can_read": reads}, as_json, text)
        return 0
    raise Usage("use: sigcli host list, or sigcli host show HOST")


def cmd_secret(args, path, as_json):
    if args != ["list"]:
        raise Usage("only 'sigcli secret list' is built; change secrets with scripts/secrets.sh")
    rows = F.secrets(path)
    text = "\n".join(f"{r['name']:34} " + (", ".join(r["readers"]) if r["encrypted"] else "NOT ENCRYPTED") for r in rows) or "no secrets"
    emit(rows, as_json, text)
    return 0 if all(r["encrypted"] for r in rows) else 1


def run(argv):
    args = list(argv)
    if not args or args in (["--help"], ["-h"], ["help"]):
        print(HELP, end="")
        return 0
    wants_help = take(args, "--help") | take(args, "-h")
    if args and args[0] == "help":
        args, wants_help = args[1:], True
    fleet_arg = take(args, "--fleet", value=True)
    as_json = take(args, "--json")
    if not args:
        print(HELP, end="")
        return 0
    command, rest = args[0], args[1:]
    if command in NOT_BUILT or (command == "route" and rest[:1] in (["add"], ["remove"])):
        print(f"sigcli {command}: not built yet. See 'NOT BUILT YET' in: sigcli --help", file=sys.stderr)
        return 2
    if command not in COMMANDS:
        raise Usage(f"unknown command: {command}")
    if wants_help:
        print(COMMANDS[command])
        return 0
    strict = command == "check" and take(rest, "--strict")
    flags = [a for a in rest if a.startswith("-")]
    if flags and command != "reconcile":            # reconcile reads its own options
        raise Usage(f"unknown option for {command}: {flags[0]}")
    if as_json and command in ("check", "route", "tui"):
        raise Usage(f"{command} has no --json output")
    if command == "doctor":
        if rest:
            raise Usage("doctor takes no arguments")
        return cmd_doctor(rest, fleet_arg, as_json)
    path = F.find(fleet_arg)
    if command == "tui":
        if rest:
            raise Usage("tui takes no arguments")
        return cmd_tui(path)
    if command == "check":
        if rest:
            raise Usage("check takes no arguments")
        return fleet_script(path, "preflight.sh", ["--strict"] if strict else [])
    if command == "route":
        if rest[:1] != ["list"] or len(rest) > 2:
            raise Usage("use: sigcli route list [HOST]")
        return fleet_script(path, "routes.sh", rest[1:])
    return {"health": cmd_health, "survey": cmd_survey, "reconcile": cmd_reconcile, "host": cmd_host, "secret": cmd_secret}[command](rest, path, as_json)


def main(argv=None):
    try:
        return run(sys.argv[1:] if argv is None else argv)
    except Usage as e:
        print(f"sigcli: {e}\nRun 'sigcli --help' for usage.", file=sys.stderr)
        return 2
    except F.Problem as e:
        print(f"sigcli: {e}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130
    except BrokenPipeError:      # the reader went away (sigcli ... | head): not an error
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 0


def tui_main():
    """The `sigtui` command: the same as `sigcli tui`. It lives here so that a missing extra gives a plain message."""
    return main(["tui", *sys.argv[1:]])
