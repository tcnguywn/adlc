---
name: requirements-discovery
description: Structured PM/BA methodology for MVP scoping, atomic FR/NFR/BR specification, Given/When/Then acceptance criteria, and UI interaction expectations.
whenToUse: Load during Phase 01 discovery or when incorporating human CHANGES_REQUESTED feedback into Phase 01 artifacts.
---

# Product & Requirements Discovery Playbook

## 1. Atomic Scoping & Prioritization
- Split capabilities strictly into **MVP Scope (In Scope)** and **Out of Scope**.
- Tag every User Story (`US-NNN`) with `P0` (Must-Have for MVP), `P1` (Should-Have), or `P2` (Nice-to-Have).
- Avoid vague quality adjectives ("fast", "secure", "user-friendly"); replace with measurable thresholds (e.g., p95 latency < 300ms, bcrypt password hashing, JWT expiry 8h).

## 2. Testable Acceptance Criteria (`AC-NNN`)
- Write every `AC-NNN` in concrete **Given / When / Then** form.
- Cover BOTH happy paths and negative/validation/authorization error cases.
- Ensure **100% coverage**: every `US-NNN` maps to at least one `AC-NNN`, and every `FR-NNN` links back to at least one `GOAL-NNN`.

## 3. Replacing a Separate Design Agent for MVP
- In `acceptance-criteria.md` under `## UI & Interaction Expectations`, specify:
  - Core screens/routes and primary user flows
  - Required form fields, client/server validation messages
  - Empty, loading, and error states.

## 4. Handling `CHANGES_REQUESTED`
- Address every single human feedback point explicitly across all 5 artifacts (`product-brief.md`, `requirements.md`, `user-stories.md`, `acceptance-criteria.md`, `business-rules.md`) so zero contradictions remain.
