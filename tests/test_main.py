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
    data = response.json()
    assert data["status"] == "ready"


def test_list_mcp_tools():
    response = client.get("/mcp/tools")
    assert response.status_code == 200
    data = response.json()
    assert "tools" in data
    assert len(data["tools"]) >= 3
    tool_names = {tool["name"] for tool in data["tools"]}
    assert {"cloud_status_check", "k8s_resource_analyzer", "telemetry_query"}.issubset(tool_names)


@pytest.mark.parametrize(
    "tool_name,arguments",
    [
        ("cloud_status_check", {"cluster": "eu-west-1"}),
        ("k8s_resource_analyzer", {"namespace": "production"}),
        ("telemetry_query", {"metric": "cpu_usage_percent", "window": "5m"}),
    ],
)
def test_mcp_execute_success(tool_name, arguments):
    response = client.post(
        "/mcp/execute",
        json={"tool_name": tool_name, "arguments": arguments, "estimated_tokens": 500},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "success"
    assert data["tool_name"] == tool_name
    assert data["request_id"]
    assert data["latency_ms"] >= 0
    assert isinstance(data["result"], dict)


def test_mcp_execute_unknown_tool_returns_404():
    response = client.post(
        "/mcp/execute",
        json={"tool_name": "nonexistent_tool", "arguments": {}, "estimated_tokens": 100},
    )
    assert response.status_code == 404
    assert "Unknown MCP tool" in response.json()["detail"]


def test_mcp_execute_token_budget_guardrail_rejection():
    response = client.post(
        "/mcp/execute",
        json={
            "tool_name": "cloud_status_check",
            "arguments": {},
            "estimated_tokens": main.MAX_TOKEN_BUDGET + 1,
        },
    )
    assert response.status_code == 422
    assert "Token budget exceeded" in response.json()["detail"]


def test_mcp_execute_latency_budget_guardrail_rejection():
    async def slow_handler(**kwargs):
        await asyncio.sleep(0.05)
        return {"ok": True}

    with patch.object(main, "MAX_LATENCY_MS", 5):
        with patch.dict(main.TOOL_REGISTRY["cloud_status_check"], {"handler": slow_handler}):
            response = client.post(
                "/mcp/execute",
                json={"tool_name": "cloud_status_check", "arguments": {}, "estimated_tokens": 100},
            )
    assert response.status_code == 504
    assert "exceeded latency SLA" in response.json()["detail"]
