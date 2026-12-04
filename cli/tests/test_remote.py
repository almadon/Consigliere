import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sigcli import main  # noqa: E402
from sigcli.remote import Remote  # noqa: E402

KEY = "ssh-ed25519 AAAAexample admin"


class RemoteTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.fleet = self.tmp.name
        os.makedirs(os.path.join(self.fleet, "config", "inventory"))
        os.makedirs(os.path.join(self.fleet, "config", "vars", "group"))
        self.write("config/inventory/hosts.yml", "all:\n  hosts:\n    web1: {}\n    db1: {ssh_port: 2222}\n")
        self.write("config/vars/group/all.yml", f"baseline_admin_ssh_keys: ['{KEY}']\n")
        env = mock.patch.dict(os.environ, {"HOME": self.fleet}, clear=False)
        env.start()
        self.addCleanup(env.stop)
        for name in ("RECONCILE_SSH_OPTS", "AUDIT_SSH_OPTS"):
            os.environ.pop(name, None)

    def write(self, path, text):
        with open(os.path.join(self.fleet, path), "w") as fh:
            fh.write(text)

    def remote(self):
        remote = Remote(self.fleet)
        remote.tailnet = lambda: {"web1": {"ip": "100.64.0.1", "online": True}, "db1": {"ip": "100.64.0.2", "online": True}}
        return remote

    def values(self, command, option):
        """Every value given for an ssh -o option, in order: ssh uses the first."""
        return [command[i + 1].split("=", 1)[1] for i, a in enumerate(command[:-1]) if a == "-o" and command[i + 1].startswith(option + "=")]

    def test_nothing_is_forwarded_even_when_asked_for(self):
        os.environ["RECONCILE_SSH_OPTS"] = "-o ForwardAgent=yes -o ForwardX11=yes"
        command = self.remote().command("100.64.0.1", "true")
        self.assertEqual(self.values(command, "ForwardAgent")[0], "no")
        self.assertEqual(self.values(command, "ForwardX11")[0], "no")
        self.assertEqual(self.values(command, "ClearAllForwardings")[0], "yes")

    def test_offers_the_admin_key_and_the_hosts_port(self):
        command = self.remote().command("100.64.0.2", "uptime")
        with open(command[command.index("-i") + 1]) as fh:
            self.assertEqual(fh.read().strip(), KEY)
        self.assertEqual(command[command.index("-p") + 1], "2222")
        self.assertEqual(command[-2:], ["root@100.64.0.2", "uptime"])
        self.assertNotIn("-p", self.remote().command("100.64.0.1", "uptime"))

    def test_no_code_from_the_fleet_repo_is_run(self):
        os.makedirs(os.path.join(self.fleet, "scripts"))
        self.write("scripts/reconcile_now.py", "raise SystemExit('fleet code ran')\n")
        self.remote().command("100.64.0.1", "true")
        self.assertNotIn("reconcile_now", sys.modules)

    def test_an_ssh_that_cannot_run_is_an_answer_not_a_crash(self):
        with mock.patch("subprocess.run", side_effect=OSError("no ssh here")):
            self.assertEqual(self.remote().ssh("100.64.0.1", "true"), (255, "no ssh here"))


class OutputTest(unittest.TestCase):
    def printed(self, data, as_json, text):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            main.emit(data, as_json, text)
        return out.getvalue()

    def test_control_codes_from_a_host_are_not_printed(self):
        hostile = "unit \x1b]0;owned\x07\x1b[2J\r‮evil"
        self.assertEqual(self.printed({}, False, hostile + "\nnext"), "unit ]0;owned[2Jevil\nnext\n")
        as_json = self.printed({"text": hostile}, True, "")
        self.assertNotIn("\x1b", as_json)
        self.assertEqual(json.loads(as_json), {"text": hostile})


if __name__ == "__main__":
    unittest.main()
