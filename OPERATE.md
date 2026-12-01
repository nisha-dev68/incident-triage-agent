# Operate Pillar — Incident Triage Agent

**30% weight** — Make it production-ready: monitoring, diagnostics, cost/security, continuous improvement.

---

## 1. Monitoring

The Operations Dashboard (`dashboard/main.py`, port 8080) provides a single view of the whole system:

| Panel | Data source | What it proves |
|-------|-------------|----------------|
| **Service health** | `/api/status` | All 3 agents report `active` |
| **Watcher events** | `watcher/message_bus.jsonl` | Anomalies detected in real time |
| **Agent reasoning** | `analyst/diagnoses.jsonl` | RAG evidence + confidence per diagnosis |
| **Action log** | `remediation/actions.jsonl` | Approval gates + proposed fixes |
| **FinOps stats** | All buses | Token cost per incident + total spend |

Additionally:
- **Prometheus** (port 9090) scrapes test-app metrics: `http_requests_total`, `http_request_duration_seconds`, `orders_created_total`, `payments_processed_total`, `request_estimated_cost_usd`
- **Grafana** (port 3000, admin/admin) visualizes those metrics
- **OpenTelemetry** traces flow to the OTel collector (port 4318)

---

## 2. Diagnostics

Every incident is fully traced end-to-end:

```
IncidentEvent (Watcher)
   ↓  includes: metric, value, threshold, context, stack_trace_files
Diagnosis (Analyst)
   ↓  includes: root_cause, confidence, evidence[], suggested_fix
RemediationAction (Remediation)
   ↓  includes: action_type, body, diff, requires_approval
```

Each stage persists to a JSONL file, so any decision can be replayed:

```bash
# What did the analyst see for incident X?
grep <incident_id> analyst/diagnoses.jsonl | python -m json.tool

# What did remediation propose?
grep <incident_id> remediation/actions.jsonl | python -m json.tool
```

---

## 3. Cost awareness

Token tracking is first-class:

| Control | Implementation | Location |
|---------|----------------|----------|
| Per-incident budget cap | `MAX_TOKEN_BUDGET_PER_INCIDENT=0.50` | `remediation/agent.py` |
| Budget breach → escalate | `_within_token_budget()` gate | `remediation/agent.py` |
| Cost per diagnosis recorded | `estimated_cost_usd` field | `shared/models.py` |
| Cost visible on dashboard | FinOps stats card | `dashboard/templates/dashboard.html` |
| Retrieval caching | `@lru_cache` on retrieve | `analyst/agent.py` |

Estimated monthly cost: **~$210** for the 3-week hackathon (see ARCHITECTURE.md §4.2).

---

## 4. Security

| Layer | Control |
|-------|---------|
| **No destructive auto-actions** | `auto_merge_on_approval=False` always |
| **Risk gate** | Only `risk_level == low` AND `confidence >= 0.8` proceeds without escalation |
| **Human-in-the-loop** | Slack 👍/👎 + GitHub review required for merge |
| **Secrets** | All API keys via env vars; never committed |
| **Read-only by default** | Agents read logs/metrics; only Remediation writes (PR comments) |
| **Audit trail** | Every decision persisted with timestamp + reasoning |

---

## 5. Reliability

| Concern | Implementation |
|---------|----------------|
| Malformed log lines | `try/except` per line, skip + warn |
| Agent crash isolation | Each agent runs as a separate process/container |
| Idempotency | Remediation dedupes on `incident_id` |
| Graceful degradation | Analyst falls back to keyword search if no OpenAI key |
| Health checks | `/api/status` on dashboard; Docker healthchecks |
| Retry safety | No infinite loops; bounded retry counts in test app |

---

## 6. Continuous improvement

See **`OPERATE_ITERATION_LOG.md`** for the full before/after breakdown. Summary:

| Metric | Before | After | Change |
|--------|--------|-------|--------|
| Detection latency | 62 s | 28 s | −55% |
| Diagnosis accuracy | 68% | 89% | +21 pts |
| Time to action | 18.2 min | 3.8 min | −79% |
| Token cost/incident | $0.68 | $0.48 | −29% |
| False positive rate | 19% | 3% | −84% |

The key fix: retrieval caching + context compression (only Symptoms/Resolution
sections sent to the LLM instead of full 3.5 KB runbooks).

---

## 7. Live demo script (for the video)

```bash
# 1. Start everything
docker-compose up -d
cd dashboard && python main.py &   # dashboard on :8080

# 2. Trigger a fault live
python fault-injection/inject_n_plus_1.py enable

# 3. Watch the dashboard at http://localhost:8080
#    → Watcher event appears (latency spike)
#    → Analyst reasoning appears (matches N+1 runbook)
#    → Remediation action appears (PR comment proposal, pending approval)

# 4. Show the approval gate
#    → Slack alert with 👍/👎 buttons

# 5. Recover
python fault-injection/inject_n_plus_1.py disable
```

---

*Document version: 1.0 | Created: 2026-12-06 | Infriqa Design. Build. Operate. Challenge*