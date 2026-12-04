# sigcli

Set up and run a [Consigliere](../README.md) fleet from your admin machine. It mostly looks: `doctor`, `check`, `health`, `survey` and lists, as commands (`sigcli`) and on screen (`sigtui`). The one command that changes a host is [`reconcile`](#updating-hosts-now), and it asks first. Design and plan: [docs/sigcli.md](../docs/sigcli.md).

## Install

From a checkout of this repository, with [uv](https://docs.astral.sh/uv/) (or `pipx install --editable ./cli`):

```bash
uv tool install --editable './cli[tui]'
```

Leave out `[tui]` for the command line alone. `sigtui` uses [Textual](https://github.com/Textualize/textual) (MIT).

## sigtui

Run `sigtui` (or `sigcli tui`) inside your fleet repo. Tabs: health, hosts, routes, secret names with who can read them, and setup checks. Keys: 1 to 5 switch tabs, `r` refreshes the tab, `c` runs the repo checks, `q` quits. **No host is contacted until you press `r` on the health tab**, because that can make your SSH agent ask for approval. If a health check cannot run, earlier results are cleared rather than left looking current. Nothing in this version changes anything.

It needs Python 3.11 or newer and PyYAML. Run `sigcli` inside your fleet repo, or set `SIG_FLEET`. `sigcli` on its own prints the usage.

## Updating hosts now

`sigcli reconcile` asks hosts to update instead of waiting for their timer. It is the one command that changes a host, so it names the hosts and asks first.

```bash
sigcli reconcile web1 --check    # what would change, changing nothing
sigcli reconcile web1            # apply, after you confirm
sigcli reconcile all --dry-run   # only list who would be asked
```

A run that fails is reported as failed, and one whose result cannot be read, or a host that is offline, is `unknown` rather than a success.

## What it relies on

- `check` and `route list` run your fleet repo's own `scripts/preflight.sh` and `scripts/routes.sh`, which have their own needs (`sigcli doctor` lists them).
- `health` and `survey` reach hosts over SSH on the tailnet, as root, offering your fleet's admin key (`RECONCILE_SSH_OPTS` replaces those options). No agent, X11 or port forwarding, whatever your SSH configuration says, and control characters in a host's answer are removed before printing. `health` runs [a read-only script](sigcli/probe.sh) on each host. No code from your fleet repo is run to connect.
- `health` fetches from both repos' remotes to learn what `main` is. It changes no branch or file.

## Survey

`sigcli survey` is step 1 of [fleet adoption](../docs/fleet-adoption.md): it lists what runs on each host and flags what stands out. It runs [a read-only script](sigcli/survey.sh) that never asks for environment values. Debian and Ubuntu hosts only so far; others are reported as not surveyed. The output describes your fleet, so keep it out of public places.

## What health does not see

- It reports when you ask. It is not alerting. It does show alerts a host has not managed to send yet.
- A host behind a commit that is less than 45 minutes old shows as "update pending", not failing. While `main` keeps moving, a stuck host is caught by its last run failing, or after 8 hours without a successful apply.
- Containers that are stopped cleanly, or created and never started, are not listed.

## Tests

```bash
python -m unittest discover -s cli/tests
```
