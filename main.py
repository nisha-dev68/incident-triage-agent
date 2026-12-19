"""Root entrypoint for Infriqa Managed.

Combines Order API and Operations Dashboard into a single robust app.
"""
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import HTMLResponse
from dashboard.main import app as dashboard_app
import uuid
import time
import random

app = FastAPI(title="Incident Triage Agent", version="0.1.0")

# Mount dashboard
app.mount("/dashboard", dashboard_app)

# --- Inlined API endpoints so /api is guaranteed available ---
api_sub = FastAPI(title="Order API")

INVENTORY_DB = {
    "item_001": {"name": "Widget A", "stock": 100, "price": 29.99},
    "item_002": {"name": "Widget B", "stock": 50, "price": 49.99},
    "item_003": {"name": "Widget C", "stock": 200, "price": 9.99},
    "item_004": {"name": "Gadget X", "stock": 10, "price": 199.99},
}

@api_sub.get("/health")
async def api_health():
    return {"status": "healthy", "service": "order-api"}

@api_sub.get("/inventory/{item_id}")
async def get_inventory(item_id: str):
    item = INVENTORY_DB.get(item_id)
    if not item:
        raise HTTPException(status_code=404, detail=f"Item {item_id} not found")
    return {"item_id": item_id, **item, "available": item["stock"] > 0}

@api_sub.post("/orders", status_code=201)
async def create_order(order: dict):
    order_id = f"ord_{uuid.uuid4().hex[:12]}"
    total = sum(INVENTORY_DB.get(i["item_id"], {"price": 10.0})["price"] * i.get("quantity", 1) for i in order.get("items", []))
    return {"order_id": order_id, "status": "completed", "total": total, "items": order.get("items", [])}

app.mount("/api", api_sub)

@app.get("/")
async def root():
    return {
        "service": "incident-triage-agent",
        "status": "running",
        "endpoints": {
            "dashboard": "/dashboard",
            "api": "/api",
            "health": "/api/health"
        }
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
