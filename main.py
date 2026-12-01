"""Root entrypoint for Infriqa Managed deployment.

Mounts the dashboard and test-app as sub-applications so Infriqa can launch
the whole stack from a single `main:app` target in the repository root.
"""

import importlib.util

from fastapi import FastAPI

app = FastAPI(title="Incident Triage Agent", version="0.1.0")

# Mount the dashboard and test-app as sub-applications
from dashboard.main import app as dashboard_app  # noqa: E402
app.mount("/dashboard", dashboard_app)

spec = importlib.util.spec_from_file_location(
    "test_app_main",
    "test-app/main.py"
)
test_app_module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(test_app_module)  # type: ignore[attr-defined]

app.mount("/api", test_app_module.app)  # type: ignore[attr-defined]

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)