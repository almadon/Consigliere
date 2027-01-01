# arcane_exposure

Reports container ports that are published to the outside and that nothing declares. It asks the Arcane manager, which already lists every
container's port mappings on every host with an agent, so nothing runs on the other hosts. It complements two other checks:

| Check | Looks from | Catches |
| --- | --- | --- |
| `exposure_watch` | outside, over the internet | what answers now, on the public addresses |
| the Docker guard (`firewall` role) | the host's own firewall | blocks undeclared published ports from untrusted interfaces |
| `arcane_exposure` (this role) | inside, from Docker's own port list | a container that publishes a port it should not, even one the firewall or the scan does not reach yet |

## Settings

- `arcane_exposure_manager_url`: the manager's URL.
- The secret `arcane.monitor` with `arcane_monitor_api_key`: a **read-only** Arcane API key (Arcane: Settings, API Keys, scoped to read environments and containers).
  Keep it apart from the key that adds agents (`arcane.api`).
- `arcane_exposure_targets` defaults to `exposure_watch_targets`: what each host may publish (Arcane environment name = the `name` in the list).
  `arcane_exposure_allow` adds ports without touching the scan's list.
- `arcane_exposure_scope`: `declared` (default) judges only hosts that have an entry, that is hosts with a public address; `all` judges every environment.
- A port counts as exposed when it is bound to all interfaces or to an address that is not loopback, private or Tailscale. Containers on the host network are not in
  Arcane's port list; the firewall rules cover them.

## Running it

`fleet-arcane-exposure --print` shows the findings without notifying or storing anything. A run notifies new findings once (fleet-notify), repeats them every
`arcane_exposure_repeat_days` while they persist, and exits 1 when anything is found. An offline environment is itself reported, because its ports were not checked.

## Not verified

Written against Arcane's OpenAPI description and tested against a mock manager only: the real response fields (`hostIp`, `isPublished`, the pagination fields)
and the permission the key needs have not been checked on the real manager. The first run should be `--print`.
