# Consigliere

***Declare & Chill***

Consigliere is a [GitOps](https://en.wikipedia.org/wiki/GitOps) [Infrastructure as Code](https://en.wikipedia.org/wiki/Infrastructure_as_code) (IaC) framework for a small-to-medium fleet of hosts across a variety of operating systems, connected by a [Tailscale](https://tailscale.com) network (a [tailnet](https://tailscale.com/kb/1136/tailnet)). The major focus is [Linux](https://en.wikipedia.org/wiki/Linux), with less on [macOS](https://en.wikipedia.org/wiki/MacOS) and [Windows](https://en.wikipedia.org/wiki/Microsoft_Windows). [BSD](https://en.wikipedia.org/wiki/Berkeley_Software_Distribution) is not supported yet.

It sets itself apart with a deliberately primitive, statically timed, **[pull-based](https://en.wikipedia.org/wiki/Pull_technology) and serverless** approach: there is no control server of its own, only your git host and Tailscale. Instead of a central system pushing [configuration](https://en.wikipedia.org/wiki/Configuration_management) out, each host is responsible for pulling changes from your configuration repository and adopting them. The idea is closer to the periodic refresh of [Group Policy](https://en.wikipedia.org/wiki/Group_Policy) than to a push-based pipeline, with a git repository where the domain controller would be.

---

Duplicate the [`consigliere-fleet-template`](https://github.com/almadon/consigliere-fleet-template) (*Use this template*; **set to private**), then adjust it to define the properties and functionality of your machines. This private repo describes what your fleet should be: its [*single source of truth*](https://en.wikipedia.org/wiki/Single_source_of_truth).

After the initial bootstrap, each host pulls that description on a timer (every 20 minutes by default), compares itself with it, and corrects the difference, with no central server pushing changes.

Made a bad change? There are several nets. When a repository has changed, a check pass runs first, and a failing check stops the run before anything is applied. Roles that use [`safe_apply`](../hosts/roles/safe_apply/README.md) (today `otel_agent`, `forgejo_runner`, `notify_relay` and `zwave_js_ui`; others are to follow) put the last good configuration back when a service does not come back healthy. With notifications set up, a failed run alerts you.

> **Status: in testing.** Used on a real fleet, but the interfaces still move and several roles have not been run on every platform.
> This project comes with no warranty or guarantee of fitness for any purpose. Use it at your own risk.

> **LLM use.** Built and maintained with AI assistance (Claude Code). Design decisions and reviews are by a human; generated code is reviewed before it is merged. See [AGENTS.md](../AGENTS.md).

<p align="center">
  <img src="images/layers.svg" alt="The six layers of Consigliere, from git at the top to applications at the bottom, with Tailscale on the left and drift checking on the right" width="100%">
</p>

## What it does

A host's table entry lists tags such as `util: [traefik]` or `feat: [otel]`. Each tag has a manifest that names the [Ansible](https://docs.ansible.com) roles to run. The host reconciles itself every 20 minutes: it pulls the framework repo and your private fleet repo, runs a check pass when something changed, applies, and skips the run when nothing is new. Drift is corrected without anyone running a playbook.

## Use cases

**Reach for it when** you run a handful to a few dozen hosts you care about (a [homelab](https://en.wikipedia.org/wiki/Home_server), a few VPSs, a [Proxmox](https://www.proxmox.com/en/products/proxmox-virtual-environment/overview) node, an [Unraid](https://unraid.net) box, or even end-user machines), you want the whole setup reviewable (*and editable*) in git, and you do not want to run a central controller or keep a push-based pipeline healthy.

**Look elsewhere when** you need dynamic autoscaling, thousands of nodes, or a hosted control plane with a vendor behind it.

## How it fits together

| Layer | Where | Does |
|---|---|---|
| 1. Declare | This repo (public, generic) and your **private fleet repo** | Roles, scripts and the console live here; your host table, variables and sops-encrypted secrets live there |
| 2. Reconcile | `hosts/bootstrap/reconcile.sh`, on a timer on every host (a [systemd](https://en.wikipedia.org/wiki/Systemd) timer, or a container loop on Unraid and Alpine; macOS and Windows have their own reconcilers) | Syncs both repos, assembles a run directory, checks, applies |
| 3. Configure | `hosts/tags/`, your `config/tags/`, `hosts/roles/` | A host's tags choose roles, in manifest order |
| 4. Host | `baseline`, `tailscale`, `firewall`, `docker` | The same ground floor on every host |
| 5. Platform | The role library | Edge, observability, backups, security, consoles |
| 6. Applications | `stacks/` and Arcane | Your containers |

Two rules keep this readable. The **host table** (`config/inventory/hosts.yml` in your fleet repo) is the one place that says what a machine is, keyed by its Tailscale name. Settings live in one [YAML](https://en.wikipedia.org/wiki/YAML) file per scope: `config/vars/group/<group>.yml`, `config/vars/host/<host>.yml` and `config/vars/routes/<host>.yml`, which the reconciler gives each host as a merged `host_vars/<host>/` directory.

## Reconciling

Each run is a short sequence, and every step is skippable on purpose:

1. **Sync** the framework and fleet repos.
2. **Skip** the whole run if neither repo changed since the last successful apply and a full run is not yet due (every 6 hours by default). `scripts/reconcile-now.sh` forces a run.
3. **Check** (`--check --diff`) when a repo changed. A failing check stops the run before anything is applied. `RECONCILE_PRECHECK=1` checks always, `0` never.
4. **Apply**, and record the commits that were applied.

Reconcile runs at low CPU and disk priority and caps the journal, so it does not compete with what the host is really for. `RECONCILE_PROFILE=1` prints per-task timings. The variables are in the [command-line reference](cli-reference.md).

## Where to go next

[Getting started](getting-started.md) takes a new host to its first reconcile. [Ownership](ownership.md) says what Consigliere will change on a host and what it leaves alone.
