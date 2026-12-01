"""The notification relay and the fleet-notify client, end to end against a stand-in for Home Assistant. Standard library only."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "roles", "notify_relay", "files"))
import relay  # noqa: E402

KEY = "k" * 32
CLIENT = os.path.join(HERE, "..", "roles", "notify_client", "templates", "fleet-notify.j2")
# fleet-notify is a bash script that sends with curl. A bare image may have neither; the notify_client role installs both on a host.
needs_client_tools = unittest.skipUnless(shutil.which("bash") and shutil.which("curl"), "needs bash and curl")


def serve(handler):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


class FakeHomeAssistant(BaseHTTPRequestHandler):
    status, calls = 200, []

    def log_message(self, *args):
        pass

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        FakeHomeAssistant.calls.append((self.path, self.headers.get("Authorization"), json.loads(body)))
        self.send_response(FakeHomeAssistant.status)
        self.send_header("Content-Length", "0")
        self.end_headers()


class RelayTest(unittest.TestCase):
    def setUp(self):
        FakeHomeAssistant.status, FakeHomeAssistant.calls = 200, []
        self.ha, ha_url = serve(FakeHomeAssistant)
        self.settings = relay.settings({"RELAY_HA_URL": ha_url, "RELAY_HA_TOKEN": "secret-token", "RELAY_KEY": KEY, "RELAY_TARGETS": '["person.alex"]'})
        self.relay, self.url = serve(relay.handler(self.settings))
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        for srv in (self.relay, self.ha):
            srv.shutdown()
            srv.server_close()
        shutil.rmtree(self.tmp)

    def waiting(self):
        spool = os.path.join(self.tmp, "spool")
        return sorted(d for d in os.listdir(spool) if d.startswith("m.")) if os.path.isdir(spool) else []

    def notify(self, *args, key=KEY, endpoint=None, tag=None, extra=None):
        script = os.path.join(self.tmp, "fleet-notify")
        with open(CLIENT) as src, open(script, "w") as out:
            out.write(src.read().replace("{{ inventory_hostname }}", "host1").replace("{{ notify_client_title_prefix }}", "host1"))
        cfg = os.path.join(self.tmp, "cfg.json")
        with open(cfg, "w") as f:
            json.dump({"endpoint": endpoint or self.url, "key": key}, f)
        env = dict(os.environ, FLEET_NOTIFY_CONFIG=cfg, FLEET_NOTIFY_SPOOL=os.path.join(self.tmp, "spool"), **(extra or {}))
        env.pop("FLEET_NOTIFY_TAG", None)
        if tag:
            env["FLEET_NOTIFY_TAG"] = tag
        return subprocess.run(["bash", script, *args], env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60)

    @needs_client_tools
    def test_alert_reaches_home_assistant(self):
        r = self.notify("disk full", 'volume "a" & b=c\nsecond line')
        self.assertEqual(r.returncode, 0, r.stderr)
        path, auth, data = FakeHomeAssistant.calls[0]
        self.assertEqual((path, auth), ("/api/services/supernotify/notify", "Bearer secret-token"))
        self.assertEqual(data, {"title": "[host1] disk full", "message": 'volume "a" & b=c\nsecond line', "target": ["person.alex"],
                                "priority": "high", "force_resend": True})

    @needs_client_tools
    def test_tags_set_priority_and_unknown_is_loud(self):
        self.notify("a", "b", tag="info")
        self.notify("a", "b", tag="something-new")
        self.assertEqual([c[2]["priority"] for c in FakeHomeAssistant.calls], ["low", "high"])

    @needs_client_tools
    def test_failures_are_visible_to_the_caller(self):
        FakeHomeAssistant.status = 401
        refused = self.notify("a", "b")
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("refused the call (HTTP 401)", refused.stderr)
        self.assertNotIn("secret-token", refused.stderr)
        self.ha.shutdown()
        self.ha.server_close()
        down = self.notify("a", "b")
        self.assertNotEqual(down.returncode, 0)
        self.assertIn("could not be reached", down.stderr)

    @needs_client_tools
    def test_wrong_key_and_no_relay(self):
        self.assertIn("wrong or missing key", self.notify("a", "b", key="x" * 32).stderr)
        self.assertEqual(FakeHomeAssistant.calls, [])
        self.assertNotEqual(self.notify("a", "b", endpoint="http://127.0.0.1:1").returncode, 0)

    @needs_client_tools
    def test_unsent_alert_is_kept_and_sent_later(self):
        FakeHomeAssistant.status = 500
        r = self.notify("disk full", 'a "quoted" $HOME `x`\nsecond line', tag="info")
        self.assertEqual(r.returncode, 1)
        self.assertIn("ALERT NOT SENT: disk full", r.stderr)
        self.assertIn("saved, will be retried", r.stderr)
        self.assertEqual(len(self.waiting()), 1)
        entry = os.path.join(self.tmp, "spool", self.waiting()[0])
        self.assertEqual(os.stat(entry).st_mode & 0o077, 0, "the queued alert is private")
        self.assertEqual(self.notify("--flush").returncode, 0)          # still down: it stays
        self.assertEqual(len(self.waiting()), 1)
        FakeHomeAssistant.status, FakeHomeAssistant.calls = 200, []
        r = self.notify("--flush")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.waiting(), [])
        data = FakeHomeAssistant.calls[0][2]
        self.assertRegex(data["title"], r"^\[host1\] disk full \(delayed, from .+ UTC\)$")
        self.assertEqual((data["message"], data["priority"]), ('a "quoted" $HOME `x`\nsecond line', "low"))
        self.notify("--flush")
        self.assertEqual(len(FakeHomeAssistant.calls), 1, "sent once")

    @needs_client_tools
    def test_unreachable_relay_queues_once_and_keeps_order(self):
        down = "http://127.0.0.1:1"
        for title in ("first", "second", "first"):
            self.notify(title, "same", endpoint=down)
        self.assertEqual(len(self.waiting()), 2, "the same alert is not queued twice")
        # file names start with the second they were queued; make the order unambiguous
        spool = os.path.join(self.tmp, "spool")
        for name in self.waiting():
            with open(os.path.join(spool, name, "title")) as fh:
                os.rename(os.path.join(spool, name), os.path.join(spool, {"first": "m.1.a", "second": "m.2.b"}[fh.read()]))
        self.notify("--flush")
        self.assertEqual([c[2]["title"].split()[1] for c in FakeHomeAssistant.calls], ["first", "second"])

    @needs_client_tools
    def test_old_alerts_and_overflow_are_dropped_out_loud(self):
        down = "http://127.0.0.1:1"
        self.notify("stale", "x", endpoint=down)
        with open(os.path.join(self.tmp, "spool", self.waiting()[0], "queued"), "w") as fh:
            fh.write("1000")
        r = self.notify("--flush")
        self.assertIn("ALERT DROPPED (could not be sent for over 24 hours): stale", r.stderr)
        self.assertEqual((self.waiting(), FakeHomeAssistant.calls), ([], []))
        for i in range(3):
            r = self.notify(f"n{i}", "x", endpoint=down, extra={"FLEET_NOTIFY_MAX_WAITING": "2"})
        self.assertIn("ALERT DROPPED (more than 2 waiting)", r.stderr)
        self.assertEqual(len(self.waiting()), 2)

    @needs_client_tools
    def test_content_the_relay_refuses_is_not_retried(self):
        r = self.notify("a", "x" * 20000)
        self.assertIn("not retried", r.stderr)
        self.assertEqual(self.waiting(), [])

    def test_refuses_to_start_without_a_real_key(self):
        with self.assertRaises(SystemExit):
            relay.settings({"RELAY_HA_URL": "http://x", "RELAY_HA_TOKEN": "t", "RELAY_KEY": "short", "RELAY_TARGETS": '["person.a"]'})


if __name__ == "__main__":
    unittest.main()
