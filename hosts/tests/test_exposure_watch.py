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


class Confirm(unittest.TestCase):
    def setUp(self):
        self.ew = load()
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.ew.log = lambda *a, **k: None
        conf = os.path.join(self.tmp, "conf.json")
        with open(conf, "w") as fh:
            json.dump({"shodan": False, "confirm_delay": 600, "targets": [{"name": "web", "ips": ["192.0.2.1"], "tcp": [443]}]}, fh)
        self.ew.CONF, self.ew.STATE, self.ew.REPORT = conf, os.path.join(self.tmp, "state.json"), os.path.join(self.tmp, "report.json")
        self.sent, self.waits, self.probes = [], [], []
        self.ew.routable = lambda ip: True
        self.ew.notify = lambda title, body: self.sent.append(body)
        self.ew.scan = lambda ip, cfg, target=None: {"tcp": {443, 3000}, "udp": set()}

    def run_with(self, second):
        def verify(ip, cfg, ports, deadline=None):
            self.probes.append(sorted(ports))
            if isinstance(second, Exception):
                raise second
            return second

        self.ew.verify = verify
        with mock.patch.object(self.ew.time, "sleep", self.waits.append):
            self.assertEqual(self.ew.main([]), 0)
        with open(self.ew.REPORT) as fh:
            return json.load(fh)["targets"]["web"]["192.0.2.1"]["findings"]

    def test_a_port_that_does_not_answer_again_is_not_sent_or_remembered(self):
        findings = self.run_with(set())
        self.assertEqual((self.sent, self.waits, self.probes), ([], [600], [[3000]]))
        self.assertEqual([(f["port"], f["severity"]) for f in findings], [(3000, "info")])
        self.run_with({3000})
        self.assertEqual(len(self.sent), 1)
        self.assertIn("(new)", self.sent[0], "an earlier unconfirmed sighting does not make it an old finding")

    def test_a_port_that_stays_open_alerts_once_and_is_not_probed_again(self):
        self.run_with({3000})
        self.run_with({3000})
        self.assertEqual((len(self.sent), self.waits), (1, [600]))

    def test_the_alert_is_sent_when_the_second_probe_cannot_run(self):
        self.run_with(RuntimeError("nmap failed"))
        self.assertEqual(len(self.sent), 1)


if __name__ == "__main__":
    unittest.main()
