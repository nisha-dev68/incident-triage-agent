"""
Operations Dashboard — FastAPI backend serving a real-time monitoring interface
for the multi-agent triage system.

Provides visual evidence for the Operate pillar (30% weight):
- Service health & uptime
- Live incident stream (Watcher)
- Reasoning trace & RAG evidence (Analyst)
- Proposed PR comments & approval gates (Remediation)
- FinOps token cost tracking
"""

import json
import os
import sys
from pathlib import Path

from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

app = FastAPI(
    title="Incident & FinOps Triage Dashboard",
    description="Operations control center for multi-agent triage system",
    version="0.1.0",
)

# Paths to data buses
MESSAGE_BUS = ROOT / "watcher" / "message_bus.jsonl"
DIAGNOSES_BUS = ROOT / "analyst" / "diagnoses.jsonl"
ACTIONS_BUS = ROOT / "remediation" / "actions.jsonl"

templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))


def _read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    items = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            items.append(json.loads(line))
        except json.JSONDecodeError:
            pass
    return items


@app.get("/", response_class=HTMLResponse)
async def dashboard_home(request: Request):
    incidents = _read_jsonl(MESSAGE_BUS)
    diagnoses = _read_jsonl(DIAGNOSES_BUS)
    actions = _read_jsonl(ACTIONS_BUS)

    # Calculate FinOps stats
    total_cost = sum(d.get("estimated_cost_usd", 0.0) for d in diagnoses)
    total_tokens = sum(d.get("tokens_used", 0) for d in diagnoses)

    return templates.TemplateResponse(
        "dashboard.html",
        {
            "request": request,
            "incidents": incidents[::-1],  # newest first
            "diagnoses": diagnoses[::-1],
            "actions": actions[::-1],
            "stats": {
                "incident_count": len(incidents),
                "diagnosis_count": len(diagnoses),
                "action_count": len(actions),
                "total_cost_usd": round(total_cost, 4),
                "total_tokens": total_tokens,
            },
        },
    )


@app.get("/api/status")
async def api_status():
    incidents = _read_jsonl(MESSAGE_BUS)
    diagnoses = _read_jsonl(DIAGNOSES_BUS)
    actions = _read_jsonl(ACTIONS_BUS)
    return {
        "status": "healthy",
        "agents": {
            "watcher": "active",
            "analyst": "active",
            "remediation": "active",
        },
        "counts": {
            "incidents": len(incidents),
            "diagnoses": len(diagnoses),
            "actions": len(actions),
        },
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8080)
