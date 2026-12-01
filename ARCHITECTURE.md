# Autonomous Incident & FinOps Triage Agent — Architecture Design

**Challenge:** Infriqa Design. Build. Operate. (Nov 30 – Dec 20, 2026)
**Pillar:** Design (25% weight) — Application, AI/agent, and workflow architecture; Data & RAG design; Cloud architecture, fit, cost, and security

---

## 1. System Overview

```mermaid
flowchart TB
    subgraph INFRIQA["Infriqa Managed Cloud"]
        direction TB
        
        subgraph TESTAPP["Test Application (Order API)"]
            TA1[FastAPI: POST /orders]
            TA2[FastAPI: GET /inventory]
            TA3[FastAPI: POST /payments]
            TA1 --> TA2
            TA2 --> TA3
        end
        
        subgraph OBS["Observability Layer"]
            OTLP[OpenTelemetry Collector]
            LOGS[(Structured JSON Logs)]
            METRICS[(Prometheus Metrics)]
            TRACES[(Jaeger Traces)]
        end
        
        subgraph AGENTS["Multi-Agent Triage System"]
            direction TB
            
            WATCHER[Watcher Agent\n🔍 Polls logs/metrics\n⚡ Rule-based detectors]
            ANALYST[Analyst Agent\n🧠 RAG retrieval\n🔗 Commit correlation]
            REMED[Remediation Agent\n🔧 Patch proposal\n✅ Human-in-loop]
            
            WATCHER -->|IncidentEvent| ANALYST
            ANALYST -->|Diagnosis| REMED
        end
        
        subgraph RAG["Knowledge Base"]
            CHROMA[(ChromaDB Vector Store)]
            RUNBOOKS[Runbooks\n15 markdown files]
            COMMITS[Git Commits\nRecent + relevant]
        end
        
        subgraph DASH["Operations Dashboard"]
            UI[FastAPI + HTMX\nReal-time WebSocket]
            PANELS[Health | Reasoning | Actions | Cost]
        end
        
        subgraph EXTERNAL["External Integrations"]
            GITHUB[GitHub API\nPR comments, merge]
            SLACK[Slack/Discord\nAlerts, approvals]
            LLM[OpenAI API\nGPT-4o-mini]
        end
    end
    
    TESTAPP -->|OTel| OTLP
    OTLP --> LOGS
    OTLP --> METRICS
    OTLP --> TRACES
    
    LOGS --> WATCHER
    METRICS --> WATCHER
    
    ANALYST --> CHROMA
    CHROMA --> RUNBOOKS
    CHROMA --> COMMITS
    
    REMED --> GITHUB
    REMED --> SLACK
    WATCHER --> SLACK
    ANALYST --> LLM
    REMED --> LLM
    
    AGENTS --> DASH
    DASH --> UI
    UI --> PANELS
    
    style INFRIQA fill:#f0f4f8,stroke:#3b82f6
    style TESTAPP fill:#dbeafe,stroke:#2563eb
    style AGENTS fill:#fef3c7,stroke:#f59e0b
    style RAG fill:#dcfce7,stroke:#16a34a
    style DASH fill:#fce7f3,stroke:#db2777
    style EXTERNAL fill:#f3f4f6,stroke:#6b7280
```

---

## 2. Agent Workflow Architecture

```mermaid
sequenceDiagram
    participant TestApp as Test App (Order API)
    participant Watcher as Watcher Agent
    participant Analyst as Analyst Agent
    participant Remed as Remediation Agent
    participant Human as Human Operator
    participant GitHub as GitHub PR
    participant Dash as Dashboard
    
    loop Every 30s
        Watcher->>TestApp: Poll logs/metrics (OTel)
        alt Anomaly detected
            Watcher->>Analyst: IncidentEvent{type, severity, context}
            Analyst->>Analyst: Retrieve runbooks (RAG)
            Analyst->>Analyst: Correlate recent commits
            Analyst->>Remed: Diagnosis{root_cause, confidence, fix_hint}
            Remed->>Remed: Generate patch/config diff
            Remed->>GitHub: Create PR comment with diff + explanation
            Remed->>Slack: Alert with 👍/👎 approval buttons
            alt Human approves
                Human->>GitHub: 👍 reaction
                GitHub->>Remed: Webhook: approved
                Remed->>GitHub: Auto-merge (stretch)
            else Human rejects/modifies
                Human->>GitHub: Comment
                Remed->>Analyst: Feedback loop
            end
            Dash->>Dash: Update reasoning trace, action log
        end
    end
```

---

## 3. Data & RAG Design

### 3.1 Vector Store Schema (ChromaDB)

| Collection | Document Type | Metadata Fields | Embedding Model |
|------------|---------------|-----------------|-----------------|
| `runbooks` | Markdown (15 files) | `service`, `error_pattern`, `severity`, `tags` | `text-embedding-3-small` |
| `commits` | Git commit messages + diffs | `repo`, `author`, `date`, `files_changed` | `text-embedding-3-small` |
| `incidents` | Historical IncidentEvents | `type`, `root_cause`, `resolution`, `timestamp` | `text-embedding-3-small` |

