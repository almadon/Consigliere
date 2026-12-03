"""The exposure watch's time limit per address, and the state it saves as it goes. Runs the real script with a fake nmap."""
import importlib.util
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "roles", "exposure_watch", "files", "fleet-exposure-watch.py")


def load():
    spec = importlib.util.spec_from_file_location("exposure_watch", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TimeLimit(unittest.TestCase):
    def setUp(self):
        self.ew = load()
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.ew.log = lambda *a, **k: None

    def test_a_hanging_nmap_is_stopped(self):
        with self.assertRaisesRegex(self.ew.Unreliable, "time limit"):
            self.ew.run_nmap(["sleep", "30"], self.ew.time.monotonic() + 0.2)

    def test_both_tries_fit_in_the_limit_for_one_address(self):
        limits = []

        def slow(cmd, **kw):
            limits.append(kw["timeout"])
            raise subprocess.TimeoutExpired(cmd, kw["timeout"])

        clock = [1000.0]
        with mock.patch.object(self.ew.shutil, "which", return_value="/usr/bin/nmap"), mock.patch.object(self.ew.time, "monotonic", lambda: clock[0]), \
                mock.patch.object(self.ew.subprocess, "run", slow):
            with self.assertRaisesRegex(RuntimeError, "scan unreliable"):
                self.ew.scan("192.0.2.1", {"address_minutes": 10})
        self.assertEqual(limits, [300.0, 600.0], "half for the first try; the second gets what is left")

    def test_state_is_saved_before_the_next_address(self):
        conf, state = os.path.join(self.tmp, "conf.json"), os.path.join(self.tmp, "state.json")
        with open(conf, "w") as fh:
            json.dump({"shodan": False, "targets": [{"name": "slow", "ips": ["192.0.2.1"]}, {"name": "next", "ips": ["192.0.2.2"]}]}, fh)

        class Killed(BaseException):
            pass

        def scan(ip, cfg, target=None):
            if ip == "192.0.2.2":
                raise Killed
            raise RuntimeError("scan unreliable (test)")

        sent = []
        self.ew.CONF, self.ew.STATE, self.ew.REPORT = conf, state, os.path.join(self.tmp, "report.json")
        self.ew.scan, self.ew.routable, self.ew.notify = scan, lambda ip: True, lambda title, body: sent.append(title)
        for _ in range(2):
            with self.assertRaises(Killed):
                self.ew.main([])
        self.assertEqual(sent, ["Exposure scan could not be trusted: slow 192.0.2.1"], "sent once, although the run was killed both times")


if __name__ == "__main__":
    unittest.main()
