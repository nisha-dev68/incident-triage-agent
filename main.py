"""Root entrypoint for Infriqa Managed.

Combines Order API, Operations Dashboard, and Agent logic into a single app.
"""
import importlib.util
from pathlib import Path
from fastapi import FastAPI
from dashboard.main import app as dashboard_app

app = FastAPI(title="Incident Triage Agent", version="0.1.0")

# Mount dashboard
app.mount("/dashboard", dashboard_app)

# Safely mount test-app (bypass hyphen in folder name)
try:
    spec = importlib.util.spec_from_file_location(
        "test_app_main", "test-app/main.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    app.mount("/api", module.app)
    api_status = "/api"
except Exception as e:
    print(f"Failed to mount API: {e}")
    api_status = "unavailable"

@app.get("/")
async def root():
    return {
        "service": "incident-triage-agent",
        "status": "running",
        "endpoints": {
            "dashboard": "/dashboard",
            "api": api_status,
        }
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)