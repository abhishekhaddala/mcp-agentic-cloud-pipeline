# mcp-agentic-cloud-pipeline

A production-ready, cloud-native multi-agent AI and **Model Context Protocol (MCP)** microservice pipeline built with **FastAPI**, **LangGraph**, **Docker**, and **Prometheus/OpenTelemetry** observability. Designed for resilient, observable, and guardrail-enforced agentic tool execution in containerized and Kubernetes-native environments.

## Project Overview

Modern agentic AI systems require deterministic interfaces, strict runtime guardrails, and deep observability when deployed in cloud-native infrastructure. `mcp-agentic-cloud-pipeline` provides a modular starter architecture that bridges **Model Context Protocol (MCP)** tool servers with **FastAPI** microservices and **LangGraph** orchestration workflows:

- **Standardized Tooling:** Exposes strongly typed MCP tools over HTTP/JSON-RPC for seamless interoperability across agent runtimes.
- **Production Guardrails:** Enforces per-request token budgets, execution latency SLAs, and Pydantic schema validation before and after tool invocation.
- **Cloud-Native Observability:** Emits structured JSON logs, latency histograms, and OpenTelemetry-ready trace context for Prometheus/Grafana and Kubernetes monitoring stacks.
- **Container-First Deployment:** Ships with a slim, non-root `Dockerfile` ready for local Docker Compose, Kubernetes, or serverless container runtimes.

## Architecture Flow

- **1. Ingress & API Gateway (`FastAPI`)**
  - Receives agent or client requests via `/health`, `/mcp/tools`, and `/mcp/execute`.
  - Validates payloads using strict **Pydantic v2** schemas and attaches a unique `request_id` / trace context.
- **2. Guardrail & Policy Layer**
  - **Token Budget Check:** Verifies input/output token estimates against configured `MAX_TOKEN_BUDGET` thresholds before execution.
  - **Latency SLA Enforcement:** Wraps tool execution in an async timeout (`MAX_LATENCY_MS`) to prevent cascading stalls.
- **3. Agentic Orchestration & MCP Tool Server (`LangGraph` + `MCP`)**
  - Routes validated tool calls to registered **MCP** handlers (`cloud_status_check`, `k8s_resource_analyzer`, `telemetry_query`).
  - Supports stateful multi-step **LangGraph** agent workflows with deterministic tool-calling contracts.
- **4. Observability & Telemetry (`Prometheus` / `OpenTelemetry`)**
  - Logs structured execution metadata (tool name, status, token usage, latency in ms, guardrail outcomes).
  - Exposes `/metrics`-compatible counters and health probes (`/health`, `/ready`) for Kubernetes liveness/readiness checks.

## Tech Stack

- **Language:** Python 3.11+
- **API & Runtime:** FastAPI, Uvicorn (ASGI), HTTPX
- **Agent & Protocol Layer:** Model Context Protocol (`mcp`), LangGraph
- **Validation:** Pydantic v2
- **Observability:** OpenTelemetry, Prometheus metrics, structured JSON logging
- **Containerization:** Docker (multi-stage / slim Python image)

## Guardrail Features

- **Token Budget Guardrails:** Rejects oversized prompts or tool payloads exceeding `MAX_TOKEN_BUDGET` (default: `4096` tokens) with HTTP `422` / structured error codes.
- **Latency Circuit Breaker:** Enforces strict async execution timeouts (`MAX_LATENCY_MS`, default: `2500ms`) and returns deterministic timeout diagnostics.
- **Schema & Type Safety:** All tool inputs and outputs are validated via Pydantic models, preventing malformed agent tool calls from reaching downstream cloud APIs.
- **Auditability:** Every tool execution records `request_id`, `tool_name`, `tokens_used`, `latency_ms`, and `guardrail_passed` for compliance and debugging.

## Quickstart (Docker)

### 1. Build the Container Image

```bash
docker build -t mcp-agentic-cloud-pipeline:latest .
```

### 2. Run the Service

```bash
docker run -d \
  --name mcp-pipeline \
  -p 8000:8000 \
  -e MAX_TOKEN_BUDGET=4096 \
  -e MAX_LATENCY_MS=2500 \
  mcp-agentic-cloud-pipeline:latest
```

### 3. Verify Health & Execute an MCP Tool

```bash
# Health check
curl http://localhost:8000/health

# List available MCP tools
curl http://localhost:8000/mcp/tools

# Execute a guarded MCP tool
curl -X POST http://localhost:8000/mcp/execute \
  -H "Content-Type: application/json" \
  -d '{"tool_name": "cloud_status_check", "arguments": {"cluster": "prod-eu-1"}, "estimated_tokens": 250}'
```

## Local Development

```bash
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```
