# Getting started

1. Create your private fleet repo from [consigliere-fleet-template](https://github.com/almadon/consigliere-fleet-template) ("Use this template", private).
2. Describe a host in `config/inventory/hosts.yml`, keyed by its Tailscale hostname.
3. On the new host, as root, run `hosts/bootstrap/bootstrap.sh`. It installs git and Ansible, clones this repo, grants the host a read-only deploy key for your fleet repo, runs one reconcile, and installs the timer.
4. Give the host its secrets from your admin machine: `scripts/access.sh add-host <name> <age key>`, then `sync`, then push.

The host generates its own age key; nothing secret is copied to it. Tailscale auth keys are never stored: `bootstrap.sh` prompts for one.

## Secrets

Nothing sensitive is committed to this repo, ever. Secrets live in your fleet repo under `config/secrets/<kind>/<name>.yml`, encrypted with [sops](https://github.com/getsops/sops) to the [age](https://github.com/FiloSottile/age) public keys of the hosts allowed to read them. A host decrypts only what it is a recipient of, with a private key that never leaves it. Who can read what follows from each host's tags: add `util: [arkeep]` to a host, run `scripts/access.sh sync`, and it can read the Arkeep secrets. The `load_secrets` role is the only code that reads them. See [security.md](security.md).

## Particular hosts

Some kinds of host have their own guide: [Proxmox VE](proxmox-host.md), [Windows](windows-host.md) (experimental), [Alpine](../hosts/bootstrap/alpine/README.md) and [Unraid](../hosts/bootstrap/unraid/README.md). Which platforms are supported, and how far, is in [platforms](platforms.md).
