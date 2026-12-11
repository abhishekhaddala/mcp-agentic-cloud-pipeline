import asyncio
import json
import logging
import os
import time
import uuid
from contextlib import asynccontextmanager
from typing import Any, Dict, List, Optional

import httpx
from fastapi import FastAPI, HTTPException, Request
from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, Field

# ---------------------------------------------------------------------------
# Configuration & Guardrail Thresholds
# ---------------------------------------------------------------------------
MAX_TOKEN_BUDGET = int(os.getenv("MAX_TOKEN_BUDGET", "4096"))
MAX_LATENCY_MS = int(os.getenv("MAX_LATENCY_MS", "2500"))
SERVICE_NAME = os.getenv("SERVICE_NAME", "mcp-agentic-cloud-pipeline")


# ---------------------------------------------------------------------------
# Structured Observability Logging
# ---------------------------------------------------------------------------
class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        log_record: Dict[str, Any] = {
            "timestamp": self.formatTime(record, self.datefmt),
            "level": record.levelname,
            "service": SERVICE_NAME,
            "message": record.getMessage(),
        }
        if hasattr(record, "extra_fields"):
            log_record.update(record.extra_fields)
        return json.dumps(log_record)


handler = logging.StreamHandler()
handler.setFormatter(JsonFormatter())
logger = logging.getLogger(SERVICE_NAME)
logger.setLevel(logging.INFO)
logger.handlers = [handler]


# ---------------------------------------------------------------------------
# Metrics Store (Prometheus-compatible counters)
# ---------------------------------------------------------------------------
METRICS = {
    "requests_total": 0,
    "guardrail_rejections_total": 0,
    "tool_executions_total": 0,
    "tool_timeouts_total": 0,
}


# ---------------------------------------------------------------------------
# MCP Server & Tool Definitions
# ---------------------------------------------------------------------------
mcp_server = FastMCP(SERVICE_NAME)


@mcp_server.tool()
async def cloud_status_check(cluster: str = "prod-eu-1") -> Dict[str, Any]:
    """Check health and readiness of a target cloud-native cluster."""
    await asyncio.sleep(0.05)
    return {
        "cluster": cluster,
        "status": "healthy",
        "nodes_ready": 12,
        "nodes_total": 12,
        "mcp_protocol_version": "2024-11-05",
    }


@mcp_server.tool()
async def k8s_resource_analyzer(namespace: str = "default") -> Dict[str, Any]:
    """Analyze Kubernetes namespace resource utilization and pod health."""
    await asyncio.sleep(0.08)
    return {
        "namespace": namespace,
        "cpu_utilization_pct": 42.5,
        "memory_utilization_pct": 61.0,
        "active_pods": 18,
        "recommendations": ["HPA scaling within nominal thresholds"],
    }


@mcp_server.tool()
async def telemetry_query(metric: str = "http_requests_total", window: str = "5m") -> Dict[str, Any]:
    """Query observability metrics for agentic pipeline telemetry."""
    await asyncio.sleep(0.04)
    return {
        "metric": metric,
        "window": window,
        "value": METRICS["requests_total"],
        "unit": "count",
    }


TOOL_REGISTRY = {
    "cloud_status_check": {
        "description": "Check health and readiness of a target cloud-native cluster.",
        "handler": cloud_status_check,
        "parameters": {"cluster": "string (default: prod-eu-1)"},
    },
    "k8s_resource_analyzer": {
        "description": "Analyze Kubernetes namespace resource utilization and pod health.",
        "handler": k8s_resource_analyzer,
        "parameters": {"namespace": "string (default: default)"},
    },
    "telemetry_query": {
        "description": "Query observability metrics for agentic pipeline telemetry.",
        "handler": telemetry_query,
        "parameters": {"metric": "string", "window": "string (default: 5m)"},
    },
}


# ---------------------------------------------------------------------------
# Pydantic Schemas
# ---------------------------------------------------------------------------
class ToolExecutionRequest(BaseModel):
    tool_name: str = Field(..., description="Registered MCP tool name")
    arguments: Dict[str, Any] = Field(default_factory=dict, description="Tool input arguments")
    estimated_tokens: int = Field(default=256, ge=1, description="Estimated token budget for request")


class ToolExecutionResponse(BaseModel):
    request_id: str
    tool_name: str
    status: str
    latency_ms: float
    tokens_used: int
    guardrail_passed: bool
    result: Dict[str, Any]


# ---------------------------------------------------------------------------
# FastAPI Lifespan & App Initialization
# ---------------------------------------------------------------------------
@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.http_client = httpx.AsyncClient(timeout=5.0)
    logger.info("Service started", extra={"extra_fields": {"event": "startup"}})
    yield
    await app.state.http_client.aclose()
    logger.info("Service stopped", extra={"extra_fields": {"event": "shutdown"}})


