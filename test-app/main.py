"""
Test Application: Order Processing API

A minimal FastAPI service with 3 endpoints that emits structured logs,
OpenTelemetry traces, and Prometheus metrics for the Watcher Agent to monitor.

Endpoints:
- POST /orders - Create order (triggers inventory + payment)
- GET /inventory/{item_id} - Check inventory
- POST /payments - Process payment
"""

import os
import time
import uuid
import random
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
import structlog
from prometheus_client import Counter, Histogram, Gauge, generate_latest, CONTENT_TYPE_LATEST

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
        structlog.stdlib.filter_by_level,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.stdlib.PositionalArgumentsFormatter(),
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
        structlog.processors.UnicodeDecoder(),
        structlog.processors.JSONRenderer(),
    ],
    context_class=dict,
    logger_factory=structlog.stdlib.LoggerFactory(),
    wrapper_class=structlog.stdlib.BoundLogger,
    cache_logger_on_first_use=True,
)

logger = structlog.get_logger()

# Prometheus metrics
REQUEST_COUNT = Counter(
    "http_requests_total",
    "Total HTTP requests",
    ["method", "endpoint", "status"]
)
REQUEST_LATENCY = Histogram(
    "http_request_duration_seconds",
    "HTTP request latency in seconds",
    ["method", "endpoint"]
)
ACTIVE_REQUESTS = Gauge(
    "http_requests_active",
    "Active HTTP requests",
    ["method", "endpoint"]
)
ORDER_COUNT = Counter(
    "orders_created_total",
    "Total orders created",
    ["status"]
)
INVENTORY_CHECKS = Counter(
    "inventory_checks_total",
    "Total inventory checks",
    ["result"]
)
PAYMENT_COUNT = Counter(
    "payments_processed_total",
    "Total payments processed",
    ["status"]
)
# Cost estimation metric (simulated cloud cost per request)
REQUEST_COST = Histogram(
    "request_estimated_cost_usd",
    "Estimated cloud cost per request in USD",
    ["endpoint"]
)

# OpenTelemetry setup
OTEL_ENDPOINT = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://localhost:4318/v1/traces")
SERVICE_NAME_VALUE = os.getenv("OTEL_SERVICE_NAME", "order-api")

trace.set_tracer_provider(
    TracerProvider(
        resource=Resource.create({SERVICE_NAME: SERVICE_NAME_VALUE})
    )
)
tracer = trace.get_tracer(__name__)

otlp_exporter = OTLPSpanExporter(endpoint=OTEL_ENDPOINT)
trace.get_tracer_provider().add_span_processor(BatchSpanProcessor(otlp_exporter))

# Simulated database (in-memory for demo)
INVENTORY_DB = {
    "item_001": {"name": "Widget A", "stock": 100, "price": 29.99},
    "item_002": {"name": "Widget B", "stock": 50, "price": 49.99},
    "item_003": {"name": "Widget C", "stock": 200, "price": 9.99},
    "item_004": {"name": "Gadget X", "stock": 10, "price": 199.99},
    "item_005": {"name": "Gadget Y", "stock": 5, "price": 499.99},
}

# Fault injection flags (set via environment or API for demo)
FAULT_N_PLUS_ONE = os.getenv("FAULT_N_PLUS_ONE", "false").lower() == "true"
FAULT_RETRY_STORM = os.getenv("FAULT_RETRY_STORM", "false").lower() == "true"
FAULT_MEMORY_LEAK = os.getenv("FAULT_MEMORY_LEAK", "false").lower() == "true"
FAULT_THIRD_PARTY_TIMEOUT = os.getenv("FAULT_THIRD_PARTY_TIMEOUT", "false").lower() == "true"

