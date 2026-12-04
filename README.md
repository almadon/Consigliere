<p align="center">
  <img src="docs/images/banner.svg" alt="Consigliere, with a small fedora resting on the first letter i" width="820">
</p>

<p align="center"><strong>Keep a small fleet of hosts converged from Git, with no central management server.</strong></p>

<p align="center"><em>Your partner in <s>crime</s> ops.</em></p>

<p align="center">
  <a href="https://github.com/almadon/Consigliere/actions/workflows/lint.yml"><img src="https://github.com/almadon/Consigliere/actions/workflows/lint.yml/badge.svg?branch=main" alt="Lint status"></a>
  <a href="https://github.com/almadon/Consigliere/actions/workflows/platforms.yml"><img src="https://github.com/almadon/Consigliere/actions/workflows/platforms.yml/badge.svg?branch=main" alt="Platform tests status"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/licence-MIT-231F1C" alt="Licence: MIT"></a>
</p>

> [!IMPORTANT]
> **Status: in testing.** Used on a real fleet, but the interfaces still move and several roles have not been run on every platform.
> This project comes with no warranty or guarantee of fitness for any purpose. Use it at your own risk.

> [!NOTE]
> **LLM use.** Built and maintained with AI assistance (Claude Code). Design decisions and reviews are by a human; generated code is reviewed before it is merged. See [AGENTS.md](AGENTS.md).

<p align="center">
  <img src="docs/images/sigtui.svg" alt="sigtui's health tab for a made-up fleet of five hosts: db1 is failing because its postgres container keeps restarting, one host is unknown and three are ok" width="860">
  <br><sub><code>sigtui</code>, shown with a made-up fleet.</sub>
</p>

<p align="center">
  <a href="#getting-started">Getting started</a> ·
  <a href="#usage">Usage</a> ·
  <a href="#configuration">Configuration</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#documentation">Documentation</a> ·
  <a href="https://almadon.dev/consigliere/">Docs site</a>
</p>

## What it does

