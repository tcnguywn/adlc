---
name: clean-implementation-and-unit-testing
description: Implementation discipline for adhering to OpenAPI/DB contracts, writing deterministic unit tests in tests/unit/, and executing root-cause QA defect fixes with regression tests.
whenToUse: Load during Phase 03 implementation, build/unit-test debugging, or when fixing defects reported in defect-report.md.
---

# Implementation & Unit Testing Playbook

## 1. Contract-First Implementation
- Implement every endpoint, field name, HTTP status code, and error envelope strictly matching `api-contracts.yaml` and `database-design.md`.
- Read all runtime configuration and secrets from environment variables — **never hardcode secrets or write `.env` files with credentials into the repo**.
- Respect workspace write boundaries: only touch production source, migrations, manifests, and `tests/unit/`; **never modify `tests/qa/`**.

## 2. Deterministic Unit Tests (`tests/unit/`)
- Isolate external I/O (use in-memory SQLite/fakes where appropriate) so unit tests pass with `--network=none`.
- Cover every core business rule (`BR-NNN`), boundary condition, and error path.
- Never weaken, skip, or delete an existing failing test to force green builds.

## 3. Defect Fix Cycle (`defect-report.md`)
- For each `OPEN`/`REOPENED` `DEF-NNN` (especially `CRITICAL` and `HIGH`):
  1. Reproduce the failure locally.
  2. Fix the underlying root cause (not a superficial workaround).
  3. Add a targeted regression unit test in `tests/unit/` referencing `DEF-NNN`.
  4. Document root cause, changed files, and test output in `implementation-report.md` and `task-status.md`.
