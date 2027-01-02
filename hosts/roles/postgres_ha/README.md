# postgres_ha

A highly available PostgreSQL: on every tagged host, Patroni (inside Zalando's Spilo image) and one member of a small etcd cluster. etcd records who the leader is;
the other nodes replicate from it and one of them takes over when it fails. Written for Pangolin's cluster mode (`pangolin_server`), usable for anything else.

## Settings

`postgres_ha_nodes` lists every node as `{name, address}`: the name is the inventory name, the address is one the other nodes can reach (use the Tailscale address: every
port this role publishes is bound to the node's own address, so nothing listens publicly, and the tailnet encrypts the traffic between nodes). Use an odd number of nodes:
1 for a trial, 3 for a cluster that survives one node failing (etcd and Patroni need a majority). `postgres_ha_databases` names the databases and their owners.

The secret `postgres.ha` holds `postgres_ha_superuser_password`, `_standby_password`, `_admin_password` and `postgres_ha_users` (a map of role name to password). Passwords are
letters, digits, `-` and `_`, 16 or more, so they can travel through SQL and environment files without quoting.

## How it behaves

- Starting a node is safe at any time. It joins when etcd has a majority; a cluster that has lost its majority stops accepting writes until a majority is back.
- The databases and owners are created by whichever node is the leader when the reconciler runs, and again on any later run. It only creates what is missing.
- A node that was down comes back and catches up by itself.
- Clients connect to the leader. This role does not give them one stable address; that is what the HAProxy step of the Pangolin cluster adds (`/primary` on port 8008 answers 200
  only on the leader). Creating the databases asks PostgreSQL itself whether it is the primary (`pg_is_in_recovery()`) and waits for it to answer..

## Not safe_apply

The compose and environment files are written plainly, like the other data services. Rolling one member back by itself while the others run is not safe, and the image
migrates its own data.

## Recovery plan (VERIFY: not yet tested)

1. One node lost: the other two keep serving. Rebuild the host, tag it again, let the reconciler run. Its empty volume is filled from the leader. If the node keeps its name and
   address nothing else is needed; if not, remove the old member first (`docker exec postgres-ha-etcd etcdctl member list`, then `member remove <id>`).
2. Majority lost (two of three): stop the survivors, restore a backup into one, start it as a one-node cluster (`postgres_ha_nodes` with that node only), then add the rest back.
   A backup does not exist yet: before production use, schedule `pg_dumpall` from the leader to the restic repository (Arkeep), and restore it once to prove it.

## Not verified

Written from the Spilo and Patroni documentation and tested only by rendering the templates (`hosts/tests/test_ha_roles.py`). Not yet run on a host: the image's handling of
`PG_CONNECT_ADDRESS`, `RESTAPI_CONNECT_ADDRESS` and `ETCD3_HOSTS`, and the first election on three nodes, are the things to watch on the first run.
