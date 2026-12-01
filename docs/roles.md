# Role library

A host's tags choose which of these roles run on it. The roles are in [`hosts/roles/`](../hosts/roles); each name below links to its README where it has one.

| Area | Roles |
|---|---|
| Ground floor | `baseline`, `tailscale`, `sops`, `docker`, `firewall`, `timezone`, `dns_resolver`, `nic_offload`, `data_disk` |
| Edge and certificates | [`traefik_server`](../hosts/roles/traefik_server/README.md), `certwarden_server`, `certwarden_agent` |
| Observability | [`otel_agent`](../hosts/roles/otel_agent/README.md), [`loki_server`](../hosts/roles/loki_server/README.md), `victoria_server`, [`grafana_server`](../hosts/roles/grafana_server/README.md), `exposure_watch`, `beszel_hub`, `beszel_agent` |
| Backups | `arkeep_server`, `arkeep_agent`, [`restic_server`](../hosts/roles/restic_server/README.md), `restic_mirror`, `pbs_server` |
| Security | `wazuh_agent`, `wazuh_server` |
| Consoles | [`cmdr`](../hosts/roles/cmdr/README.md), [`muximux`](../hosts/roles/muximux/README.md), [`homarr`](../hosts/roles/homarr/README.md) |
| Shared services | [`garage`](../hosts/roles/garage/README.md), `apprise`, `apprise_server`, [`notify_relay`, `notify_client`](../hosts/roles/notify_relay/README.md), `apt_updates`, `compose_updates`, `semaphore_server`, [`forgejo_runner`](../hosts/roles/forgejo_runner/README.md), `zwave_js_ui` |
| Containers | `arcane_server`, `arcane_agent` |
| Internals | `platform` (decides what kind of machine a host is), `fleet_plan` (reads tag manifests), `load_secrets`, [`safe_apply`](../hosts/roles/safe_apply/README.md) (validate, keep a copy, apply, health-check, restore) |
