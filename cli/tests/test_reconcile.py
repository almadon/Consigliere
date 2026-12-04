import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sigcli import main, reconcile  # noqa: E402

OKAY = "web1 : ok=12 changed=1 unreachable=0 failed=0\n"
BAD = "web1 : ok=3 changed=0 unreachable=0 failed=1\n"
PEER = {"ip": "192.0.2.1", "online": True}


class Host:
    """Answers ssh with the queued (status, output) pairs, and remembers what was asked."""

    def __init__(self, *answers):
        self.answers, self.asked = list(answers), []

    def tailnet(self):
        return {"web1": PEER, "box1": {"ip": "192.0.2.3", "online": True}, "db1": {"ip": "192.0.2.2", "online": False}}

    def ssh(self, ip, command, timeout=90):
        self.asked.append(command)
        return self.answers.pop(0)


def one(host, entry=None, **kw):
    kw.setdefault("check", False)
    kw.setdefault("wait", True)
    return reconcile.one(entry or {}, PEER, host, timeout=60, sleep=lambda s: None, **kw)


class Shell(unittest.TestCase):
    def test_the_status_is_the_commands_own_not_tails(self):
        done = subprocess.run(["sh", "-c", reconcile.keeping_status("sh -c 'echo one; echo two; exit 7'", 1)], capture_output=True, text=True)
        self.assertEqual((done.returncode, done.stdout), (7, "two\n"))


class Judge(unittest.TestCase):
    def test_success_needs_a_result(self):
        self.assertEqual(reconcile.judge(True, OKAY, False)[0], reconcile.OK)
        self.assertEqual(reconcile.judge(True, "no result here", False)[0], reconcile.UNKNOWN)
        self.assertEqual(reconcile.judge(False, OKAY, False)[0], reconcile.FAILED)
        self.assertEqual(reconcile.judge(True, BAD, False)[0], reconcile.FAILED)

    def test_a_skipped_run_is_nothing_new(self):
        text = "web1 : ok=0 changed=0 unreachable=0 failed=0 skipped=0 rescued=0 ignored=0 (unchanged, run skipped)"
        self.assertEqual(reconcile.judge(True, text, False)[:2], (reconcile.OK, "nothing new to apply"))

    def test_changed_tasks_are_named(self):
        text = "TASK [role : write file] ****\nchanged: [web1]\n" + OKAY
        self.assertEqual(reconcile.judge(True, text, True)[2], ["role : write file"])


class One(unittest.TestCase):
    def test_systemd_apply_reads_the_log_from_the_hosts_own_clock(self):
        host = Host((0, "1796000000"), (0, "active"), (255, "connection reset"), (0, "inactive"), (0, "success\n" + OKAY))
        self.assertEqual(one(host)[0], reconcile.OK)
        self.assertIn("--since @1796000000", host.asked[-1])
        self.assertEqual(len(host.asked), 5, "a dropped connection while waiting is asked again, not taken as finished")

    def test_failed_unit_and_unreadable_result(self):
        self.assertEqual(one(Host((0, "1"), (0, "failed"), (0, "exit-code\n" + OKAY)))[0], reconcile.FAILED)
        self.assertEqual(one(Host((0, "1"), (0, "inactive"), (255, "gone")))[0], reconcile.UNKNOWN)
        self.assertEqual(one(Host((255, "no route")))[0], reconcile.FAILED)

    def test_check_never_starts_the_service(self):
        host = Host((1, "ERROR: the check failed"))
        self.assertEqual(one(host, check=True)[0], reconcile.FAILED)
        self.assertNotIn("systemctl", host.asked[0])
        self.assertNotIn("force-run", host.asked[0])
        self.assertIn("RECONCILE_MODE=check", host.asked[0])

    def test_container_hosts_use_the_reconciler_container(self):
        for entry in ({"os": "alpine"}, {"os": "Unraid"}, {"type": "unraid"}):
            host = Host((0, OKAY))
            self.assertEqual(one(host, entry)[0], reconcile.OK)
            self.assertIn("docker exec -e RECONCILE_MODE=apply consigliere-reconcile", host.asked[0])

    def test_offline_is_unknown_and_not_a_success(self):
        results = reconcile.collect(["db1", "gone"], {}, Host(), check=True)
        self.assertEqual([r["state"] for r in results], [reconcile.UNKNOWN, reconcile.UNKNOWN])
        self.assertEqual(reconcile.exit_code(results), 3)


class CommandLine(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        for path, text in (("config/inventory/hosts.yml", "all:\n  hosts:\n    web1: {}\n    db1: {}\n"), ("config/access.yml", "{}\n")):
            full = os.path.join(self.tmp.name, path)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "w") as fh:
                fh.write(text)

    def run_cli(self, *args, host=None):
        out, err = io.StringIO(), io.StringIO()
        host = host or Host()
        with mock.patch.object(main, "Remote", return_value=host), mock.patch("sys.stdin", io.StringIO("y\n")), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main.main(["reconcile", *args, "--fleet", self.tmp.name])
        return code, out.getvalue(), err.getvalue(), host

    def test_applying_without_a_terminal_or_yes_starts_nothing(self):
        code, _, err, host = self.run_cli("web1")
        self.assertEqual((code, host.asked), (2, []))
        self.assertIn("web1", err)

    def test_dry_run_contacts_nobody(self):
        code, _, _, host = self.run_cli("all", "--dry-run")
        self.assertEqual((code, host.asked), (0, []))

    def test_yes_runs_and_hosts_must_be_named(self):
        self.assertEqual(self.run_cli()[0], 2)
        self.assertEqual(self.run_cli("nope", "--yes")[0], 2)
        self.assertEqual(self.run_cli("web1", "--bogus")[0], 2)
        code, out, _, _ = self.run_cli("web1", "--check", host=Host((0, OKAY + "\x1b[2J")))
        self.assertEqual(code, 0)
        self.assertNotIn("\x1b", out)


if __name__ == "__main__":
    unittest.main()
