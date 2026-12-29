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
    status, calls, reject_extra = 200, [], None

    def log_message(self, *args):
        pass

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        FakeHomeAssistant.calls.append((self.path, self.headers.get("Authorization"), json.loads(body)))
        rejected = FakeHomeAssistant.reject_extra and b'"extra_data"' in body
        self.send_response(FakeHomeAssistant.reject_extra if rejected else FakeHomeAssistant.status)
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

    def test_ntfy_takes_the_place_of_home_assistant(self):
        # The stand-in records path, Authorization and body, which is all an ntfy publish consists of.
        url = f"http://127.0.0.1:{self.ha.server_address[1]}"
        s = relay.settings({"RELAY_NTFY_URL": url + "/", "RELAY_NTFY_TOPIC": "fleet", "RELAY_NTFY_TOKEN": "tk_secret", "RELAY_KEY": KEY})
        for tag in ("alert", "info", "something-new"):
            self.assertEqual(relay.deliver(s, relay.payload(s, "t", "b", tag)), (True, "accepted"))
        path, auth, data = FakeHomeAssistant.calls[0]
        self.assertEqual((path, auth), ("/", "Bearer tk_secret"))
        self.assertEqual(data, {"topic": "fleet", "title": "t", "message": "b", "priority": 4})
        self.assertEqual([c[2]["priority"] for c in FakeHomeAssistant.calls], [4, 2, 4])
        FakeHomeAssistant.status = 403
        ok, why = relay.deliver(s, relay.payload(s, "t", "b", "alert"))
        self.assertEqual((ok, why), (False, "ntfy refused the call (HTTP 403)"))

    def test_ntfy_needs_a_topic_and_a_token(self):
        with self.assertRaises(SystemExit) as e:
            relay.settings({"RELAY_NTFY_URL": "http://x", "RELAY_KEY": KEY})
        self.assertIn("ntfy_topic, ntfy_token", str(e.exception))

    def test_icon_is_sent_only_when_set(self):
        self.assertNotIn("extra_data", relay.payload(self.settings, "t", "b", "alert"))
        with_icon = dict(self.settings, icon_url="/local/x.png")
        data = relay.payload(with_icon, "t", "b", "alert")
        self.assertEqual(data["extra_data"], {"icon_url": "/local/x.png"})
        self.assertEqual(relay.deliver(with_icon, data), (True, "accepted"))
        self.assertEqual(FakeHomeAssistant.calls[-1][2]["extra_data"], {"icon_url": "/local/x.png"})
        env = {"RELAY_HA_URL": "http://x", "RELAY_HA_TOKEN": "t", "RELAY_KEY": KEY, "RELAY_TARGETS": '["person.a"]'}
        self.assertEqual(relay.settings(env)["icon_url"], "")
        self.assertEqual(relay.settings(dict(env, RELAY_ICON_URL=" /local/x.png "))["icon_url"], "/local/x.png")

    def test_a_rejected_icon_never_costs_the_alert(self):
        for status in (400, 500):
            FakeHomeAssistant.calls, FakeHomeAssistant.reject_extra = [], status
            self.addCleanup(setattr, FakeHomeAssistant, "reject_extra", None)
            s = dict(self.settings, icon_url="/local/x.png")
            ok, why = relay.deliver(s, relay.payload(s, "t", "b", "alert"))
            self.assertTrue(ok, why)
            self.assertIn(f"accepted without the icon (Home Assistant refused the call (HTTP {status}) with it)", why)
            self.assertEqual(["extra_data" in c[2] for c in FakeHomeAssistant.calls], [True, False])

    def test_other_failures_are_not_sent_twice(self):
        FakeHomeAssistant.status = 401
        s = dict(self.settings, icon_url="/local/x.png")
        self.assertFalse(relay.deliver(s, relay.payload(s, "t", "b", "alert"))[0])
        self.assertEqual(len(FakeHomeAssistant.calls), 1)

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
        r = self.notify("a", "x" * 20000, extra={"FLEET_NOTIFY_MAX_BODY": "30000"})
        self.assertIn("not retried", r.stderr)
        self.assertEqual(self.waiting(), [])

    @needs_client_tools
    def test_every_message_is_cut_to_phone_length(self):
        self.assertEqual(self.notify("a", "x" * 5000).returncode, 0)
        self.assertEqual(FakeHomeAssistant.calls[-1][2]["message"], "x" * 300 + "...")
        self.notify("a", "\n".join(f"line {i}" for i in range(500)))
        self.assertLessEqual(len(FakeHomeAssistant.calls[-1][2]["message"]), 303)
        self.notify("a", "short\nbody")
        self.assertEqual(FakeHomeAssistant.calls[-1][2]["message"], "short\nbody")

    def test_refuses_to_start_without_a_real_key(self):
        with self.assertRaises(SystemExit):
            relay.settings({"RELAY_HA_URL": "http://x", "RELAY_HA_TOKEN": "t", "RELAY_KEY": "short", "RELAY_TARGETS": '["person.a"]'})


if __name__ == "__main__":
    unittest.main()
