# pangolin_server

**Feature branch (`feat/pangolin`), not for `main` yet.** Runs [Pangolin](https://docs.pangolin.net): an identity-aware reverse proxy and WireGuard tunnel server, as three containers (Pangolin, Gerbil, Traefik) after the project's own manual Docker Compose install. It is an alternative to [`traefik_server`](../traefik_server/README.md): a host runs one of them, because both want ports 80 and 443. Tag a host `util: [pangolin]`.

- **Owns:** `/opt/pangolin` (compose file, `config/config.yml`, `config/traefik/*`), the three containers, the certificate store (`config/letsencrypt`) and Pangolin's database (`config/db`).
- **Does not own:** the organisation, sites, resources and users inside Pangolin. They live in its database, created in the dashboard, with the Integration API or from blueprints (planned: a `pangolin_sites` role and blueprints generated from `config/routes/`).
- **Written for Debian** (`platform.yml`). Paths and ports are Debian's; another platform gets its layout from the platform profile.

## Settings and secrets

See `defaults/main.yml`. The secret `pangolin.server` holds `pangolin_server_secret` (and, when used, `pangolin_server_acme_dns_env`, `pangolin_server_mm_admin_token`, `pangolin_server_mm_provider_token`).

## First start (manual, once)

1. Reconcile the host. Pangolin prints a one-time setup token in its log (`docker logs pangolin`); open `https://<dashboard host>/auth/initial-setup` and create the first admin. **VERIFY** the path on the version you run.
2. Create the organisation. Enterprise Edition: Server Admin > License, enter the key (it binds to this server's host ID; a rebuilt server needs the binding cleared first).
3. Create an Integration API key for the organisation (used for blueprints, later by Ansible).

## Address pools (Tailscale alongside Pangolin)

Pangolin hands out tunnel addresses from three pools that default to the 100.64.0.0/10 range Tailscale uses for node addresses. On a host that also runs Tailscale set `pangolin_server_gerbil_subnet_group`, `pangolin_server_orgs_subnet_group` and `pangolin_server_orgs_utility_subnet_group` to a private range that nothing in the tailnet (subnet routes included) uses. The pools must not overlap each other or the subnet an organization was given when it was created (Organization settings). After changing the exit-node pool on an existing install run `docker exec pangolin pangctl clear-exit-nodes`, then restart Gerbil so it registers again, and Traefik after it (Traefik shares Gerbil's network namespace and loses it when Gerbil restarts; until then ports 80 and 443 are refused); organizations that already exist keep their subnet.

## Sign-in with your own identity provider (Pocket ID)

The identity provider is set up in the dashboard and kept in Pangolin's database, not in this role's configuration, so it is a manual step (checked against docs.pangolin.net/manage/identity-providers/pocket-id, 2026-12-31).

1. The provider must be reachable from the internet and **not** protected by Pangolin itself, or sign-in would depend on itself.
2. In Pocket ID create an OIDC client named for Pangolin; leave the callback URL empty for now. Note the client ID, client secret, authorization URL and token URL.
3. In Pangolin (Server Admin, Identity Providers) add an OAuth2/OIDC provider with those four values, scopes `openid profile email`, and **Identifier Path `preferred_username`**. Save, then copy the redirect URL from its General tab.
4. Back in Pocket ID add that redirect URL to the client's callback URLs.
5. Add your user in Pangolin by hand (manual provisioning) or turn on auto provisioning (just in time) with a role mapping. Keep the first local admin as the break-glass login.

Store the client secret in your password manager, not in the repository: only Pangolin needs it.

## Certificates by DNS challenge (wildcards)

HTTP-01 (the default) gets one certificate per name and needs nothing from the DNS provider. DNS-01 is needed for a wildcard and for names that are not
yet reachable on port 80. Set, for the host:

```yaml
pangolin_server_acme_challenge: dns
pangolin_server_acme_dns_provider: bunny            # the provider's name in lego (Traefik's ACME client), docs: go-acme.github.io/lego/dns
pangolin_server_prefer_wildcard_cert: true          # optional: one *.example.com certificate per base domain
```

and put the provider's credentials in the secret `pangolin.server` as a map (the variable names are the provider's, see lego's page for it):

```yaml
pangolin_server_acme_dns_env:
  BUNNY_API_KEY: "..."
```

The role refuses to run a DNS challenge without a provider and credentials. Switching from HTTP-01 to DNS-01 rewrites Traefik's static configuration; the compose
file is applied outside `safe_apply`, so a wrong credential shows up as a certificate that stays pending, not a rollback: read `docker logs traefik`.
A DNS provider's API key can be more powerful than the job needs (some are account-wide). Use a key limited to the zones where the provider allows it (bunny.net offers
scoped keys), or point `_acme-challenge.<domain>` by CNAME at a small zone of its own, which also serves zones in another account with no second key.

## Gotchas found while reading the documentation (2026-12-31)

- **Middlewares are global or a separate tool.** `traefik.additional_middlewares` in Pangolin's config applies to every resource router, not one. The `rate_limit` in its config file is only for the browser gateway, and `rate_limits` throttles Pangolin's own API. Per-resource rate limits, headers and CrowdSec need [Middleware Manager](https://github.com/hhftechnology/middleware-manager) (community, not supported by Pangolin), which this role can run (`pangolin_server_middleware_manager`).
- **Middleware Manager's rules are its own state.** They are set in its UI and kept in `mm-data/`, not in git. It can also rewrite Traefik's `traefik_config.yml` (plugins); this role writes that file, so a reconcile puts the managed version back.
- **Middleware Manager needs its login.** 5.0.0 had none. From 5.1.0 `ADMIN_TOKEN` protects the UI and API, and `PROVIDER_TOKEN` protects the configuration Traefik polls. This role refuses to start it without two different tokens of 16 or more characters, and publishes its port on the tailnet address only.
- **Traefik's API (port 8080) has no login.** It is not published: Traefik shares Gerbil's network, and only Gerbil's ports are.
- **The database migrates forward on start.** A newer image cannot go back, so the compose file is written outside `safe_apply` (decision 34 leaves out services that migrate their data); the configuration files are inside it and roll back if Pangolin is unhealthy.
- **Certificates.** Wildcards need DNS-01 with a provider Traefik supports; the resolver name must match Pangolin's `cert_resolver`. Cert Warden is not used by this role.
- **High availability is Enterprise only** (clustering). One edge host is a single point of failure for every published site; Tailscale stays as the management path.
- **Not verified:** a live run of this role, the `safe_apply` health command, and image tag formats for pinning.
