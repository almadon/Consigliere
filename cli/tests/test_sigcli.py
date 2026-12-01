"""Tests for sigcli: no hosts, no real fleet, no secrets. Run: python -m unittest discover -s cli/tests (needs PyYAML)."""
import contextlib
import io
import os
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

CLI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, CLI)

from sigcli import fleet, health, main  # noqa: E402

NOW = 1_800_000_000
FW, FLEET = "a" * 40, "b" * 40
HEADS = {"framework": (FW, NOW - 86400), "fleet": (FLEET, NOW - 86400)}


def probe(*extra, drop=(), applied=(FW, FLEET, 600)):
    lines = ["probe=1", "workdir=/opt/fleet-reconcile", f"applied={applied[0]}-{applied[1]} {NOW - applied[2]}", "log_age=60",
             "recap=ok=10 changed=0 unreachable=0 failed=0", "log_errors=0", "unit_state=inactive", "unit_result=success",
             "units=ok", "containers=ok"]
    lines = [x for x in lines if x.split("=")[0] not in drop and x.split("=")[0] not in {e.split("=")[0] for e in extra}]
    return health.parse("\n".join(lines + list(extra) + ["probe_end=1"]))


def judge(facts, entry=None, heads=HEADS):
    status, findings, _ = health.judge(facts, entry or {}, heads, NOW)
    return status, " | ".join(text for _, text in findings)


class Judge(unittest.TestCase):
    def test_healthy(self):
        self.assertEqual(judge(probe())[0], "ok")

    def test_cut_off_probe_is_unknown(self):
        self.assertEqual(judge(health.parse("probe=1\nunits=ok"))[0], "unknown")

    def test_missing_record_is_unknown_not_ok(self):
        self.assertEqual(judge(probe(drop=("applied",)))[0], "unknown")

    def test_unreadable_main_is_unknown(self):
        status, text = judge(probe(), heads={"framework": None, "fleet": HEADS["fleet"]})
        self.assertEqual(status, "unknown")
        self.assertIn("framework", text)

    def test_services_or_containers_that_cannot_be_listed_are_unknown(self):
        self.assertEqual(judge(probe("units=error"))[0], "unknown")
        self.assertEqual(judge(probe("containers=error"))[0], "unknown")
        self.assertEqual(judge(probe(drop=("units",)))[0], "unknown")

    def test_docker_missing_matters_only_on_a_docker_host(self):
        self.assertEqual(judge(probe("containers=n/a"))[0], "ok")
        self.assertEqual(judge(probe("containers=n/a"), {"util": ["docker"]})[0], "unknown")

    def test_failed_run(self):
        self.assertEqual(judge(probe("unit_result=exit-code", "unit_state=failed"))[0], "failing")

    def test_container_host_reads_the_log(self):
        base = ("unit_state", "unit_result")
        self.assertEqual(judge(probe(drop=base))[0], "ok")
        self.assertEqual(judge(probe("recap=ok=1 changed=0 unreachable=0 failed=2", drop=base))[0], "failing")
        self.assertEqual(judge(probe("recap=ok=1 changed=0 unreachable=0 failed=10", drop=base))[0], "failing")
        self.assertEqual(judge(probe("log_errors=1", drop=base))[0], "failing")
        self.assertEqual(judge(probe(drop=base + ("log_age",)))[0], "unknown")
        self.assertEqual(judge(probe("log_age=7200", drop=base + ("recap",)))[0], "unknown")
        self.assertEqual(judge(probe("log_age=30", drop=base + ("recap",)))[0], "ok")

    def test_behind_main(self):
        old = "c" * 40
        status, text = judge(probe(applied=(old, FLEET, 600)))
        self.assertEqual(status, "failing")
        self.assertIn("behind on framework", text)
        fresh = {"framework": (FW, NOW - 300), "fleet": HEADS["fleet"]}
        status, text = judge(probe(applied=(old, FLEET, 600)), heads=fresh)
        self.assertEqual(status, "ok")
        self.assertIn("pending", text)

    def test_stale_apply_fails_even_when_main_just_moved(self):
        fresh = {"framework": (FW, NOW - 300), "fleet": HEADS["fleet"]}
        self.assertEqual(judge(probe(applied=("c" * 40, FLEET, 9 * 3600)), heads=fresh)[0], "failing")

    def test_units_and_containers(self):
        status, text = judge(probe("unit_failed=x.service", "container_bad=db|Restarting (1) 5 seconds ago"))
        self.assertEqual(status, "failing")
        self.assertIn("x.service", text)
        self.assertIn("container db: Restarting", text)
        self.assertEqual(judge(probe("container_exited=old|Exited (143) 3 months ago"))[0], "warning")

    def test_alerts_waiting_are_shown(self):
        self.assertEqual(judge(probe("alerts_waiting=0"))[0], "ok")
        status, text = judge(probe("alerts_waiting=2"))
        self.assertEqual(status, "warning")
        self.assertIn("2 alert(s) not sent yet", text)
        self.assertEqual(judge(probe("alerts_waiting=error"))[0], "unknown")

    def test_certificates(self):
        entry = {"cert": ["a.example"]}
        far, soon, now = ("cert=a.example|Mar  1 04:26:20 2030 GMT",
                          "cert=a.example|" + "Jan 25 08:00:00 2027 GMT", "cert=a.example|" + "Jan 17 08:00:00 2027 GMT")
        self.assertEqual(judge(probe(far), entry)[0], "ok")
        self.assertEqual(judge(probe(soon), entry)[0], "warning")      # NOW is 2027-01-15
        self.assertEqual(judge(probe(now), entry)[0], "failing")
        self.assertEqual(judge(probe(), entry)[0], "unknown")
        self.assertEqual(judge(probe("cert=a.example|unreadable"), entry)[0], "unknown")

    def test_exit_codes(self):
        r = lambda *s: [{"status": x} for x in s]  # noqa: E731
        self.assertEqual(health.exit_code(r("ok", "warning")), 0)
        self.assertEqual(health.exit_code(r("ok", "unknown")), 3)
        self.assertEqual(health.exit_code(r("unknown", "failing")), 1)
        self.assertEqual(health.exit_code([]), 3)


