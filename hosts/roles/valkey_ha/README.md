# valkey_ha

A highly available Valkey (Redis-compatible): on every tagged host a Valkey server and a Sentinel. One node starts as the primary, the others replicate it, and the Sentinels
vote to promote a replica when the primary is unreachable. Written for Pangolin's cluster mode, which shares state through a Redis-compatible server.

## Settings

`valkey_ha_nodes` lists every node as `{name, address}` (the inventory name and a Tailscale address the others can reach; every port is published on that address only).
Use an odd number: 1 for a trial, 3 to survive one node failing (the quorum is a majority). `valkey_ha_primary` names the node that starts as primary (default: the first).
The secret `valkey.ha` holds `valkey_ha_password` (letters, digits, `-` and `_`, 16 or more): used by clients, replication and the Sentinels.

## The configuration files are written once

Valkey and Sentinel rewrite `valkey.conf` and `sentinel.conf` during a failover (who the primary is now). The role therefore writes them only when they do not exist; a later run leaves
them alone, so it cannot point a node back at a primary that is no longer one. To change a setting or the password on a running cluster: edit the file on each node by hand (or use
`valkey-cli`/Sentinel's `CONFIG SET`), or, for a cluster that is down or being rebuilt, set `valkey_ha_rewrite_config: true` for one run and then remove it.

## Finding the primary

`valkey-cli -h <node address> -p 26379 -a <password> sentinel get-master-addr-by-name pangolin` answers with the current primary. Pangolin takes one address, so the Pangolin cluster
step puts a small HAProxy in front that follows the primary.

## Recovery plan (VERIFY: not yet tested)

Valkey here is a cache and coordination store (Pangolin's cluster sync), not the system of record, so losing all of it loses sessions and in-flight state, not configuration. Rebuild:
remove `/opt/valkey-ha` and the `valkey-data` volume on every node, run the role with `valkey_ha_rewrite_config: true`, start the primary first.

## Not verified

Tested only by rendering the templates (`hosts/tests/test_ha_roles.py`). Not yet run on a host: the container user (`valkey_ha_uid`, 999 assumed) owning the directories, the
health check's password lookup, `sentinel sentinel-pass`, and a real failover.
