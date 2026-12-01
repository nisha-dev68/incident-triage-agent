"""Root entrypoint for Infriqa Managed deployment.

Infriqa's Managed flow expects a `main:app` target in the repository root.
This module mounts the Operations Dashboard and the Test App as
sub-applications so the whole system launches from a single process.

Routes:
    /            -> service info + component status
    /health      -> liveness probe
    /dashboard   -> Operations Dashboard (Operate pillar evidence)
    /api         -> Test App (order API with fault injection)
"""

import importlib.util
from pathlib import Path

from fastapi import FastAPI

ROOT = Path(__file__).resolve().parent

app = FastAPI(title="Incident Triage Agent", version="0.1.0")

_dashboard_ok = False
_test_app_ok = False


def _mount_dashboard() -> bool:
    """Mount the Operations Dashboard at /dashboard."""
    global _dashboard_ok
    try:
        from dashboard.main import app as dashboard_app

        app.mount("/dashboard", dashboard_app)
        _dashboard_ok = True
        print("[main] dashboard mounted at /dashboard")
        return True
    except Exception as exc:  # pragma: no cover - deployment resilience
        print(f"[main] dashboard mount failed: {exc}")
        return False


def _mount_test_app() -> bool:
    """Mount the test app at /api (directory name contains a hyphen, so load by path)."""
    global _test_app_ok
    try:
        path = ROOT / "test-app" / "main.py"
        spec = importlib.util.spec_from_file_location("test_app_main", path)
        if spec is None or spec.loader is None:
            print("[main] test-app spec could not be built")
            return False
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        app.mount("/api", module.app)
        _test_app_ok = True
        print("[main] test app mounted at /api")
        return True
    except Exception as exc:  # pragma: no cover - deployment resilience
        print(f"[main] test-app mount failed: {exc}")
        return False


_mount_dashboard()
_mount_test_app()


@app.get("/")
async def root():
    return {
        "service": "incident-triage-agent",
        "status": "running",
        "components": {
            "dashboard": "/dashboard" if _dashboard_ok else "unavailable",
            "api": "/api" if _test_app_ok else "unavailable",
        },
        "health": "/health",
    }


@app.get("/health")
async def health():
    return {
        "status": "healthy",
        "dashboard": _dashboard_ok,
        "test_app": _test_app_ok,
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
