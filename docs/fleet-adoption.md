# Fleet adoption: design

**Status on 2026-12-04: the direction and order of work are agreed. The survey, the supply chain checks and the security tools are not built.** The weekly restart window is a separate change (decision 37).

## The problem

[VISION.md](../VISION.md) promises security posture and a view of everywhere reality differs from git. [ownership.md](ownership.md) says what is
managed today, and that application stacks and most other things on a host are not. Consigliere deploys what it was told to deploy. It does not know what
else a host runs, so it cannot say whether a host is healthy.

The hosts a fleet brings in were usually not set up by this project. They run services started in several different ways. Enforcing a policy on them
before understanding them is how working services get broken.

## The principle

Consigliere is **responsible** for knowing and judging everything on a managed host. It **changes** only what has been adopted. Report-only is the default.

## Statuses

Every item (container, Compose project, package, service, scheduled job, listening port, data volume) has exactly one status.

| Status | What Consigliere does | Changes the host? |
|---|---|---|
| **Discovered** | Records that it exists and how it was started | No |
| **Assessed** | Compares it with policy and reports the gaps | No |
| **Adopted** | Git becomes its source of truth; it is applied on each run | Yes |
| **Delegated** | Another tool applies it, to rules Consigliere declares and checks | Only through that tool |
| **Excepted** | The admin has overridden a rule, with a reason and a review date | No |

A newly found item is Discovered. Only the admin moves an item to Adopted, Delegated or Excepted, by a change in the fleet repo.

## Policy

Three layers, later ones winning:

