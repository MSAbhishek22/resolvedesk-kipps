import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
import core


def ticket(channel="cms", subject="", message="", name="Test User"):
    t = {"id": "RD-TEST", "channel": channel, "name": name,
         "contact": "t@example.com", "subject": subject, "message": message}
    return core.run_pipeline(t)


class Triage(unittest.TestCase):
    def test_billing_classified(self):
        t = core.triage("charged twice, double charge on my invoice")
        self.assertEqual(t.category, "billing")
        self.assertGreaterEqual(t.confidence, 0.85)

    def test_delivery_classified(self):
        self.assertEqual(core.triage("delivery late, parcel tracking stuck").category,
                         "delivery")

    def test_unknown_is_general_low_confidence(self):
        t = core.triage("hello, just saying hi")
        self.assertEqual((t.category, t.confidence), ("general", 0.3))

    def test_angry_urgent_refund_is_p1(self):
        t = core.triage("angry! refund immediately, worst service")
        self.assertEqual((t.priority, t.sentiment), ("P1", "angry"))


class Pipeline(unittest.TestCase):
    def test_at_least_three_automated_steps(self):
        t = ticket(message="delivery late, parcel not delivered, tracking stuck")
        self.assertGreaterEqual(len(t["steps"]), 3)
        names = [s["name"] for s in t["steps"]]
        self.assertTrue(any("Triage" in n for n in names))
        self.assertTrue(any("Auto-reply" in n for n in names))
        self.assertTrue(any("Escalation" in n for n in names))

    def test_calm_ticket_auto_handled(self):
        t = ticket(message="delivery late, parcel tracking has not moved")
        self.assertEqual(t["status"], "auto_handled")
        self.assertEqual(t["assignee"], "automation")

    def test_angry_legal_ticket_escalates(self):
        t = ticket(message="I am furious, refund my money back or consumer court")
        self.assertEqual(t["status"], "escalated")
        self.assertEqual(t["assignee"], "human-queue")
        self.assertIn("Legal", t["steps"][-1]["detail"])

    def test_human_request_escalates(self):
        t = ticket(message="please talk to a human about my order")
        self.assertEqual(t["status"], "escalated")

    def test_low_confidence_escalates_for_review(self):
        t = ticket(message="hello there")
        self.assertEqual(t["status"], "escalated")

    def test_repeat_customer_escalates(self):
        t = {"id": "RD-2", "channel": "cms", "name": "A", "contact": "a@x.in",
             "subject": "", "message": "delivery late, parcel tracking stuck"}
        core.run_pipeline(t, repeat_customer=True)
        self.assertEqual(t["status"], "escalated")

    def test_whatsapp_reply_is_short_and_labelled_mock(self):
        t = ticket(channel="whatsapp", message="order missing, wrong item delivered")
        self.assertIn("MOCK", t["steps"][1]["name"])
        self.assertIn("RD-TEST", t["messages"][1]["text"])
        self.assertLess(len(t["messages"][1]["text"]), 220)

    def test_kb_answer_matches_category(self):
        t = ticket(message="login failed, otp verification code not coming")
        self.assertEqual(t["category"], "account")
        self.assertIn("OTP", t["messages"][2]["text"])


class WebhookParsing(unittest.TestCase):
    def test_simple_mock_shape(self):
        p = core.parse_whatsapp_webhook({"name": "R", "contact": "+91", "message": "hi"})
        self.assertEqual(p["message"], "hi")

    def test_meta_cloud_shape(self):
        payload = {"entry": [{"changes": [{"value": {
            "contacts": [{"profile": {"name": "Priya"}}],
            "messages": [{"from": "9198XXXXXX01",
                          "text": {"body": "refund please"}}]}}]}]}
        p = core.parse_whatsapp_webhook(payload)
        self.assertEqual((p["name"], p["message"]), ("Priya", "refund please"))

    def test_garbage_payload_returns_none(self):
        self.assertIsNone(core.parse_whatsapp_webhook({"nope": 1}))
        self.assertIsNone(core.parse_whatsapp_webhook("not a dict"))


class Stats(unittest.TestCase):
    def test_stats_counts(self):
        ts = [ticket(message="delivery late, parcel tracking stuck"),
              ticket(channel="whatsapp", message="talk to a human, order missing")]
        s = core.stats(ts)
        self.assertEqual(s["total"], 2)
        self.assertEqual(s["by_channel"], {"cms": 1, "whatsapp": 1})
        self.assertEqual(s["escalated"], 1)


if __name__ == "__main__":
    unittest.main()
