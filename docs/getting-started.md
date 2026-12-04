# Getting started

This takes you from nothing to a first host that keeps itself up to date. You need a [Tailscale](https://tailscale.com) network, a GitHub account, a Debian or Ubuntu host you can reach as root, and on your own machine `git`, [sops](https://github.com/getsops/sops) and [age](https://github.com/FiloSottile/age). Other kinds of host have [their own guides](#particular-hosts).

## 1. Create your fleet repo

Your fleet repo is where your hosts, settings and encrypted secrets live. Make it from [consigliere-fleet-template](https://github.com/almadon/consigliere-fleet-template), keep it private, and turn on the commit check that refuses an unencrypted secret:

```bash
gh repo create <you>/<fleet-name> --private --template almadon/consigliere-fleet-template --clone
cd <fleet-name>
git config core.hooksPath .githooks
git clone https://github.com/almadon/Consigliere.git ../consigliere    # the scripts look for it here
scripts/secrets.sh init-admin    # your own key; back it up
```

The [template's README](https://github.com/almadon/consigliere-fleet-template#readme) covers the values to fill in before the first push.

## 2. Describe a host

Add it to `config/inventory/hosts.yml`. The key has to match the host's Tailscale name.

```yaml
all:
  hosts:
    web1:
      type: vps
      site: home
      util: [docker]    # what the host provides
      feat: [arkeep]    # agents it runs
```

Commit and push.

## 3. Bootstrap the host

On the host, as root:

```bash
apt-get update && apt-get install -y git
git clone --depth 1 https://github.com/almadon/Consigliere.git
bash Consigliere/hosts/bootstrap/bootstrap.sh
```

The script asks for the two repo addresses and, if the host isn't on your tailnet yet, a Tailscale auth key, which it never stores. It installs what it needs and makes a read-only deploy key for your fleet repo on the host. Unless you gave it a GitHub token to register the key itself, it prints the key and waits while you add it. It then runs a check pass and asks before applying anything or starting the timer. The [command-line reference](cli-reference.md) lists the variables for running it unattended.

## 4. Let the host read its secrets

The bootstrap ends by printing the host's age public key. On your own machine:

```bash
scripts/access.sh add-host web1 <age public key>
scripts/access.sh sync
```

Commit and push, and the host picks up the change on its next run.

## Secrets

Nothing sensitive is ever committed to the framework repo. Secrets live in your fleet repo under `config/secrets/<kind>/<name>.yml`, encrypted to the public keys of exactly the hosts allowed to read them. A host's private key is made on the host and never leaves it.

Who can read what follows from each host's tags. If you add `util: [arkeep]` to a host and run `scripts/access.sh sync`, that host can read the Arkeep secrets. The `load_secrets` role is the only code that reads them. [Security](security.md) has the details.

## Particular hosts

Some kinds of host have their own guide: [Proxmox VE](proxmox-host.md), [Windows](windows-host.md) (experimental), [Alpine](../hosts/bootstrap/alpine/README.md) and [Unraid](../hosts/bootstrap/unraid/README.md). [Platforms](platforms.md) says which are supported, and how far.