class FakeRemote:
    def __init__(self, peers, answer):
        self.peers, self.answer = peers, answer

    def tailnet(self):
        return self.peers

    def ssh(self, ip, command, timeout):
        return self.answer


class Collect(unittest.TestCase):
    def test_offline_absent_and_ssh_failure_are_unknown(self):
        remote = FakeRemote({"off": {"ip": "192.0.2.1", "online": False}, "denied": {"ip": "192.0.2.2", "online": True}},
                            (255, "Permission denied (publickey)."))
        results = health.collect(["off", "absent", "denied"], {}, remote, HEADS, now=NOW)
        self.assertEqual([r["status"] for r in results], ["unknown"] * 3)
        self.assertIn("Permission denied", results[2]["findings"][0]["text"])


class Probe(unittest.TestCase):
    def test_shell_syntax_and_runs_to_the_end(self):
        script = os.path.join(CLI, "sigcli", "probe.sh")
        self.assertEqual(subprocess.run(["sh", "-n", script]).returncode, 0)
        out = subprocess.run(["sh", script], capture_output=True, text=True, timeout=120).stdout
        self.assertEqual(health.parse(out).get("probe_end"), "1")


def cli(*args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = main.main(list(args))
    return rc, out.getvalue(), err.getvalue()


class CommandLine(unittest.TestCase):
    def test_bare_sigcli_prints_help_and_names_the_tui(self):
        rc, out, _ = cli()
        self.assertEqual((rc, out), (0, main.HELP))
        self.assertIn("sigtui", out)
        self.assertLessEqual(max(map(len, out.splitlines())), 80)

    def test_help_lists_exactly_the_built_commands(self):
        look = main.HELP.split("LOOK")[1].split("NOT BUILT YET")[0]
        listed = {line.split()[0] for line in look.splitlines()[1:] if line.startswith("  ")}
        self.assertEqual(listed, set(main.COMMANDS))

    def test_every_command_has_help_with_an_example(self):
        for name in main.COMMANDS:
            for args in ((name, "--help"), ("help", name)):
                rc, out, _ = cli(*args)
                self.assertEqual(rc, 0)
                self.assertIn("Example", out)

    def test_unbuilt_and_unknown_commands_exit_2(self):
        for args in (("tui",), ("run", "web1"), ("cert", "add", "x"), ("route", "add"), ("nonsense",), ("health", "--bogus")):
            self.assertEqual(cli(*args)[0], 2, args)


class Fleet(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.root = os.path.realpath(self.dir.name)
        self.write("config/inventory/hosts.yml", "all:\n  hosts:\n    Web1: {type: vps, util: [docker]}\n")
        self.write("config/access.yml", "admins: {me: age1admin}\nhosts: {web1: age1web}\n")
        self.write("config/secrets/app/server.yml",
                   "password: ENC[do-not-print]\nsops:\n  age:\n  - {recipient: age1admin}\n  - {recipient: age1web}\n")
        env = mock.patch.dict(os.environ, {}, clear=False)
        env.start()
        os.environ.pop("SIG_FLEET", None)
        self.addCleanup(env.stop)
        self.addCleanup(self.dir.cleanup)

    def write(self, rel, text):
        path = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            fh.write(text)

    def test_found_from_a_folder_inside(self):
        self.assertEqual(fleet.find(start=os.path.join(self.root, "config", "inventory")), self.root)

    def test_secret_list_names_readers_and_never_values(self):
        rc, out, _ = cli("secret", "list", "--fleet", self.root)
        self.assertEqual(rc, 0)
        self.assertIn("app.server", out)
        self.assertIn("web1", out)
        self.assertNotIn("do-not-print", out + cli("secret", "list", "--json", "--fleet", self.root)[1])

    def test_plaintext_secret_is_flagged_without_showing_it(self):
        self.write("config/secrets/app/open.yml", "password: hunter2\n")
        rc, out, _ = cli("secret", "list", "--fleet", self.root)
        self.assertEqual(rc, 1)
        self.assertIn("NOT ENCRYPTED", out)
        self.assertNotIn("hunter2", out)

    def test_host_show(self):
        rc, out, _ = cli("host", "show", "WEB1", "--fleet", self.root)
        self.assertEqual(rc, 0)
        self.assertIn("app.server", out)

    def test_not_a_fleet(self):
        rc, _, err = cli("host", "list", "--fleet", os.path.join(self.root, "config"))
        self.assertEqual(rc, 2)
        self.assertTrue(re.search("not a fleet repo", err))


if __name__ == "__main__":
    unittest.main()
