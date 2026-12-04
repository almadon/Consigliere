"""net_git in reconcile.sh: retries a git command, and marks only a connection failure as UNREACHABLE. Runs the real function with the real git."""
import os
import re
import shutil
import subprocess
import tempfile
import unittest

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "bootstrap", "reconcile.sh")


def net_git_source():
    with open(SCRIPT) as fh:
        return re.search(r"^net_git\(\) \{.*?^\}\n", fh.read(), re.M | re.S).group(0)


@unittest.skipUnless(shutil.which("bash") and shutil.which("git"), "needs bash and git")
class NetGit(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)

    def run_git(self, url):
        env = dict(os.environ, RECONCILE_FETCH_ATTEMPTS="3", RECONCILE_FETCH_RETRY_SECS="0", GIT_TERMINAL_PROMPT="0")
        for name in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "all_proxy"):
            env.pop(name, None)
        script = f'set -euo pipefail\n{net_git_source()}\nnet_git "$1" clone "$1" "$2"\necho reached-the-end'
        return subprocess.run(["bash", "-c", script, "x", url, os.path.join(self.tmp, "clone")], env=env, capture_output=True, text=True, timeout=60)

    def test_refused_connection_is_retried_and_marked(self):
        r = self.run_git("http://127.0.0.1:1/repo.git")
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(r.stdout.count("trying again"), 2, r.stdout)
        self.assertIn("UNREACHABLE: 127.0.0.1\n", r.stdout)
        self.assertNotIn("reached-the-end", r.stdout, "the run still stops")

    def test_unknown_name_is_marked(self):
        r = self.run_git("https://nobody@example.invalid/repo.git")
        self.assertIn("UNREACHABLE: example.invalid\n", r.stdout)

    def test_both_spellings_of_gits_message_are_marked(self):
        for message in ("Couldn't resolve host 'x'", "Could not resolve host: x", "ssh: connect to host x port 22: Connection timed out"):
            fake = f'git() {{ echo "fatal: {message}" >&2; return 128; }}\nRECONCILE_FETCH_ATTEMPTS=1\n{net_git_source()}\nnet_git git@x:o/r.git fetch'
            r = subprocess.run(["bash", "-c", fake], capture_output=True, text=True, timeout=60)
            self.assertIn("UNREACHABLE: x\n", r.stdout, message)

    def test_other_failure_is_not_marked(self):
        r = self.run_git(os.path.join(self.tmp, "no-such-repo"))
        self.assertNotEqual(r.returncode, 0)
        self.assertNotIn("UNREACHABLE", r.stdout)

    def test_success_is_quiet(self):
        origin = os.path.join(self.tmp, "origin")
        subprocess.run(["git", "init", "-q", origin], check=True)
        r = self.run_git(origin)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertNotIn("trying again", r.stdout)
        self.assertIn("reached-the-end", r.stdout)


if __name__ == "__main__":
    unittest.main()
