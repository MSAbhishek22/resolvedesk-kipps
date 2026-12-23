"""ResolveDesk core automation — pure Python stdlib, no paid APIs.

Pipeline (every ticket, either channel):
  Step 1  Triage / classify   category + priority + sentiment + confidence
  Step 2  Auto-reply          channel-aware acknowledgement with ticket id + SLA
  Step 3  Resolution attempt  knowledge-base answer matched to the category
  Step 4  Escalation check    human handoff when rules fire, else stays
                              auto-handled pending customer confirmation

Honest limit: classification is transparent keyword rules, not an LLM.
The WhatsApp channel here is a local mock. Real sending is blocked by
Meta error 131037 (display-name approval pending) — see README.md.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone

# ---------------------------------------------------------------- rules ---

CATEGORY_RULES: list[tuple[str, list[str]]] = [
    ("refund",   ["refund", "money back", "chargeback", "return my money"]),
    ("billing",  ["bill", "billing", "charged twice", "double charge", "invoice",
                  "payment failed", "deducted", "upi", "card charged"]),
    ("delivery", ["delivery", "delivered", "courier", "shipment", "tracking",
                  "order not received", "parcel", "late delivery"]),
    ("account",  ["login", "log in", "password", "otp", "account locked",
                  "sign in", "verification code"]),
    ("technical", ["error", "bug", "crash", "not working", "broken", "500",
                   "app freezes", "website down", "glitch"]),
    ("order",    ["order", "cancel my order", "change address", "item missing",
                  "wrong item"]),
]

KB_ANSWERS = {
    "refund": ("Refunds are issued to the original payment method within "
               "5-7 business days after approval. Share your order id and "
               "we will confirm the status on this ticket."),
    "billing": ("If you were charged twice, the duplicate charge is usually "
                "auto-reversed by your bank in 3-5 business days. We have "
                "flagged this for a billing check so you do not pay twice."),
    "delivery": ("You can track your parcel from the link in your order "
                 "confirmation. If tracking has not moved in 48 hours, we "
                 "raise a courier trace from this ticket."),
    "account": ("Try 'Forgot password' on the login page — the reset link "
                "is valid for 30 minutes. Never share your OTP with anyone, "
                "including us."),
    "technical": ("Please force-close and reopen the app once; if the error "
                  "returns, reply with a screenshot and the exact time. We "
                  "have logged this for the technical queue."),
    "order": ("Order changes are possible until the order is packed. Reply "
              "with your order id and what needs to change."),
    "general": ("Thanks for writing in. We have logged your message and a "
                "support specialist will pick it up from this ticket."),
}

URGENT_WORDS = ["urgent", "asap", "immediately", "emergency", "right now",
                "since yesterday", "3 days", "three days", "still waiting"]
ANGRY_WORDS = ["angry", "furious", "worst", "pathetic", "useless", "scam",
               "fraud", "cheated", "disgusting", "never again"]
HUMAN_WORDS = ["talk to a human", "real person", "speak to someone",
               "manager", "supervisor", "escalate", "human agent"]
LEGAL_WORDS = ["consumer court", "legal notice", "lawyer", "police complaint"]

SLA_MINUTES = {"P1": 30, "P2": 240, "P3": 1440}  # first human response target


@dataclass
class Triage:
    category: str
    priority: str          # P1 | P2 | P3
    sentiment: str         # angry | frustrated | neutral
    confidence: float      # 0..1, rule-match strength
    matched: list[str] = field(default_factory=list)


def triage(text: str) -> Triage:
    """Step 1 — classify a support message with transparent rules."""
    low = f" {text.lower()} "
    best_cat, best_hits = "general", []
    for cat, words in CATEGORY_RULES:
        hits = [w for w in words if w in low]
        if len(hits) > len(best_hits):
            best_cat, best_hits = cat, hits

    angry = [w for w in ANGRY_WORDS if w in low]
    urgent = [w for w in URGENT_WORDS if w in low]
    sentiment = "angry" if angry else ("frustrated" if urgent else "neutral")

    if angry or (urgent and best_cat in ("refund", "billing")):
        priority = "P1"
    elif urgent or best_cat in ("refund", "billing", "account"):
        priority = "P2"
    else:
        priority = "P3"

    # 1 keyword hit = 0.6, 2+ = 0.85, none = 0.3 (low -> human review)
    confidence = 0.85 if len(best_hits) >= 2 else (0.6 if best_hits else 0.3)
    return Triage(best_cat, priority, sentiment, confidence,
                  best_hits + angry + urgent)


def auto_reply(name: str, ticket_id: str, channel: str, t: Triage) -> str:
    """Step 2 — channel-aware acknowledgement (WhatsApp = short form)."""
    sla = SLA_MINUTES[t.priority]
    sla_txt = f"{sla} minutes" if sla < 1440 else "24 hours"
    first = (name or "there").strip().split()[0]
    if channel == "whatsapp":
        return (f"Hi {first}, we got your message. Ticket {ticket_id} "
                f"({t.category}, {t.priority}). We reply here within "
                f"{sla_txt}. Reply HUMAN anytime for a person.")
    return (f"Hi {first}, thanks for contacting support. Your ticket "
            f"{ticket_id} is logged under '{t.category}' at priority "
            f"{t.priority}. First response target: {sla_txt}. "
            f"You can track everything on this ticket.")


def escalation_reason(text: str, t: Triage, repeat_customer: bool = False) -> str | None:
    """Step 4 rule check. Returns a human-readable reason or None."""
    low = text.lower()
    if any(w in low for w in LEGAL_WORDS):
        return "Legal/consumer-court mention — needs a human owner"
    if any(w in low for w in HUMAN_WORDS):
        return "Customer explicitly asked for a human"
    if t.sentiment == "angry":
        return "Angry sentiment detected at triage"
    if t.priority == "P1":
        return "P1 priority (urgent + money/account impact)"
    if t.confidence < 0.5:
        return "Low triage confidence — human should classify"
    if repeat_customer:
        return "Repeat contact on the same issue"
    return None


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def run_pipeline(ticket: dict, repeat_customer: bool = False) -> dict:
    """Run all automated steps on a fresh ticket dict (mutates + returns it).

    Ticket keys in: id, channel, name, contact, subject, message.
    Adds: category, priority, sentiment, confidence, status, assignee,
          steps[] (automation log), messages[] (conversation).
    """
    text = f"{ticket.get('subject', '')} {ticket.get('message', '')}".strip()
    t = triage(text)
    ticket.update(category=t.category, priority=t.priority,
                  sentiment=t.sentiment, confidence=t.confidence,
                  sla_minutes=SLA_MINUTES[t.priority], created_at=now_iso())

    steps = [{
        "step": 1, "name": "Triage / classify", "at": now_iso(),
        "detail": (f"category={t.category} priority={t.priority} "
                   f"sentiment={t.sentiment} confidence={t.confidence:.2f} "
                   f"matched={t.matched or 'none'}"),
    }]

    reply = auto_reply(ticket.get("name", ""), ticket["id"],
                       ticket["channel"], t)
    steps.append({"step": 2, "name": "Auto-reply sent"
                  + (" (WhatsApp MOCK — not delivered via Meta)"
                     if ticket["channel"] == "whatsapp" else " (CMS)"),
                  "at": now_iso(), "detail": reply})

    kb = KB_ANSWERS[t.category]
    steps.append({"step": 3, "name": "Resolution attempt (KB answer)",
                  "at": now_iso(), "detail": kb})

    reason = escalation_reason(text, t, repeat_customer)
    if reason:
        ticket["status"] = "escalated"
        ticket["assignee"] = "human-queue"
        steps.append({"step": 4, "name": "Escalated to human",
                      "at": now_iso(), "detail": reason})
    else:
        ticket["status"] = "auto_handled"
        ticket["assignee"] = "automation"
        steps.append({"step": 4, "name": "Escalation check — not needed",
                      "at": now_iso(),
                      "detail": "No escalation rule fired; awaiting customer "
                                "confirmation to close."})

    ticket["steps"] = steps
    ticket["messages"] = [
        {"from": "customer", "channel": ticket["channel"],
         "text": ticket["message"], "at": ticket["created_at"]},
        {"from": "automation", "channel": ticket["channel"],
         "text": reply, "at": now_iso()},
        {"from": "automation", "channel": ticket["channel"],
         "text": kb, "at": now_iso()},
    ]
    return ticket


def parse_whatsapp_webhook(payload: dict) -> dict | None:
    """Accept a Meta-WhatsApp-Cloud-shaped webhook OR the simple mock shape.

    Returns {name, contact, message} or None if no inbound text found.
    This parses the shape only — no Meta API call is made anywhere.
    """
    if not isinstance(payload, dict):
        return None
    # Simple mock shape from the dashboard simulator
    if payload.get("message"):
        return {"name": payload.get("name", "WhatsApp customer"),
                "contact": payload.get("contact", "+91-XXXXXXXXXX"),
                "message": str(payload["message"])}
    # Meta Cloud API shape: entry[].changes[].value.messages[]
    try:
        value = payload["entry"][0]["changes"][0]["value"]
        msg = value["messages"][0]
        contact = (value.get("contacts") or [{}])[0]
        return {
            "name": (contact.get("profile") or {}).get("name", "WhatsApp customer"),
            "contact": msg.get("from", "unknown"),
            "message": (msg.get("text") or {}).get("body", ""),
        }
    except (KeyError, IndexError, TypeError):
        return None


def stats(tickets: list[dict]) -> dict:
    total = len(tickets)
    by_status: dict[str, int] = {}
    by_channel: dict[str, int] = {}
    by_category: dict[str, int] = {}
    for tk in tickets:
        by_status[tk["status"]] = by_status.get(tk["status"], 0) + 1
        by_channel[tk["channel"]] = by_channel.get(tk["channel"], 0) + 1
        by_category[tk["category"]] = by_category.get(tk["category"], 0) + 1
    auto = by_status.get("auto_handled", 0) + by_status.get("resolved", 0)
    return {
        "total": total, "by_status": by_status, "by_channel": by_channel,
        "by_category": by_category,
        "automation_rate": round(auto / total, 2) if total else 0.0,
        "escalated": by_status.get("escalated", 0),
    }