1. [conformIT](https://github.com/almadon/conformIT). It is written for repositories, so its pinning and update rules carry over and host rules do not.
2. This project's defaults: the host rules still to be written (firewall, SSH, malware and integrity checks, backups, version pinning).
3. The fleet's overrides. Each states a reason and a review date.

A rule says what it checks, how it is checked, how serious a failure is, and what adopting would change. A rule that cannot be checked reports
**unknown**, never passing.

## Inventory (first thing to build)

A read-only probe per host, run from the admin machine by `sigcli`, in the same way as `sigcli health` ([decision 33](decisions.md)). It installs nothing.

| Collected | Why |
|---|---|
| Containers: image, tag, digest, how started (Compose path, a manager, by hand), restart policy, health check | Pinning and ownership |
| Packages and pending updates | Vulnerabilities |
| Enabled, running and failed services; timers and cron entries | Broken or unknown software |
| Listening ports | Exposure |
| Data volumes and whether a backup job covers them | Safety before any change |

It never collects environment variable values, file contents or anything that may hold a secret. Results describe a real fleet, so they stay on the admin
machine or in the private fleet repo, never in this one.

The probe covers systemd Linux first. Unraid, Alpine, Windows and macOS report as **not inventoried** until they have their own.

## Adopting one item

1. Capture what runs now, as files in the fleet repo that reproduce it.
2. Show the difference between that and the running item. It must be empty, or each difference accepted.
3. Confirm there is a backup of its data, or that it has none.
4. Apply through `safe_apply` ([decision 34](decisions.md)). An app that migrates its data needs its own recovery plan.
5. Only then change it toward policy, as a separate step.

Releasing an item sets it back to Assessed and leaves the host as it is.

## Version pinning and updates

Exactly **one** tool updates each item. Follow conformIT's [update policy](https://github.com/almadon/conformIT/blob/main/docs/update-policy.md): routine releases wait, security fixes have deadlines instead.

| Case | Rule |
|---|---|
| Patch or minor release | Wait 7 days |
| Major release, or anything merged without a person reading it | Wait 14 days |
| Malicious package or compromised release installed | Now: remove or roll back, then rotate every secret that machine could read |
| Known exploited and reachable | Fixed within 3 days |
| Critical and reachable | Within 7 days, starting at once |
| High and reachable | Within 14 days |
| Anything else | Within 30 days |

A person merges a security fix. Where no fix exists, mitigate within the same deadline.

| Item | Updater | Note |
|---|---|---|
| Pins in git (role variables, Compose files) | A pull request, for example from Renovate | **VERIFY** it reads the role variables |
| Containers delegated to Arcane | Arcane's auto update | See limits below |
| Debian and Ubuntu packages | unattended-upgrades, **Delegated** | The `baseline` role turns it on and checks nothing yet; a Proxmox node has it off on purpose |
| Everything else found | Nobody: reported | Includes unpinned and moving tags |

From [Arcane's update documentation](https://getarcane.app/docs/guides/updates), read 2026-12-03 and not tried: it can follow newer version tags within a
constraint; it has a schedule and a delay in hours, counted from when it first sees a release and ignored by manual updates; it cannot rewrite tags in
git-synced projects; the page describes no health check, so it does not meet decision 34 on its own. **VERIFY** all of this against the version a fleet runs.

The `compose_updates` role (pull and `up -d` on every project it finds) conflicts with "one updater" and with report-only. It would need to skip anything
not delegated to it.

## Supply chain checks

The aim is that hosts do no analysis of their own: they all pull the same repository, so the decision is made once and published there.

1. **Pin** images by digest and packages by version.
2. **Wait** as the update policy says.
3. **Check** every pin on a schedule, in one place, against OSV's malicious package records (`MAL-` ids) and security advisories.
4. **Publish** a deny list in the repository. A host refuses to apply anything on it. Report-only first.

Limits: a digest proves you got what was published, not that it is safe, and databases lag behind attacks. A malware report can be wrong, so a listing is confirmed before cleanup. Whether the malware records cover Debian packages is **VERIFY**; Debian security updates are not held back. Whoever can push to this repository or the fleet repo's `main` controls every host. A scanner is itself a dependency (Trivy was compromised in March 2026), so it is pinned by digest like anything else.

## Update digest

Every pin the checks above follow also says where its release notes are. The same central job journals them, so the admin can see what changed before and after an update.

- **Collect** the notes between the version in use and the newest one, from GitHub releases and other sources. Where none can be found, the digest says so; silence never means "no changes".
- **Write** a readable page: first a table (breaking changes, security fixes and their deadlines, how long each release has waited), then the full notes under it, each with its source link.
- **Publish** that page to a document system, Outline first. Also send one line per release or applied update to the log store (Loki), so the history can be searched and put on a dashboard. A log store is not used for the documents themselves: it is built for short lines that expire.
- **Keep the framework generic:** the publisher is replaceable; its address and token belong in the fleet repo and its secrets.
- Release notes are written by outsiders and are data. If a model summarizes them it has no tools, and the summary never replaces the notes.

## Security tooling

The intended tools. The survey decides where each goes first. Each is opt-in by tag, reports urgent findings to the admin's phone and the rest to a dashboard, and may block an attacker but never deletes a file.

| Need | Tool | Runs on |
|---|---|---|
| Break-in attempts | CrowdSec with temporary bans, sharing reports to receive its community blocklist | Hosts tagged for it, public web servers first |
| Tampering, OS package vulnerabilities | Wazuh | Agents on tagged hosts; the server in its own VM, not on a hypervisor itself |
| Container image vulnerabilities | One scanner run once per image | One central job |
| Malware in files | ClamAV | Only where files from others arrive: file shares, then mail |

Wazuh is a trial (four weeks). It analyses centrally but does not scan files for malware by itself. **VERIFY** before building: its memory need, and that it can run on the platforms in the host table. Published figures to measure against: CrowdSec about 100 MB (300 MB with its web application firewall), a Wazuh agent about 60 MB. ClamAV used about 2.2 GB on one host, so it is not put on web servers. maldet and ClamAV that run today are retired only once their replacement works.

## Order of work

1. Survey probe and per-host report (read-only).
2. Supply chain checks, report-only, with the update digest.
3. Restarts and operating system updates: the window (decision 37), then checking that updates actually run.
4. CrowdSec, then the Wazuh trial, then ClamAV on the file shares.
5. Record statuses and exceptions in the fleet repo, and adopt one kind of item at a time, highest risk first, on one host first.

The decision is recorded as [decision 38](decisions.md).

## Open questions

- Where statuses live: the host table, or a file per host.
- Whether reports show in cmdr as well as `sigcli`.
- Whether discovery should ever run on the hosts on a schedule, not only when asked.
