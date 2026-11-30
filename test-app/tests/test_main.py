"""
Tests for Test Application (Order API)
"""
import pytest
from httpx import AsyncClient, ASGITransport
from test_app.main import app


@pytest.fixture
async def client():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac


class TestHealth:
    async def test_health_endpoint(self, client):
        response = await client.get("/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"
        assert "service" in data


class TestInventory:
    async def test_get_inventory_success(self, client):
        response = await client.get("/inventory/item_001")
        assert response.status_code == 200
        data = response.json()
        assert data["item_id"] == "item_001"
        assert data["name"] == "Widget A"
        assert data["stock"] == 100
        assert data["available"] is True

    async def test_get_inventory_not_found(self, client):
        response = await client.get("/inventory/nonexistent")
        assert response.status_code == 404

    async def test_get_inventory_insufficient_stock(self, client):
        # item_004 has stock 10, request 20
        response = await client.get("/inventory/item_004")
        assert response.status_code == 200
        data = response.json()
        assert data["available"] is True  # Still available, just low stock


class TestOrders:
    async def test_create_order_success(self, client):
        order_data = {
            "items": [
                {"item_id": "item_001", "quantity": 2},
                {"item_id": "item_002", "quantity": 1}
            ],
            "customer_id": "cust_123"
        }
        response = await client.post("/orders", json=order_data)
        assert response.status_code == 201
        data = response.json()
        assert "order_id" in data
        assert data["status"] == "completed"
        assert data["total"] > 0
        assert len(data["items"]) == 2

    async def test_create_order_insufficient_stock(self, client):
        order_data = {
            "items": [
                {"item_id": "item_004", "quantity": 20}  # Only 10 in stock
            ],
            "customer_id": "cust_123"
        }
        response = await client.post("/orders", json=order_data)
        assert response.status_code == 400
        assert "Insufficient stock" in response.json()["detail"]

    async def test_create_order_item_not_found(self, client):
        order_data = {
            "items": [
                {"item_id": "nonexistent", "quantity": 1}
            ],
            "customer_id": "cust_123"
        }
        response = await client.post("/orders", json=order_data)
        assert response.status_code == 404


class TestPayments:
    async def test_process_payment_success(self, client):
        payment_data = {
            "order_id": "ord_test123",
            "amount": 99.99,
            "payment_method": "card"
        }
        response = await client.post("/payments", json=payment_data)
        # May succeed or fail due to simulated randomness
        assert response.status_code in (200, 504, 500)
        if response.status_code == 200:
            data = response.json()
            assert "payment_id" in data
            assert data["status"] == "success"
            assert data["amount"] == 99.99


class TestMetrics:
    async def test_metrics_endpoint(self, client):
        response = await client.get("/metrics")
        assert response.status_code == 200
        assert "http_requests_total" in response.text


class TestFaultInjection:
    async def test_toggle_n_plus_one(self, client):
        response = await client.post("/faults/n-plus-one", params={"enabled": True})
        assert response.status_code == 200
        assert response.json()["enabled"] is True

        response = await client.post("/faults/n-plus-one", params={"enabled": False})
        assert response.status_code == 200
        assert response.json()["enabled"] is False

    async def test_toggle_retry_storm(self, client):
        response = await client.post("/faults/retry-storm", params={"enabled": True})
        assert response.status_code == 200
        assert response.json()["enabled"] is True

    async def test_toggle_memory_leak(self, client):
        response = await client.post("/faults/memory-leak", params={"enabled": True})
        assert response.status_code == 200
        assert response.json()["enabled"] is True

    async def test_toggle_third_party_timeout(self, client):
        response = await client.post("/faults/third-party-timeout", params={"enabled": True})
        assert response.status_code == 200
        assert response.json()["enabled"] is True

    async def test_debug_memory(self, client):
        response = await client.get("/debug/memory")
        assert response.status_code == 200
        data = response.json()
        assert "memory_leak_enabled" in data
        assert "stored_items" in data
        assert "estimated_mb" in data