### 3.2 Retrieval Strategy

```python
# Analyst Agent retrieval (pseudocode)
def retrieve_context(incident: IncidentEvent) -> List[Document]:
    # 1. Semantic search runbooks by error message + stack trace
    runbook_docs = chroma.runbooks.query(
        query_text=incident.error_summary,
        n_results=3,
        where={"service": incident.service}
    )
    
    # 2. Keyword search recent commits (last 14 days) by file paths in stack trace
    commit_docs = chroma.commits.query(
        query_text=incident.stack_trace_files,
        n_results=5,
        where={"date": {"$gte": "14_days_ago"}}
    )
    
    # 3. Similar past incidents
    incident_docs = chroma.incidents.query(
        query_text=incident.error_summary,
        n_results=2
    )
    
    return rerank(runbook_docs + commit_docs + incident_docs)
```

### 3.3 Runbook Topics (17 Curated)

| Category | Runbooks |
|----------|----------|
| Database (3) | N+1 query detection, connection pool exhaustion, slow query analysis |
| HTTP/External (4) | Timeout cascade, retry storm, circuit breaker misconfig, third-party timeout |
| Resource (3) | Memory leak, CPU throttling, disk pressure |
| Application (4) | Null pointer, config drift, feature flag flip, deployment rollback |
| Cost (4) | Idle resource detection, over-provisioned instances, token budget breach, unused services |

---

## 4. Cloud Architecture & Infriqa Fit

### 4.1 Deployment Topology (All on Infriqa Managed)

| Component | Compute | Storage | Networking | Infriqa Service |
|-----------|---------|---------|------------|-----------------|
| Test App | Container (2 vCPU, 2GB) | — | Internal LB | Managed Containers |
| Watcher | Container (1 vCPU, 1GB) | — | Internal | Managed Containers |
| Analyst | Container (2 vCPU, 4GB) | ChromaDB volume | Internal | Managed Containers + Volumes |
| Remediation | Container (1 vCPU, 1GB) | — | Outbound (GitHub, Slack) | Managed Containers |
| Dashboard | Container (1 vCPU, 1GB) | — | Public LB (HTTPS) | Managed Containers |
| ChromaDB | Embedded in Analyst | Persistent volume | Internal | Managed Volumes |
| Redis (queue) | Container (1 vCPU, 1GB) | — | Internal | Managed Containers |

### 4.2 Cost Model (Estimated Monthly)

| Item | Units | Unit Cost | Monthly |
|------|-------|-----------|---------|
| Container compute (6 services) | ~8 vCPU, 10GB RAM | $0.04/vCPU-hr | ~$230 |
| Persistent volume (ChromaDB) | 10 GB | $0.10/GB-mo | $1 |
| Outbound API calls (GitHub, Slack, OpenAI) | ~50k calls | $0.001/call | $50 |
| OpenAI tokens (GPT-4o-mini) | 5M tokens | $0.15/M input, $0.60/M output | ~$15 |
| **Total** | | | **~$296/mo** |

> **Hackathon scope:** Actual run time ~3 weeks → **~$210**. Well within free credits.

### 4.3 Security Model

| Layer | Control |
|-------|---------|
| **Network** | All inter-service comms on private Infriqa VPC; only Dashboard + Test App public |
| **Identity** | Service accounts per container; least-privilege IAM roles |
| **Secrets** | Infriqa secret manager (API keys, tokens); never in code/images |
| **Agent Permissions** | Watcher: read logs/metrics only; Analyst: read RAG + GitHub (read); Remediation: write GitHub PR comments + Slack; **no direct cloud mutating APIs** |
| **Human-in-Loop** | All destructive actions (merge, scale, restart) require explicit approval |
| **Token Budget** | Hard cap: $0.50/incident, $5/day; enforced in Analyst/Remediation LLM calls |
| **Audit** | Every agent decision logged with timestamp, input, output, confidence |

---

## 5. Interface Contracts

### 5.1 IncidentEvent (Watcher → Analyst)

```json
{
  "incident_id": "inc_20261201_001",
  "timestamp": "2026-12-01T14:23:12Z",
  "type": "latency_spike",
  "severity": "high",
  "service": "order-api",
  "endpoint": "POST /orders",
  "metric": "p99_latency_ms",
  "value": 2450,
  "threshold": 500,
  "context": {
    "recent_error_rate": 0.12,
    "top_error": "psycopg2.OperationalError: connection pool exhausted",
    "stack_trace_files": ["orders.py", "db.py"],
    "recent_deploys": ["abc1234", "def5678"]
  }
}
```

### 5.2 Diagnosis (Analyst → Remediation)

