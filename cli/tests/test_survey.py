"""sigcli survey: judging what the script reports. No hosts."""
import os
import subprocess
import sys
import unittest

CLI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, CLI)

from sigcli import survey  # noqa: E402

BASE = ["survey|1", "os|debian|13", "pending|0|0", "lists_age_hours|2", "auto_updates|on"]


def run(*lines, end=True):
    return survey.report(survey.parse("\n".join(BASE + list(lines) + (["end|1"] if end else []))))


class Survey(unittest.TestCase):
    def test_a_clean_host_has_no_flags(self):
        self.assertEqual((run()["status"], run()["flags"]), ("surveyed", []))

    def test_cut_off_is_unknown(self):
        self.assertEqual(run(end=False)["status"], "unknown")

    def test_a_section_that_failed_is_incomplete_not_clean(self):
        got = run("error|containers")
        self.assertEqual(got["status"], "incomplete")
        self.assertIn("could not read: containers", got["flags"])
        self.assertEqual(survey.exit_code([{"host": "a", **got}]), 3)

    def test_unsupported_platform_says_so(self):
        got = survey.report(survey.parse("survey|1\nunsupported|unraid\nend|1"))
        self.assertEqual(got["status"], "not surveyed")

    def test_image_pins(self):
        for image, pin in (("nginx", "moving"), ("nginx:latest", "moving"), ("x/y:next", "moving"), ("registry:5000/app", "moving"),
                           ("postgres:16-alpine", "version"), ("a/b:v1.2.3", "version"), ("a/b:v1@sha256:" + "0" * 64, "digest")):
            self.assertEqual(survey.image_pin(image), pin, image)

    def test_container_flags(self):
        got = run("container|/web|nginx:latest|running|no|||", "container|/db|postgres:16|running|always|healthy|app|/srv/app")
        text = " | ".join(got["flags"])
        for expected in ("images on a moving tag: web", "no restart policy: web", "started outside Compose: web", "2 of 2 images", "1 running container(s) have no health"):
            self.assertIn(expected, text)

    def test_only_public_listeners_are_flagged(self):
        got = run("listen|tcp|0.0.0.0:80|traefik", "listen|tcp|127.0.0.1:5432|postgres", "listen|tcp|100.101.1.1:9000|x",
                  "listen|udp|127.0.0.53%lo:53|resolve", "listen|tcp|[::1]:25|exim", "listen|tcp|[fd7a:115c:a1e0::1]:1|ts")
        self.assertEqual(got["flags"], ["listening on all or public addresses: tcp 80 (traefik)"])

    def test_updates(self):
        got = survey.report(survey.parse("survey|1\npending|4|2\nauto_updates|off\nreboot|waiting\nend|1"))
        text = " | ".join(got["flags"])
        for expected in ("a restart is waiting", "updates are off", "4 package update(s) pending, 2", "older than 3 days"):
            self.assertIn(expected, text)

    def test_script_is_posix_sh_and_never_asks_for_environment_values(self):
        path = os.path.join(CLI, "sigcli", "survey.sh")
        self.assertEqual(subprocess.run(["sh", "-n", path]).returncode, 0)
        with open(path) as fh:
            commands = "\n".join(line for line in fh.read().splitlines() if not line.strip().startswith("#"))
        for forbidden in (".Config.Env", "printenv", "/environ", ".env"):
            self.assertNotIn(forbidden, commands)


if __name__ == "__main__":
    unittest.main()
