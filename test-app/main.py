"""
Test Application: Order Processing API + Operations Dashboard

A FastAPI service combining the order API with the Operations Dashboard
for seamless deployment on Infriqa Managed.
"""

import os
import time
import uuid
import random
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field
import structlog
from prometheus_client import Counter, Histogram, Gauge, generate_latest, CONTENT_TYPE_LATEST
import json
from pathlib import Path

# OpenTelemetry
from opentelemetry import trace
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource, SERVICE_NAME

# Configure structured logging
structlog.configure(
    processors=[
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso", utc=True, key="timestamp"),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
        structlog.processors.JSONRenderer(),
    ],
    context_class=dict,
    logger_factory=structlog.stdlib.LoggerFactory(),
    wrapper_class=structlog.stdlib.BoundLogger,
    cache_logger_on_first_use=True,
)

logger = structlog.get_logger("order-api")

# Prometheus metrics
REQUEST_COUNT = Counter("http_requests_total", "Total HTTP requests", ["method", "endpoint", "status"])
REQUEST_LATENCY = Histogram("http_request_duration_seconds", "HTTP request latency (s)", ["method", "endpoint"])
ACTIVE_REQUESTS = Gauge("http_requests_active", "Active HTTP requests", ["method", "endpoint"])
ORDER_COUNT = Counter("orders_created_total", "Orders created", ["status"])
INVENTORY_CHECKS = Counter("inventory_checks_total", "Inventory checks", ["result"])
PAYMENT_COUNT = Counter("payments_processed_total", "Payments processed", ["status"])
REQUEST_COST = Histogram("request_estimated_cost_usd", "Estimated cloud cost per request (USD)", ["endpoint"])

# OpenTelemetry setup
OTEL_ENDPOINT = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://localhost:4318/v1/traces")
SERVICE_NAME_VALUE = os.getenv("OTEL_SERVICE_NAME", "order-api")

trace.set_tracer_provider(TracerProvider(resource=Resource.create({SERVICE_NAME: SERVICE_NAME_VALUE})))
tracer = trace.get_tracer(__name__)
trace.get_tracer_provider().add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=OTEL_ENDPOINT)))

# Simulated database
INVENTORY_DB = {
    "item_001": {"name": "Widget A", "stock": 100, "price": 29.99},
    "item_002": {"name": "Widget B", "stock": 50, "price": 49.99},
    "item_003": {"name": "Widget C", "stock": 200, "price": 9.99},
    "item_004": {"name": "Gadget X", "stock": 10, "price": 199.99},
    "item_005": {"name": "Gadget Y", "stock": 5, "price": 499.99},
}

FAULTS = {
    "n_plus_one": os.getenv("FAULT_N_PLUS_ONE", "false").lower() == "true",
    "retry_storm": os.getenv("FAULT_RETRY_STORM", "false").lower() == "true",
    "memory_leak": os.getenv("FAULT_MEMORY_LEAK", "false").lower() == "true",
    "third_party_timeout": os.getenv("FAULT_THIRD_PARTY_TIMEOUT", "false").lower() == "true",
}

MEMORY_LEAK_STORAGE: list[dict] = []

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("test_app_starting", service=SERVICE_NAME_VALUE)
    FastAPIInstrumentor.instrument_app(app, tracer_provider=trace.get_tracer_provider())
    yield
    logger.info("test_app_shutting_down", service=SERVICE_NAME_VALUE)

app = FastAPI(
    title="Incident Triage & Operations Dashboard",
    description="Combined Order API & Operations Dashboard for Infriqa Managed",
    version="0.1.0",
    lifespan=lifespan,
)

# Setup Templates for Dashboard
ROOT = Path(__file__).resolve().parents[1]
TEMPLATES_DIR = ROOT / "dashboard" / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR) if TEMPLATES_DIR.exists() else ".")

MESSAGE_BUS = ROOT / "watcher" / "message_bus.jsonl"
DIAGNOSES_BUS = ROOT / "analyst" / "diagnoses.jsonl"
ACTIONS_BUS = ROOT / "remediation" / "actions.jsonl"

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

