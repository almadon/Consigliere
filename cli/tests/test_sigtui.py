"""sigtui, driven headless against a made-up fleet and fake hosts. Skipped when Textual is not installed."""
import asyncio
import os
import sys
import tempfile
import time
import unittest

CLI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, CLI)

try:
    from textual.widgets import DataTable, Static, TabbedContent

    from sigcli import fleet as F  # noqa: E402

    from sigcli import tui
except ImportError:
    tui = None

FW, FLEET = "a" * 40, "b" * 40


def answer(extra=()):
    lines = ["probe=1", "workdir=/x", f"applied={FW}-{FLEET} {int(time.time()) - 120}", "log_age=60", "log_errors=0",
             "recap=ok=1 changed=0 unreachable=0 failed=0", "unit_state=inactive", "unit_result=success", "units=ok", "containers=ok"]
    return "\n".join(lines + list(extra) + ["probe_end=1"])


class Hosts:
    def __init__(self, fail=None):
        self.asked, self.fail = [], fail

    def tailnet(self):
        if self.fail:
            raise F.Problem(self.fail)
        return {"web1": {"ip": "192.0.2.1", "online": True}, "db1": {"ip": "192.0.2.2", "online": False}}

    def ssh(self, ip, command, timeout):
        self.asked.append(ip)
        return 0, answer(["container_bad=[bold]evil[/bold] \x1b[31mred|Restarting (1)"])


@unittest.skipUnless(tui, "needs Textual (the tui extra)")
class Tui(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.root = self.dir.name
        self.write("config/inventory/hosts.yml", "all:\n  hosts:\n    web1: {type: vps, util: [docker], cert: []}\n    db1: {type: lxc}\n")
        self.write("config/access.yml", "admins: {me: age1admin}\nhosts: {web1: age1web}\n")
        self.write("config/secrets/app/server.yml", "password: ENC[do-not-show]\nsops:\n  age:\n  - {recipient: age1web}\n")
        self.write("config/secrets/app/open.yml", "password: hunter2\n")
        for name, body in (("routes.sh", "echo 'web1  a.example -> http://app:80'"), ("preflight.sh", "echo checked $1; exit 1")):
            self.write(f"scripts/{name}", f"#!/bin/sh\n{body}\n")
            os.chmod(os.path.join(self.root, "scripts", name), 0o755)

    def write(self, rel, text):
        path = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            fh.write(text)

    def drive(self, scenario, hosts):
        async def go():
            app = tui.SigTui(self.root, remote=hosts, heads={"framework": (FW, 1), "fleet": (FLEET, 1)})
            async with app.run_test(size=(120, 40)) as pilot:
                await app.workers.wait_for_complete()
                await scenario(app, pilot)
        asyncio.run(go())

    @staticmethod
    def rows(app, table):
        widget = app.query_one(f"#{table}", DataTable)
        return [[str(c) for c in widget.get_row_at(i)] for i in range(widget.row_count)]

    @staticmethod
    def text(app, widget):
        return str(app.query_one(f"#{widget}", Static).render())

    async def press_and_wait(self, app, pilot, key):
        await pilot.press(key)
        await app.workers.wait_for_complete()
        await pilot.pause()

    def test_opening_contacts_no_host_and_shows_no_health(self):
        hosts = Hosts()

        async def scenario(app, pilot):
            self.assertEqual(hosts.asked, [])
            self.assertEqual({r[0] for r in self.rows(app, "health-table")}, {"not checked"})
            self.assertIn("Press r", self.text(app, "health-note"))
        self.drive(scenario, hosts)

    def test_health_after_r_shows_the_worst_first_and_plain_text(self):
        hosts = Hosts()

        async def scenario(app, pilot):
            await self.press_and_wait(app, pilot, "r")
            rows = self.rows(app, "health-table")
            self.assertEqual([r[:2] for r in rows], [["FAILING", "web1"], ["UNKNOWN", "db1"]])
            detail = self.text(app, "health-detail")
            self.assertIn("[bold]evil[/bold]", detail, "markup from a host is shown, not obeyed")
            self.assertNotIn("\x1b", detail + rows[0][3])
            self.assertIn("1 failing, 1 unknown", self.text(app, "health-note"))
            self.assertEqual(hosts.asked, ["192.0.2.1"])
        self.drive(scenario, hosts)

    def test_a_check_that_cannot_run_leaves_nothing_looking_healthy(self):
        hosts = Hosts()

        async def scenario(app, pilot):
            await self.press_and_wait(app, pilot, "r")
            hosts.fail = "could not read the tailnet"
            await self.press_and_wait(app, pilot, "r")
            self.assertEqual({r[0] for r in self.rows(app, "health-table")}, {"not checked"})
            self.assertIn("could not run", self.text(app, "health-note"))
            self.assertTrue(app.is_running)
        self.drive(scenario, hosts)

    def test_tabs_show_hosts_routes_secrets_and_checks_without_secret_values(self):
        async def scenario(app, pilot):
            await pilot.press("2")
            await pilot.pause()
            self.assertEqual(app.query_one(TabbedContent).active, "hosts")
            self.assertIn("app.server", self.text(app, "hosts-detail"))
            self.assertIn("a.example", self.text(app, "routes-text"))
            await pilot.press("4")
            secrets = self.rows(app, "secrets-table")
            self.assertEqual(sorted(secrets), [["app.open", "NOT ENCRYPTED"], ["app.server", "web1"]])
            await self.press_and_wait(app, pilot, "c")
            self.assertEqual(app.query_one(TabbedContent).active, "setup")
            self.assertIn("FAILED (exit 1)", self.text(app, "checks-text"))
            self.assertIn("checked --strict", self.text(app, "checks-text"))
            everything = str(secrets) + "".join(self.text(app, w) for w in ("hosts-detail", "routes-text", "checks-text", "health-detail"))
            self.assertNotIn("hunter2", everything)
            self.assertNotIn("do-not-show", everything)
        self.drive(scenario, Hosts())


if __name__ == "__main__":
    unittest.main()