```json
{
  "incident_id": "inc_20261201_001",
  "root_cause": "Connection pool exhaustion due to N+1 query in orders.py:42 introduced in commit abc1234",
  "confidence": 0.87,
  "evidence": [
    {"source": "runbook", "title": "Connection Pool Exhaustion", "score": 0.92},
    {"source": "commit", "sha": "abc1234", "file": "orders.py", "diff": "+ for item in items:\n+     db.query(Item).filter(...)"},
    {"source": "incident", "id": "inc_20261115_003", "similarity": 0.78}
  ],
  "suggested_fix": "Batch the query: db.query(Item).filter(Item.id.in_([i.id for i in items]))",
  "risk_level": "low"
}
```

### 5.3 RemediationAction (Remediation → GitHub/Slack)

```json
{
  "incident_id": "inc_20261201_001",
  "action_type": "pr_comment",
  "title": "Fix: Batch N+1 query in orders.py (incident inc_20261201_001)",
  "body": "## Root Cause\nConnection pool exhaustion from N+1 query...",
  "diff": "```diff\n- for item in items:\n-     db.query(Item).filter(Item.id == item.id)\n+ item_ids = [i.id for i in items]\n+ db.query(Item).filter(Item.id.in_(item_ids))\n```",
  "requires_approval": true,
  "auto_merge_on_approval": false
}
```

---

## 6. Operational Concerns (Operate Pillar Readiness)

| Concern | Implementation |
|---------|----------------|
| **Monitoring** | Dashboard shows: agent health, incident throughput, diagnosis accuracy, token spend |
| **Diagnostics** | Every decision traced: IncidentEvent → retrieved docs → LLM prompt → Diagnosis → Action |
| **Cost Awareness** | Per-incident token tracking; daily budget alerts; cached embeddings; prompt compression |
| **Reliability** | Watcher: stateless, horizontal scalable; Analyst: circuit breaker on LLM; Remediation: idempotent PR comments |
| **Improvement Loop** | `OPERATE_ITERATION_LOG.md` documents: bottleneck found → fix applied → before/after metrics |

---

## 7. Infriqa-Specific Integration Points

| Capability | How We Use It |
|------------|---------------|
| **Managed Containers** | All 6 services deployed as containers with health checks |
| **Managed Volumes** | ChromaDB persistence across restarts/deploys |
| **Log/Metric APIs** | Watcher polls Infriqa's log/metric endpoints (TBD: exact API) |
| **Secret Manager** | OpenAI key, GitHub token, Slack webhook URL |
| **Public Load Balancer** | Dashboard + Test App exposed via HTTPS |
| **Private Networking** | Inter-agent comms on internal VPC |
| **Deployment API** | CI/CD via Infriqa CLI (push on merge to main) |

---

## 8. Architecture Decision Log

| Date | Decision | Rationale |
|------|----------|-----------|
| 2026-12-01 | 3-agent pipeline (Watcher→Analyst→Remediation) | Separation of concerns; each agent testable independently; matches Design pillar criteria |
| 2026-12-01 | ChromaDB for RAG (local, embedded) | Zero infra ops; runs in Analyst container; persistent volume on Infriqa |
| 2026-12-01 | Rule-based Watcher detectors first | Fast to build; deterministic; LLM only for analysis/remediation (cost control) |
| 2026-12-01 | Human-in-loop for all destructive actions | Security requirement; judges value operational maturity |
| 2026-12-01 | Test app co-deployed on Infriqa | Generates realistic logs/metrics in same environment; enables live fault injection demo |

---

## 9. Implementation Status (as of Dec 5, 2026)

| Component | Status | Files |
|-----------|--------|-------|
| Architecture design | ✅ Complete | `ARCHITECTURE.md` |
| Test app (FastAPI + OTel) | ✅ Complete | `test-app/main.py`, `test-app/Dockerfile`, `test-app/otel-config.yaml` |
| Watcher Agent | ✅ Complete | `watcher/agent.py`, `watcher/detectors.py`, `watcher/models.py` |
| Analyst Agent | ✅ Complete | `analyst/agent.py`, `analyst/models.py` |
| Remediation Agent | ✅ Complete | `remediation/agent.py`, `remediation/models.py` |
| Shared data models | ✅ Complete | `shared/models.py` |
| End-to-end demo | ✅ Verified | `demo_pipeline.py` |
| Runbooks (RAG knowledge base) | ✅ Complete | `runbooks/*.md` (17 files) |
| Docker Compose stack | ✅ Complete | `docker-compose.yml`, `infra/prometheus.yml`, `infra/grafana-datasources.yml` |

---

## 10. Unstop Submission Checklist

- [ ] Register on Unstop (deadline: Dec 5, 11:59 PM IST)
- [ ] Submit problem statement
- [ ] Submit architecture design (this document)
- [ ] Submit working application link (GitHub repo)
- [ ] Submit deployment proof (Infriqa Managed deploy)
- [ ] Submit operations demonstration (fault injection demo video)
- [ ] Submit source code link (GitHub)
- [ ] Submit demo video (Design → Build → Operate walkthrough)
- [ ] Mark which parts used Infriqa vs other tools

---

*Document version: 1.0 | Created: 2026-12-01 | For Infriqa Design. Build. Operate. Challenge*