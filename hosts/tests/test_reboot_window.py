"""fleet-reboot.sh: restarts only when an update waits for it, and not while something is running or half installed. Fake systemctl, dpkg and fleet-notify."""
import os
import shutil
import subprocess
import tempfile
import unittest

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "roles", "baseline", "files", "fleet-reboot.sh")


class Reboot(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        fakes = {
            "systemctl": 'if [ "$1" = show ]; then echo "${STATE:-inactive}"; else echo "$1" >>"$TMP/did"; fi',
            "dpkg": 'printf "%s" "$AUDIT"',
            "fleet-notify": 'echo "$1|$2" >>"$TMP/sent"',
        }
        for name, body in fakes.items():
            path = os.path.join(self.tmp, name)
            with open(path, "w") as fh:
                fh.write(f"#!/bin/sh\n{body}\n")
            os.chmod(path, 0o755)

    def run_script(self, waiting=True, **extra):
        flag = os.path.join(self.tmp, "reboot-required")
        if waiting:
            open(flag, "w").close()
        env = dict(os.environ, PATH=self.tmp + os.pathsep + os.environ["PATH"], TMP=self.tmp, REBOOT_REQUIRED_FILE=flag,
                   REBOOT_WAIT_SECS="0", REBOOT_WAIT_TRIES="2", **extra)
        result = subprocess.run(["sh", SCRIPT], env=env, capture_output=True, text=True, timeout=60)

        def read(name):
            path = os.path.join(self.tmp, name)
            if not os.path.exists(path):
                return ""
            with open(path) as fh:
                return fh.read()

        return result.returncode, read("did"), read("sent")

    def test_nothing_waiting_nothing_happens(self):
        self.assertEqual(self.run_script(waiting=False), (0, "", ""))

    def test_waiting_update_restarts(self):
        self.assertEqual(self.run_script(), (0, "reboot\n", ""))

    def test_a_running_job_that_never_ends_skips_and_reports(self):
        rc, did, sent = self.run_script(STATE="activating")
        self.assertEqual((rc, did), (1, ""))
        self.assertIn("reboot skipped|fleet-reconcile.service", sent)

    def test_unfinished_packages_skip_and_report(self):
        rc, did, sent = self.run_script(AUDIT="The following packages are only half configured")
        self.assertEqual((rc, did), (1, ""))
        self.assertIn("dpkg reports unfinished packages", sent)


if __name__ == "__main__":
    unittest.main()
