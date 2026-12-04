# Welcome to Consigliere!

*Your partner in c̶r̶i̶m̶e̶ ops.*

A declarative framework for cross-platform host **[deployment | configuration | reconciliation | management | observability | alerting ]**. Git-as-SSoT, with no central management server required.


## Synopsis

**An Infrastructure-as-Code (Iac) framework that keeps a small-to-medium fleet of hosts converged - each one pulling its own shared and individual configuration from your private fleet repo (PFR), with a management plane over [Tailscale](https://tailscale.com) or another overlay network solution. No public exposure of SSH.**


> **Status: in testing.** Used on a real fleet, but the interfaces still move and several roles have not been run on every platform.
> This project comes with no warranty or guarantee of fitness for any purpose. Use it at your own risk.
>
> **LLM use.** Built and maintained with AI assistance (Claude Code). Design decisions and reviews are by a human; generated code is reviewed before it is merged. See [AGENTS.md](AGENTS.md).

<p align="center">
  <img src="docs/images/layers.svg" alt="The six layers of Consigliere, from git at the top to applications at the bottom, with Tailscale on the left and drift checking on the right" width="100%">
</p>

**Documentation: [almadon.dev/consigliere](https://almadon.dev/consigliere/)**

## What it does

A private repo made from [consigliere-fleet-template](https://github.com/almadon/consigliere-fleet-template) says what your fleet should be. Every 20 minutes by default, each host pulls that repo and this one, runs a check pass when something changed, and applies the [Ansible](https://docs.ansible.com) roles its tags ask for. There is no control server of its own, only your git host and Tailscale. The main focus is Linux, with less on macOS and Windows. The [overview](docs/overview.md) covers how it works.

> [!WARNING]
> Manual changes to anything Consigliere manages will be overwritten by its reconciler; this is intentional. Make those changes in your private fleet repo. [What it manages, and what it leaves alone](docs/ownership.md#at-a-glance).

## Use cases

**Reach for it when** you run a handful to a few dozen hosts you care about (a homelab, a few VPSs, a Proxmox node, an Unraid box, or even end-user machines), you want the whole setup reviewable and editable in git, and you do not want to run a central controller or keep a push-based pipeline healthy.

**Look elsewhere when** you need dynamic autoscaling, thousands of nodes, or a hosted control plane with a vendor behind it.

## Getting started

1. Create your fleet repo from the [template](https://github.com/almadon/consigliere-fleet-template) (*Use this template*; **set it to private**).
2. Describe a host in its `config/inventory/hosts.yml`, keyed by the host's Tailscale name.
3. On the new host, as root, run `hosts/bootstrap/bootstrap.sh`.
4. From your admin machine, give the host access to its secrets.

[Getting started](docs/getting-started.md) has the details of each step.

## Documentation

The groups below match the sidebar on [the documentation site](https://almadon.dev/consigliere/).

| Section | Pages |
|---|---|
| Overview | [What Consigliere is and how it fits together](docs/overview.md) |
| Concepts | [Architecture](docs/architecture.md) · [Ownership](docs/ownership.md) · [Security](docs/security.md) · [Platforms](docs/platforms.md) |
| Guides | [Getting started](docs/getting-started.md) · [Proxmox VE](docs/proxmox-host.md) · [Windows](docs/windows-host.md) · [Coordination server](docs/coordination-server.md) · [Alpine](hosts/bootstrap/alpine/README.md) · [Unraid](hosts/bootstrap/unraid/README.md) |
| Reference | [Command line](docs/cli-reference.md) · [sigcli](cli/README.md) · [sigcli design](docs/sigcli.md) · [Fleet adoption design](docs/fleet-adoption.md) · [Console](console/README.md) · [Platform profiles](hosts/platforms/README.md) |
| Roles | [Role library](docs/roles.md) |
| Windows roles | [baseline](windows/roles/baseline/README.md) · [ssh](windows/roles/ssh/README.md) · [tailscale](windows/roles/tailscale/README.md) |
| Stacks | [About stacks](stacks/README.md) · [MailFlow](stacks/mailflow/README.md) · [Wazuh](stacks/wazuh/README.md) |
| Project | [Vision](VISION.md) · [Decisions](docs/decisions.md) · [State](docs/STATE.md) · [Changelog](CHANGELOG.md) · [Credits](docs/credits.md) |
| Your fleet repo | [consigliere-fleet-template](https://github.com/almadon/consigliere-fleet-template) |

## Contributing

Pushes to `main` are what hosts apply, so the lint gate ([`ansible-lint`](https://github.com/ansible/ansible-lint) and [`yamllint`](https://github.com/adrienverge/yamllint) in `.github/workflows/lint.yml`) is the change-approval step: review pull requests like deployments. The project follows the [conformIT](https://github.com/almadon/conformIT) engineering standard; conventions for people and agents are in [AGENTS.md](AGENTS.md).

Consigliere is mostly glue around other people's software. [Credits](docs/credits.md) thanks them and lists their licences.

## License

[MIT](LICENSE)
