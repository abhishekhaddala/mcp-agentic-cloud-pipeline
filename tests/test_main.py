import asyncio
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

import main

client = TestClient(main.app)


def test_health_endpoint():
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["service"] == main.SERVICE_NAME
    assert data["guardrails"]["max_token_budget"] == main.MAX_TOKEN_BUDGET
    assert data["guardrails"]["max_latency_ms"] == main.MAX_LATENCY_MS


def test_ready_endpoint():
    response = client.get("/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


def test_list_mcp_tools():
    response = client.get("/mcp/tools")
    assert response.status_code == 200
    data = response.json()
    assert data["count"] == 3
    tool_names = {tool["name"] for tool in data["tools"]}
    assert tool_names == {
        "cloud_status_check",
        "k8s_resource_analyzer",
        "telemetry_query",
    }


@pytest.mark.parametrize(
    "tool_name,arguments",
    [
        ("cloud_status_check", {"region": "eu-central-1"}),
        ("k8s_resource_analyzer", {"namespace": "production"}),
        ("telemetry_query", {"metric": "cpu_usage", "window": "5m"}),
    ],
)
def test_mcp_execute_success(tool_name, arguments):
    payload = {
        "tool_name": tool_name,
        "arguments": arguments,
        "estimated_tokens": 256,
    }
    response = client.post("/mcp/execute", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["tool_name"] == tool_name
    assert data["status"] == "success"
    assert data["guardrail_passed"] is True
    assert data["tokens_used"] == 256
    assert data["latency_ms"] >= 0
    assert "request_id" in data
    assert isinstance(data["result"], dict)


def test_mcp_execute_unknown_tool():
    payload = {
        "tool_name": "non_existent_tool",
        "arguments": {},
        "estimated_tokens": 64,
    }
    response = client.post("/mcp/execute", json=payload)
    assert response.status_code == 404


def test_mcp_execute_token_budget_guardrail_rejection(monkeypatch):
    monkeypatch.setattr(main, "MAX_TOKEN_BUDGET", 500)
    payload = {
        "tool_name": "cloud_status_check",
        "arguments": {"region": "us-east-1"},
        "estimated_tokens": 501,
    }
    response = client.post("/mcp/execute", json=payload)
    assert response.status_code == 429


def test_mcp_execute_latency_circuit_breaker(monkeypatch):
    monkeypatch.setattr(main, "MAX_LATENCY_MS", 10)

    async def slow_wait_for(coro, timeout):
        coro.close()
        raise asyncio.TimeoutError()

    with patch("main.asyncio.wait_for", side_effect=slow_wait_for):
        payload = {
            "tool_name": "k8s_resource_analyzer",
            "arguments": {"namespace": "default"},
            "estimated_tokens": 128,
        }
        response = client.post("/mcp/execute", json=payload)

    assert response.status_code == 504
