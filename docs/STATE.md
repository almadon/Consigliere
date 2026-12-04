# State

What is true right now, including what does not work. Delete this file if it stops being edited, rather than let it turn into a misleading history. Last edited 2026-12-04; older statements were carried over without being tested again.

## What works

Reconciling works on Debian and Ubuntu, x86_64 and ARM64, on a real fleet, including skipping unchanged runs and running at low priority. The [platform layer](platforms.md) is tested on Debian 13, Ubuntu 24.04 and Alpine 3.22 in containers on x86_64 CI runners, and was compared on real Debian and Ubuntu hosts through check-only runs. An Alpine LXC on a Proxmox node is reconciled by the container reconciler, as Unraid is. The maintainer's fleet uses per-domain Traefik route files and the roles in the [role library](roles.md).

`sigcli` and `sigtui` can look at a fleet (health, hosts, routes, who can read each secret) but change nothing.

## Known gaps

Safe apply is the rule but not yet the practice. Four roles use it (`otel_agent`, `forgejo_runner`, `notify_relay`, `zwave_js_ui`) and 25 are still to convert, listed in `hosts/tests/safe_apply_coverage.yml`. Until then those have no automatic restore after a bad config ([decision 34](decisions.md)).

Nothing watches from outside. If a host, the notification relay or Home Assistant is down, no other part says so, and a host without `fleet-notify` only records `ALERT NOT SENT` in its log. This matters more now that hosts can restart in a weekly window: nothing notices one that doesn't come back. The window is set on the maintainer's fleet, but no restart had run when this was written.

The [fleet adoption design](fleet-adoption.md), covering pinned versions, supply chain checks and security tooling, is proposed and not built.

26 of 45 roles have a README, and not all of those open with the contract block from [ownership](ownership.md).

macOS and Windows are outside the platform layer. macOS has a small playbook of its own. Windows is a separate PowerShell reconciler that has run on one VM; its `ssh` and `tailscale` roles and the MinGit and Tailscale installers have not run on a host, and ARM64 Windows has not been tried ([Windows](windows-host.md)).

Alpine hosts run only container-based roles in practice. The host-level roles pass in a CI container, but no Alpine host reconciles natively, so `wazuh_agent`, `firewall` and `dns_resolver` don't run there. `otel_agent` runs as a container instead (decision 27), on an Unraid host and a Proxmox LXC in the maintainer's fleet. It has not run on a real Alpine host.

Without systemd, a scheduled job missed while the host was off waits for its next time, because cron can't catch up.

Provisioning is not built: a host has to exist before Consigliere can configure it.

Wazuh (`stacks/wazuh/` and its roles) has not been run against a live host. The submodule is pinned to `v4.14.7` as of 2026-08-21, and its `main` branch tracks an unreleased 5.x line, so check again before deploying (VERIFY).

The console in `console/` builds and type-checks but has not been run against real Outline, Pocket ID and Tailscale accounts, and its Outline field names are unchecked. The recommended console is [Cmdr](../hosts/roles/cmdr/README.md) (VERIFY).

Dependabot has a cooldown, but `console/Dockerfile` uses the moving tag `node:26-alpine` and `requirements-ci.txt` is unpinned, both of which conformIT flags.

The last recorded conformIT audit (2026-10-28) had 18 passes, 9 warnings and 2 failures. Both failures were the scanner misreading a `git@github.com:` address as email and example tailnet placeholders as private hostnames.

Both web interfaces are below conformIT's accessibility floor or untested. Cmdr's options are listed in [its README](../hosts/roles/cmdr/README.md#accessibility); the console has not been assessed.

## Unverified

The translator from systemd calendars to cron is tested on the forms the fleet uses and refuses the rest.

The `otel-container` CI job failed on the three merges that introduced container mode, because the test couldn't delete files its container had written as root. The fix (`2655bad`) is on `main`, and the job passed on the next pull request.

The reconcile speed-ups in the [changelog](../CHANGELOG.md) were reasoned from a profile of one run on one host. The saving on scheduled runs has not been measured.
