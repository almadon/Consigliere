"""What a run reports through fleet-notify: short, because it is read on a phone. Sources the real script with a fake notifier."""
import os
import shutil
import subprocess
import tempfile
import unittest

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "bootstrap", "reconcile-report.sh")


@unittest.skipUnless(shutil.which("bash") and shutil.which("sha256sum"), "needs bash and sha256sum")
class Report(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        for name, body in (("fleet-notify", 'printf "%s|%s|%s\\n" "$FLEET_NOTIFY_TAG" "$1" "$2" >>"$SENT"'), ("timeout", 'shift; exec "$@"')):
            path = os.path.join(self.tmp, name)
            with open(path, "w") as fh:
                fh.write(f"#!/bin/sh\n{body}\n")
            os.chmod(path, 0o755)

    def report(self, log, rc, more=True):
        logfile, sent = os.path.join(self.tmp, "run.log"), os.path.join(self.tmp, "sent")
        with open(logfile, "w") as fh:
            fh.write(log)
        if os.path.exists(sent):
            os.remove(sent)
        env = dict(os.environ, PATH=self.tmp + os.pathsep + os.environ["PATH"], SENT=sent, RUN_LOG=logfile, RECONCILE_STATE_DIR=self.tmp,
                   RECONCILE_MODE="apply")
        for name in ("RECONCILE_NOTIFY_CHANGES", "RECONCILE_NOTIFY_RECOVERY"):
            env.pop(name, None)
            if more:                       # most tests ask for the optional notes, to see what they say
                env[name] = "1"
        r = subprocess.run(["bash", "-c", f'set -u; . "{SCRIPT}"; report_run {rc}'], env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        if not os.path.exists(sent):
            return []
        with open(sent) as fh:
            return fh.read().splitlines()

    @staticmethod
    def applied(tasks):
        body = "".join(f"TASK [{t}] ****\nchanged: [web1]\n" for t in tasks)
        return f"==> Applying\n{body}PLAY RECAP ***\nweb1 : ok=9 changed={len(tasks)} unreachable=0 failed=0\n"

    def test_changes_name_roles_not_tasks(self):
        sent = self.report(self.applied(["alpha : Write a file", "alpha : Start it", "safe_apply : Restart", "beta : Write"]), 0)
        self.assertEqual(sent, ["info|4 change(s) applied|alpha, beta"])

    def test_many_roles_are_counted(self):
        sent = self.report(self.applied([f"{r} : x" for r in "abcde"]), 0)
        self.assertEqual(sent, ["info|5 change(s) applied|a, b, c and 2 more"])

    def test_only_helper_roles_are_still_named(self):
        self.assertEqual(self.report(self.applied(["safe_apply : Restart"]), 0), ["info|1 change(s) applied|safe_apply"])

    def test_failure_is_one_short_line(self):
        error = "ALERT NOT SENT. demo: the new configuration was not healthy. " + "log line | " * 60
        log = f'TASK [safe_apply : Fail the run] ****\nfatal: [web1]: FAILED! => {{"changed": false, "msg": "{error}"}}\nPLAY RECAP\n'
        sent = self.report(log, 2)
        self.assertEqual(len(sent), 1)
        tag, title, body = sent[0].split("|", 2)
        self.assertEqual((tag, title), ("alert", "update FAILED"))
        self.assertTrue(body.startswith("safe_apply : Fail the run: ALERT NOT SENT. demo:"), body)
        self.assertTrue(body.endswith("..."))
        self.assertLessEqual(len(body), 200)
        self.assertNotIn('"changed"', body)

    def test_short_error_is_clean_and_recovery_follows(self):
        log = 'TASK [web : Check] **\nfatal: [web1]: FAILED! => {"changed": false, "msg": "port 80 is taken"}\n'
        self.assertEqual(self.report(log, 2), ["alert|update FAILED|web : Check: port 80 is taken"])
        self.assertEqual(self.report(log, 2), [], "the same failure is not repeated at once")
        self.assertEqual(self.report("==> Applying\nweb1 : ok=1 changed=0 unreachable=0 failed=0\n", 0),
                         ["info|update recovered|The last run succeeded."])

    def test_by_default_only_failures_are_sent(self):
        self.assertEqual(self.report(self.applied(["alpha : x"]), 0, more=False), [])
        failed = self.report("ERROR: the pre-check failed; not applying\n", 1, more=False)
        self.assertEqual(len(failed), 1)
        self.assertTrue(failed[0].startswith("alert|update FAILED|"))
        self.assertEqual(self.report(self.applied(["alpha : x"]), 0, more=False), [], "no recovery or change note")
        again = self.report("ERROR: the pre-check failed; not applying\n", 1, more=False)
        self.assertEqual(len(again), 1, "a failure after a recovery is new and is sent")

    def test_unreachable_host_alerts_on_the_second_run_in_a_row(self):
        log = "fatal: unable to access 'https://example.invalid/x.git/': Failed to connect\nUNREACHABLE: example.invalid\n"
        self.assertEqual(self.report(log, 128), [])
        self.assertEqual(self.report(log, 128), ["alert|can't fetch updates|Could not reach example.invalid, 2 run(s) in a row. Nothing was changed."])
        self.assertEqual(self.report(log, 128), [], "not repeated at once, although the count grew")

    def test_a_good_run_restarts_the_count(self):
        log = "UNREACHABLE: example.invalid\n"
        self.assertEqual(self.report(log, 128), [])
        self.report("==> Applying\nweb1 : ok=1 changed=0 unreachable=0 failed=0\n", 0, more=False)
        self.assertEqual(self.report(log, 128), [])

    def test_another_failure_between_restarts_the_count(self):
        self.assertEqual(self.report("UNREACHABLE: example.invalid\n", 128), [])
        self.assertEqual(len(self.report("ERROR: the pre-check failed; not applying\n", 1)), 1)
        self.assertEqual(self.report("UNREACHABLE: example.invalid\n", 128), [])

    def test_error_without_a_task(self):
        sent = self.report("ERROR: the pre-check failed; not applying\n", 1)
        self.assertEqual(sent, ["alert|update FAILED|ERROR: the pre-check failed; not applying"])


if __name__ == "__main__":
    unittest.main()
