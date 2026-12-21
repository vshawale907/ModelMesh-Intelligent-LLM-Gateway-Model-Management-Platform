# ADR-0001: Start with a Modular Monolith Architecture

- **Status**: Accepted
- **Date**: 2026-12-21

## Context

ModelMesh combines a low-latency LLM gateway data plane with multi-tenant management APIs, cost accounting, benchmarking, and observability. While a large-scale SaaS deployment might eventually split data plane and control plane services, premature microservices add network serialization overhead, distributed transaction complexity, multiple deployment pipelines, and duplicated models.

## Decision

Implement the backend as a **single FastAPI modular monolith** under `backend/src/modelmesh/` with clearly separated domain packages (`modules/*`), a pure provider adapter layer (`providers/`), thin transport routes (`api/v1/`), and enforced dependency rules documented in `docs/architecture.md`.

## Alternatives Considered

- **Microservices from Day 1** (gateway, auth, billing, routing, benchmark services): Rejected due to operational overhead, slower iteration, and unnecessary distributed-consistency complexity for the project's stage.
- **Flat layered monolith** (`routes/`, `models/`, `services/` without domain boundaries): Rejected because unrelated domains tangle quickly as the codebase grows.

## Consequences

- **Positive**: Single deployable unit, atomic PostgreSQL transactions where needed, fast local dev & testing, clean module seams for future extraction.
- **Trade-off**: Data plane and control plane share process memory/CPU initially; mitigated by strict async I/O, short DB transactions, explicit timeouts, and stateless request handling so horizontal replicas remain trivial.
