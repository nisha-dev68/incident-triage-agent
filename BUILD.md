# Build Pillar — Incident Triage Agent

**30% weight** — Turn architecture into a working solution.

---

## What Was Built

### Test Application (Deployed on Infriqa Managed)
- FastAPI Order API with 3 endpoints: `POST /orders`, `GET /inventory/{item_id}`, `POST /payments`
- Structured JSON logging (consumable by Watcher Agent)
- OpenTelemetry tracing instrumentation
- Prometheus metrics endpoint
- Fault injection toggles (`/faults/n-plus-one`, `/faults/retry-storm`, `/faults/memory-leak`, `/faults/third-party-timeout`)
- Dockerfile for container deployment

### Watcher Agent (`watcher/agent.py`)
- Polls logs/metrics every 5 seconds
- Rule-based detectors: error spike, latency spike, memory growth, cost spike
- Emits `IncidentEvent` objects to message bus (`watcher/message_bus.jsonl`)
- Stateless, horizontal-scalable design

### Analyst Agent (`analyst/agent.py`)
- Reads `IncidentEvent` from Watcher message bus
- Keyword-based RAG retrieval over 17 runbooks
- Git commit correlation (matches commit file changes to incident context files)
- Produces `Diagnosis` objects with root cause, confidence, evidence, suggested fix
- Operates in RAG mode (OpenAI) or keyword fallback mode (no API key needed)

### Remediation Agent (`remediation/agent.py`)
- Reads `Diagnosis` from Analyst message bus
- Generates GitHub PR comments with diagnosis + suggested fix + diff
- Sends Slack/Discord webhook alerts with approval buttons (👍/👎)
- Safety gates: token budget cap ($0.50/incident), risk-based escalation (low risk only for auto-approve)
- Human-in-the-loop: all destructive actions require explicit approval

### Operations Dashboard (`dashboard/main.py`)
- FastAPI + HTMX + Tailwind CSS dashboard at port 8080
- Shows: incident stream, reasoning trace, action log, FinOps cost tracking
- `/api/status` endpoint for programmatic health checks

### Infrastructure
- `docker-compose.yml`: test-app, OTel collector, Prometheus, Grafana, Redis, ChromaDB
- `infra/prometheus.yml`: metrics scraping config
- `infra/grafana-datasources.yml`: datasource provisioning

---

## Repeatable Delivery

All agents share a stable contract via `shared/models.py`:

```
IncidentEvent  →  Diagnosis  →  RemediationAction
```

This means each agent can be replaced, tested, or scaled independently.

**Local run:**
```bash
# Terminal 1: test app
cd test-app && uvicorn main:app --reload --port 8001

# Terminal 2: watcher
cd watcher && python agent.py

# Terminal 3: analyst
cd analyst && python agent.py

# Terminal 4: remediation
cd remediation && python agent.py

# Terminal 5: dashboard
cd dashboard && python main.py
```

Then open http://localhost:8080 for the Operate dashboard.

**Demo pipeline (no infra required):**
```bash
python demo_pipeline.py
```

---

## Code Quality

- Type hints throughout all Python modules
- Structured logging with `structlog`
- Unit tests in `test-app/tests/test_main.py`
- `pyproject.toml` with ruff linting, mypy type checking, pytest config
- `.gitignore` excludes `__pycache__`, `.env`, `chroma/`, logs

---

## What Was NOT Built (scope decisions)

- **Real ChromaDB/pgvector**: keyword fallback used instead, works without OpenAI key
- **Real GitHub API integration**: PR posting gated on `GITHUB_TOKEN` env var
- **Real Slack/Discord**: webhook posting gated on `SLACK_WEBHOOK_URL` env var
- **Real Prometheus**: demo uses seeded message bus instead
- **Auto-merge**: disabled by default, requires `ALLOW_AUTO_MERGE=true`

These are stretch goals clearly marked, not hidden dependencies.