"""Run: python3 -m unittest discover -s hosts/tests   (from the repository root; needs PyYAML and Jinja2)

Renders the postgres_ha and valkey_ha templates for a three-node cluster and checks what each node gets: its own address, the same cluster for everyone,
one starting primary, and nothing listening on an address other than the node's own."""
import os
import unittest

import jinja2
import yaml

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "roles")
NODES = [{"name": "nova", "address": "100.64.0.1"}, {"name": "constant", "address": "100.64.0.2"}, {"name": "armoni", "address": "100.64.0.3"}]


def render(role, template, **ctx):
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(os.path.join(ROOT, role, "templates")), undefined=jinja2.StrictUndefined)
    return env.get_template(template).render(**ctx)


def defaults(role):
    with open(os.path.join(ROOT, role, "defaults", "main.yml")) as fh:
        return yaml.safe_load(fh)


class PostgresHa(unittest.TestCase):
    def ctx(self, me):
        d = defaults("postgres_ha")
        d.update(postgres_ha_nodes=NODES, inventory_hostname=me["name"], _postgres_ha_self=me, postgres_ha_superuser_password="s" * 20,
                 postgres_ha_standby_password="t" * 20, postgres_ha_admin_password="a" * 20, postgres_ha_users={"pangolin": "p" * 20},
                 postgres_ha_databases=[{"name": "pangolin", "owner": "pangolin"}])
        return d

    def test_compose_is_valid_and_bound_to_the_nodes_own_address(self):
        for me in NODES:
            c = yaml.safe_load(render("postgres_ha", "docker-compose.yml.j2", **self.ctx(me)))
            ports = c["services"]["etcd"]["ports"] + c["services"]["postgres"]["ports"]
            self.assertTrue(ports and all(p.startswith(me["address"] + ":") for p in ports), ports)
            self.assertEqual(c["services"]["postgres"]["hostname"], me["name"])

    def test_every_node_gets_the_same_etcd_cluster(self):
        seen = set()
        for me in NODES:
            c = yaml.safe_load(render("postgres_ha", "docker-compose.yml.j2", **self.ctx(me)))
            seen.add(c["services"]["etcd"]["environment"]["ETCD_INITIAL_CLUSTER"])
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen.pop(), "nova=http://100.64.0.1:2380,constant=http://100.64.0.2:2380,armoni=http://100.64.0.3:2380")

    def test_environment_file(self):
        env = dict(l.split("=", 1) for l in render("postgres_ha", "postgres-ha.env.j2", **self.ctx(NODES[1])).splitlines() if "=" in l and not l.startswith("#"))
        self.assertEqual(env["ETCD3_HOSTS"], '"100.64.0.1:2379","100.64.0.2:2379","100.64.0.3:2379"')
        self.assertEqual(env["PG_CONNECT_ADDRESS"], "100.64.0.2:5432")
        self.assertEqual(env["RESTAPI_CONNECT_ADDRESS"], "100.64.0.2:8008")
        self.assertEqual(env["SCOPE"], "pangolin")

    def test_sql_is_repeatable(self):
        sql = render("postgres_ha", "databases.sql.j2", **self.ctx(NODES[0]))
        self.assertIn("IF NOT EXISTS (SELECT FROM pg_roles", sql)
        self.assertIn("WHERE NOT EXISTS (SELECT FROM pg_database", sql)
        self.assertIn("ALTER ROLE \"pangolin\" PASSWORD '" + "p" * 20 + "'", sql)


class ValkeyHa(unittest.TestCase):
    def ctx(self, me, primary=None):
        d = defaults("valkey_ha")
        d.update(valkey_ha_nodes=NODES, _valkey_ha_self=me, _valkey_ha_primary_node=primary or NODES[0], valkey_ha_password="v" * 20)
        return d

    def test_only_the_replicas_follow_the_primary(self):
        self.assertNotIn("replicaof", render("valkey_ha", "valkey.conf.j2", **self.ctx(NODES[0])))
        for me in NODES[1:]:
            self.assertIn("replicaof 100.64.0.1 6379", render("valkey_ha", "valkey.conf.j2", **self.ctx(me)))

    def test_sentinel_quorum_is_a_majority(self):
        s = render("valkey_ha", "sentinel.conf.j2", **self.ctx(NODES[2]))
        self.assertIn("sentinel monitor pangolin 100.64.0.1 6379 2", s)
        self.assertIn("sentinel announce-ip 100.64.0.3", s)
        one = dict(self.ctx(NODES[0]), valkey_ha_nodes=NODES[:1])
        self.assertIn("6379 1", render("valkey_ha", "sentinel.conf.j2", **one))

    def test_compose_is_valid_and_bound_to_the_nodes_own_address(self):
        for me in NODES:
            c = yaml.safe_load(render("valkey_ha", "docker-compose.yml.j2", **self.ctx(me)))
            ports = c["services"]["valkey"]["ports"] + c["services"]["sentinel"]["ports"]
            self.assertTrue(all(p.startswith(me["address"] + ":") for p in ports), ports)


if __name__ == "__main__":
    unittest.main()
