# agent-factory-lite

Run a 3-agent production line — **orchestrator + workers + adversarial QC** — on one cheap VPS. No framework, no database, no Redis. Docker + Python stdlib only.

This is the free core of a stack that has run real production workloads daily for 4 months. Boring on purpose.

```
┌──────────────┐     ┌───────────┐     ┌────────────┐
│ orchestrator │────▶│  worker   │────▶│ QC (fresh  │
│  (delegates, │     │ (one task │     │  session,  │
│ never writes)│     │  at once) │     │  pass/fail)│
└──────────────┘     └───────────┘     └────────────┘
        ▲                   │                 │
        └──── taskq.py ─────┴──── 15-min ─────┘
             (ledger)            watchdog
```

## What's included

| File | What it does |
|------|--------------|
| `taskq.py` | 120-line file-based task ledger. 5-state machine, atomic writes (`os.replace`), 45-min claim expiry, revision cap with human escalation. |
| `route.py` | Model router: task kind → cheap/standard/strong tier. `route.py costs` projects your monthly bill (74% saved vs all-strong in our sample). |
| `fleet_watchdog.py` | 15-min cron: dead-container restart, stale-state nudge, escalation alerts, optional webhook. |
| `qc_rubric.yaml` | The QC contract: pass/fail only, claims without artifacts are FAILs, two FAILs = escalate to human. |
| `docker-compose.yml` | 3 containers with resource limits and restart policy. Point each at any OpenAI-compatible endpoint (cloud or local — llama.cpp/vLLM/ollama work). |

## Quick start

```bash
python3 taskq.py add worker-01 "Reply with the word READY and nothing else"
python3 taskq.py status
python3 route.py decide "support ticket: where is my download link"
#   -> kind: support  tier: small   est cost: $0.0026
```

The ledger is just JSON on disk. Claims expire after 45 minutes, so a crashed worker can't deadlock the queue. Rejected tasks bounce back with a revision counter; after 3 rejections they escalate to a human instead of silently retrying forever.

## The three rules that matter

1. **QC independence is a context property, not a model property.** Review in a fresh session that has never seen the production conversation, or you've lost the adversarial edge.
2. **Frameworks optimize for demos; cron + containers + a ledger optimize for 3am.** Every failure mode needs a mechanical recovery path.
3. **Rejected twice = escalate.** Silent third retries are how agent pipelines rot.

## Full production stack + 120-page book

The complete kit ships with a 120-page book (*Self-Hosting AI Agents with Docker* — cost math, Docker isolation patterns, HTTPS with Caddy, state management, security red lines) plus the production stack: role prompts for all three agents, a `bootstrap.sh` that goes zero-to-fleet in one command, and a commercial license.

→ [The Self-Hosted Agent Factory — Production Kit ($29 launch)](https://qiliang.gumroad.com/l/wwwta)

## Book: Self-Hosting AI Agents with Docker

The full 277-page hands-on book — real cost math, Docker isolation patterns, HTTPS with Caddy, multi-agent architecture, cron-driven autonomy, state management, security red lines, and a weekend deploy runbook — is live on Amazon Kindle:

- [Self-Hosting AI Agents with Docker ($9.99, Kindle)](https://www.amazon.com/dp/B0HX9638R6)
- [Free sample chapter](https://qiliang.gumroad.com/l/eazzsp)

## Lite vs Production Kit

| | agent-factory-lite (this repo) | Production Kit |
|---|---|---|
| Task ledger (`taskq.py`) | full | full |
| Model router (`route.py`) | full | full |
| Watchdog (`fleet_watchdog.py`) | full | full |
| QC rubric (`qc_rubric.yaml`) | full | full |
| docker-compose (3 agents) | yes | hardened (healthchecks, tuned limits) |
| Role prompts (orchestrator / worker / QC) | - | yes |
| `bootstrap.sh` zero-to-fleet script | - | yes |
| 120-page book: Self-Hosting AI Agents with Docker | - | yes (PDF + EPUB) |
| Cost math, Caddy/HTTPS, state mgmt, security red lines | - | yes |
| Commercial license (use in client work) | MIT only | yes |
| Price | free | $29 launch (first 100, then $59) |

Get the Production Kit on Gumroad: https://qiliang.gumroad.com/l/wwwta

## License

MIT for the code in this repo. The book and production kit are separate commercial products.
