# Changelog

What changed and why, including reverts. Dates are absolute.

No version has been released or tagged yet. The work since the last dated section below is listed under **Unreleased**, grouped by type, with the pull request that merged each change. Dated sections further down are the days their changes merged, not releases. Entries from before 2026-12-01 come from the first version of this file and were not rebuilt.

## Unreleased

### Changed (breaking)

- **The `muximux` and `homarr` roles are removed (decision 41).** ([#42](https://github.com/almadon/Consigliere/pull/42)) An app that is only containers belongs in a compose stack, not in a framework role. A host still tagged `util: [muximux]` or `util: [homarr]` is no longer managed for it; with `fleet_tags_strict` on, its run fails until the tag is removed. Their containers were stopped on 2026-12-04 and their data was kept. [Cmdr](hosts/roles/cmdr/README.md) is the fleet console.

### Added

- **CI no longer downloads from Ansible Galaxy.** Galaxy was taken offline after a compromise in December 2026. Lint and the platform tests take the collections from the pinned `ansible` package on PyPI. Hosts and the Unraid image are unchanged.
- **The notification relay can send to ntfy (decision 43).** Set `notify_relay_ntfy_url` and `notify_relay_ntfy_topic`; hosts need no change. Without them it sends to Home Assistant as before.
- **A route can be left out of the access log.** `access_log: false` on a route turns Traefik's access log off for that route alone, for a path that carries a secret such as a single-use token. The default is unchanged.
- **`sigtui`, a read-only terminal interface (decision 36).** ([#28](https://github.com/almadon/Consigliere/pull/28)) `sigtui` or `sigcli tui`: health, hosts, routes, secret names and setup checks on screen. No host is contacted until asked, text from hosts is shown as plain text, and nothing is changed. Needs the `tui` extra (Textual).
- **`sigcli`, read-only (decision 33).** ([#19](https://github.com/almadon/Consigliere/pull/19), [#21](https://github.com/almadon/Consigliere/pull/21)) A new `cli/`: `doctor`, `check`, `health`, and lists of hosts, routes and secrets. It changes nothing in a fleet repo or on a host. `sigcli` alone prints the usage.
- **`sigcli survey`, read-only.** ([#35](https://github.com/almadon/Consigliere/pull/35)) Lists containers, services, timers, cron jobs and listening ports per host, and flags moving image tags, missing restart policies, failed services, pending updates and public listeners. Debian and Ubuntu only.
- **`sigcli reconcile`.** ([#40](https://github.com/almadon/Consigliere/pull/40)) Updates hosts after naming them and asking; `--check` and `--dry-run` change nothing.
- **A weekly restart window.** ([#34](https://github.com/almadon/Consigliere/pull/34)) `baseline_reboot_calendar` (empty by default) installs a timer that restarts a Debian or Ubuntu host only when an installed update is waiting for it. It waits for a reconcile or apt run to finish, and a restart it has to skip is reported. Nothing notices from outside if a host does not come back.
- **A host can be exempt from the exposed ports alert.** ([#27](https://github.com/almadon/Consigliere/pull/27)) `firewall_exposed_alert: false` keeps the warning in the run's log and sends nothing; no firewall rule changes. A fleet can give it to a tag, for example `prop: [behind_firewall]` with `vars/group/prop_behind_firewall.yml`.
- **An icon for fleet alerts.** ([#24](https://github.com/almadon/Consigliere/pull/24)) `notify_relay_icon_url` (empty by default) is sent to Supernotify as `extra_data.icon_url`. If Home Assistant rejects a call carrying it, the relay sends the alert without it.
- **`SECURITY.md`, and the wordmark at the top of the README.** ([#39](https://github.com/almadon/Consigliere/pull/39)) `SECURITY.md` says how to report a vulnerability.

### Changed

- **Only failures are sent.** ([#25](https://github.com/almadon/Consigliere/pull/25)) The notes after a successful run with changes and after a recovery are now off (`RECONCILE_NOTIFY_CHANGES=1` and `RECONCILE_NOTIFY_RECOVERY=1` turn them on), as are the success notes of the apt and compose update jobs and the exposure watch's "cleared" note (a role variable each). `fleet-notify` cuts every message body to 300 characters, and the apt and restic failure messages carry the last 3 lines of their log.
- **Shorter alerts.** ([#23](https://github.com/almadon/Consigliere/pull/23)) An update notice says how many changes were applied and in which roles (three, then a count), not the task names. A failed run sends the failing task and the first 160 characters of its error. A rollback alert says what was wrong and whether the service is running again, without log lines; its title says "change failed" when there was nothing to roll back to. The full text stays in the host's logs.
- **Safe apply is a core rule (decision 34).** ([#22](https://github.com/almadon/Consigliere/pull/22)) A new test fails when a role writes configuration and manages a service without `safe_apply` and is not listed; 25 roles are listed as still to convert.
- **One slow target no longer stops the exposure scan.** ([#32](https://github.com/almadon/Consigliere/pull/32)) An address gets at most 60 minutes, retry included (`exposure_watch_address_minutes`). The run's time limit grows with the number of addresses instead of a fixed 3 hours, and results are saved after each address. Before, a slow target could stop the run before it reached the last one, with no alert for it.
- **`sigcli` connects with its own code and trusts hosts less (decision 40).** ([#36](https://github.com/almadon/Consigliere/pull/36)) It no longer runs the fleet repo's `reconcile_now.py`. Agent, X11 and port forwarding are off for its connections, and control characters a host sends are removed from the command line output, as `sigtui` does.
- **The README, getting started, security and state pages are plainer prose** following conformIT's writing and visual style. ([#37](https://github.com/almadon/Consigliere/pull/37), [#26](https://github.com/almadon/Consigliere/pull/26)) Stale statements were corrected, and the security page now says that a compromised host can read the whole fleet repo.
- **The README uses the Showcase layout.** ([#43](https://github.com/almadon/Consigliere/pull/43)) A banner from the brand kit, separate status and LLM use boxes, a `sigtui` screenshot of a made-up fleet, and a Configuration section. The layers diagram moved to How it works.

### Fixed

- **A short network problem no longer alerts.** ([#31](https://github.com/almadon/Consigliere/pull/31)) A git fetch or clone is tried 3 times, 20 seconds apart. If the repository host still cannot be reached, the first run stays quiet and the second in a row sends `can't fetch updates`, naming the host. Other failures alert at once, as before. A host that stays cut off is reported one run later (about 20 minutes).
- **An unsent alert is no longer silent.** ([#8](https://github.com/almadon/Consigliere/pull/8)) `safe_apply` says `ALERT NOT SENT` when a rollback alert cannot go out. `fleet-notify` keeps unsent alerts and retries them every five minutes for a day; each sending host gets a `fleet-notify-retry` timer on its next run. `sigcli health` warns about waiting alerts.
- **Static sites pick up config changes.** ([#20](https://github.com/almadon/Consigliere/pull/20)) `traefik-static` mounts its nginx configuration as a single file. Ansible replaces the file when it writes it, so the running container kept the old copy, and a host name added to an existing site answered 404 until something else recreated the container. The service now carries a label with the configuration's checksum, so compose recreates it when the content changes. Each host with static sites recreates `traefik-static` once on its next run, which interrupts those sites briefly. Other roles that mount a single configuration file have not been checked for the same problem.
- **A failed check or container run is reported as failed.** The fleet repo's `reconcile-now.sh` took the exit status of `tail`, so a failure could report success. The fix is in the fleet repo ([tmeuze/fleet64#19](https://github.com/tmeuze/fleet64/pull/19)) and the template ([almadon/consigliere-fleet-template#12](https://github.com/almadon/consigliere-fleet-template/pull/12)). `sigcli reconcile` reports failures correctly from its first version ([#40](https://github.com/almadon/Consigliere/pull/40)).

### Docs

- **Fleet adoption design and security tooling plan.** ([#33](https://github.com/almadon/Consigliere/pull/33)) The update digest, the isolated-fleet idea and the security tooling plan, recorded in `docs/fleet-adoption.md`.
- **A conformIT documentation pass.** ([#37](https://github.com/almadon/Consigliere/pull/37)) Ownership, architecture, security, credits and STATE pages brought onto the standard.

## 2026-11-26

- **Managed files say so.** Files the framework writes to a host that lacked it now open with a "Managed by Ansible" line (JSON files carry a `_comment` key), and a test fails when a new one does not. Not marked, with reasons in the test: credential and key files, state records, dashboard JSON, and the Muximux config the app itself rewrites. Files where only a line is edited are left alone. The systemd units and env file that `bootstrap.sh` installs say who wrote them and that the reconciler does not rewrite them; existing hosts keep their current copies. The first reconcile after this rewrites the changed files once: cmdr restarts and the firewall guard re-applies its rules. Docker is not restarted.

## 2026-11-25

- **Notification relay (decision 31).** New `util: [notify_relay]` and `feat: [notify]`: `fleet-notify` posts to one relay host, which holds the Home Assistant token and calls Supernotify. It exits non-zero when the alert is not accepted. Nothing uses it until a fleet adds the tags; `feat: [apprise]` is unchanged. Not yet run against a real Home Assistant.

## 2026-11-17

- **Host metrics from an LXC.** In container mode on an Alpine LXC the collector reported the Proxmox machine's CPU, memory and load as the LXC's (lxcfs shows the LXC its own `/proc`, but a Docker container inside it reads the kernel's, even through the `/hostfs` mount). They are now left out where the Docker daemon's memory is far below the kernel's, with a note in the run; filesystem metrics stay. A normal host and every systemd host are unchanged (the native render is byte-identical). Unraid's numbers were right all along: the memory states of the collector overlap, so they do not add up to the total, but the utilization that cmdr and the dashboards use is.
- **Quieter Docker proxy.** The read-only socket proxy behind `otel_agent` logged every request at HAProxy's info level, and the collector shipped those lines to Loki: on a Docker host it was the largest log source (893 lines in 15 minutes on one). `otel_agent_docker_proxy_log_level` (default `warning`) drops them. The proxy is recreated once on each Docker host.
- **`otel_agent` container mode, first real hosts.** It did not start on an Alpine LXC (no memory controller: `memory.max` missing) or on Unraid (an explicit `rslave` mount of `/` is refused when the root is not shared), and the next runs reported success with the collector not running. The memory limit is now probed and left out where Docker cannot set it, the host mount names no mode, and every run makes sure the collector is up. The test gained both cases.
- **`otel_agent` as a container.** On a host without apt and systemd (Alpine, Unraid, a container reconciler) the collector runs from its image under Docker, reading the host through read-only mounts: the system log from a file (`/var/log/messages` or `/var/log/syslog`, by platform), Docker logs, and host metrics through `/hostfs` when asked. `otel_agent_mode: auto` leaves every Debian and Ubuntu host on the native service, whose configuration renders byte for byte as before. Applied through `safe_apply`; the collector image's own `validate` checks the configuration. Decision 27, `ci/otel-container.sh`.
- **A platform layer.** What kind of machine a host is (family, release, architecture, whether Ansible changes it or runs in a container) is worked out once by the `platform` role from the Ansible facts and a profile in `hosts/platforms/`; roles declare what they need in `platform.yml` and `fleet_plan` skips a role a host cannot run, with a message. Decisions 18 to 26 record the choices. Each change was compared check-only against the previous version on a sample of the maintainer's Debian, Ubuntu and Proxmox hosts before it was merged, and showed no change.
- **One entry playbook.** `hosts/site-unraid.yml` is gone: `site.yml` serves every Linux-like host, and `RECONCILE_RUNTIME=container` (or the older `RECONCILE_PLAYBOOK=site-unraid.yml`, still accepted) runs it on a container host.
- **Alpine hosts.** `hosts/bootstrap/alpine/` installs Docker, Tailscale, OpenSSH and the admin key, then uses the container reconciler as Unraid does; `bootstrap.sh` detects Alpine. The host-level roles also run on Alpine with OpenRC in the CI matrix.
- **Host table: `os:` and `arch:`.** Optional for a host that runs Ansible itself; the fleet's scripts read `os:` to know a host is reconciled by a container (`reconcile-now`, `fleet-run`). Cmdr shows both as chips.
- **Releases and tool versions.** `platform_version`, per-release profile overrides, `requires_version`, and a Debian-style version comparison (Ansible's `version` test gets `~`, epochs and `ubuntu1` wrong). `baseline_apt_retries: auto` applies the apt retry stopgap only where apt is in a vulnerable range (opt-in; the ranges are marked VERIFY).
- **Six portable tasks** in the platform role: `package`, `repo`, `service`, `schedule`, `boot_task`, `artifact`. The systemd units of `certwarden_agent`, `restic_mirror`, `exposure_watch`, `apt_updates`, `compose_updates` and `nic_offload` are written through them, byte for byte as before (checked by rendering the old templates and the new output side by side); on a host without systemd they become cron entries and `local.d` scripts. cron cannot catch up a missed run.
- **Traefik routes by domain.** `config/routes/<domain>.yml` in the fleet repo: a default `via` and `cert` per file, `via` per route. Both layouts work and add up. Cmdr gained a Domains section.
- **Deprecations fixed:** top-level facts (`ansible_facts[...]`), the internal `vars` dictionary (the `vars` lookup), and `ansible.posix` 2.2.2 installed on the hosts from `hosts/requirements-hosts.yml` (the bundled 2.1.x imports from a removed module).
- **CI:** the `platforms` workflow runs the layer on Debian 13, Ubuntu 24.04 and Alpine 3.22 in containers; unit tests for the version, schedule and route code run in the same job.
- **Documentation reviewed:** the README, platforms, architecture, ownership, security, credits and STATE pages updated for the above; the Windows page's status corrected (it is experimental and has run on one VM); role READMEs added for `platform` and `fleet_plan`.

## 2026-11-01

- **Muximux 3.7.0 (from 3.6.2).** Released 2026-10-29. Embedded apps such as a Homarr dashboard can now switch Muximux to other apps (`allow_navigation`, off by default, per app), and the release updates `go-jose` for a denial-of-service fix. The role gains an optional `allow_navigation` field on tiles in `muximux_apps`; nothing changes for a tile that does not set it. The role's own pin is the only version change, so a host takes the upgrade at its next reconcile (the container image is pulled and recreated).

## 2026-10-28

- **Reconcile is faster on routine runs.** `RECONCILE_PRECHECK` now defaults to `auto`: the check pass runs only when a repo changed since the last successful apply. A scheduled drift-correction pass over commits already checked and applied goes straight to apply, roughly halving its time. `RECONCILE_PRECHECK=1` restores the old always-check behaviour. Measured on an Oracle ARM VM: one pass took about 76 seconds, spread over roughly 80 tasks, so there was no single slow task to fix.
- `site.yml`: the second play no longer gathers facts again; the first play's stay available.
- `RECONCILE_PROFILE=1` prints per-task timings.
- Documentation brought onto the conformIT standard: README redesign with a layer diagram and a managed/not-managed contract, `docs/ownership.md`, `architecture.md`, `security.md`, `credits.md`, `STATE.md`, `decisions.md`, `AGENTS.md`, `LICENSE`.
- Naming history and references to unrelated sibling projects removed from the docs.
