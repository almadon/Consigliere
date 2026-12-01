# Consigliere

***Declare & Chill***

Consigliere is a [GitOps](https://en.wikipedia.org/wiki/GitOps) [Infrastructure as Code](https://en.wikipedia.org/wiki/Infrastructure_as_code) (IaC) framework for a small-to-medium fleet of hosts across a variety of operating systems, connected by a [Tailscale](https://tailscale.com) network (a [tailnet](https://tailscale.com/kb/1136/tailnet)). The major focus is [Linux](https://en.wikipedia.org/wiki/Linux), with less on [macOS](https://en.wikipedia.org/wiki/MacOS) and [Windows](https://en.wikipedia.org/wiki/Microsoft_Windows). [BSD](https://en.wikipedia.org/wiki/Berkeley_Software_Distribution) is not supported yet.

It sets itself apart with a deliberately primitive, statically timed, **[pull-based](https://en.wikipedia.org/wiki/Pull_technology) and serverless** approach: there is no control server of its own, only your git host and Tailscale. Instead of a central system pushing [configuration](https://en.wikipedia.org/wiki/Configuration_management) out, each host is responsible for pulling changes from your configuration repository and adopting them. The idea is closer to the periodic refresh of [Group Policy](https://en.wikipedia.org/wiki/Group_Policy) than to a push-based pipeline, with a git repository where the domain controller would be.

---

Duplicate the [`consigliere-fleet-template`](https://github.com/almadon/consigliere-fleet-template) (*Use this template*; **set to private**), then adjust it to define the properties and functionality of your machines. This private repo describes what your fleet should be: its [*single source of truth*](https://en.wikipedia.org/wiki/Single_source_of_truth).

After the initial bootstrap, each host pulls that description on a timer (every 20 minutes by default), compares itself with it, and corrects the difference, with no central server pushing changes.

Made a bad change? There are several nets. When a repository has changed, a check pass runs first, and a failing check stops the run before anything is applied. Roles that use [`safe_apply`](hosts/roles/safe_apply/README.md) (today `otel_agent`, `forgejo_runner`, `notify_relay` and `zwave_js_ui`; others are to follow) put the last good configuration back when a service does not come back healthy. With notifications set up, a failed run alerts you.


> **Status: in testing.** Used on a real fleet, but the interfaces still move and several roles have not been run on every platform.
> This project comes with no warranty or guarantee of fitness for any purpose. Use it at your own risk.


> **LLM use.** Built and maintained with AI assistance (Claude Code). Design decisions and reviews are by a human; generated code is reviewed before it is merged. See [AGENTS.md](AGENTS.md).


<p align="center">
  <img src="docs/images/layers.svg" alt="The six layers of Consigliere, from git at the top to applications at the bottom, with Tailscale on the left and drift checking on the right" width="100%">
</p>

## What it does

A host's table entry lists tags such as `util: [traefik]` or `feat: [otel]`. Each tag has a manifest that names the [Ansible](https://docs.ansible.com) roles to run. The host reconciles itself every 20 minutes: it pulls the framework repo and your private fleet repo, runs a check pass when something changed, applies, and skips the run when nothing is new. Drift is corrected without anyone running a playbook.

## Use cases

**Reach for it when** you run a handful to a few dozen hosts you care about (a [homelab](https://en.wikipedia.org/wiki/Home_server), a few VPSs, a [Proxmox](https://www.proxmox.com/en/products/proxmox-virtual-environment/overview) node, an [Unraid](https://unraid.net) box, or even end-user machines), you want the whole setup reviewable (*and editable*) in git, and you do not want to run a central controller or keep a push-based pipeline healthy.

**Look elsewhere when** you need dynamic autoscaling, thousands of nodes, or a hosted control plane with a vendor behind it.

## Getting started

1. Create your private fleet repo from [consigliere-fleet-template](https://github.com/almadon/consigliere-fleet-template) ("Use this template", private).
2. Describe a host in `config/inventory/hosts.yml`, keyed by its Tailscale hostname.
3. On the new host, as root, run `hosts/bootstrap/bootstrap.sh`. It installs git and Ansible, clones this repo, grants the host a read-only deploy key for your fleet repo, runs one reconcile, and installs the timer.
4. Give the host its secrets from your admin machine: `scripts/access.sh add-host <name> <age key>`, then `sync`, then push.

The host generates its own age key; nothing secret is copied to it. Tailscale auth keys are never stored: `bootstrap.sh` prompts for one.

## What Consigliere manages, and what it does not

### Managed by Consigliere

> [!WARNING]
> Manual configuration changes will be overwritten by Consigliere's reconciler; this is intentional. Do not make changes to these properties anywhere other than your private fleet repo.

> Configuration changes to the components listed in this table should be edited in your private fleet repo. They will be applied at next reconcile. 

| Area | What | Where it is declared |
|---|---|---|
| Host OS | Packages, users, [SSH](https://en.wikipedia.org/wiki/Secure_Shell) hardening, [sysctl](https://en.wikipedia.org/wiki/Sysctl), [unattended upgrades](https://wiki.debian.org/UnattendedUpgrades), hostname, time zone, journald and reconcile limits | `baseline` role, `vars/` |
| Network | Tailscale install and enrollment, the [ufw](https://launchpad.net/ufw) firewall (tailnet open, the world only where a tag asks), DNS resolver | `tailscale`, `firewall`, `dns_resolver` |
| Container engine | [Docker](https://docs.docker.com/engine/) install, the guard that controls published ports, [Arcane](https://github.com/getarcaneapp/arcane)'s own containers | `docker`, `arcane_*` |
| Edge | [Traefik](https://github.com/traefik/traefik) routes (one file per domain, each route naming the host that serves it), headers and certificates, issued once by [Cert Warden](https://github.com/gregtwallace/certwarden) and fetched as files | `traefik_server`, `certwarden_*`, `config/routes/<domain>.yml` |
| Observability | The [OpenTelemetry](https://github.com/open-telemetry/opentelemetry-collector-contrib) agent on each host, [Loki](https://github.com/grafana/loki), [VictoriaMetrics](https://github.com/VictoriaMetrics/VictoriaMetrics), [Grafana](https://github.com/grafana/grafana)'s provisioned data sources and dashboards, exposure scans | `otel_agent`, `loki_server`, `victoria_server`, `grafana_server`, `exposure_watch` |
| Backups | The [Arkeep](https://github.com/arkeep-io/arkeep) server and agents, the [restic](https://github.com/restic/restic) [REST target](https://github.com/restic/rest-server) and mirror | `arkeep_*`, `restic_*` |
| Security | The [Wazuh](https://github.com/wazuh/wazuh) agents and the manager's kernel setting | `wazuh_*` |
| Consoles | [Cmdr](hosts/roles/cmdr/README.md) (the fleet console), [Muximux](https://github.com/mescon/Muximux) tiles, [Homarr](https://github.com/homarr-labs/homarr) and its sign-in gate | `cmdr`, `muximux`, `homarr` |
| Shared services | [Garage](https://garagehq.deuxfleurs.fr) S3, notifications ([Apprise](https://github.com/caronc/apprise), or a relay to [Home Assistant](https://www.home-assistant.io) [Supernotify](https://supernotify.rhizomatics.org.uk)) and run reports, scheduled apt and [Compose](https://docs.docker.com/compose/) updates, [Forgejo runner](https://code.forgejo.org/forgejo/runner) | `garage`, `apprise`, `apt_updates`, `compose_updates`, `forgejo_runner` |
| Secrets access | Who can decrypt which secret, derived from tags | `config/secrets/`, `scripts/access.sh` in the fleet repo |
| Platforms | What kind of machine each host is ([Debian](https://www.debian.org), [Ubuntu](https://ubuntu.com), [Alpine](https://alpinelinux.org), Unraid), so a role runs only where it can: capabilities, releases, tool versions, and portable package, repository, service, schedule, boot and download tasks | `hosts/platforms/`, the `platform` role, `os:` and `arch:` in the host table |
| Windows hosts (experimental) | Clock, Windows Update policy, Defender, firewall, Remote Desktop, [OpenSSH](https://www.openssh.com) and Tailscale, from a pull-only PowerShell reconciler | `windows/`, `windows_*` variables |

### Not managed: owned by something else

> These, and just about everything else running on your host, is managed independently. 

| Thing | Owner | Consigliere's part |
|---|---|---|
| Application stacks (`stacks/`) | **Arcane**, which syncs them from git and owns drift and redeploys | Installs Arcane, never touches the running containers |
| Edits made in an app's own UI: Grafana dashboards saved in the UI, Muximux tiles you add, Homarr boards | **You, in that app** | Only what is declared is restored; everything else is yours |
| Who may sign in, groups, passkeys, OIDC clients | **Your identity provider** (for example [Pocket ID](https://github.com/pocket-id/pocket-id)) | Reads the [OIDC](https://en.wikipedia.org/wiki/OpenID_Connect) client ID and secret from a sops secret |
| [DNS](https://en.wikipedia.org/wiki/Domain_Name_System) records, registrar settings | **Your DNS provider** | Documents the names; the one automated part is the [ACME](https://en.wikipedia.org/wiki/Automatic_Certificate_Management_Environment) challenge record |
| Tailscale ACLs, tailnet settings, key expiry | **The Tailscale admin console** | Enrolls the host; never edits the policy |
| Cloud provider firewalls and security lists (for example Oracle's) | **The provider** | Leaves them alone |
| Creating hosts: VMs, VPSs, bare metal, hypervisor guests | **You** (provisioning is not built) | Takes a host that already exists and makes it converge |
| Proxmox, Unraid and the hardware under them | **The platform itself** | Container-based roles run on Unraid and Alpine hosts; Proxmox has its own [guide](docs/proxmox-host.md) |
| Data inside services: backups' contents, databases, object storage buckets' contents | **The service and you** | Runs the service and declares buckets and keys, not the data |
| Hand-registered credentials: the Forgejo runner registration, Garage's capacity layout | **You, once** | Keeps the result in place afterwards |

The full table, with the mechanism and rollback for each row, is [docs/ownership.md](docs/ownership.md).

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

Reconcile runs at low CPU and disk priority and caps the journal, so it does not compete with what the host is really for. `RECONCILE_PROFILE=1` prints per-task timings. The variables are in the [command-line reference](docs/cli-reference.md).

## Secrets

Nothing sensitive is committed to this repo, ever. Secrets live in your fleet repo under `config/secrets/<kind>/<name>.yml`, encrypted with [sops](https://github.com/getsops/sops) to the [age](https://github.com/FiloSottile/age) public keys of the hosts allowed to read them. A host decrypts only what it is a recipient of, with a private key that never leaves it. Who can read what follows from each host's tags: add `util: [arkeep]` to a host, run `scripts/access.sh sync`, and it can read the Arkeep secrets. The `load_secrets` role is the only code that reads them. See [docs/security.md](docs/security.md).

## The role library

<details>
<summary><b>Roles by area</b> (each links to its README where it has one)</summary>

| Area | Roles |
|---|---|
| Ground floor | `baseline`, `tailscale`, `sops`, `docker`, `firewall`, `timezone`, `dns_resolver`, `nic_offload`, `data_disk` |
| Edge and certificates | [`traefik_server`](hosts/roles/traefik_server/README.md), `certwarden_server`, `certwarden_agent` |
| Observability | [`otel_agent`](hosts/roles/otel_agent/README.md), [`loki_server`](hosts/roles/loki_server/README.md), `victoria_server`, [`grafana_server`](hosts/roles/grafana_server/README.md), `exposure_watch`, `beszel_hub`, `beszel_agent` |
| Backups | `arkeep_server`, `arkeep_agent`, [`restic_server`](hosts/roles/restic_server/README.md), `restic_mirror`, `pbs_server` |
| Security | `wazuh_agent`, `wazuh_server` |
| Consoles | [`cmdr`](hosts/roles/cmdr/README.md), [`muximux`](hosts/roles/muximux/README.md), [`homarr`](hosts/roles/homarr/README.md) |
| Shared services | [`garage`](hosts/roles/garage/README.md), `apprise`, `apprise_server`, [`notify_relay`, `notify_client`](hosts/roles/notify_relay/README.md), `apt_updates`, `compose_updates`, `semaphore_server`, [`forgejo_runner`](hosts/roles/forgejo_runner/README.md), `zwave_js_ui` |
| Containers | `arcane_server`, `arcane_agent` |
| Internals | `platform` (decides what kind of machine a host is), `fleet_plan` (reads tag manifests), `load_secrets`, [`safe_apply`](hosts/roles/safe_apply/README.md) (validate, keep a copy, apply, health-check, restore) |

</details>

## Documentation

| Read | For |
|---|---|
| [docs/architecture.md](docs/architecture.md) | How the pieces fit and why |
| [docs/ownership.md](docs/ownership.md) | What is managed, how, and how to roll it back |
| [docs/cli-reference.md](docs/cli-reference.md) | `bootstrap.sh`, `reconcile.sh` and their variables |
| [docs/platforms.md](docs/platforms.md) | Debian, Ubuntu, Alpine, ARM64, Unraid, macOS, Windows, and the platform layer that lets one role run on several |
| [docs/windows-host.md](docs/windows-host.md), [docs/proxmox-host.md](docs/proxmox-host.md), [docs/coordination-server.md](docs/coordination-server.md) | Specific host kinds |
| [docs/sigcli.md](docs/sigcli.md) | The design of `sigcli`, the admin command line (`cli/`) |
| [docs/security.md](docs/security.md) | Trust boundaries and secrets |
| [docs/decisions.md](docs/decisions.md), [docs/STATE.md](docs/STATE.md), [CHANGELOG.md](CHANGELOG.md) | Why it is this way, what is true now, what changed |
| [docs/credits.md](docs/credits.md) | Every component adopted, its licence, and what was passed over |
| [VISION.md](VISION.md) | Where it is going and what it will not do |

## Contributing

Pushes to `main` are what hosts apply, so the lint gate ([`ansible-lint`](https://github.com/ansible/ansible-lint) and [`yamllint`](https://github.com/adrienverge/yamllint) in `.github/workflows/lint.yml`) is the change-approval step: review pull requests like deployments. The project follows the [conformIT](https://github.com/almadon/conformIT) engineering standard; conventions for people and agents are in [AGENTS.md](AGENTS.md).

## Gratitudes

Consigliere is mostly glue around other people's software, and none of it would work without them. **Core** is what the framework itself is built from. **Extensions** are complementary: a host gets one only when its tags ask for it, and a fleet can run with none of them. Licences, and what was passed over, are in [docs/credits.md](docs/credits.md).

### Core

| Role it plays | Technology |
|---|---|
| Source of truth and delivery | [Git](https://git-scm.com); [GitHub](https://github.com) for hosting, read-only deploy keys and CI |
| Configuration engine | [Ansible](https://github.com/ansible/ansible), with the [`community.general`](https://github.com/ansible-collections/community.general), [`community.docker`](https://github.com/ansible-collections/community.docker) and [`ansible.posix`](https://github.com/ansible-collections/ansible.posix) collections |
| Network between hosts | [Tailscale](https://tailscale.com) |
| Secrets | [sops](https://github.com/getsops/sops) (encryption) with [age](https://github.com/FiloSottile/age) (per-host keys) |
| Scheduling the reconcile | [systemd](https://systemd.io) timers on Debian and Ubuntu; a container loop on Unraid and Alpine; [launchd](https://en.wikipedia.org/wiki/Launchd) on macOS; [Task Scheduler](https://en.wikipedia.org/wiki/Windows_Task_Scheduler) on Windows |
| Container engine | [Docker Engine](https://docs.docker.com/engine/) and [Compose](https://docs.docker.com/compose/) |
| Host access and protection (Linux) | [OpenSSH](https://www.openssh.com), [ufw](https://launchpad.net/ufw), [nftables](https://netfilter.org/projects/nftables/) (the guard on Docker's published ports), [unattended-upgrades](https://wiki.debian.org/UnattendedUpgrades) |
| Languages and data | [YAML](https://yaml.org), [Python](https://www.python.org), [Bash](https://www.gnu.org/software/bash/); [PowerShell 7](https://github.com/PowerShell/PowerShell) on Windows |

**Platforms it runs on:** [Debian](https://www.debian.org), [Ubuntu](https://ubuntu.com), [Alpine Linux](https://alpinelinux.org) (with [OpenRC](https://github.com/OpenRC/openrc)), [Unraid](https://unraid.net), [macOS](https://www.apple.com/macos/) and [Windows 11](https://www.microsoft.com/windows/windows-11) (experimental). How far each one is supported is in [docs/platforms.md](docs/platforms.md).

### Extensions

| Area | Technology | What it adds |
|---|---|---|
| Edge and certificates | [Traefik](https://github.com/traefik/traefik) | Edge proxy |
| | [Cert Warden](https://github.com/gregtwallace/certwarden) | Issues certificates once and hands them to the hosts that need them |
| Observability | [OpenTelemetry Collector](https://github.com/open-telemetry/opentelemetry-collector-contrib) | Ships logs and metrics from each host |
| | [Loki](https://github.com/grafana/loki), [VictoriaMetrics](https://github.com/VictoriaMetrics/VictoriaMetrics) | Store the logs and the metrics |
| | [Grafana](https://github.com/grafana/grafana) | Dashboards |
| | [Beszel](https://github.com/henrygd/beszel) | Lightweight host monitoring |
| Backups | [Arkeep](https://github.com/arkeep-io/arkeep) | Backup server and agents |
| | [restic](https://github.com/restic/restic), [rest-server](https://github.com/restic/rest-server) | Repository format, backup target and mirror |
| | [Proxmox Backup Server](https://www.proxmox.com/en/products/proxmox-backup-server/overview) ([community image](https://github.com/ayufan/pve-backup-server-dockerfiles)) | Backups of Proxmox guests |
| Security | [Wazuh](https://github.com/wazuh/wazuh) | Security monitoring |
| | [Nmap](https://nmap.org), [Shodan](https://www.shodan.io) | Exposure watch: what the internet can reach, checked against what is declared |
| | [docker-socket-proxy](https://github.com/Tecnativa/docker-socket-proxy) | Limits what a container may ask the Docker socket |
| Containers | [Arcane](https://github.com/getarcaneapp/arcane) | Syncs application stacks from git and manages containers |
| Consoles | [Cmdr](hosts/roles/cmdr/README.md) (part of this repo, served by [nginx](https://nginx.org)) | Fleet console, with map outlines from [Natural Earth](https://www.naturalearthdata.com) |
| | [Muximux](https://github.com/mescon/Muximux), [Homarr](https://github.com/homarr-labs/homarr) | Dashboards of links to your services |
| Notifications | [Apprise](https://github.com/caronc/apprise) ([API server](https://github.com/caronc/apprise-api)) | One call, many delivery services |
| Storage | [Garage](https://garagehq.deuxfleurs.fr) ([web UI](https://github.com/khairul169/garage-webui)) | S3-compatible object store |
| Automation | [Forgejo runner](https://code.forgejo.org/forgejo/runner) | CI jobs for [Forgejo](https://forgejo.org) |
| | [Semaphore UI](https://github.com/semaphoreui/semaphore) | Run Ansible from a web page |
| Home automation | [Z-Wave JS UI](https://github.com/zwave-js/zwave-js-ui) | Z-Wave controller |

### Pairs well with

These are not deployed by this repo. The framework can talk to them: [Home Assistant](https://www.home-assistant.io) with [Supernotify](https://supernotify.rhizomatics.org.uk) for alerts, and [Pocket ID](https://github.com/pocket-id/pocket-id) for sign-in.

### Building it

[ansible-lint](https://github.com/ansible/ansible-lint), [yamllint](https://github.com/adrienverge/yamllint) and [ShellCheck](https://www.shellcheck.net) keep the code honest, [conformIT](https://github.com/almadon/conformIT) is the engineering standard, and [Claude Code](https://claude.com/claude-code) assists with the work.

## License

[MIT](LICENSE) ([about the licence](https://en.wikipedia.org/wiki/MIT_License)).
