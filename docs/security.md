# Security

This page says what Consigliere trusts, how it protects secrets and where its limits are. There is no `SECURITY.md` or private reporting channel for vulnerabilities yet.

## What trusts what

Every host trusts git. A push to `main`, on the framework or on your fleet repo, is applied by every host that tracks it, so review is the approval step. Protect both default branches and treat a pull request as a deployment.

The framework repo is public and holds nothing site-specific: a hostname, address, token or key in it is a bug. Those belong in your private fleet repo, which each host reads with its own read-only deploy key.

Collections that need to be newer than the operating system's Ansible come from Ansible Galaxy at an exact version (`hosts/requirements-hosts.yml`). They are downloaded over TLS and checked against Galaxy's own checksum, without a signature check. Releases installed by the `artifact` task are checked against a SHA-256 digest recorded in the data, and a wrong digest stops the run. Where a release's own `.sha256` file is used instead, the check is only as trustworthy as that release.

A wrong entry in the host table can't make a host run another platform's roles. On an ordinary host the host's own facts win, and `os:` and `arch:` only produce a warning when they disagree. Inside a container (Unraid, Alpine) the table is what says what the host is.

## Secrets

Backup credentials, API keys and tokens live in the fleet repo under `config/secrets/<kind>/<name>.yml`, encrypted with sops. Each file is encrypted to the age keys of the hosts allowed to read it, and a host's private key never leaves it. The `load_secrets` role is the only code that reads them, so the backend can change. Tailscale auth keys are never stored; `bootstrap.sh` asks for one. The fleet template ships a pre-commit check that refuses an unencrypted secret. A role that writes a credential to disk uses mode `0600` and `no_log` on the task.

## Network exposure

Hosts are closed to the world by default. ufw denies inbound traffic except what arrives on the tailnet interface and the ports a tag asks for, so your Tailscale access rules decide which machines can reach each other. SSH is reachable over Tailscale, or from LAN networks listed in `firewall_ssh_from`. A host that isn't on the tailnet yet keeps SSH open, with a warning, so it can't be locked out.

Ports published by Docker bypass ufw, so the `firewall` role adds a guard for them. `exposure_watch` scans public addresses on a schedule and reports anything the fleet did not declare. Public web routes go through Traefik, with header profiles (`app`, `strict`, `relaxed`, `framed`) and sign-in through an OIDC provider.

## Known limits

A compromised host can read the whole fleet repo: your host table, settings, routes and the encrypted secret files. It can decrypt only the secrets it is a recipient of, and its deploy key can't push. To remove it, take its key out of the recipients with `scripts/access.sh`, remove its deploy key, and change the values of the secrets it could read, because it has seen them. Don't enrol a host you don't trust.

Consigliere doesn't back up the hosts' age keys. A host that loses its key has to be added again.

Cloud provider firewalls are out of reach of an agent on the host and are not managed.

The Wazuh stack in `stacks/wazuh/` ships with default credentials that must be changed before it listens beyond localhost; its README has the procedure. It has not been run against a live host (VERIFY).
