# Autonomous Incident & FinOps Triage Agent

> **Infriqa Design. Build. Operate. Challenge** — Nov 30 – Dec 20, 2026

A multi-agent system that watches a live backend service, catches errors/cost spikes in real time, diagnoses root causes using RAG over runbooks and git commits, and proposes fixes with human-in-the-loop approval.

## Architecture

```mermaid
flowchart LR
    TestApp[Test App\nOrder API] -->|OTel Logs/Metrics| Watcher[Watcher Agent\n🔍 Detect anomalies]
    Watcher -->|IncidentEvent| Analyst[Analyst Agent\n🧠 RAG + Commit Correlation]
    Analyst -->|Diagnosis| Remed[Remediation Agent\n🔧 Patch Proposal]
    Remed -->|PR Comment + Approval| GitHub[(GitHub)]
    Remed -->|Alert| Slack[(Slack/Discord)]
    Analyst -->|Query| ChromaDB[(ChromaDB\nRunbooks + Commits)]
```

## Three Pillars

| Pillar | Weight | Evidence |
|--------|--------|----------|
| **Design** | 25% | Multi-agent architecture, RAG design, cost/security model |
| **Build** | 30% | Working agents, deployed test app, dashboard, IaC |
| **Operate** | 30% | Live fault injection demo, iteration log, monitoring |

## Quickstart

```bash
# 1. Clone and setup
git clone https://github.com/<your-username>/incident-triage-agent.git
cd incident-triage-agent
uv venv && source .venv/bin/activate
uv pip install -e .

# 2. Configure secrets
cp .env.example .env
# Edit .env with your API keys

# 3. Run test app (generates logs/metrics)
cd test-app && uvicorn main:app --reload --port 8001

# 4. Run Watcher Agent (separate terminal)
cd ../watcher && python agent.py

# 5. Inject a fault to test end-to-end
cd ../fault-injection && python inject_n_plus_1.py
```

## Project Structure

```
incident-triage-agent/
├── ARCHITECTURE.md          # Design pillar deliverable
├── BUILD.md                 # Build pillar deliverable
├── OPERATE.md               # Operate pillar deliverable
├── OPERATE_ITERATION_LOG.md # Operate iteration evidence
├── pyproject.toml           # Python project config
├── docker-compose.yml       # Local development stack
├── test-app/                # Deployed test application
│   ├── main.py              # FastAPI order/inventory/payments API
│   ├── Dockerfile
│   └── otel-config.yaml
├── watcher/                 # Watcher Agent
│   ├── agent.py
│   ├── detectors.py
│   └── tests/
├── analyst/                 # Analyst Agent
│   ├── agent.py
│   ├── rag.py
│   ├── runbooks/            # 15 markdown runbooks
│   └── tests/
├── remediation/             # Remediation Agent
│   ├── agent.py
│   ├── github_client.py
│   └── tests/
├── dashboard/               # Operations Dashboard
│   ├── main.py
│   ├── templates/
│   └── static/
├── fault-injection/         # Fault injection scripts
│   ├── inject_n_plus_1.py
│   ├── inject_retry_storm.py
│   ├── inject_memory_leak.py
│   └── inject_third_party_timeout.py
└── infra/                   # Infrastructure as Code
    ├── docker-compose.yml
    └── infriqa-config.yaml
```

## Tech Stack

- **Language:** Python 3.11+
- **Framework:** FastAPI, HTMX (dashboard)
- **Agents:** Custom multi-agent pipeline
- **Vector DB:** ChromaDB (embedded)
- **Observability:** OpenTelemetry, Prometheus, Jaeger
- **LLM:** OpenAI GPT-4o-mini (configurable)
- **Deployment:** Infriqa Managed Containers
- **Package Manager:** uv

## License

MIT — Built for the Infriqa Design. Build. Operate. Challenge.