# Memory leak simulation storage
MEMORY_LEAK_STORAGE = []


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan handler."""
    logger.info("test_app_starting", service=SERVICE_NAME_VALUE)
    FastAPIInstrumentor.instrument_app(app, tracer_provider=trace.get_tracer_provider())
    yield
    logger.info("test_app_shutting_down", service=SERVICE_NAME_VALUE)


app = FastAPI(
    title="Order Processing API",
    description="Test application for Incident Triage Agent demo",
    version="0.1.0",
    lifespan=lifespan,
)


# Request/Response Models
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


# Middleware for metrics
@app.middleware("http")
async def metrics_middleware(request: Request, call_next):
    method = request.method
    endpoint = request.url.path
    ACTIVE_REQUESTS.labels(method=method, endpoint=endpoint).inc()
    start_time = time.time()

    try:
        response = await call_next(request)
        status = response.status_code
        return response
    except Exception as e:
        status = 500
        raise
    finally:
        duration = time.time() - start_time
        ACTIVE_REQUESTS.labels(method=method, endpoint=endpoint).dec()
        REQUEST_COUNT.labels(method=method, endpoint=endpoint, status=status).inc()
        REQUEST_LATENCY.labels(method=method, endpoint=endpoint).observe(duration)

        # Estimate cost (simplified: $0.0001 per request + $0.00001 per ms)
        cost = 0.0001 + (duration * 0.00001)
        REQUEST_COST.labels(endpoint=endpoint).observe(cost)


# Health check
@app.get("/health")
async def health():
    return {"status": "healthy", "service": SERVICE_NAME_VALUE}


# Metrics endpoint for Prometheus
@app.get("/metrics")
async def metrics():
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


# Fault injection control endpoints (for demo)
@app.post("/faults/n-plus-one")
async def enable_n_plus_one(enabled: bool = True):
    global FAULT_N_PLUS_ONE
    FAULT_N_PLUS_ONE = enabled
    logger.info("fault_toggled", fault="n_plus_one", enabled=enabled)
    return {"fault": "n_plus_one", "enabled": enabled}


@app.post("/faults/retry-storm")
async def enable_retry_storm(enabled: bool = True):
    global FAULT_RETRY_STORM
    FAULT_RETRY_STORM = enabled
    logger.info("fault_toggled", fault="retry_storm", enabled=enabled)
    return {"fault": "retry_storm", "enabled": enabled}


@app.post("/faults/memory-leak")
async def enable_memory_leak(enabled: bool = True):
    global FAULT_MEMORY_LEAK
    FAULT_MEMORY_LEAK = enabled
    logger.info("fault_toggled", fault="memory_leak", enabled=enabled)
    return {"fault": "memory_leak", "enabled": enabled}


@app.post("/faults/third-party-timeout")
async def enable_third_party_timeout(enabled: bool = True):
    global FAULT_THIRD_PARTY_TIMEOUT
    FAULT_THIRD_PARTY_TIMEOUT = enabled
    logger.info("fault_toggled", fault="third_party_timeout", enabled=enabled)
    return {"fault": "third_party_timeout", "enabled": enabled}


# Simulated external service calls
async def call_inventory_service(item_id: str, quantity: int) -> dict:
    """Simulate calling inventory service with optional faults."""
    with tracer.start_as_current_span("call_inventory_service") as span:
        span.set_attribute("item_id", item_id)
        span.set_attribute("quantity", quantity)

        # Simulate N+1 query fault: query DB once per item instead of batch
        if FAULT_N_PLUS_ONE:
            logger.warning("fault_triggered", fault="n_plus_one", item_id=item_id)
            # Intentionally inefficient: loop with delay
            for _ in range(quantity):
                await simulate_db_query(item_id)
                time.sleep(0.01)  # Simulate DB round-trip
        else:
            # Normal: single batch query
            await simulate_db_query(item_id)

        item = INVENTORY_DB.get(item_id)
        if not item:
            raise HTTPException(status_code=404, detail=f"Item {item_id} not found")

        if item["stock"] < quantity:
            INVENTORY_CHECKS.labels(result="insufficient_stock").inc()
            raise HTTPException(status_code=400, detail=f"Insufficient stock for {item_id}")

        INVENTORY_CHECKS.labels(result="success").inc()
        return {"item_id": item_id, "available": True, "price": item["price"]}


async def call_payment_service(amount: float, payment_method: str) -> dict:
    """Simulate calling payment service with optional faults."""
    with tracer.start_as_current_span("call_payment_service") as span:
        span.set_attribute("amount", amount)
        span.set_attribute("payment_method", payment_method)

        # Simulate retry storm: exponential backoff with too many retries
        max_retries = 10 if FAULT_RETRY_STORM else 3
        base_delay = 0.1

        for attempt in range(max_retries):
            try:
                await simulate_external_api_call("payment-gateway", amount)

                # Simulate third-party timeout fault
                if FAULT_THIRD_PARTY_TIMEOUT and attempt == 0:
                    logger.warning("fault_triggered", fault="third_party_timeout")
                    raise TimeoutError("Payment gateway timeout")

                PAYMENT_COUNT.labels(status="success").inc()
                return {"status": "success", "transaction_id": f"txn_{uuid.uuid4().hex[:12]}"}

            except TimeoutError as e:
                if attempt == max_retries - 1:
                    PAYMENT_COUNT.labels(status="failed").inc()
                    logger.error("payment_failed", error=str(e), attempts=attempt + 1)
                    raise HTTPException(status_code=504, detail="Payment gateway timeout after retries")

                delay = base_delay * (2 ** attempt) + random.uniform(0, 0.1)
                logger.warning("payment_retry", attempt=attempt + 1, delay=delay)
                time.sleep(delay)

        PAYMENT_COUNT.labels(status="failed").inc()
        raise HTTPException(status_code=500, detail="Payment processing failed")


async def simulate_db_query(item_id: str):
    """Simulate a database query with tracing."""
    with tracer.start_as_current_span("db_query") as span:
        span.set_attribute("table", "inventory")
        span.set_attribute("item_id", item_id)
        time.sleep(0.005)  # Simulate DB latency


async def simulate_external_api_call(service: str, amount: float):
    """Simulate an external API call with tracing."""
    with tracer.start_as_current_span("external_api_call") as span:
        span.set_attribute("service", service)
        span.set_attribute("amount", amount)
        time.sleep(0.05)  # Simulate network latency

        # Simulate occasional failures
        if random.random() < 0.05:
            raise TimeoutError(f"{service} timeout")


# API Endpoints
@app.post("/orders", response_model=OrderResponse, status_code=201)
async def create_order(order: OrderCreate):
    """Create a new order - triggers inventory check and payment."""
    order_id = f"ord_{uuid.uuid4().hex[:12]}"
    logger.info("order_created", order_id=order_id, customer_id=order.customer_id, item_count=len(order.items))

    total = 0.0
    order_items = []

    with tracer.start_as_current_span("create_order") as span:
        span.set_attribute("order_id", order_id)
        span.set_attribute("customer_id", order.customer_id)
        span.set_attribute("item_count", len(order.items))

        # Check inventory for each item
        for item in order.items:
            inv_result = await call_inventory_service(item.item_id, item.quantity)
            item_total = inv_result["price"] * item.quantity
            total += item_total
            order_items.append({
                "item_id": item.item_id,
                "quantity": item.quantity,
                "unit_price": inv_result["price"],
                "total": item_total
            })

        # Process payment
        payment = await call_payment_service(total, "card")

        ORDER_COUNT.labels(status="completed").inc()

        # Simulate memory leak: accumulate data in global list
        if FAULT_MEMORY_LEAK:
            MEMORY_LEAK_STORAGE.append({
                "order_id": order_id,
                "timestamp": time.time(),
                "data": "x" * 10000  # 10KB per order
            })
            logger.warning("fault_triggered", fault="memory_leak", storage_size_mb=len(MEMORY_LEAK_STORAGE) * 10 / 1024)

    return OrderResponse(
        order_id=order_id,
        status="completed",
        total=total,
        items=order_items
    )


@app.get("/inventory/{item_id}", response_model=InventoryResponse)
async def get_inventory(item_id: str):
    """Check inventory for a specific item."""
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
            available=item["stock"] > 0
        )


@app.post("/payments", response_model=PaymentResponse)
async def process_payment(payment: PaymentCreate):
    """Process a payment directly."""
    logger.info("payment_initiated", order_id=payment.order_id, amount=payment.amount)

    with tracer.start_as_current_span("process_payment") as span:
        span.set_attribute("order_id", payment.order_id)
        span.set_attribute("amount", payment.amount)

        result = await call_payment_service(payment.amount, payment.payment_method)

        return PaymentResponse(
            payment_id=result["transaction_id"],
            status=result["status"],
            amount=payment.amount
        )


# Debug endpoint to check memory leak
@app.get("/debug/memory")
async def debug_memory():
    return {
        "memory_leak_enabled": FAULT_MEMORY_LEAK,
        "stored_items": len(MEMORY_LEAK_STORAGE),
        "estimated_mb": len(MEMORY_LEAK_STORAGE) * 10 / 1024
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8001)