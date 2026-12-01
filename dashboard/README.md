# Operations Dashboard

Real-time monitoring interface for the multi-agent triage system.

## Run

```bash
cd dashboard
uv pip install fastapi uvicorn jinja2
python main.py
```

Then open http://localhost:8080

## What it shows

| Section | Source | Operate Pillar Evidence |
|---------|--------|------------------------|
| Watcher Events | `watcher/message_bus.jsonl` | Live incident detection |
| Agent Reasoning | `analyst/diagnoses.jsonl` | RAG trace + commit correlation |
| Action Log | `remediation/actions.jsonl` | Human-in-loop approval gates |
| FinOps Stats | All buses | Token cost tracking |
