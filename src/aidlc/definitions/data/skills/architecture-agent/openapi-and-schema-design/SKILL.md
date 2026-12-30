---
name: openapi-and-schema-design
description: Practical patterns for modular monolith architecture, strict OpenAPI 3.0/3.1 api-contracts.yaml authoring, normalized database schemas, and reproducible Docker sandbox commands.
whenToUse: Load during Phase 02 architecture design or when resolving Dev/QA collaboration requests about API contracts, DB schemas, or technical constraints.
---

# Architecture, OpenAPI & Schema Design Playbook

## 1. Strict `api-contracts.yaml` (OpenAPI 3.0 / 3.1)
- Ensure valid YAML with **zero duplicate keys**.
- Include top-level `openapi`, `info`, `paths`, and `components.schemas`.
- Assign unique `API-NNN` identifiers (`operationId` or `x-api-id`) and explicit `x-requirement-ids: [FR-NNN, BR-NNN]` traceability on every endpoint.
- Standardize error response schemas (`400`, `401`, `403`, `404`, `409`, `422`, `500`) across all routes.

## 2. Acyclic Module & Data Design
- Default to a clean **modular monolith** unless NFRs mandate distributed services.
- Verify the dependency graph in `module-design.md` has **zero cycles**.
- In `database-design.md`, define explicit column types, primary/foreign keys, `UNIQUE`/`CHECK` constraints, indexes, and map each invariant to `BR-NNN`.

## 3. Reproducible Docker Sandbox Commands (`technical-constraints.md`)
- Document exact, non-interactive commands that work offline (`--network=none` during test runs) inside Docker:
  - Dependency install / build command
  - Unit test command (`tests/unit/`)
  - QA test command (`tests/qa/`).
