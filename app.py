"""ResolveDesk — Kipps.AI Season 2 demo server (Python stdlib only).

Run:  python3 app.py            -> http://127.0.0.1:8765
      PORT=9000 python3 app.py

Channels:
  * CMS      — the web dashboard in static/index.html (real, local)
  * WhatsApp — MOCK. Inbound shape matches Meta Cloud API webhooks and the
               dashboard simulates a phone, but nothing is sent to Meta.
               Real sending is blocked: error 131037, display-name
               approval pending (see README.md). No keys are used here.
"""
from __future__ import annotations

import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

import core

ROOT = Path(__file__).parent
_lock = threading.Lock()
_tickets: dict[str, dict] = {}
_counter = [1000]


def _next_id() -> str:
    _counter[0] += 1
    return f"RD-{_counter[0]}"


def create_ticket(channel: str, name: str, contact: str,
                  subject: str, message: str) -> dict:
    with _lock:
        repeat = any(t["contact"] == contact and t["status"] != "resolved"
                     for t in _tickets.values()) if contact else False
        ticket = {"id": _next_id(), "channel": channel, "name": name,
                  "contact": contact, "subject": subject, "message": message}
        core.run_pipeline(ticket, repeat_customer=repeat)
        _tickets[ticket["id"]] = ticket
        return ticket


def seed() -> None:
    if _tickets:
        return
    samples = [
        ("cms", "Priya Sharma", "priya@example.com", "Charged twice",
         "I was charged twice for the same order, billing shows a double "
         "charge on my card. Please fix the invoice."),
        ("whatsapp", "Rahul Verma", "+91-98XXXXXX01", "",
         "My delivery is late, tracking has not moved and the parcel is "
         "still not delivered."),
        ("cms", "Ananya Iyer", "ananya@example.com", "Cannot log in",
         "Login keeps failing, the OTP verification code never arrives and "
         "my account locked message shows."),
        ("whatsapp", "Vikram Singh", "+91-98XXXXXX02", "",
         "This is the worst service, I am angry. Refund my money back "
         "immediately or I will go to consumer court."),
        ("cms", "Meera Nair", "meera@example.com", "App error",
         "The app freezes with an error every time I open orders. "
         "It is not working since the update."),
        ("whatsapp", "Arjun Patel", "+91-98XXXXXX03", "",
         "Please cancel my order and change address for the next one."),
    ]
    for s in samples:
        create_ticket(*s)
    # One ticket already resolved by a human, for a realistic dashboard.
    first = next(iter(_tickets.values()))
    first["status"] = "resolved"
    first["assignee"] = "human-queue"
    first["steps"].append({"step": 5, "name": "Resolved by human agent",
                           "at": core.now_iso(),
                           "detail": "Duplicate charge reversed; customer "
                                     "confirmed on the ticket."})


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):  # keep console clean
        pass

    # ------------------------------------------------------------- helpers
    def _json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        if not n:
            return {}
        try:
            return json.loads(self.rfile.read(n) or b"{}")
        except json.JSONDecodeError:
            return {}

    # ----------------------------------------------------------------- GET
    def do_GET(self):
        path = urlparse(self.path).path
        if path in ("/", "/index.html"):
            data = (ROOT / "static" / "index.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        elif path == "/api/health":
            self._json({"ok": True, "service": "resolvedesk",
                        "whatsapp": "mock — Meta error 131037, display-name "
                                    "approval pending; nothing sent to Meta"})
        elif path == "/api/tickets":
            items = sorted(_tickets.values(),
                           key=lambda t: t["created_at"], reverse=True)
            self._json({"tickets": items})
        elif path == "/api/stats":
            self._json(core.stats(list(_tickets.values())))
        elif path.startswith("/api/tickets/"):
            tk = _tickets.get(path.rsplit("/", 1)[-1])
            self._json(tk or {"error": "ticket not found"},
                       200 if tk else 404)
        else:
            self._json({"error": "not found"}, 404)

    # ---------------------------------------------------------------- POST
    def do_POST(self):
        path = urlparse(self.path).path
        data = self._body()

        if path == "/api/tickets":  # CMS channel
            if not str(data.get("message", "")).strip():
                return self._json({"error": "message is required"}, 400)
            tk = create_ticket("cms", data.get("name", "CMS customer"),
                               data.get("contact", ""),
                               data.get("subject", ""), data["message"])
            return self._json(tk, 201)

        if path == "/api/whatsapp/inbound":  # WhatsApp MOCK webhook
            parsed = core.parse_whatsapp_webhook(data)
            if not parsed or not parsed["message"].strip():
                return self._json({"error": "no inbound text in payload"}, 400)
            tk = create_ticket("whatsapp", parsed["name"], parsed["contact"],
                               "", parsed["message"])
            return self._json({
                "ticket": tk, "mock": True,
                "delivery": "NOT sent via Meta — error 131037 display-name "
                            "approval pending. Reply shown in dashboard only.",
            }, 201)

        if path.startswith("/api/tickets/") and path.endswith("/action"):
            tid = path.split("/")[3]
            tk = _tickets.get(tid)
            if not tk:
                return self._json({"error": "ticket not found"}, 404)
            action = data.get("action")
            with _lock:
                if action == "resolve":
                    tk["status"], tk["assignee"] = "resolved", "human-queue"
                    tk["steps"].append({"step": len(tk["steps"]) + 1,
                                        "name": "Resolved by human agent",
                                        "at": core.now_iso(),
                                        "detail": data.get("text") or
                                        "Marked resolved from CMS dashboard."})
                elif action == "escalate":
                    tk["status"], tk["assignee"] = "escalated", "human-queue"
                    tk["steps"].append({"step": len(tk["steps"]) + 1,
                                        "name": "Escalated manually from CMS",
                                        "at": core.now_iso(),
                                        "detail": data.get("text") or
                                        "Agent escalated from dashboard."})
                elif action == "reply":
                    text = str(data.get("text", "")).strip()
                    if not text:
                        return self._json({"error": "reply text required"}, 400)
                    tk["messages"].append(
                        {"from": "agent", "channel": tk["channel"],
                         "text": text, "at": core.now_iso()})
                    if tk["channel"] == "whatsapp":
                        tk["steps"].append(
                            {"step": len(tk["steps"]) + 1,
                             "name": "Agent reply (WhatsApp MOCK)",
                             "at": core.now_iso(),
                             "detail": "Queued locally only — Meta 131037 "
                                       "blocks real delivery."})
                else:
                    return self._json({"error": "unknown action"}, 400)
            return self._json(tk)

        return self._json({"error": "not found"}, 404)


def main():
    seed()
    port = int(os.environ.get("PORT", "8765"))
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"ResolveDesk on http://127.0.0.1:{port}  "
          f"({len(_tickets)} seeded tickets, WhatsApp = mock)")
    srv.serve_forever()


if __name__ == "__main__":
    main()
