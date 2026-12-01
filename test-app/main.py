"""
Test Application: Order Processing API

A minimal FastAPI service with 3 endpoints that emits structured logs,
OpenTelemetry traces, and Prometheus metrics for the Watcher Agent to monitor.

Endpoints:
- POST /orders              Create order (checks inventory, processes payment)
- GET  /inventory/{item_id} Check inventory for one item
- POST /payments            Process a payment directly

Fault toggles (for the Operate demo):
- POST /faults/n-plus-one
- POST /faults/retry-storm
- POST /faults/memory-leak
- POST /faults/third-party-timeout
"""

import os
import random
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request, Response
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.sdk.resources import SERVICE_NAME, Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)
from pydantic import BaseModel, Field
import structlog

# ---------------------------------------------------------------------------
# Structured logging (JSON lines -> consumable by the Watcher Agent)
# ---------------------------------------------------------------------------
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

# ---------------------------------------------------------------------------
# Prometheus metrics
# ---------------------------------------------------------------------------
REQUEST_COUNT = Counter(
    "http_requests_total", "Total HTTP requests", ["method", "endpoint", "status"]
)
REQUEST_LATENCY = Histogram(
    "http_request_duration_seconds", "HTTP request latency (s)", ["method", "endpoint"]
)
ACTIVE_REQUESTS = Gauge(
    "http_requests_active", "Active HTTP requests", ["method", "endpoint"]
)
ORDER_COUNT = Counter("orders_created_total", "Orders created", ["status"])
INVENTORY_CHECKS = Counter("inventory_checks_total", "Inventory checks", ["result"])
PAYMENT_COUNT = Counter("payments_processed_total", "Payments processed", ["status"])
REQUEST_COST = Histogram(
    "request_estimated_cost_usd", "Estimated cloud cost per request (USD)", ["endpoint"]
)

# ---------------------------------------------------------------------------
# OpenTelemetry
# ---------------------------------------------------------------------------
OTEL_ENDPOINT = os.getenv(
    "OTEL_EXPORTER_OTLP_ENDPOINT", "http://localhost:4318/v1/traces"
)
SERVICE_NAME_VALUE = os.getenv("OTEL_SERVICE_NAME", "order-api")

trace.set_tracer_provider(
    TracerProvider(resource=Resource.create({SERVICE_NAME: SERVICE_NAME_VALUE}))
)
tracer = trace.get_tracer(__name__)
trace.get_tracer_provider().add_span_processor(
    BatchSpanProcessor(OTLPSpanExporter(endpoint=OTEL_ENDPOINT))
)

# ---------------------------------------------------------------------------
# Simulated state
# ---------------------------------------------------------------------------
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
    "third_party_timeout": os.getenv("FAULT_THIRD_PARTY_TIMEOUT", "false").lower()
    == "true",
}

MEMORY_LEAK_STORAGE: list[dict] = []


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("test_app_starting", service=SERVICE_NAME_VALUE)
    FastAPIInstrumentor.instrument_app(
        app, tracer_provider=trace.get_tracer_provider()
    )
    yield
    logger.info("test_app_shutting_down", service=SERVICE_NAME_VALUE)


app = FastAPI(
    title="Order Processing API",
    description="Test application for the Incident Triage Agent demo",
    version="0.1.0",
    lifespan=lifespan,
)


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------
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


# ---------------------------------------------------------------------------
# Middleware
# ---------------------------------------------------------------------------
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
        REQUEST_COST.labels(endpoint=endpoint).observe(
            0.0001 + duration * 0.00001
        )


# ---------------------------------------------------------------------------
# Simulated dependencies
# ---------------------------------------------------------------------------
async def simulate_db_query(item_id: str) -> None:
    with tracer.start_as_current_span("db_query") as span:
        span.set_attribute("table", "inventory")
        span.set_attribute("item_id", item_id)
        time.sleep(0.005)


async def simulate_external_api_call(service: str, amount: float) -> None:
    with tracer.start_as_current_span("external_api_call") as span:
        span.set_attribute("service", service)
        span.set_attribute("amount", amount)
        time.sleep(0.05)
        if random.random() < 0.05:
            raise TimeoutError(f"{service} timeout")


async def call_inventory_service(item_id: str, quantity: int) -> dict:
    with tracer.start_as_current_span("call_inventory_service") as span:
        span.set_attribute("item_id", item_id)
        span.set_attribute("quantity", quantity)

        if FAULTS["n_plus_one"]:
            # Intentionally inefficient: one DB round-trip per unit ordered
            logger.warning("fault_triggered", fault="n_plus_one", item_id=item_id)
            for _ in range(quantity):
                await simulate_db_query(item_id)
        else:
            await simulate_db_query(item_id)

        item = INVENTORY_DB.get(item_id)
        if not item:
            INVENTORY_CHECKS.labels(result="not_found").inc()
            raise HTTPException(status_code=404, detail=f"Item {item_id} not found")
        if item["stock"] < quantity:
            INVENTORY_CHECKS.labels(result="insufficient_stock").inc()
            raise HTTPException(
                status_code=400, detail=f"Insufficient stock for {item_id}"
            )

        INVENTORY_CHECKS.labels(result="success").inc()
        return {"item_id": item_id, "available": True, "price": item["price"]}


