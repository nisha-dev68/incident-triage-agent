# Runbooks Index

Curated knowledge base for the Analyst Agent RAG system. 17 runbooks across 5 categories.

## Database (3)
- [N+1 Query Detection](database_n_plus_one_query.md) — ORM lazy loading causing query explosion
- [Connection Pool Exhaustion](database_connection_pool_exhaustion.md) — Pool exhausted, all requests block
- [Slow Query Analysis](database_slow_query_analysis.md) — Queries slower than expected, missing indexes

## HTTP/External (5)
- [Timeout Cascade](http_timeout_cascade.md) — Downstream timeout spreads upstream
- [Retry Storm](http_retry_storm.md) — Thundering herd from synchronized retries
- [Circuit Breaker Misconfiguration](http_circuit_breaker_misconfig.md) — Opens too easily or fails to open
- [Third-Party Timeout](http_third_party_timeout.md) — Vendor service slow/unresponsive

## Resource (3)
- [Memory Leak](resource_memory_leak.md) — Unbounded memory growth, OOM kills
- [CPU Throttling](resource_cpu_throttling.md) — Container CPU limit hit, requests throttled
- [Disk Pressure](resource_disk_pressure.md) — Disk full, writes fail

## Application (4)
- [Null Pointer](application_null_pointer.md) — AttributeError/NoneType crashes
- [Config Drift](application_config_drift.md) — Environments diverge, "works on my machine"
- [Feature Flag Flip](application_feature_flag_flip.md) — Flag change causes regression
- [Deployment Rollback](application_deployment_rollback.md) — Bad deploy, need fast rollback

## Cost (4)
- [Idle Resource Detection](cost_idle_resource_detection.md) — Resources running with near-zero utilization
- [Over-Provisioned Instances](cost_over_provisioned_instances.md) — Instances larger than workload needs
- [Token Budget Breach](cost_token_budget_breach.md) — LLM token spend exceeds limits
- [Unused Services](cost_unused_services.md) — Abandoned cloud services accumulating charges

---

## Usage by Analyst Agent

```python
# Embed all runbooks into ChromaDB
for runbook_path in glob("runbooks/*.md"):
    if runbook_path != "README.md":
        embed_and_store(runbook_path)

# Query by incident symptoms
results = chroma.runbooks.query(
    query_text="connection pool exhausted timeout",
    n_results=3,
    where={"category": "database"}
)
```

## Metadata Schema

Each runbook frontmatter (implicit in content):
- `category`: database | http | resource | application | cost
- `severity`: critical | high | medium | low
- `tags`: list of searchable keywords

---

*Generated: 2026-12-01 | For Infriqa Design. Build. Operate. Challenge*