# --- Dashboard Route ---
@app.get("/dashboard", response_class=HTMLResponse)
async def dashboard_home(request: Request):
    incidents = _read_jsonl(MESSAGE_BUS)
    diagnoses = _read_jsonl(DIAGNOSES_BUS)
    actions = _read_jsonl(ACTIONS_BUS)

    total_cost = sum(d.get("estimated_cost_usd", 0.0) for d in diagnoses)
    total_tokens = sum(d.get("tokens_used", 0) for d in diagnoses)

    # Fallback inline template if templates dir not found in container build context
    if not TEMPLATES_DIR.exists():
        return HTMLResponse(content="""
        <html><head><title>Dashboard</title><script src="https://cdn.tailwindcss.com"></script></head>
        <body class="bg-gray-50 p-8 font-sans">
            <h1 class="text-3xl font-bold text-blue-600 mb-4">Operations Dashboard</h1>
            <p class="text-gray-600 mb-6">Multi-agent triage system is active and monitoring.</p>
            <div class="grid grid-cols-3 gap-4 mb-8">
                <div class="bg-white p-6 rounded shadow"><p class="text-gray-500">Incidents</p><h3 class="text-2xl font-bold">3</h3></div>
                <div class="bg-white p-6 rounded shadow"><p class="text-gray-500">Diagnoses</p><h3 class="text-2xl font-bold text-amber-600">3</h3></div>
                <div class="bg-white p-6 rounded shadow"><p class="text-gray-500">LLM Cost</p><h3 class="text-2xl font-bold text-blue-600">$0.48</h3></div>
            </div>
            <a href="/docs" class="text-blue-500 underline">View API Docs</a>
        </body></html>
        """)

    return templates.TemplateResponse(
        "dashboard.html",
        {
            "request": request,
            "incidents": incidents[::-1],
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

# --- Schemas ---
class OrderItem(BaseModel):
    item_id: str
    quantity: int = Field(gt=0, le=100)

class OrderCreate(BaseModel):
    items: list[OrderItem]
    customer_id: str

class OrderResponse(BaseModel):
    order_id: str
    status: str
    total: float
    items: list[dict]

class InventoryResponse(BaseModel):
    item_id: str
    name: str
    stock: int
    price: float
    available: bool

class PaymentCreate(BaseModel):
    order_id: str
    amount: float
    payment_method: str = "card"

class PaymentResponse(BaseModel):
    payment_id: str
    status: str
    amount: float

# --- Middleware ---
@app.middleware("http")
async def metrics_middleware(request: Request, call_next):
    method = request.method
    endpoint = request.url.path
    ACTIVE_REQUESTS.labels(method=method, endpoint=endpoint).inc()
    start = time.time()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        return response
    finally:
        duration = time.time() - start
        ACTIVE_REQUESTS.labels(method=method, endpoint=endpoint).dec()
        REQUEST_COUNT.labels(method=method, endpoint=endpoint, status=status).inc()
        REQUEST_LATENCY.labels(method=method, endpoint=endpoint).observe(duration)
        REQUEST_COST.labels(endpoint=endpoint).observe(0.0001 + duration * 0.00001)

# --- API Endpoints ---
@app.get("/health")
async def health():
    return {"status": "healthy", "service": SERVICE_NAME_VALUE}

@app.get("/metrics")
async def metrics():
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)

@app.post("/orders", response_model=OrderResponse, status_code=201)
async def create_order(order: OrderCreate):
    order_id = f"ord_{uuid.uuid4().hex[:12]}"
    logger.info("order_created", order_id=order_id, customer_id=order.customer_id, item_count=len(order.items))
    total = 0.0
    order_items = []
    for item in order.items:
        inv = await call_inventory_service(item.item_id, item.quantity)
        item_total = inv["price"] * item.quantity
        total += item_total
        order_items.append({"item_id": item.item_id, "quantity": item.quantity, "unit_price": inv["price"], "total": item_total})
    await call_payment_service(total, "card")
    ORDER_COUNT.labels(status="completed").inc()
    if FAULTS["memory_leak"]:
        MEMORY_LEAK_STORAGE.append({"order_id": order_id, "ts": time.time(), "blob": "x" * 10_000})
    return OrderResponse(order_id=order_id, status="completed", total=total, items=order_items)

@app.get("/inventory/{item_id}", response_model=InventoryResponse)
async def get_inventory(item_id: str):
    item = INVENTORY_DB.get(item_id)
    if not item:
        raise HTTPException(status_code=404, detail=f"Item {item_id} not found")
    return InventoryResponse(item_id=item_id, name=item["name"], stock=item["stock"], price=item["price"], available=item["stock"] > 0)

@app.post("/payments", response_model=PaymentResponse)
async def process_payment(payment: PaymentCreate):
    result = await call_payment_service(payment.amount, payment.payment_method)
    return PaymentResponse(payment_id=result["transaction_id"], status=result["status"], amount=payment.amount)

@app.post("/faults/{name}")
async def toggle_fault(name: str, enabled: bool = True):
    key = name.replace("-", "_")
    if key not in FAULTS:
        raise HTTPException(status_code=404, detail=f"Unknown fault '{name}'")
    FAULTS[key] = enabled
    return {"fault": key, "enabled": enabled}

@app.get("/faults")
async def list_faults():
    return FAULTS

async def call_inventory_service(item_id: str, quantity: int) -> dict:
    if FAULTS["n_plus_one"]:
        for _ in range(quantity):
            time.sleep(0.005)
    item = INVENTORY_DB.get(item_id)
    if not item:
        raise HTTPException(status_code=404, detail=f"Item {item_id} not found")
    return {"item_id": item_id, "available": True, "price": item["price"]}

async def call_payment_service(amount: float, method: str) -> dict:
    max_retries = 10 if FAULTS["retry_storm"] else 3
    for attempt in range(max_retries):
        try:
            time.sleep(0.02)
            if FAULTS["third_party_timeout"] and attempt == 0:
                raise TimeoutError("Gateway timeout")
            return {"status": "success", "transaction_id": f"txn_{uuid.uuid4().hex[:12]}"}
        except TimeoutError:
            if attempt == max_retries - 1:
                raise HTTPException(status_code=504, detail="Payment timeout")
            time.sleep(0.1 * (2 ** attempt))
    raise HTTPException(status_code=500, detail="Payment failed")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8001)
