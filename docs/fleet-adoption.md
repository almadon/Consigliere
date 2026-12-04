# Fleet adoption: design

**Status on 2026-12-03: proposed. Nothing here is built.**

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

Exactly **one** tool updates each item. Follow conformIT's [update policy](https://github.com/almadon/conformIT/blob/main/docs/update-policy.md): 7 days
for patch and minor releases, 14 for majors and for anything applied without a person reading it, and no wait for security fixes.

| Item | Updater | Note |
|---|---|---|
| Pins in git (role variables, Compose files) | A pull request, for example from Renovate | **VERIFY** it reads the role variables |
| Containers delegated to Arcane | Arcane's auto update | See limits below |
| Everything else found | Nobody: reported | Includes unpinned and moving tags |

From [Arcane's update documentation](https://getarcane.app/docs/guides/updates), read 2026-12-03 and not tried: it can follow newer version tags within a
constraint; it has a schedule and a delay in hours, counted from when it first sees a release and ignored by manual updates; it cannot rewrite tags in
git-synced projects; the page describes no health check, so it does not meet decision 34 on its own. **VERIFY** all of this against the version a fleet runs.

The `compose_updates` role (pull and `up -d` on every project it finds) conflicts with "one updater" and with report-only. It would need to skip anything
not delegated to it.

## Security tooling

Malware, integrity, intrusion and vulnerability tools are sources for **Assessed**. Which ones to use is decided after the first inventory shows what
there is to protect.

## Order of work

1. Inventory probe and per-host report (read-only).
2. The first rules, judged against that report.
3. Record statuses and exceptions in the fleet repo.
4. Adopt one kind of item at a time, highest risk first, on one host first.

## Decision to record when this is accepted

**Chosen.** Consigliere is responsible for knowing every item on a managed host, and changes only what the admin has adopted. Report-only is the default.
**Why.** The hosts were not set up by this project, and enforcing blind breaks working services. **Cost.** It becomes a configuration auditor as well as a
deployer, and the gap between found and adopted may stay large. **Rejected.** Enforcing policy on discovery; leaving other software out of scope.
**Revisit if** the reports go unread, or adopting proves too costly to do item by item. It would supersede the "never touches the running containers"
position on application stacks in [ownership.md](ownership.md) for stacks the admin adopts.

## Open questions

- Where statuses live: the host table, or a file per host.
- Whether reports show in cmdr as well as `sigcli`.
- Whether discovery should ever run on the hosts on a schedule, not only when asked.
