# newt_site

Runs **Newt**, Pangolin's site connector, on a host (tag `feat/newt`, feature branch `feat/pangolin`). Newt opens an outbound WireGuard tunnel to a Pangolin server; Pangolin then reaches the services on this host's network through it. The host needs no inbound port and no public address, which is the point: a service behind NAT or a firewall can be published through the edge without opening anything.

Written for Debian (`platform.yml`: `written_for: debian`, requires Docker).

## What you need

| | |
|---|---|
| Variable `newt_site_endpoint` | the Pangolin server, for example `https://pg.example.com` (fleet group vars) |
| Secret `newt.site` | one key, `newt_site_provisioning_key`, created in Pangolin (below) |

## Enrolling a site

1. In Pangolin, open the organization the site belongs to, then Sites, Provisioning Keys, and create a key. Give it a **usage limit** (the number of hosts you will enrol) and an **expiry**; a key that runs out or expires simply stops enrolling new sites.
2. Store it as the sops secret `newt.site` (key `newt_site_provisioning_key`) and tag the host `feat: [newt]`.
3. On its first start Newt trades the key for its own site id and secret and keeps them in `newt_site_dir/config/newt.json`; from then on it ignores the key. The site appears in Pangolin named after the host (`newt_site_name`), and depending on the organization's settings may wait for an admin's approval.

A provisioning key belongs to one organization. A host for another organization sets `newt_site_secret_scope` to another scope and grants it with `extra_grants` in `config/access.yml`.

## Things to know

- A host that loses `newt_site_dir/config` enrols again and uses the key once more, and the old site stays in Pangolin until it is deleted there.
- `newt_site_host_network: true` (default) lets Newt reach services on the host as `localhost`. Set it to false to keep Newt on a bridge network.
- `newt_site_docker_socket: true` lets Newt read container labels (read-only socket; it is still root-equivalent on the host), so it is off by default.
- `newt_site_networks` (with `newt_site_host_network: false`) puts Newt on existing Docker networks, so a Pangolin target can be a container name such as `http://vaultwarden:80` instead of a published host port.
- The environment and compose files are applied with `safe_apply`: if Newt is not healthy (connected to Pangolin) after a change, the previous files are restored and the run fails.
- The image is `fosrl/newt:latest` by default; pin `newt_site_version` to hold a release back.

## Not verified

The role has not run on a host yet. Unchecked: the environment variable names Newt reads for the provisioning key and the site name (both the `SITE_*` and `NEWT_*` spellings are set), that the image's health check works with `CMD-SHELL`, and the behaviour when Pangolin holds a new site for approval.