async def call_payment_service(amount: float, payment_method: str) -> dict:
    with tracer.start_as_current_span("call_payment_service") as span:
        span.set_attribute("amount", amount)
        span.set_attribute("payment_method", payment_method)

        max_retries = 10 if FAULTS["retry_storm"] else 3
        base_delay = 0.1

        for attempt in range(max_retries):
            try:
                await simulate_external_api_call("payment-gateway", amount)

                if FAULTS["third_party_timeout"] and attempt == 0:
                    logger.warning("fault_triggered", fault="third_party_timeout")
                    raise TimeoutError("Payment gateway timeout")

                PAYMENT_COUNT.labels(status="success").inc()
                return {
                    "status": "success",
                    "transaction_id": f"txn_{uuid.uuid4().hex[:12]}",
                }
            except TimeoutError as exc:
                if attempt == max_retries - 1:
                    PAYMENT_COUNT.labels(status="failed").inc()
                    logger.error(
                        "payment_failed", error=str(exc), attempts=attempt + 1
                    )
                    raise HTTPException(
                        status_code=504,
                        detail="Payment gateway timeout after retries",
                    )
                delay = base_delay * (2**attempt) + random.uniform(0, 0.1)
                logger.warning(
                    "payment_retry", attempt=attempt + 1, delay=round(delay, 3)
                )
                time.sleep(delay)

        PAYMENT_COUNT.labels(status="failed").inc()
        raise HTTPException(status_code=500, detail="Payment processing failed")


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------
@app.get("/health")
async def health():
    return {"status": "healthy", "service": SERVICE_NAME_VALUE}


@app.get("/metrics")
async def metrics():
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.post("/orders", response_model=OrderResponse, status_code=201)
async def create_order(order: OrderCreate):
    order_id = f"ord_{uuid.uuid4().hex[:12]}"
    logger.info(
        "order_created",
        order_id=order_id,
        customer_id=order.customer_id,
        item_count=len(order.items),
    )

    total = 0.0
    order_items: list[dict] = []

    with tracer.start_as_current_span("create_order") as span:
        span.set_attribute("order_id", order_id)
        span.set_attribute("customer_id", order.customer_id)
        span.set_attribute("item_count", len(order.items))

        for item in order.items:
            inv = await call_inventory_service(item.item_id, item.quantity)
            item_total = inv["price"] * item.quantity
            total += item_total
            order_items.append(
                {
                    "item_id": item.item_id,
                    "quantity": item.quantity,
                    "unit_price": inv["price"],
                    "total": item_total,
                }
            )

        await call_payment_service(total, "card")
        ORDER_COUNT.labels(status="completed").inc()

        if FAULTS["memory_leak"]:
            MEMORY_LEAK_STORAGE.append(
                {"order_id": order_id, "ts": time.time(), "blob": "x" * 10_000}
            )
            logger.warning(
                "fault_triggered",
                fault="memory_leak",
                stored_items=len(MEMORY_LEAK_STORAGE),
                estimated_mb=round(len(MEMORY_LEAK_STORAGE) * 10 / 1024, 2),
            )

    return OrderResponse(
        order_id=order_id, status="completed", total=total, items=order_items
    )


@app.get("/inventory/{item_id}", response_model=InventoryResponse)
async def get_inventory(item_id: str):
    logger.info("inventory_checked", item_id=item_id)

    with tracer.start_as_current_span("get_inventory") as span:
        span.set_attribute("item_id", item_id)

        item = INVENTORY_DB.get(item_id)
        if not item:
            INVENTORY_CHECKS.labels(result="not_found").inc()
            raise HTTPException(status_code=404, detail=f"Item {item_id} not found")

        INVENTORY_CHECKS.labels(result="success").inc()
        return InventoryResponse(
            item_id=item_id,
            name=item["name"],
            stock=item["stock"],
            price=item["price"],
            available=item["stock"] > 0,
        )


@app.post("/payments", response_model=PaymentResponse)
async def process_payment(payment: PaymentCreate):
    logger.info(
        "payment_initiated",
        order_id=payment.order_id,
        amount=payment.amount,
    )

    with tracer.start_as_current_span("process_payment") as span:
        span.set_attribute("order_id", payment.order_id)
        span.set_attribute("amount", payment.amount)

        result = await call_payment_service(payment.amount, payment.payment_method)
        return PaymentResponse(
            payment_id=result["transaction_id"],
            status=result["status"],
            amount=payment.amount,
        )


# ---------------------------------------------------------------------------
# Fault toggles + debug
# ---------------------------------------------------------------------------
@app.post("/faults/{name}")
async def toggle_fault(name: str, enabled: bool = True):
    key = name.replace("-", "_")
    if key not in FAULTS:
        raise HTTPException(
            status_code=404,
            detail=f"Unknown fault '{name}'. Valid: {list(FAULTS)}",
        )
    FAULTS[key] = enabled
    logger.info("fault_toggled", fault=key, enabled=enabled)
    return {"fault": key, "enabled": enabled}


@app.get("/faults")
async def list_faults():
    return FAULTS


@app.get("/debug/memory")
async def debug_memory():
    return {
        "memory_leak_enabled": FAULTS["memory_leak"],
        "stored_items": len(MEMORY_LEAK_STORAGE),
        "estimated_mb": round(len(MEMORY_LEAK_STORAGE) * 10 / 1024, 2),
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8001)
