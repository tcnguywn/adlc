---
name: aidlc-artifact-conventions
description: Strict YAML front-matter, ordered H2 headings, traceable IDs, and ExecutionSummary JSON envelope rules for all AI-DLC artifacts.
whenToUse: Load whenever authoring or revising any staged Markdown, YAML, or JSON artifact in AI-DLC phases 01-03.
---

# AI-DLC Artifact Authoring Conventions

## 1. Required YAML Front-Matter (Markdown Artifacts)
Every Markdown artifact written to `staging_path` MUST start with valid YAML front-matter containing:

```yaml
---
artifact_key: <exact-filename.md>
schema: <schema_id>@1.0.0
version: <integer >= 1>
created_by: <agent_id>
dependencies: [<upstream-artifact-keys>]
---
```

- Never duplicate YAML keys.
- Preserve exact H2 (`## `) section titles and order from the artifact catalog.

## 2. Traceable ID Grammar & Cross-References
- Every ID MUST match `PREFIX-NNN` (e.g., `FR-001`, `AC-004`, `API-002`, `TC-007`) and be unique within its artifact.
- Never invent upstream IDs that do not exist in pinned context references.
- Always cite upstream IDs explicitly:
  - `FR-NNN` -> cites `GOAL-NNN`
  - `US-NNN` -> cites `FR-NNN`
  - `AC-NNN` -> cites `US-NNN` and `FR-NNN`/`BR-NNN`
  - `MOD-NNN`, `API-NNN`, `DB-NNN` -> cite `FR-NNN`/`NFR-NNN`/`BR-NNN`
  - `TASK-NNN` -> cites `MOD-NNN`/`US-NNN`
  - `TC-NNN` -> cites `AC-NNN`/`BR-NNN`/`API-NNN`
  - `DEF-NNN` -> cites `TC-NNN`/`AC-NNN`

## 3. Final Output Envelope
Conclude every execution with a single fenced `json` block matching `ExecutionSummary`:
- `status`: `"SUCCEEDED" | "NEEDS_COLLABORATION" | "BLOCKED" | "FAILED"`
- `reason_code`: `null` on `SUCCEEDED`, otherwise a valid `ReasonCode`
- `produced_artifacts`, `collaboration_requests`, `collaboration_response`, `conflicts_detected`, `notes`.
