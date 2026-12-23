# ResolveDesk — Support Resolution + Escalation

Kipps.AI Developer Hackathon Season 2 entry (local build, not yet submitted).

One support inbox, two channels — a **CMS web dashboard** and **WhatsApp** —
where every ticket runs the same automated pipeline and only reaches a human
when a clear escalation rule fires.

## What it does

Every ticket, from either channel, runs **4 automated steps**:

1. **Triage / classify** — category (refund, billing, delivery, account,
   technical, order, general), priority P1–P3, sentiment, confidence score.
2. **Auto-reply** — channel-aware acknowledgement with ticket id and an SLA
   first-response target (short form on WhatsApp, full form on CMS).
3. **Resolution attempt** — a knowledge-base answer matched to the category,
   sent immediately so common questions resolve without waiting.
4. **Escalation check** — hands off to the human queue when any rule fires:
   legal/consumer-court mention, customer asked for a human, angry
   sentiment, P1 priority, low triage confidence, or a repeat contact.
   Otherwise the ticket stays auto-handled pending customer confirmation.

Agents work from the CMS dashboard: unified inbox (both channels), ticket
conversation, full automation log per ticket, agent reply, resolve, manual
escalate, and live stats (volume, automation rate, escalations, channel split).

## Run it

```bash
python3 app.py            # http://127.0.0.1:8765
PORT=9000 python3 app.py  # custom port
python3 -m unittest discover -s tests -v   # 25 tests
```

Python 3.10+ standard library only. No installs, no paid APIs, no keys.
State is in-memory with 6 seeded demo tickets (3 CMS + 3 WhatsApp).

## API

| Route | What |
|---|---|
| `GET /` | CMS dashboard |
| `GET /api/health` | service + WhatsApp mock status |
| `GET /api/tickets` · `GET /api/tickets/<id>` | inbox / one ticket |
| `POST /api/tickets` | new CMS ticket → runs pipeline |
| `POST /api/whatsapp/inbound` | WhatsApp webhook (mock — see below) |
| `POST /api/tickets/<id>/action` | `reply` / `resolve` / `escalate` |
| `GET /api/stats` | totals, automation rate, channel/category split |

## Honest limits (read before judging)

- **WhatsApp is a mock.** The inbound endpoint accepts the real Meta
  WhatsApp Cloud API webhook shape (`entry[].changes[].value.messages[]`)
  and the dashboard simulates the customer phone, but **nothing is sent to
  Meta**. Real sending is currently blocked by **Meta error 131037 —
  display-name approval pending** on the WhatsApp Business account, and the
  first-number choice matters (first integration free 30 days once; switching
  numbers after that is charged), so the number must be chosen deliberately
  once approval lands. Agent/auto replies on the WhatsApp channel are queued
  locally and labelled "mock — not delivered" everywhere in the UI and API.
- **No Kipps.AI API integration yet.** Wiring the real Kipps CMS/WhatsApp
  APIs needs the account credentials from the registered Kipps workspace;
  this build proves the flow locally first, with the same ticket model.
- **Classification is transparent keyword rules, not an LLM.** That is a
  deliberate trade: zero cost, fully explainable (every ticket shows which
  words matched), and low-confidence cases escalate to a human instead of
  guessing. Swapping in an LLM classifier is a one-function change
  (`core.triage`).
- **In-memory state.** Restarting reseeds the demo data. A production build
  would persist tickets (SQLite/Postgres) — the ticket dict shape is already
  storage-ready.
- Demo names/numbers are fictional; phone numbers are masked.

## Layout

```
app.py               stdlib HTTP server + seed data + routes
core.py              triage, auto-reply, KB, escalation, webhook parsing, stats
static/index.html    CMS dashboard + WhatsApp mock phone (no build step)
tests/test_core.py   pipeline/rule tests
tests/test_api.py    HTTP API tests (ephemeral port)
VIDEO_SCRIPT.md      ≤5-minute demo video script
FORM_ANSWERS_DRAFT.md  submission form draft (not submitted)
```

## Submission status

Built for the 23 Dec 2026, 23:59 IST deadline (extension email; the form
text still shows the older date). Demo video: `ResolveDesk_Demo.mp4`
(73s, real local UI recording, mock disclosed on screen). Form answers:
`FORM_ANSWERS_FINAL.md`. Tests verified 23 Dec 2026: 25/25 PASS.
