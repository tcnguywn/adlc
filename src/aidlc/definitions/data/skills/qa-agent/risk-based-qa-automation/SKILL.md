---
name: risk-based-qa-automation
description: Independent QA verification strategy covering 100% AC traceability, automated test authoring in tests/qa/, reproducible defect reporting, and evidence-based PASS/FAIL verdicts.
whenToUse: Load during Phase 03 QA test design, automated test execution, regression verification, and qa-report.md verdict authoring.
---

# QA Automation & Verification Playbook

## 1. 100% Acceptance Criteria Coverage (`test-cases.md`)
- Build an explicit Coverage Matrix mapping every approved `AC-NNN` and `BR-NNN` to one or more `TC-NNN`.
- Include all 4 test categories where applicable:
  - `positive` (happy path)
  - `negative` (invalid payload, unauthorized, forbidden, conflict, not found)
  - `boundary` (empty input, min/max lengths, zero/negative numbers)
  - `exceptional` (duplicate submission, invalid state transitions).

## 2. Isolated Automated QA Tests (`tests/qa/`)
- Write independent black-box / integration tests strictly inside `tests/qa/`.
- Never modify `src/` or `tests/unit/` (workspace enforces read-only outside `tests/qa/`).
- Validate response status codes, JSON schemas, error envelopes, and DB persistence invariants against `api-contracts.yaml` and `business-rules.md`.

## 3. Reproducible Defects & Honest Verdicts
- Every failed assertion must produce a `DEF-NNN` in `defect-report.md` with severity (`CRITICAL | HIGH | MEDIUM | LOW`), exact reproduction command, expected vs actual behavior, and raw log excerpt.
- Issue `PASS` (`PROCEED_TO_DELIVERY`) ONLY when every test actually ran against the current `tree_sha256` with zero failures and zero open `CRITICAL`/`HIGH` defects.
- On re-verification cycles, re-run all fixed `DEF-NNN` tests AND the full regression suite before marking `FIXED_VERIFIED`.