app = FastAPI(
    title="MCP Agentic Cloud Pipeline",
    description="Production-ready FastAPI + MCP tool server with token/latency guardrails and observability.",
    version="1.0.0",
    lifespan=lifespan,
)


@app.middleware("http")
async def observability_middleware(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID", str(uuid.uuid4()))
    start_time = time.perf_counter()
    METRICS["requests_total"] += 1

    response = await call_next(request)
    elapsed_ms = round((time.perf_counter() - start_time) * 1000, 2)
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Process-Time-Ms"] = str(elapsed_ms)

    logger.info(
        "HTTP request completed",
        extra={
            "extra_fields": {
                "request_id": request_id,
                "method": request.method,
                "path": request.url.path,
                "status_code": response.status_code,
                "latency_ms": elapsed_ms,
            }
        },
    )
    return response


# ---------------------------------------------------------------------------
# Health, Readiness & Metrics Endpoints
# ---------------------------------------------------------------------------
@app.get("/health", tags=["Observability"])
async def health_check() -> Dict[str, Any]:
    return {
        "status": "ok",
        "service": SERVICE_NAME,
        "guardrails": {
            "max_token_budget": MAX_TOKEN_BUDGET,
            "max_latency_ms": MAX_LATENCY_MS,
        },
    }


@app.get("/ready", tags=["Observability"])
async def readiness_check() -> Dict[str, str]:
    return {"status": "ready"}


@app.get("/metrics", tags=["Observability"])
async def get_metrics() -> Dict[str, int]:
    return METRICS


# ---------------------------------------------------------------------------
# MCP Tool Discovery & Guarded Execution Endpoints
# ---------------------------------------------------------------------------
@app.get("/mcp/tools", tags=["MCP"])
async def list_mcp_tools() -> Dict[str, List[Dict[str, Any]]]:
    tools = [
        {
            "name": name,
            "description": meta["description"],
            "parameters": meta["parameters"],
        }
        for name, meta in TOOL_REGISTRY.items()
    ]
    return {"tools": tools}


@app.post("/mcp/execute", response_model=ToolExecutionResponse, tags=["MCP"])
async def execute_mcp_tool(payload: ToolExecutionRequest, request: Request) -> ToolExecutionResponse:
    request_id = request.headers.get("X-Request-ID", str(uuid.uuid4()))
    start_time = time.perf_counter()

    # Guardrail 1: Token Budget Check
    if payload.estimated_tokens > MAX_TOKEN_BUDGET:
        METRICS["guardrail_rejections_total"] += 1
        logger.warning(
            "Token budget guardrail triggered",
            extra={
                "extra_fields": {
                    "request_id": request_id,
                    "tool_name": payload.tool_name,
                    "estimated_tokens": payload.estimated_tokens,
                    "max_token_budget": MAX_TOKEN_BUDGET,
                }
            },
        )
        raise HTTPException(
            status_code=422,
            detail=f"Token budget exceeded: {payload.estimated_tokens} > {MAX_TOKEN_BUDGET}",
        )

    tool_entry = TOOL_REGISTRY.get(payload.tool_name)
    if not tool_entry:
        raise HTTPException(status_code=404, detail=f"Unknown MCP tool: {payload.tool_name}")

    # Guardrail 2: Latency SLA Enforcement
    try:
        result = await asyncio.wait_for(
            tool_entry["handler"](**payload.arguments),
            timeout=MAX_LATENCY_MS / 1000.0,
        )
    except asyncio.TimeoutError:
        METRICS["tool_timeouts_total"] += 1
        logger.error(
            "Latency SLA guardrail triggered",
            extra={
                "extra_fields": {
                    "request_id": request_id,
                    "tool_name": payload.tool_name,
                    "max_latency_ms": MAX_LATENCY_MS,
                }
            },
        )
        raise HTTPException(
            status_code=504,
            detail=f"Tool execution exceeded latency SLA of {MAX_LATENCY_MS}ms",
        )
    except TypeError as exc:
        raise HTTPException(status_code=400, detail=f"Invalid tool arguments: {exc}")

    elapsed_ms = round((time.perf_counter() - start_time) * 1000, 2)
    METRICS["tool_executions_total"] += 1

    return ToolExecutionResponse(
        request_id=request_id,
        tool_name=payload.tool_name,
        status="success",
        latency_ms=elapsed_ms,
        tokens_used=payload.estimated_tokens,
        guardrail_passed=True,
        result=result,
    )
