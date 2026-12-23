import json, sys, threading, unittest, urllib.request, urllib.error
from http.server import ThreadingHTTPServer
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
import app


class Api(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.seed()
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def call(self, method, path, body=None):
        req = urllib.request.Request(
            self.base + path, method=method,
            data=json.dumps(body).encode() if body is not None else None,
            headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    def test_health_labels_whatsapp_mock(self):
        code, d = self.call("GET", "/api/health")
        self.assertEqual(code, 200)
        self.assertIn("131037", d["whatsapp"])

    def test_seeded_inbox_has_both_channels(self):
        _, d = self.call("GET", "/api/tickets")
        channels = {t["channel"] for t in d["tickets"]}
        self.assertEqual(channels, {"cms", "whatsapp"})
        self.assertGreaterEqual(len(d["tickets"]), 6)

    def test_create_cms_ticket_runs_pipeline(self):
        code, t = self.call("POST", "/api/tickets", {
            "name": "Demo", "contact": "d@x.in", "subject": "Refund",
            "message": "refund please, money back for my order"})
        self.assertEqual(code, 201)
        self.assertEqual(t["category"], "refund")
        self.assertGreaterEqual(len(t["steps"]), 4)

    def test_empty_cms_message_rejected(self):
        code, _ = self.call("POST", "/api/tickets", {"message": "  "})
        self.assertEqual(code, 400)

    def test_whatsapp_inbound_mock_not_delivered(self):
        code, d = self.call("POST", "/api/whatsapp/inbound", {
            "name": "WA User", "contact": "+91-98XXXXXX99",
            "message": "talk to a human, my order is missing"})
        self.assertEqual(code, 201)
        self.assertTrue(d["mock"])
        self.assertIn("131037", d["delivery"])
        self.assertEqual(d["ticket"]["status"], "escalated")

    def test_whatsapp_meta_shape_accepted(self):
        payload = {"entry": [{"changes": [{"value": {
            "contacts": [{"profile": {"name": "Priya"}}],
            "messages": [{"from": "9198XXXXXX01",
                          "text": {"body": "delivery late, parcel tracking stuck"}}]}}]}]}
        code, d = self.call("POST", "/api/whatsapp/inbound", payload)
        self.assertEqual(code, 201)
        self.assertEqual(d["ticket"]["category"], "delivery")

    def test_resolve_and_reply_actions(self):
        _, t = self.call("POST", "/api/tickets", {
            "name": "A", "contact": "a2@x.in", "subject": "Login",
            "message": "login otp verification code issue"})
        code, t2 = self.call("POST", f"/api/tickets/{t['id']}/action",
                             {"action": "reply", "text": "We reset it for you."})
        self.assertEqual(code, 200)
        self.assertEqual(t2["messages"][-1]["from"], "agent")
        _, t3 = self.call("POST", f"/api/tickets/{t['id']}/action",
                          {"action": "resolve"})
        self.assertEqual(t3["status"], "resolved")

    def test_unknown_ticket_404(self):
        code, _ = self.call("GET", "/api/tickets/RD-999999")
        self.assertEqual(code, 404)

    def test_stats(self):
        code, s = self.call("GET", "/api/stats")
        self.assertEqual(code, 200)
        self.assertGreater(s["total"], 0)
        self.assertIn("automation_rate", s)


if __name__ == "__main__":
    unittest.main()