Consigliere is an Infrastructure-as-Code framework. A private repo made from [consigliere-fleet-template](https://github.com/almadon/consigliere-fleet-template) says what your fleet should be. Every 20 minutes by default, each host pulls that repo and this one, runs a check pass when something changed, and applies the [Ansible](https://docs.ansible.com) roles its tags ask for. There is no control server of its own, only your git host and Tailscale. No SSH needs to be open to the public. The main focus is Linux, with less on macOS and Windows. The [overview](docs/overview.md) covers how it works.

> [!WARNING]
> Manual changes to anything Consigliere manages will be overwritten by its reconciler; this is intentional. Make those changes in your private fleet repo. [What it manages, and what it leaves alone](docs/ownership.md#at-a-glance).

## Use cases

**Reach for it when** you run a handful to a few dozen hosts you care about (a homelab, a few VPSs, a Proxmox node, an Unraid box, or even end-user machines), you want the whole setup reviewable and editable in git, and you do not want to run a central controller or keep a push-based pipeline healthy.

**Look elsewhere when** you need dynamic autoscaling, thousands of nodes, or a hosted control plane with a vendor behind it.

## Getting started

Create your private fleet repo from the template:

```bash
gh repo create <you>/<fleet-name> --private --template almadon/consigliere-fleet-template --clone
```

List a host in its `config/inventory/hosts.yml`, using the host's Tailscale name:

```yaml
all:
  hosts:
    web1:
      type: vps
      util: [docker]    # what the host provides
      feat: [arkeep]    # agents it runs
```

Then, on that host, as root, bootstrap it. It asks for the two repo addresses and shows what it would change before changing anything.

```bash
apt-get update && apt-get install -y git
git clone --depth 1 https://github.com/almadon/Consigliere.git
bash Consigliere/hosts/bootstrap/bootstrap.sh
```

Finally, from your own machine, let the host read its secrets. [Getting started](docs/getting-started.md) walks through all of it.

## Usage

Day to day you edit your fleet repo, push, and wait: hosts pick the change up within about 20 minutes. When you don't want to wait, or want to look first, run these from your fleet repo:

```bash
scripts/reconcile-now.sh web1 --check    # what would change, without changing it
scripts/reconcile-now.sh web1            # apply now and report the result
sigcli health                            # is every host current and healthy?
```

[`sigcli`](cli/README.md) only looks for now. The commands that change things are still scripts in your fleet repo.

## Configuration

Everything about your fleet lives in your private fleet repo, so there is nothing to configure in this one.

| What you change | Where, in your fleet repo |
|---|---|
| Which hosts exist, and what each one does | `config/inventory/hosts.yml` |
| Settings for one host, or for everything with a tag | `config/vars/host/`, `config/vars/group/` |
| Which site names reach which service | `config/routes/` |
| Secrets, encrypted with [sops](https://github.com/getsops/sops) | `config/secrets/` |

A role's defaults file lists every setting it understands.

## How it works

Your fleet repo holds a table of hosts, and each host's tags choose which [Ansible](https://docs.ansible.com) roles run on it. On a timer, the host pulls that repo and this one, runs a check pass when either has changed, and applies the result to itself. Nothing pushes to your hosts, so one that was offline simply catches up when it returns. [Architecture](docs/architecture.md) explains the choices and what they cost.

<p align="center">
  <img src="docs/images/layers.svg" alt="The six layers of Consigliere, from git at the top to applications at the bottom, with Tailscale on the left and drift checking on the right" width="100%">
</p>

## Documentation

The groups below match the sidebar on [the documentation site](https://almadon.dev/consigliere/).

| Section | Pages |
|---|---|
| Overview | [What Consigliere is and how it fits together](docs/overview.md) |
| Concepts | [Architecture](docs/architecture.md) · [Ownership](docs/ownership.md) · [Security](docs/security.md) · [Reporting a vulnerability](SECURITY.md) · [Platforms](docs/platforms.md) |
| Guides | [Getting started](docs/getting-started.md) · [Proxmox VE](docs/proxmox-host.md) · [Windows](docs/windows-host.md) · [Coordination server](docs/coordination-server.md) · [Alpine](hosts/bootstrap/alpine/README.md) · [Unraid](hosts/bootstrap/unraid/README.md) |
| Reference | [Command line](docs/cli-reference.md) · [sigcli](cli/README.md) · [sigcli design](docs/sigcli.md) · [Fleet adoption design](docs/fleet-adoption.md) · [Console](console/README.md) · [Platform profiles](hosts/platforms/README.md) |
| Roles | [Role library](docs/roles.md) |
| Windows roles | [baseline](windows/roles/baseline/README.md) · [ssh](windows/roles/ssh/README.md) · [tailscale](windows/roles/tailscale/README.md) |
| Stacks | [About stacks](stacks/README.md) · [MailFlow](stacks/mailflow/README.md) · [Wazuh](stacks/wazuh/README.md) |
| Project | [Vision](VISION.md) · [Decisions](docs/decisions.md) · [State](docs/STATE.md) · [Changelog](CHANGELOG.md) · [Credits](docs/credits.md) |
| Your fleet repo | [consigliere-fleet-template](https://github.com/almadon/consigliere-fleet-template) |

## Development

Pushes to `main` are what hosts apply, so the lint gate ([`ansible-lint`](https://github.com/ansible/ansible-lint) and [`yamllint`](https://github.com/adrienverge/yamllint) in `.github/workflows/lint.yml`) is the change-approval step: review pull requests like deployments. The project follows the [conformIT](https://github.com/almadon/conformIT) engineering standard; conventions for people and agents are in [AGENTS.md](AGENTS.md).

Consigliere is mostly glue around other people's software. [Credits](docs/credits.md) thanks them and lists their licences.

## License

[MIT](LICENSE)
