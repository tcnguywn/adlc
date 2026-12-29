# AI_DLC_FOUNDATIONAL_SPECIFICATION — Đặc tả Kiến trúc & Vận hành Nền tảng AI-DLC Mới

> **Vai trò tài liệu:** Bản thiết kế kiến trúc nền tảng (Foundational System & Operating Specification) cho một **nền tảng AI-DLC hoàn toàn mới** theo hướng MVP tinh gọn, tự trị có kiểm soát, tái sử dụng có chọn lọc các mẫu kiến trúc đã kiểm chứng từ [PROJECT_CONTEXT_SPECIFICATION.md](file:///D:/SDSV/agent-build/docs/PROJECT_CONTEXT_SPECIFICATION.md) mà **không sao chép logic đặc thù 8 Agent / 36 Task cũ**.
>
> **Ngày thiết kế:** 2026-12-29  
> **Quy ước phân loại quyết định:**
> - `[CONFIRMED]`: Quyết định kiến trúc/công nghệ cố định theo yêu cầu đề bài (ràng buộc cứng).
> - `[REUSED]`: Mẫu kiến trúc đã xác minh hiệu quả từ kho mã nguồn tham chiếu và được kế thừa có chọn lọc (kèm sửa lỗi thiết kế cũ).
> - `[RECOMMENDED]`: Đề xuất kỹ thuật tối ưu cho MVP, có thể điều chỉnh sau PoC.
> - `[OPEN QUESTION]`: Điểm thiết kế chưa chốt do phụ thuộc vào đặc tính thực tế của DeepSeek Harness được fork hoặc chính sách nội bộ.
>
> **Tài liệu đi kèm:** Đặc tả lắp ghép prompt tại [SYSTEM_PROMPTS_SPECIFICATION.md](file:///D:/SDSV/agent-build/docs/SYSTEM_PROMPTS_SPECIFICATION.md) và 5 tệp System Prompt đã tách độc lập tại `src/aidlc/definitions/data/prompts/` (`global.md`, `product.md`, `architecture.md`, `dev.md`, `qa.md`).
>
> **Các quyết định triển khai đã chốt (`[CONFIRMED]`):**
> - **Forked Harness:** `https://github.com/deepseek-ai/deepseek-harness.git` (`dsh`, MIT, TypeScript/Node + `pnpm`, kiến trúc plugin **Cordis**, hỗ trợ `--profile headless`).
> - **Model DeepSeek:** Thống nhất dùng **DeepSeek-V4.1-Flash** (`model: "deepseek-flash"`, `base_url: "https://api.deepseek.com"`) đã gộp sẵn cả chế độ suy luận (thinking) và không suy luận (non-thinking) thông qua `thinking` + `reasoning_effort`.
> - **Môi trường vận hành MVP:** Chạy cục bộ trên máy cá nhân (Windows + Docker Desktop), gọi trực tiếp DeepSeek API; Phase 04 bàn giao bằng Git commit trên repo cục bộ.

---

## 1. Tầm nhìn và Phạm vi dự án (Project Vision and Scope)

### 1.1 Tầm nhìn `[CONFIRMED]`
Xây dựng nền tảng **AI-DLC (AI-Driven Development Life Cycle)** tự động hoá vòng đời phát triển phần mềm bằng đội ngũ **đúng 4 AI Agent chuyên biệt** (`Product Agent`, `Architecture Agent`, `Dev Agent`, `QA Agent`). Nền tảng tiếp nhận ý tưởng hoặc yêu cầu dự án phần mềm và tự chủ biến đổi thành một dự án phần mềm **chạy được, đã kiểm thử tự động, có tài liệu truy vết đầy đủ và đã được commit sạch vào Git**.

### 1.2 Phạm vi MVP (In-Scope vs Out-of-Scope) `[CONFIRMED]`

| Trong phạm vi MVP (In-Scope) | Ngoài phạm vi MVP (Out-of-Scope) |
|---|---|
| Vòng đời 4 Phase tinh gọn: **Product Discovery → Architecture → Construction (Dev↔QA loop) → Delivery** | Tái tạo đầy đủ 6 phase / 17 stage / 8 agent / 36 task của AWS AI-DLC cũ |
| **Duy nhất 1 cổng duyệt của con người** tại cuối Phase 01 (Requirement Sign-Off) | Cổng duyệt con người cho Architecture, Design, Code Review, QA Review hay Git Commit |
| **4 Agent cố định:** Product (BA+PM), Architecture, Dev, QA | Tách Design Agent, Reviewer Agent, AppSec Agent, hoặc cho phép tạo Agent động từ UI |
| Cộng tác liên Agent có cấu trúc, có giới hạn vòng lặp (bounded structured collaboration) | Chat tự do không giới hạn giữa các Agent |
| Điều phối bền vững bằng **Temporal** + thực thi Agent qua **Forked Open-Source DeepSeek Harness** thông qua **Harness Adapter** + **DeepSeek API** | LangGraph, tự viết Agent Loop từ đầu, đa nhà cung cấp LLM ở MVP, hoặc RabbitMQ/Kafka |
| Cô lập thực thi build/test bằng **Docker** và bàn giao mã nguồn bằng **Git commit có cấu trúc** | CI/CD pipeline (GitHub Actions/GitLab CI), tự động deploy lên staging/production, cấp phát hạ tầng Cloud |
| Kiến trúc **Modular Monolith** tách tiến trình `API Server` khỏi `Temporal Worker` | Microservices phân tán, Kubernetes, hoặc tách 2 backend rời rạc như kho cũ |
| Hỗ trợ khởi tạo dự án mới (Greenfield) và nền tảng sẵn sàng mở rộng Brownfield sau MVP | Tích hợp MCP ngoài (Jira/Confluence/GitHub PR tự động) ở giai đoạn MVP đầu tiên |

### 1.3 Ánh xạ Kế thừa có chọn lọc từ Dự án Tham chiếu `[REUSED]`

| Thành phần từ `PROJECT_CONTEXT_SPECIFICATION.md` | Quyết định | Lý do kỹ thuật |
|---|---|---|
| YAML Source of Truth + Strict Loader (`extra="forbid"`, chặn trùng khóa) + Integrity Validator (`INT-*`) | **Kế thừa (`[REUSED]`)** | Chống trôi hợp đồng, xác định phiên bản bằng SHA-256, kiểm định tĩnh trước khi chạy |
| Artifact Store bất biến (SHA-256, lineage, idempotency `ON CONFLICT DO NOTHING`) | **Kế thừa & Sửa lỗi (`[REUSED]`)** | Thay `_sync_directory` POSIX-only bằng `BlobStorage` tương thích đa nền tảng (Windows/Linux/S3) |
| Hybrid Validation (JSON Schema 2020-12 + Markdown Profile `PREFIX-NNN` + Cross-ref validator) | **Kế thừa & Mở rộng (`[REUSED]`)** | Thêm validator OpenAPI YAML cho `api-contracts.yaml`; nối `validate_cross_references()` ngay từ ngày đầu |
| Per-ref `effective_loading()` (`EAGER/FILTERED/SUMMARY/METADATA_ONLY/ON_DEMAND`) + fail-closed budget | **Kế thừa & Nối dây (`[REUSED]`)** | Tránh Context Rot và giảm mạnh chi phí token DeepSeek API |
| Temporal Workflow thuần túy + `@workflow.update` ràng buộc SHA-256 chống stale approval | **Kế thừa (`[REUSED]`)** | Đảm bảo phê duyệt của con người luôn gắn chính xác phiên bản yêu cầu đã đọc |
| Tách `backend/` và `agent_runtime/` thành 2 FastAPI rời rạc | **Loại bỏ** | Hợp nhất thành **1 Modular Monolith** (2 process: `api` & `worker` dùng chung 1 codebase + 1 DB miền) |
| 8 Agents / 36 Tasks / 101 Artifacts / 35 Construction `opaque` | **Loại bỏ** | Rút gọn về **4 Agents / 4 Phases / 20+ Artifacts có hợp đồng rõ ràng 100%** |

---

## 2. Kiến trúc Hệ thống (System Architecture)

### 2.1 Sơ đồ Kiến trúc Thành phần (Mermaid Component Diagram) `[CONFIRMED]` + `[RECOMMENDED]`

```mermaid
flowchart TB
    subgraph Clients["Giao diện & Tương tác ngoài"]
        Client["Web UI / CLI Client"]
        Human["Human Reviewer\n(ONLY Phase 01 Approval Gate)"]
    end

    subgraph PlatformMonolith["AI-DLC Modular Monolith (1 Codebase, 2 Processes)"]
        subgraph APIProc["Process 1: Platform API (FastAPI :8000)"]
            AuthMod["Auth & Project Module"]
            WfAPI["Workflow & Approval API\n(Start, Progress, Approve/Revise, Artifacts)"]
        end

        subgraph WorkerProc["Process 2: Temporal Worker (Python)"]
            WFEngine["Temporal Workflows\n(AiDlcCycleWorkflow - Deterministic)"]
            ActLayer["Temporal Activities\n(Agent, Collaboration, Validation, Git, Docker)"]
            CoreDom["Shared Core Domain\n(YAML Registry, Context Builder,\nSchema & Cross-Ref Validator,\nArtifact & Stale Manager)"]
            Adapter["Harness Adapter Layer\n(Stable Contract, Timeout, Normalize)"]
        end
    end

    subgraph ExternalRuntime["Tầng Thực thi Cô lập & AI"]
        Harness["Forked Open-Source DeepSeek Harness\n(Agent Loop, Session, Native Tools)"]
        DeepSeek["DeepSeek API\n(LLM Reasoning & Generation)"]
        DockerExec["Docker Sandbox Containers\n(Build, Unit Tests, QA Automated Tests)"]
        Workspace["Isolated Per-Workflow Git Workspace\n(Scoped FS + Fencing Lock)"]
    end

    subgraph Infra["Hạ tầng Dữ liệu & Điều phối tối giản"]
        TemporalSrv["Temporal Server (:7233) + UI (:8233)"]
        TemporalDB[("PostgreSQL 16\n(Temporal DB)")]
        DomainDB[("PostgreSQL 16\n(AI-DLC Domain DB)")]
        BlobStore[("Artifact Blob Storage\n(Cross-Platform FS / S3-compatible)")]
    end

    Client --> AuthMod
    Client --> WfAPI
    Human --> WfAPI
    WfAPI --> DomainDB
    WfAPI <--> TemporalSrv
    TemporalSrv --> TemporalDB
    WorkerProc <--> TemporalSrv
    WFEngine --> ActLayer
    ActLayer --> CoreDom
    ActLayer --> Adapter
    ActLayer --> Workspace
    ActLayer --> DockerExec
    CoreDom --> DomainDB
    CoreDom --> BlobStore
    Adapter <--> Harness
    Harness <--> DeepSeek
    Harness --> Workspace
    DockerExec --> Workspace
```

### 2.2 Nguyên tắc Kiến trúc Cốt lõi
1. **Một Modular Monolith — Hai ranh giới tiến trình (`[CONFIRMED]`):**
   - `platform-api` (FastAPI): phục vụ REST API cho quản lý project, khởi tạo workflow, đọc tiến độ/artifact, và gửi lệnh phê duyệt/chỉnh sửa yêu cầu vào Temporal. Không chạy tác vụ nặng hay gọi LLM trực tiếp.
   - `platform-worker` (Temporal Worker): thực thi `AiDlcCycleWorkflow` và toàn bộ Activities (gọi Harness, chạy Docker build/test, validate artifact, thao tác Git).
   - Cả hai tiến trình dùng chung gói Python nội bộ `aidlc_platform` (cùng models, config, registry, repositories, migrations) để triệt tiêu độ lệch hợp đồng vốn xảy ra giữa `backend/` và `agent_runtime/` trong hệ thống cũ.
2. **Tách biệt hoàn toàn Orchestration vs Agent Loop (`[CONFIRMED]`):** Temporal chỉ quản lý vòng đời cấp Phase/Task/Collaboration/Retry/Signal. Mọi vòng lặp suy luận LLM ↔ gọi tool bên trong 1 task thuộc hoàn toàn về **Forked DeepSeek Harness**.
3. **Artifact-First & Deterministic Gates (`[REUSED]`):** Agent không có thẩm quyền tự chuyển phase, tự bỏ qua lỗi test hay tự commit Git. Mọi bước chuyển giao đều phải đi qua validator xác định (schema, cross-ref, build/test exit code, Git cleanliness).
4. **Cơ sở hạ tầng tối giản & Chạy cục bộ (`[CONFIRMED]`):** Giai đoạn đầu chạy trực tiếp trên máy cá nhân (Windows + Docker Desktop), gọi trực tiếp **DeepSeek API** (`https://api.deepseek.com`). Hạ tầng `compose.yaml` chỉ gồm 4 dịch vụ lõi: `postgres` (Temporal), `aidlc-db` (Domain), `temporal` (+ `temporal-ui`), và Docker daemon cho sandbox. Không đưa RabbitMQ, Redis hay vector DB vào MVP.

---

## 3. Trách nhiệm các Thành phần (Component Responsibilities)

| Thành phần | Sở hữu (Owns) | Không sở hữu (Does NOT Own) |
|---|---|---|
| **Platform API (`api/`)** | Auth (JWT), CRUD Project, khởi chạy Temporal Workflow, đọc read-model tiến độ/artifact, chuyển tiếp phê duyệt Phase 01 tới `@workflow.update`, tải gói kết quả | Logic điều phối phase, gọi DeepSeek API, thực thi Docker/Git trực tiếp |
| **Temporal Workflow (`workflows/`)** | Trình tự 4 Phase, trạng thái workflow, durable wait tại Phase 01 approval, điều phối Collaboration có giới hạn, vòng lặp Dev↔QA có giới hạn, chuyển `NEEDS_INTERVENTION`, replay xác định | Gọi mạng/DB/Filesystem/LLM/Docker/Git, giữ nội dung artifact lớn trong Workflow state |
| **Temporal Activities (`activities/`)** | Gọi `HarnessAdapter`, ghi/đọc `ArtifactStore`, chạy deterministic validators, gọi `DockerSandboxRunner`, thực thi `GitWorkspaceManager`, cập nhật projection DB (idempotent) | Thay đổi luật chuyển phase độc lập ngoài kết quả trả về cho Workflow |
| **Definition Registry (`definitions/`)** | Nạp YAML định nghĩa 4 Agent, Artifact schemas, Prompt templates, Collaboration rules, Capability matrix; kiểm định toàn vẹn tĩnh (`INT-*`) và hash SHA-256 | Thực thi runtime hay gọi LLM |
| **Context Manager (`context/`)** | Phân giải `ArtifactReference`, áp dụng `effective_loading`, lọc phần liên quan theo ID/scope, kiểm tra ngân sách token/byte fail-closed, lắp ghép gói ngữ cảnh cho `HarnessAdapter` | Lưu trữ dài hạn hay tự cắt xén im lặng nội dung bắt buộc |
| **Artifact Manager (`artifacts/`)** | Lưu trữ bất biến (versioning + SHA-256), quản lý lineage/dependencies, phát hiện & đánh dấu `STALE` khi requirement đổi, kiểm tra ownership & status transitions | Nội suy nghiệp vụ hay tự sửa artifact lỗi |
| **Harness Adapter (`harness/`)** | Giao diện chuẩn `HarnessAdapter`, dịch `AgentExecutionRequest` ↔ giao thức của Forked DeepSeek Harness, quản lý subprocess/timeout/cancel, chuẩn hoá `AgentExecutionResult` & phân loại lỗi | Luật nghiệp vụ AI-DLC, phê duyệt, chuyển phase |
| **Forked DeepSeek Harness** | Agent Loop, gọi DeepSeek API, tool-call iteration, quản lý phiên native & context compaction nội bộ | Phê duyệt yêu cầu, quyết định chuyển phase, Git commit bàn giao cuối cùng |
| **Workspace & Sandbox (`workspace/`, `sandbox/`)** | Cấp phát thư mục dự án cô lập theo `workflow_id`, khóa fencing chống ghi đồng thời, thực thi build/test trong Docker container cô lập mạng/quyền, kiểm tra & tạo Git commit Phase 04 | Gọi LLM hay quyết định nghiệp vụ |

---

## 4. Kiến trúc 4 Agent (Four-Agent Architecture)

Hệ thống vận hành **đúng 4 Agent chuyên biệt** (`[CONFIRMED]`). Không tạo thêm Design Agent hay Reviewer Agent riêng; các kiểm tra tính nhất quán được thực hiện bằng **Deterministic Validators** kết hợp **Structured Collaboration** có giới hạn giữa 4 Agent.

### 4.1 Ma trận Vai trò, Ranh giới Quyền và Đầu ra `[CONFIRMED]` + `[RECOMMENDED]`

| Agent ID | Vai trò chính | Phase chính | Hỗ trợ Collaboration cho | Capabilities được cấp | Quyền ghi Workspace | Artifact sở hữu (Authoritative Outputs) |
|---|---|---|---|---|---|---|
| `product-agent` | Product Manager & Business Analyst (BA) | Phase 01 (Discovery) | Phase 02 (`architecture-agent`), Phase 03 (`qa-agent`, `dev-agent`) | `artifact.read`, `artifact.write`, `collab.request`, `collab.respond` | Không có quyền ghi mã nguồn | `product-brief.md`, `requirements.md`, `user-stories.md`, `acceptance-criteria.md`, `business-rules.md` |
| `architecture-agent` | System & Technical Architect | Phase 02 (Architecture) | Phase 01 (`product-agent`), Phase 03 (`dev-agent`, `qa-agent`) | `artifact.read`, `artifact.write`, `workspace.read`, `collab.request`, `collab.respond` | Chỉ đọc workspace (nếu có repo nền); không sửa code production | `architecture.md`, `architecture-decisions.md`, `module-design.md`, `api-contracts.yaml`, `database-design.md`, `technical-constraints.md` |
| `dev-agent` | Fullstack Software Engineer | Phase 03 (Construction — Implementation & Bugfix) | Phase 01/02 (khả thi kỹ thuật), Phase 03 (`qa-agent`) | `artifact.read`, `artifact.write`, `workspace.read`, `workspace.write`, `sandbox.build`, `sandbox.unit_test`, `collab.request`, `collab.respond` | **Duy nhất được quyền sửa mã nguồn production & unit tests** (trong phạm vi workspace được cấp) | Source code, Unit tests, `implementation-report.md`, `task-status.md`, `technical-debt.md` |
| `qa-agent` | QA & Test Automation Engineer | Phase 03 (Construction — Verification & Defect Reporting) | Phase 01 (tính kiểm thử của AC), Phase 03 (`dev-agent`) | `artifact.read`, `artifact.write`, `workspace.read`, `qa_tests.write`, `sandbox.qa_test`, `collab.request`, `collab.respond` | Đọc production code (**read-only**); chỉ ghi thư mục kiểm thử QA độc lập (`tests/qa/` hoặc test workspace riêng) | `test-plan.md`, `test-cases.md`, `defect-report.md`, `test-results.md`, `qa-report.md` |

### 4.2 Ràng buộc Cứng cho cả 4 Agent `[CONFIRMED]` + `[REUSED]`
- **Không Agent nào được giữ quyền tối thượng (Reserved Authorities):** `approve_requirements` (chỉ con người), `transition_phase` (chỉ Temporal Workflow), `pass_delivery_gate` (chỉ Deterministic Validator), `git_final_commit` (chỉ Delivery Activity).
- **Không chồng lấn quyền sở hữu Artifact:** Mỗi loại artifact có đúng 1 Agent sở hữu (`owner_agent`). Agent khác muốn góp ý/sửa đổi phải đi qua **Collaboration Protocol** hoặc **Defect Report**, tuyệt đối không ghi đè artifact của Agent khác.
- **Tách biệt mô hình thực thi:** Tất cả 4 Agent chia sẻ cùng hạ tầng Temporal Worker và cùng `HarnessAdapter`; sự chuyên biệt đến từ **Agent Definition YAML + System Prompt riêng + Scoped Context + Capability Allowlist**.

---

## 5. Thiết kế System Prompt cho Agent (Agent System Prompt Design)

### 5.1 Kiến trúc Lắp ghép Prompt 5 Lớp `[RECOMMENDED]` + `[REUSED]`
Thay vì viết 1 prompt khổng lồ trùng lặp cho từng Agent, hệ thống ghép prompt xác định theo 5 tầng bất biến từ trên xuống dưới (tối ưu cho **Prompt Caching** của DeepSeek API nhờ giữ nguyên phần tiền tố ổn định):

```text
[Layer 1 — Stable Prefix]  Global Platform System Prompt (bất biến cho mọi Agent, versioned SHA-256)
[Layer 2 — Stable Prefix]  Specialized Agent System Prompt (1 trong 4: Product / Architecture / Dev / QA)
[Layer 3 — Task Contract]  Execution Directive: Phase, Task Objective, Output Contract & Schema Rules, Capability Boundaries
[Layer 4 — Scoped Context] Resolved Artifacts (theo Loading Policy: EAGER / FILTERED / SUMMARY / METADATA_ONLY) + Pending Collaborations / Defects
[Layer 5 — Runtime Guard]  Output Envelope Requirement (structured JSON summary + danh sách artifact ghi ra + explicit uncertainty/escalation rules)
```

### 5.2 Nguyên tắc thiết kế Prompt cho DeepSeek API (`deepseek-flash`) `[CONFIRMED]` + `[RECOMMENDED]`
1. **Thống nhất trên DeepSeek-V4.1-Flash (`deepseek-flash`):** Model đã gộp sẵn 2 chế độ **thinking** và **non-thinking** (điều khiển qua `thinking: {"type": "enabled" | "disabled"}` và `reasoning_effort: "none" | "low" | "high" | "max"`), đồng thời tối ưu mạnh KV/Prompt Caching cho ngữ cảnh dài. Do đó nền tảng dùng thống nhất 1 model ID `deepseek-flash` cho cả 4 Agent và chỉ điều chỉnh `reasoning_effort` theo độ phức tạp tác vụ.
2. **Ngôn ngữ Prompt bằng Tiếng Anh chuẩn kỹ thuật:** Toàn bộ 5 System Prompt lõi viết bằng tiếng Anh rõ ràng, mệnh lệnh dứt khoát, định nghĩa chính xác định dạng ID (`FR-NNN`, `US-NNN`, `AC-NNN`, `BR-NNN`, `ADR-NNN`, `MOD-NNN`, `TASK-NNN`, `TC-NNN`, `DEF-NNN`), trong khi nội dung tài liệu nghiệp vụ đầu ra có thể tuân theo ngôn ngữ yêu cầu người dùng (`project_language` trong `ProjectInput`).
3. **Không nhồi luật kiểm định vào lời nhắc thay cho mã xác định:** Prompt hướng dẫn Agent tạo cấu trúc hợp lệ để giảm tỷ lệ retry, nhưng **mọi điều kiện bắt buộc** (schema, ID traceability, quyền sửa tệp, pass test) đều được kiểm tra bằng mã Python/Docker bên ngoài mô hình.
4. **Chống tự suy diễn & chống tự duyệt:** Mỗi Agent prompt đều có phần `Explicit Prohibitions` và `When to Collaborate vs Proceed Independently` để Agent biết chính xác khi nào phải phát `CollaborationRequest`, khi nào đánh dấu `[ASSUMPTION]`, và khi nào báo `BLOCKED`.
5. **Tách biệt 5 Tệp Prompt độc lập:** Nội dung đầy đủ của **Global Platform System Prompt** và **4 Agent System Prompts** đã được tách sẵn thành 5 tệp độc lập tại `src/aidlc/definitions/data/prompts/` (`global.md`, `product.md`, `architecture.md`, `dev.md`, `qa.md`), kèm chỉ mục lắp ghép tại [SYSTEM_PROMPTS_SPECIFICATION.md](file:///D:/SDSV/agent-build/docs/SYSTEM_PROMPTS_SPECIFICATION.md).

---

## 6. Hợp đồng Đầu vào/Đầu ra của Agent (Agent Input/Output Contracts)

### 6.1 Hợp đồng Thực thi Chuẩn (Temporal Activity ↔ Harness Adapter) `[REUSED]` + `[RECOMMENDED]`

#### Example JSON: `AgentExecutionRequest` (`schema_version: "1.0.0"`)
```json
{
  "schema_version": "1.0.0",
  "execution_id": "wf-proj01-001:phase02:architecture:attempt-1",
  "idempotency_key": "8f3c2a1e9b7d4c05a123456789abcdef0123456789abcdef0123456789abcdef",
  "project_id": "proj-001",
  "workflow_id": "wf-proj01-001",
  "phase": "PHASE_02_ARCHITECTURE",
  "task_type": "DESIGN_ARCHITECTURE",
  "attempt": 1,
  "agent_id": "architecture-agent",
  "definition_revision": "c91f4d7b2a8e6f10123456789abcdef0123456789abcdef0123456789abcdef0",
  "prompt_bundle_revision": "a45e8c2d1f9b3a70123456789abcdef0123456789abcdef0123456789abcdef0",
  "llm_profile": {
    "provider": "deepseek",
    "base_url": "https://api.deepseek.com",
    "model": "deepseek-flash",
    "thinking": {
      "type": "enabled"
    },
    "reasoning_effort": "high",
    "max_output_tokens": 16384
  },
  "budget": {
    "max_input_tokens": 64000,
    "max_output_tokens": 16000,
    "max_tool_calls": 30,
    "timeout_seconds": 300
  },
  "capabilities": [
    "artifact.read",
    "artifact.write",
    "workspace.read",
    "collab.request"
  ],
  "workspace": {
    "workspace_id": "ws-wf-proj01-001",
    "root_path": "/workspaces/proj-001/wf-proj01-001/repo",
    "access_mode": "read_only",
    "allowed_write_paths": [],
    "base_commit_sha": "0000000000000000000000000000000000000000"
  },
  "context_refs": [
    {
      "artifact_id": "ART-REQ-001",
      "artifact_type": "requirements.md",
      "version": 2,
      "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
      "schema_id": "aidlc.requirements",
      "schema_version": "1.0.0",
      "loading_policy": "EAGER"
    },
    {
      "artifact_id": "ART-AC-001",
      "artifact_type": "acceptance-criteria.md",
      "version": 2,
      "sha256": "d4735e3a265e16eee03f59718b9b5d03019c07d8b6c51f90da3a666eec13ab35",
      "schema_id": "aidlc.acceptance-criteria",
      "schema_version": "1.0.0",
      "loading_policy": "FILTERED"
    },
    {
      "artifact_id": "ART-APPR-001",
      "artifact_type": "requirement-approval-manifest",
      "version": 1,
      "sha256": "4e07408562bedb8b60ce05c1decfe3ad16b72230967de01f640b7e4729b49fce",
      "schema_id": "aidlc.approval-manifest",
      "schema_version": "1.0.0",
      "loading_policy": "METADATA_ONLY"
    }
  ],
  "expected_outputs": [
    { "artifact_type": "architecture.md", "schema_id": "aidlc.architecture", "required": true },
    { "artifact_type": "architecture-decisions.md", "schema_id": "aidlc.architecture-decisions", "required": true },
    { "artifact_type": "module-design.md", "schema_id": "aidlc.module-design", "required": true },
    { "artifact_type": "api-contracts.yaml", "schema_id": "aidlc.api-contracts", "required": true },
    { "artifact_type": "database-design.md", "schema_id": "aidlc.database-design", "required": true },
    { "artifact_type": "technical-constraints.md", "schema_id": "aidlc.technical-constraints", "required": true }
  ],
  "collaboration_context": {
    "incoming_request": null,
    "prior_responses": []
  }
}
```

#### Example JSON: `AgentExecutionResult` (`schema_version: "1.0.0"`)
```json
{
  "schema_version": "1.0.0",
  "execution_id": "wf-proj01-001:phase02:architecture:attempt-1",
  "agent_id": "architecture-agent",
  "status": "SUCCEEDED",
  "reason_code": null,
  "error_message": null,
  "produced_artifacts": [
    {
      "artifact_id": "ART-ARCH-001",
      "artifact_type": "architecture.md",
      "version": 1,
      "sha256": "6b86b273ff34fce19d6b804eff5a3f5747ada4eaa22f1d49c01e52ddb7875b4b",
      "schema_id": "aidlc.architecture",
      "schema_version": "1.0.0",
      "content_uri": "blob://sha256/6b86b273ff34fce19d6b804eff5a3f5747ada4eaa22f1d49c01e52ddb7875b4b"
    }
  ],
  "collaboration_requests": [],
  "collaboration_response": null,
  "conflicts_detected": [],
  "workspace_changes": {
    "modified_files": [],
    "tree_sha256": null
  },
  "usage": {
    "prompt_tokens": 11420,
    "cached_prompt_tokens": 6200,
    "completion_tokens": 3890,
    "tool_calls": 4,
    "duration_ms": 18450
  },
  "harness_metadata": {
    "harness_name": "deepseek-harness-fork",
    "harness_commit": "abc1234",
    "session_id": "sess-9921"
  }
}
```

**Giá trị `status` hợp lệ:** `SUCCEEDED`, `NEEDS_COLLABORATION`, `BLOCKED`, `FAILED`.
- Nếu `status == "NEEDS_COLLABORATION"`: bắt buộc có ít nhất 1 `collaboration_requests` hợp lệ.
- Nếu `status in {"BLOCKED", "FAILED"}`: bắt buộc có `reason_code` (từ enum chuẩn Mục 13) và `error_message` không rỗng.
- Nếu `status == "SUCCEEDED"`: `reason_code` phải là `null` và mọi `expected_outputs` có `required: true` đã vượt qua kiểm định schema + cross-ref.

### 6.2 Bảng Hợp đồng Đầu vào / Đầu ra theo từng Agent `[CONFIRMED]` + `[RECOMMENDED]`

| Agent | Đầu vào bắt buộc (`EAGER` / `FILTERED`) | Đầu vào có điều kiện (`ON_DEMAND` / `SUMMARY`) | Đầu ra bắt buộc & Định dạng kiểm định | Quy ước định danh nội bộ (`PREFIX-NNN`) |
|---|---|---|---|---|
| **Product Agent** | `project-request.json` (ý tưởng ban đầu) | `human-feedback.json` (khi `CHANGES_REQUESTED`), `CollaborationResponse` từ Architecture/Dev/QA | `product-brief.md`, `requirements.md`, `user-stories.md`, `acceptance-criteria.md`, `business-rules.md` (5 Markdown Profiles có YAML front-matter) | `GOAL-NNN`, `FR-NNN`, `NFR-NNN`, `US-NNN`, `AC-NNN` (hoặc `US-NNN.AC-NN`), `BR-NNN` |
| **Architecture Agent** | `requirements.md`, `acceptance-criteria.md`, `business-rules.md`, `approval-manifest.json` (`METADATA_ONLY`) | `product-brief.md` (`SUMMARY`), `user-stories.md` (`FILTERED`), `CollaborationRequest` từ Dev/QA | `architecture.md`, `architecture-decisions.md`, `module-design.md`, `database-design.md`, `technical-constraints.md` (Markdown Profiles) + `api-contracts.yaml` (OpenAPI 3.1 YAML hợp lệ) | `ADR-NNN`, `MOD-NNN`, `API-NNN`, `DB-NNN`, `CON-NNN` (bắt buộc tham chiếu ngược `FR/NFR/BR`) |
| **Dev Agent** | `module-design.md`, `api-contracts.yaml`, `database-design.md`, `technical-constraints.md`, `acceptance-criteria.md` | `architecture.md` (`SUMMARY`), `defect-report.md` (khi vòng sửa lỗi QA), `CollaborationResponse` từ Architecture, mã nguồn hiện tại (`ON_DEMAND`) | Source code & Unit tests (trong workspace), `implementation-report.md`, `task-status.md`, `technical-debt.md` (Markdown Profiles) + `build-unit-evidence.json` (do Sandbox Activity sinh) | `TASK-NNN`, `DEBT-NNN` (ánh xạ tới `US-NNN`, `MOD-NNN`, `DEF-NNN`) |
| **QA Agent** | `requirements.md`, `acceptance-criteria.md`, `business-rules.md`, `api-contracts.yaml`, `implementation-report.md` | `architecture.md` (`SUMMARY`), `test-plan.md` / `test-cases.md` (vòng retest), source tree (`ON_DEMAND`, **read-only**) | `test-plan.md`, `test-cases.md`, `defect-report.md`, `test-results.md`, `qa-report.md` (Markdown Profiles + `qa-verdict.json` kèm bằng chứng chạy test từ Docker Sandbox) | `TC-NNN` (ánh xạ `AC-NNN`), `DEF-NNN` (mức `CRITICAL/HIGH/MEDIUM/LOW`, kèm bước tái hiện & expected/actual) |

---

## 7. Giao thức Cộng tác liên Agent (Inter-Agent Collaboration Protocol)

### 7.1 Nguyên tắc cốt lõi `[CONFIRMED]` + `[REUSED]`
1. **Không chat tự do:** Mọi trao đổi liên Agent đều là một giao dịch có cấu trúc (`CollaborationRequest` → `CollaborationResponse`) do **Temporal Workflow** điều phối và lưu vết trong **Artifact Store**.
2. **Hỗ trợ luồng chính, không thay thế luồng chính:** Collaboration chỉ chạy dưới dạng nhánh con bị chặn giới hạn (`max_hops = 1`, không cho phép đệ quy A → B → C; `max_collaborations_per_phase = 3`; `max_questions_per_request = 5`).
3. **Khi nào CẦN cộng tác vs Khi nào tự tiến hành độc lập:**
   - **CẦN cộng tác:** (a) Thiếu thông tin nghiệp vụ/kỹ thuật làm tắc quyết định thiết kế hoặc kiểm thử; (b) Phát hiện mâu thuẫn giữa 2 artifact đã ban hành (ví dụ `api-contracts.yaml` trái với `business-rules.md`); (c) Yêu cầu có ràng buộc kỹ thuật trọng yếu cần thẩm định khả thi trước khi chốt MVP; (d) QA phát hiện lỗi cần gửi `defect-report` có cấu trúc cho Dev.
   - **TIẾN HÀNH ĐỘC LẬP:** (a) Câu trả lời đã có sẵn trong các artifact hiện hành; (b) Quyết định cục bộ hoàn toàn nằm trong phạm vi chuyên môn của Agent (ví dụ chọn tên hàm nội bộ, cấu trúc test helper) — chỉ cần ghi nhận vào `architecture-decisions.md` hoặc `implementation-report.md`; (c) Giả định không chặn (non-blocking) có thể ghi nhãn rõ `[ASSUMPTION]` và giữ nguyên trong phạm vi đã duyệt.
4. **Cơ chế phân xử mâu thuẫn (Conflict Resolution Hierarchy):**
   - `Approved Requirements (Phase 01)` **>** `Architecture Decisions (Phase 02)` **>** `Implementation / Test Details (Phase 03)`.
   - Nếu Collaboration trong Phase 02/03 phát hiện **mâu thuẫn không thể giải quyết nếu không thay đổi Approved Requirements**, hệ thống **CẤM** Agent tự sửa yêu cầu đã duyệt — phải ghi `ConflictRecord` và chuyển Workflow sang `NEEDS_INTERVENTION` để con người quyết định (vì Phase 01 là cổng duyệt duy nhất của con người).

### 7.2 Hợp đồng JSON Cộng tác (`CollaborationContract`) `[CONFIRMED]`

```json
{
  "schema_version": "1.0.0",
  "collaboration_id": "COLLAB-wf001-P02-01",
  "workflow_id": "wf-proj01-001",
  "phase": "PHASE_02_ARCHITECTURE",
  "requesting_agent": "architecture-agent",
  "receiving_agent": "product-agent",
  "hop_depth": 1,
  "blocking": true,
  "status": "RESOLVED",
  "reason": "Ambiguity in FR-004 and BR-002 regarding concurrent inventory reservation expiry.",
  "context_references": [
    {
      "artifact_id": "ART-REQ-001",
      "artifact_type": "requirements.md",
      "version": 2,
      "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
      "section_hint": "FR-004"
    },
    {
      "artifact_id": "ART-BR-001",
      "artifact_type": "business-rules.md",
      "version": 2,
      "sha256": "f5ca38f748a1d6eaf726b8a42fb575c3c71f1864a8143301782de13da2d9202b",
      "section_hint": "BR-002"
    }
  ],
  "specific_questions": [
    {
      "question_id": "Q-001",
      "question": "When two users order the last item simultaneously, should the reservation lock expire after 5 minutes or 15 minutes?",
      "options": ["5 minutes", "15 minutes", "No pre-checkout lock; fail at payment"]
    }
  ],
  "expected_response_format": {
    "type": "structured_answers_and_decision",
    "requires_scope_impact_flag": true
  },
  "response": {
    "answers": [
      {
        "question_id": "Q-001",
        "answer": "Use a 15-minute reservation lock; release automatically if checkout is not completed.",
        "changes_approved_scope": false,
        "citations": ["FR-004", "BR-002"]
      }
    ],
    "responded_at": "2026-12-29T16:15:00Z"
  },
  "resulting_decision": {
    "decision_id": "DEC-003",
    "summary": "Adopt 15-minute optimistic reservation TTL without altering MVP scope.",
    "authoritative_owner": "product-agent",
    "conflict_status": "NONE"
  },
  "related_artifacts": [
    "ART-REQ-001@v2",
    "ART-BR-001@v2",
    "ART-ADR-001@v1"
  ]
}
```

### 7.3 Biểu đồ Tuần tự Cộng tác liên Agent (Mermaid Sequence Diagram) `[CONFIRMED]`

```mermaid
sequenceDiagram
    participant WF as AiDlcCycleWorkflow (Temporal)
    participant ReqAct as Activity: Run Requesting Agent
    participant Arch as Architecture Agent (Harness)
    participant ResAct as Activity: Run Receiving Agent
    participant Prod as Product Agent (Harness)
    participant Store as ArtifactStore & DB

    WF->>ReqAct: execute(architecture-agent, context_refs)
    ReqAct->>Arch: invoke via HarnessAdapter
    Arch-->>ReqAct: status=NEEDS_COLLABORATION + CollaborationRequest(to=product-agent, Q-001)
    ReqAct->>Store: persist CollaborationRequest (status=OPEN)
    ReqAct-->>WF: {status: NEEDS_COLLABORATION, collaboration_id}

    Note over WF: Kiểm tra budget: collab_count < 3 & hop_depth == 1
    WF->>ResAct: resolve_collaboration(product-agent, collaboration_id)
    ResAct->>Store: load scoped context_refs + CollaborationRequest
    ResAct->>Prod: invoke via HarnessAdapter (mode=COLLAB_RESPOND, hop_depth=1, collab.request DISABLED)
    Prod-->>ResAct: CollaborationResponse(answers, changes_approved_scope=false, resulting_decision)
    ResAct->>Store: persist CollaborationRecord (status=RESOLVED) + DecisionRecord
    ResAct-->>WF: {status: RESOLVED, changes_approved_scope: false, record_ref}

    alt changes_approved_scope == true (trong Phase 02/03)
        WF->>WF: Transition -> NEEDS_INTERVENTION (Không tự sửa Approved Requirements)
    else changes_approved_scope == false
        WF->>ReqAct: re-execute(architecture-agent, context_refs + collaboration_response_ref)
        ReqAct->>Arch: invoke with resolved decision
        Arch-->>ReqAct: status=SUCCEEDED + Architecture Artifacts
        ReqAct->>Store: publish_batch(artifacts)
        ReqAct-->>WF: {status: SUCCEEDED}
    end
```

---

## 8. Kiến trúc Quản lý Ngữ cảnh (Context Management Architecture)

### 8.1 Mục tiêu & Chiến lược chống Context Rot `[REUSED]` + `[RECOMMENDED]`
Kế thừa nguyên tắc đã kiểm chứng từ `PROJECT_CONTEXT_SPECIFICATION.md` (và khắc phục lỗi `RT-002` của hệ thống cũ bằng cách nối dây `effective_loading` ngay từ ngày đầu):
- **Không bao giờ bơm toàn bộ dự án hay toàn bộ lịch sử hội thoại** vào prompt của Agent.
- **Lọc xác định theo ID & vai trò tham chiếu (Deterministic ID/Section Filtering)** trước khi cân nhắc bất kỳ cơ chế RAG/vector nào (không đưa Vector DB vào MVP).
- **Fail-Closed Budget:** Nếu ngữ cảnh bắt buộc sau khi áp dụng chính sách nạp vẫn vượt `budget.max_input_tokens`, hệ thống chặn ngay với `CONTEXT_BUDGET_EXCEEDED` và đề nghị tách batch/task, **tuyệt đối không tự cắt xén âm thầm**.

### 8.2 Chính sách Nạp Ngữ cảnh 5 Mức (`LoadingPolicy`) `[REUSED]`

| Chính sách | Dữ liệu bơm vào Prompt | Khi nào áp dụng | Chi phí Token |
|---|---|---|---|
| `EAGER` | Toàn bộ nội dung artifact | Artifact đầu vào trực tiếp, bắt buộc để hoàn thành task hiện tại (vd: `requirements.md` cho Architecture Agent; `defect-report.md` cho Dev Agent) | Cao |
| `FILTERED` | Chỉ các mục/section khớp ID (`FR-001..005`, `MOD-002`, `API-*`) do Context Builder trích xuất xác định | Khi thực thi theo từng module/task hoặc sửa lỗi theo danh sách `DEF-NNN` | Trung bình |
| `SUMMARY` | Tóm tắt cấu trúc (YAML front-matter + danh sách tiêu đề H2 + bảng ID định nghĩa) | Artifact tham khảo chéo (vd: `product-brief.md` khi đang viết `database-design.md`) | Thấp |
| `METADATA_ONLY` | Chỉ truyền `{artifact_id, version, sha256, status}` — **0 byte nội dung** | Các bản ghi thẩm quyền (`approval-manifest`, `gate-evidence`) vốn được mã xác định kiểm chứng bên ngoài LLM | Rất thấp |
| `ON_DEMAND` | Truyền mục lục file/artifact; Agent đọc mục tiêu cụ thể thông qua tool đọc có kiểm soát của Harness | Mã nguồn trong workspace (`repo/`), nhật ký test dài | Theo nhu cầu |

### 8.3 Sơ đồ Luồng Dữ liệu Ngữ cảnh (Mermaid Data Flow Diagram) `[RECOMMENDED]`

```mermaid
flowchart LR
    Req["Activity Input\n(workflow_id, phase, agent_id, task_type)"] --> CB["Context Builder"]
    Reg["YAML Registry\n(Agent & Task Input Rules)"] --> CB
    DB[("Domain DB\n(Artifact Metadata & Active Versions)")] --> CB
    CB --> StaleCheck{"Any Required Input\nSTALE or MISSING?"}
    StaleCheck -- Yes --> Block1["Return BLOCKED\n(STALE_ARTIFACT / INPUT_UNAVAILABLE)"]
    StaleCheck -- No --> Loader["Policy Loader\n(effective_loading per ref)"]
    Blob[("Blob Storage\n(SHA-256 Verified Read)")] --> Loader
    Loader --> Filter["Deterministic Section/ID Filter\n(Markdown H2 / YAML / OpenAPI)"]
    Filter --> Budget{"Estimated Tokens <=\nmax_input_tokens?"}
    Budget -- No --> Block2["Return BLOCKED\n(CONTEXT_BUDGET_EXCEEDED)"]
    Budget -- Yes --> PromptAsm["5-Layer Prompt Assembler\n(Stable Prefix + Scoped Context)"]
    PromptAsm --> Adapter["HarnessAdapter.execute()"]
```

---

## 9. Kiến trúc Quản lý Artifact (Artifact Management Architecture)

### 9.1 Mô hình Siêu dữ liệu Chuẩn (`ArtifactMetadata`) `[CONFIRMED]` + `[REUSED]`
Mỗi phiên bản artifact là **bất biến (immutable)** — mọi cập nhật tạo `version = previous_version + 1` và liên kết `supersedes_artifact_id`, giữ nguyên lịch sử audit.

| Trường | Kiểu | Mô tả |
|---|---|---|
| `artifact_id` | `UUID` / `str` | Định danh duy nhất của bản ghi phiên bản artifact |
| `project_id` | `UUID` | Dự án sở hữu |
| `workflow_id` | `str` | Temporal workflow execution ID tạo ra artifact |
| `artifact_key` | `str` | Tên logic ổn định trong dự án (vd: `requirements.md`, `api-contracts.yaml`) |
| `version` | `int (>=1)` | Số phiên bản tăng đơn điệu theo `(project_id, workflow_id, artifact_key)` |
| `artifact_type` | `enum` | `PRODUCT_BRIEF`, `REQUIREMENTS`, `USER_STORIES`, `ACCEPTANCE_CRITERIA`, `BUSINESS_RULES`, `ARCHITECTURE`, `ADR`, `MODULE_DESIGN`, `API_CONTRACTS`, `DATABASE_DESIGN`, `TECHNICAL_CONSTRAINTS`, `IMPLEMENTATION_REPORT`, `TASK_STATUS`, `TECHNICAL_DEBT`, `TEST_PLAN`, `TEST_CASES`, `DEFECT_REPORT`, `TEST_RESULTS`, `QA_REPORT`, `COLLABORATION_RECORD`, `APPROVAL_MANIFEST`, `EXECUTION_REPORT` |
| `created_by` | `str` | `product-agent \| architecture-agent \| dev-agent \| qa-agent \| human \| system` |
| `status` | `enum` | `DRAFT`, `VALIDATED`, `APPROVED`, `STALE`, `SUPERSEDED`, `ARCHIVED` |
| `schema_id` / `schema_version` | `str` | Định danh lược đồ kiểm định (`aidlc.requirements@1.0.0`) |
| `sha256` | `char(64)` | Hash nội dung để kiểm chứng toàn vẹn khi đọc/ghi |
| `content_uri` | `str` | Đường dẫn tới `BlobStorage` (`blob://sha256/<digest>`) |
| `dependencies` | `list[ArtifactRef]` | Danh sách `(artifact_id, version, sha256)` đầu vào dùng để sinh artifact này |
| `idempotency_key` | `str` | Khóa chống ghi trùng khi Temporal Activity retry |
| `created_at` | `timestamptz` | Thời điểm tạo (UTC) |

### 9.2 Vòng đời Artifact & Cơ chế Phát hiện Artifact Lỗi thời (`STALE`) `[CONFIRMED]` + `[REUSED]`

```mermaid
stateDiagram-v2
    [*] --> DRAFT: Agent produces content
    DRAFT --> VALIDATED: Schema + Cross-Ref Validator passes
    DRAFT --> SUPERSEDED: Newer attempt replaces invalid draft
    VALIDATED --> APPROVED: Phase 01 Human Approval Gate (Requirements bundle only)
    VALIDATED --> STALE: Upstream dependency changed to newer version
    APPROVED --> SUPERSEDED: Human CHANGES_REQUESTED creates v+1
    APPROVED --> STALE: Exceptional requirement update invalidates downstream
    VALIDATED --> SUPERSEDED: Re-generated after collaboration / defect fix
    STALE --> SUPERSEDED: Downstream agent regenerates against latest upstream
    VALIDATED --> ARCHIVED: Workflow completed & delivered
    APPROVED --> ARCHIVED: Workflow completed & delivered
```

**Thuật toán Phát hiện & Lan truyền `STALE` (`ArtifactManager.mark_downstream_stale`):**
1. Mọi artifact lưu danh sách `dependencies` trong bảng quan hệ `artifact_dependencies(artifact_id, depends_on_artifact_id, depends_on_key, depends_on_version)`.
2. Khi một artifact gốc (đặc biệt nhóm Phase 01: `requirements.md`, `acceptance-criteria.md`, `business-rules.md`) xuất bản `version = N+1`:
   - Bản `version = N` chuyển sang `SUPERSEDED`.
   - Truy vấn đồ thị ngược (recursive CTE trên `artifact_dependencies`) tìm toàn bộ artifact downstream đang ở trạng thái `VALIDATED` mà còn phụ thuộc vào `version <= N` và đánh dấu đồng loạt sang `STALE` trong cùng transaction DB.
3. Trước khi chạy bất kỳ Agent hoặc Delivery Gate nào, `ContextBuilder` và `DeliveryValidator` kiểm tra **không tồn tại artifact bắt buộc nào ở trạng thái `STALE`**; nếu có, tự động lên lịch tái tạo artifact bị `STALE` (hoặc chặn với `STALE_ARTIFACT_DETECTED`).

### 9.3 Lưu trữ Blob Đa nền tảng (`BlobStorage` — Khắc phục lỗi Windows của dự án cũ) `[REUSED]` + `[RECOMMENDED]`
- Định nghĩa giao diện trừu tượng `BlobStorage` (`put_if_absent(sha256, bytes) -> uri`, `get_verified(uri, expected_sha256) -> bytes`).
- **LocalFSBlobStorage (MVP single-host Docker/Windows/Linux):** Ghi tệp tạm cùng thư mục → `flush()` + `os.fsync(fd)` → `os.replace()` (atomic trên cả Windows và POSIX, **không gọi `os.open(dir, O_RDONLY)` trên Windows**, chỉ `fsync` thư mục khi `os.name == "posix"`).
- **S3BlobStorage (Sẵn sàng mở rộng multi-worker):** Hoán đổi qua cấu hình môi trường (`STORAGE_BACKEND=local|s3`) mà không sửa code nghiệp vụ.

### 9.4 Kiểm định Nội dung 3 Tầng (Artifact Validation Pipeline) `[REUSED]`
1. **Tầng 1 — Ownership & Envelope:** Kiểm tra `created_by == owner_agent(artifact_type)`, `sha256`, `schema_id@schema_version`, và tính hợp lệ của `dependencies`.
2. **Tầng 2 — Structural Schema:**
   - Markdown artifacts: kiểm tra YAML front-matter (`artifact_key`, `schema`, `version`), các section H2 bắt buộc đúng thứ tự, định dạng ID `PREFIX-NNN` duy nhất.
   - `api-contracts.yaml`: kiểm tra parse YAML (cấm duplicate key) + validate theo đặc tả OpenAPI 3.1/3.0.
   - JSON artifacts (`collaboration`, `approval-manifest`, `qa-verdict`, `execution-report`): kiểm tra JSON Schema Draft 2020-12 (`additionalProperties: false`, cấm external `$ref`, cấm duplicate key/`NaN`/`Infinity`) + Pydantic v2.
3. **Tầng 3 — Cross-Reference Integrity (`validate_cross_references`):**
   - `acceptance-criteria.md` (`AC-NNN`) phải bao phủ mọi `US-NNN` và tham chiếu `FR/NFR/BR` tồn tại.
   - `architecture.md` / `module-design.md` / `api-contracts.yaml` phải ánh xạ về `FR/NFR` đã duyệt.
   - `test-cases.md` (`TC-NNN`) phải bao phủ 100% `AC-NNN` đã duyệt (hoặc ghi rõ lý do loại trừ hợp lệ nếu không thể tự động hóa).
   - `defect-report.md` (`DEF-NNN`) phải trích dẫn `TC-NNN` và `AC-NNN` tương ứng.

---

## 10. Thiết kế Temporal Workflow (Temporal Workflow Design)

### 10.1 Máy Trạng thái tổng thể của `AiDlcCycleWorkflow` (Mermaid State/Workflow Diagram) `[CONFIRMED]`

```mermaid
flowchart TD
    START(("Start Workflow\n(project_id, idea_input)")) --> INIT["Initialize Workspace & Project Input\n(Activity: init_workspace)"]
    INIT --> P01["PHASE 01: Product & Requirement Discovery\n(Activity: run_product_agent\n+ bounded collaboration loop)"]
    P01 --> P01_VAL{"Deterministic Validation\n(5 Artifacts + Cross-Refs)?"}
    P01_VAL -- "Fail (attempt < 3)" --> P01
    P01_VAL -- "Fail (attempt >= 3)" --> NI["NEEDS_INTERVENTION\n(Exceptional Failure State)"]
    P01_VAL -- Pass --> WAIT["AWAITING_REQUIREMENTS_APPROVAL\n(ONLY Human Approval Gate)\nTemporal wait_condition + @update submit_approval"]

    WAIT -- "CHANGES_REQUESTED\n(rev < max_req_revisions=3)" --> MARK_STALE["Mark Prior Artifacts SUPERSEDED\n+ Bind Human Feedback"]
    MARK_STALE --> P01
    WAIT -- "CHANGES_REQUESTED\n(rev >= 3)" --> NI
    WAIT -- "APPROVED\n(Exact Manifest SHA-256 Matched)" --> P02

    P02["PHASE 02: Architecture\n(Activity: run_architecture_agent\n+ bounded collaboration loop)"] --> P02_VAL{"Deterministic Validation\n(6 Artifacts + OpenAPI + Cross-Refs)?"}
    P02_VAL -- "Fail (attempt < 3)" --> P02
    P02_VAL -- "Fail (attempt >= 3)" --> NI
    P02_VAL -- "Pass (No Human Gate)" --> P03_DEV

    subgraph P03["PHASE 03: Construction (Bounded Dev <-> QA Loop, max_cycles=3)"]
        P03_DEV["Activity: run_dev_agent\n(Decompose Tasks, Implement Code & Unit Tests)"] --> P03_BUILD{"Activity: run_docker_build_and_unit_tests"}
        P03_BUILD -- "Fail (dev_fix < 3)" --> P03_DEV
        P03_BUILD -- "Fail (dev_fix >= 3)" --> NI
        P03_BUILD -- Pass --> P03_QA["Activity: run_qa_agent\n(Design/Update QA Tests + Execute in Isolated Docker)"]
        P03_QA --> P03_EVAL{"Deterministic QA Gate\n(All Critical/High DEF == 0 &\nRequired Tests Passed on Same Tree SHA)?"}
        P03_EVAL -- "Fail (qa_cycle < 3)\nPublish defect-report.md" --> P03_DEV
        P03_EVAL -- "Fail (qa_cycle >= 3)" --> NI
    end

    P03_EVAL -- "Pass (No Human Gate)" --> P04
    subgraph P04["PHASE 04: Delivery (Fully Automated, Deterministic)"]
        D1["Activity: verify_final_gate_and_artifacts\n(Same Tree SHA, No STALE, All Reports Present)"] --> D2["Activity: validate_and_commit_git\n(Clean Check, Secret Scan, Conventional Commit)"]
        D2 --> D3["Activity: generate_execution_report\n(execution-report.md + Summary JSON)"]
    end
    D3 --> DONE(("COMPLETED"))

    NI -- "@signal resume_after_intervention\n(with recovery action)" --> P01
    NI -- "@signal abort_workflow" --> ABORTED(("ABORTED"))
```

### 10.2 Hợp đồng Giao tiếp Temporal (Signals, Updates, Queries) `[CONFIRMED]` + `[REUSED]`
- **Workflow ID chuẩn:** `aidlc-{project_id}-{cycle_seq}` (bảo đảm duy nhất theo nghiệp vụ).
- **`@workflow.query get_status() -> WorkflowProgress`:** Trả về `{workflow_id, phase, status, current_activity, pending_approval_manifest, dev_qa_cycle, collaboration_count, intervention_reason, last_error_code}` — tuyệt đối không chứa nội dung artifact lớn.
- **`@workflow.update submit_requirement_approval(payload) -> ApprovalAck`:**
  - *Kiểm tra đồng bộ replay-safe:* Chỉ chấp nhận khi `self.status == "AWAITING_REQUIREMENTS_APPROVAL"`, `payload.manifest_sha256 == self.pending_approval_manifest.sha256` (chống stale approval), `decision in {"APPROVED", "CHANGES_REQUESTED"}`, `reviewer` khác rỗng, và `CHANGES_REQUESTED` bắt buộc kèm `feedback_artifact_ref`.
  - Trả `{accepted: true}` hoặc `{accepted: false, reason: "..."}` ngay cho API caller.
- **`@workflow.signal resume_intervention(action)` & `@workflow.signal abort(reason)`:** Chỉ có hiệu lực khi `self.status == "NEEDS_INTERVENTION"`, cho phép kỹ sư khôi phục từ điểm lỗi (ví dụ sau khi nạp lại quota DeepSeek API hoặc giải quyết mâu thuẫn requirement) hoặc hủy sạch workflow.

### 10.3 Luồng Thực thi Temporal & Chính sách Timeout/Heartbeat (`[CONFIRMED]` + `[RECOMMENDED]`)

| Activity | Timeout (`start_to_close`) | Heartbeat Timeout | Infra Retry (`maximum_attempts`) | Non-Retryable Errors |
|---|---|---|---|---|
| `init_workspace` | 2 phút | — | 3 | `INVALID_PROJECT_INPUT`, `WORKSPACE_PERMISSION_ERROR` |
| `run_agent_task` (Product/Arch/Dev/QA) | 15 phút | 60 giây | 3 (chỉ cho lỗi transient API/mạng) | `CONTEXT_BUDGET_EXCEEDED`, `INVALID_SCHEMA`, `NOT_AUTHORIZED`, `HARNESS_FATAL` |
| `run_collaboration_response` | 5 phút | 60 giây | 3 | `COLLAB_BUDGET_EXCEEDED`, `MAX_HOPS_EXCEEDED` |
| `validate_phase_artifacts` | 2 phút | — | 2 | `SCHEMA_VALIDATION_FAILED`, `CROSS_REF_FAILED`, `STALE_ARTIFACT` |
| `run_docker_build_and_tests` | 10 phút | 30 giây | 2 (chỉ lỗi Docker daemon transient) | `BUILD_FAILED`, `UNIT_TEST_FAILED`, `QA_TEST_FAILED` (trả về kết quả có cấu trúc thay vì raise) |
| `validate_and_commit_git` | 3 phút | — | 2 | `GIT_DIRTY_UNEXPECTED`, `SECRET_LEAK_DETECTED`, `GIT_COMMIT_REJECTED` |
| `sync_workflow_projection` | 30 giây | — | 5 | — |

**Quy tắc Vàng về Determinism (`[CONFIRMED]`):**
- `AiDlcCycleWorkflow` tuyệt đối **không** dùng `datetime.now()`, `uuid.uuid4()`, `random`, đọc file, gọi HTTP hay import `sqlalchemy`/`docker`/`subprocess`. Dùng `workflow.now()`, `workflow.uuid4()`, và `workflow.patched(...)` cho mọi thay đổi tương thích ngược.
- Mọi kết quả lỗi nghiệp vụ (build fail, test fail, invalid output, collaboration needed) được trả về dưới dạng **typed result object** thay vì ném exception để Temporal không retry mù quáng cùng một đầu vào lỗi.

---

## 11. Kiến trúc Tích hợp Harness (Harness Integration Architecture)

### 11.1 Biên tách giữa AI-DLC và Forked DeepSeek Harness `[CONFIRMED]`

```mermaid
flowchart LR
    Act["Temporal Activity:\nrun_agent_task"] --> Adapter["HarnessAdapter Interface\n(Python Protocol)"]
    Adapter --> Impl["DeepSeekHarnessAdapter\n(Adapter duy nhất cho MVP)"]
    Adapter -. "Chỉ dùng cho Unit/CI Test" .-> Fix["FixtureHarnessAdapter\n(Deterministic Mock)"]
    Impl --> Transport["Process / Local IPC Boundary\n(Subprocess + Structured JSON I/O\n+ Cancellation + Heartbeat)"]
    Transport --> Fork["Forked deepseek-ai/deepseek-harness (dsh)\n(Node/TS + Cordis Plugins, --profile headless,\nAgent Loop, Session, Native Tools)"]
    Fork --> DS["DeepSeek API (https://api.deepseek.com)\nModel: deepseek-flash (V4.1-Flash Unified Thinking/Non-Thinking)"]
    Fork --> ScopedWS["Scoped Workspace Mount\n(Allowed Paths Policy)"]
```

### 11.2 Giao diện Chuẩn `HarnessAdapter` (`[RECOMMENDED]` + `[REUSED]`)
```python
class HarnessAdapter(Protocol):
    async def health_check(self) -> HarnessCapabilities: ...
    async def execute(
        self,
        request: AgentExecutionRequest,
        on_heartbeat: Callable[[HeartbeatProgress], Awaitable[None]],
        cancel_event: asyncio.Event,
    ) -> AgentExecutionResult: ...
```

**Trách nhiệm bắt buộc của `DeepSeekHarnessAdapter`:**
1. **Ẩn chi tiết riêng của Harness:** Dịch `AgentExecutionRequest` (system prompt 5 lớp, danh sách context refs đã giải nén vào thư mục chỉ đọc tạm của attempt, capability allowlist, workspace root, model profile) thành cấu hình đầu vào của Forked Harness.
2. **Bảo toàn vòng đời tiến trình con & Cancellation:** Theo dõi tiến trình con của Harness, phát `on_heartbeat` định kỳ về Temporal Activity (`activity.heartbeat(...)`) chỉ mang tiến độ gọn (số bước/số tool call, không mang nội dung prompt); khi Temporal timeout hoặc cancel, gửi `SIGTERM` → chờ grace period → `SIGKILL` toàn bộ process group để tránh tiến trình zombie ghi đè workspace.
3. **Chuẩn hoá kết quả & Kiểm định cục bộ:** Trích xuất các artifact do Harness tạo ra, kiểm tra danh sách tệp thay đổi so với `allowed_write_paths`, chuẩn hóa `usage` token và ánh xạ lỗi riêng của DeepSeek/Harness sang enum `ReasonCode` của nền tảng.
4. **Hỗ trợ kiểm thử không tốn LLM (`[REUSED]`):** Cung cấp `FixtureHarnessAdapter` cài cùng `HarnessAdapter` Protocol để kiểm thử toàn bộ Temporal Workflow, Collaboration, Approval Gate và Dev↔QA loop mà không gọi DeepSeek API.

### 11.3 Kho Nguồn Fork & Danh mục Kiểm chứng PoC cho `deepseek-ai/deepseek-harness` (`dsh`) `[CONFIRMED]`
- **Kho mã nguồn fork đã chốt:** `https://github.com/deepseek-ai/deepseek-harness.git` (giấy phép MIT, viết bằng TypeScript/Node.js quản lý qua `pnpm`, kiến trúc plugin **Cordis** *"everything-is-a-plugin"*, có sẵn chế độ CLI `--profile headless` chạy single-shot xuất kết quả ra `stdout`, log/reasoning ra `stderr` và trả exit code `0/1`, hỗ trợ tùy biến qua `--patch <path>` hoặc custom profile).
- **Chính sách Model đã chốt:** Dùng thống nhất **DeepSeek-V4.1-Flash** (`model: "deepseek-flash"`, `base_url: "https://api.deepseek.com"`), điều chỉnh suy luận qua `thinking: {"type": "enabled" | "disabled"}` và `reasoning_effort` (`"none" | "low" | "high" | "max"`).

Trước khi khóa code `DeepSeekHarnessAdapter` tại M0, đội ngũ chạy PoC cục bộ trên máy Windows (gọi trực tiếp DeepSeek API) để kiểm chứng thực tế 8 hạng mục sau trên bản fork `deepseek-harness`:
1. **Khởi chạy `dsh --profile headless` trên Windows/Docker:** Kiểm chứng quy trình build (`pnpm install && pnpm run build`), gọi subprocess non-interactive từ Python Worker, và tách bạch `stdout` (kết quả JSON/text cuối) với `stderr` (reasoning deltas & lỗi).
2. **Nạp System Prompt 5 lớp & Custom Profile/Plugin Cordis:** Kiểm chứng cơ chế truyền `prompts/global.md` + Role Prompt qua custom profile hoặc `--patch <path>` của Cordis mà không cần sửa sâu lõi upstream.
3. **Bật/tắt Tool theo Capability Allowlist:** Kiểm chứng việc cấu hình plugin tool của Cordis để tắt hoàn toàn `write_file`/`shell` cho `product-agent` và `architecture-agent`, khóa ghi ngoài `tests/qa/` cho `qa-agent` (kết hợp lớp bảo vệ OS/Docker bên ngoài).
4. **Hành vi `deepseek-flash` (Thinking vs Non-Thinking):** Kiểm chứng tool calling, JSON output, `reasoning_effort` (`low`/`high`/`max`), xử lý `429 Rate Limit`, timeout, và xác nhận bỏ qua `temperature` khi `thinking.type = "enabled"`.
5. **Báo cáo thống kê Token & Cache Hit:** Kiểm chứng khả năng trích xuất `prompt_tokens`, `prompt_cache_hit_tokens`, `completion_tokens` (bao gồm reasoning tokens) từ output/plugin của `dsh` để lưu vào `execution_attempts.usage_metrics`.
6. **Cô lập `DEEPSEEK_API_KEY`:** Đảm bảo `DEEPSEEK_API_KEY` chỉ tồn tại trong tiến trình `dsh` gọi API, tuyệt đối không bị kế thừa vào shell environment khi `dev-agent`/`qa-agent` chạy lệnh build/test.
7. **Hủy tiến trình sạch (`SIGTERM`/Cancel trên Windows & Linux):** Kiểm chứng `process_guard.py` chấm dứt toàn bộ cây tiến trình Node/`dsh` khi Temporal Activity timeout hoặc bị cancel.
8. **Chặn giới hạn nội bộ (`max_tool_calls` / `max_turns`):** Kiểm chứng cơ chế cấu hình hoặc Cordis hook giới hạn số lượt gọi tool tối đa trong 1 task của `dsh`.

---

## 12. Quản lý Workspace và Git (Workspace and Git Management)

### 12.1 Cấu trúc Thư mục Cô lập theo Workflow `[CONFIRMED]` + `[RECOMMENDED]`
Mỗi lần chạy Workflow được cấp một thư mục gốc hoàn toàn độc lập (cấu hình qua `AIDLC_WORKSPACES_ROOT`, tương thích cả Windows host local như `D:\aidlc-data\workspaces` lẫn Linux container `/var/lib/aidlc/workspaces`):
```text
/var/lib/aidlc/workspaces/
└── <project_id>/
    └── <workflow_id>/
        ├── repo/                     # Working tree Git duy nhất của sản phẩm đầu ra
        │   ├── src/                  # Mã nguồn production (CHỈ dev-agent được ghi)
        │   ├── tests/
        │   │   ├── unit/             # Unit tests (dev-agent sở hữu)
        │   │   └── qa/               # Automated QA tests (CHỈ qa-agent được ghi)
        │   └── docs/                 # Bản xuất gọn các artifact cuối ở Phase 04 (do Delivery Activity ghi)
        ├── .aidlc-runtime/           # Nằm NGOÀI repo/ (không bao giờ được git add)
        │   ├── lock.json             # Fencing lock: {owner_activity_id, fencing_token, expires_at}
        │   ├── context/<attempt_id>/ # Snapshot chỉ đọc các artifact đầu vào cho attempt hiện tại
        │   └── qa-sandbox/           # Bản sao/mount cô lập cho QA chạy kiểm thử
        └── artifacts-stage/          # Vùng đệm đầu ra của Agent trước khi validator duyệt & ghi BlobStorage
```

### 12.2 Quyền sở hữu Tệp & Chống Ghi đồng thời `[CONFIRMED]`
1. **Mutual Exclusion bằng Temporal + Fencing Lock:**
   - Trong Phase 03, Temporal thực thi `Dev` và `QA` **tuần tự nghiêm ngặt** — không bao giờ có 2 Agent ghi cùng `repo/` tại một thời điểm.
   - Ngoài ra, mỗi Activity trước khi mở workspace phải giành khóa fencing (`workspace_leases` trong PostgreSQL với `fencing_token` tăng đơn điệu); nếu một worker cũ bị treo rồi tỉnh lại sau khi Temporal retry trên worker mới, `fencing_token` cũ bị từ chối ngay (`WORKSPACE_CONFLICT`).
2. **Phân quyền ghi cứng theo Agent (thực thi ở Adapter + Docker Mount):**
   - `product-agent`: **Không mount `repo/`** (chỉ ghi vào `artifacts-stage/`).
   - `architecture-agent`: Mount `repo/` ở chế độ **read-only** (nếu có mã nguồn nền); chỉ ghi `artifacts-stage/`.
   - `dev-agent`: Ghi được `repo/` (trừ `.git/` và `tests/qa/`). **Cấm sửa `tests/qa/`** để không thể gian lận test của QA!
   - `qa-agent`: Mount `repo/src/` và `repo/tests/unit/` ở chế độ **read-only**; chỉ được quyền ghi vào `repo/tests/qa/` và `artifacts-stage/`.
3. **Cô lập môi trường chạy Test (Test Workspace Isolation):**
   - Khi `run_docker_build_and_tests` hoặc `qa-agent` chạy kiểm thử, Docker container mount `repo/` từ bản snapshot sạch (hoặc overlay read-only cho `src/` + tmpfs ghi tạm), **tắt mạng outbound (`--network=none`)** sau bước cài dependency có kiểm soát, giới hạn CPU/RAM/timeout (`--cpus`, `--memory`, `--pids-limit`).

### 12.3 Chiến lược Git Branch, Commit và Dọn dẹp `[CONFIRMED]`
- **Khởi tạo (Phase 00 / `init_workspace`):** Tạo repo Git mới với nhánh gốc `main` (hoặc tạo nhánh làm việc `aidlc/<workflow_id>` từ base commit nếu có repo sẵn), khởi tạo `.gitignore` chuẩn (bỏ qua `.env`, `node_modules/`, `.venv/`, `__pycache__/`, build cache).
- **Trong Phase 03:** Agent **KHÔNG được chạy `git commit` cuối cùng** hay `git push`. Sau mỗi vòng Dev thành công, hệ thống tính **`tree_sha256`** (hash nội dung toàn bộ file tracked/untracked hợp lệ trong `repo/`) để QA kiểm chứng và Delivery đối chiếu chính xác **cùng một trạng thái mã nguồn**.
- **Commit duy nhất tại Phase 04 (Delivery):**
  - Chỉ thực hiện sau khi `verify_final_gate_and_artifacts` xác nhận: (1) `tree_sha256` khớp 100% với bản QA đã PASS, (2) 0 lỗi `CRITICAL`/`HIGH` còn mở, (3) 0 artifact `STALE`, (4) không phát hiện tệp bí mật/credential (`.env`, API key pattern) trong `git status`.
  - Tạo 1 commit có cấu trúc Conventional Commit chứa metadata truy vết:
    ```text
    feat(aidlc): deliver verified MVP for <project_name>

    Workflow-Id: <workflow_id>
    Requirements-Approval-SHA: <approval_manifest_sha256>
    Verified-Tree-SHA: <tree_sha256>
    QA-Report-Version: v<n>
    ```
- **Bàn giao cục bộ MVP (`[CONFIRMED]`):** Ở giai đoạn chạy trực tiếp trên máy cá nhân, Phase 04 chỉ tạo commit sạch trên Git repository cục bộ tại `repo/` (không tự động `git push`); tính năng push lên remote `Project.repo_url` được để dạng tùy chọn mở rộng sau MVP.
- **Dọn dẹp & Khôi phục:**
  - Nếu `validate_and_commit_git` lỗi giữa chừng: khôi phục staging (`git reset`), giữ nguyên workspace để điều tra.
  - Khi workflow `COMPLETED` hoặc `ABORTED`: xóa `.aidlc-runtime/` và container tạm; giữ `repo/` đã commit theo chính sách lưu trữ (retention TTL cấu hình được, mặc định 7 ngày sau khi xuất bàn giao).

---

## 13. Xử lý Lỗi và Khôi phục (Failure Handling and Recovery)

### 13.1 Mã lỗi Chuẩn (`ReasonCode`) `[REUSED]` + `[RECOMMENDED]`
`DEEPSEEK_TIMEOUT`, `DEEPSEEK_RATE_LIMITED`, `HARNESS_EXECUTION_FAILED`, `INVALID_AGENT_OUTPUT`, `MISSING_CONTEXT`, `STALE_ARTIFACT`, `CONTEXT_BUDGET_EXCEEDED`, `CONFLICTING_DECISIONS`, `COLLAB_BUDGET_EXCEEDED`, `ACTIVITY_INFRA_FAILED`, `BUILD_FAILED`, `UNIT_TEST_FAILED`, `QA_VERIFICATION_FAILED`, `WORKSPACE_CONFLICT`, `GIT_COMMIT_FAILED`, `SECRET_LEAK_DETECTED`, `RETRY_BUDGET_EXHAUSTED`.

### 13.2 Ma trận Xử lý 12 Kịch bản Lỗi Bắt buộc `[CONFIRMED]`

| # | Kịch bản lỗi | Cơ chế phát hiện | Chính sách Retry | Chiến lược khôi phục | Giới hạn tối đa | Trạng thái Workflow sau khi hết hạn | Báo cáo cuối |
|---|---|---|---|---|---|---|---|
| 1 | **DeepSeek API timeout** | HTTP/SDK read timeout hoặc Harness heartbeat timeout | Temporal Infra Retry, exponential backoff (`10s -> 30s -> 90s`, jitter) | Chạy lại cùng `idempotency_key`; adapter hủy tiến trình Harness cũ trước khi retry | `3` lần / activity | `NEEDS_INTERVENTION` (`DEEPSEEK_TIMEOUT`) | Ghi log latency, model, attempt count vào `execution-report` |
| 2 | **LLM rate limiting (`429`)** | HTTP 429 / header `Retry-After` chuẩn hoá bởi Adapter | Temporal Infra Retry, tôn trọng `Retry-After` hoặc backoff (`15s -> 45s -> 120s -> 240s`) | Giãn nhịp gọi, không đốt budget nghiệp vụ; lưu thống kê usage | `4` lần / activity | `NEEDS_INTERVENTION` (`DEEPSEEK_RATE_LIMITED`) | Báo rõ quota/rate-limit và thời điểm có thể resume |
| 3 | **Harness execution failure** | Non-zero exit code / crash tiến trình con / giao thức IPC gãy | Infra retry nếu lỗi transient (OOM/crash); không retry nếu lỗi cấu hình | Dọn tiến trình con, kiểm tra sạch workspace bằng `tree_sha256` trước khi thử lại | `2` lần / activity | `NEEDS_INTERVENTION` (`HARNESS_EXECUTION_FAILED`) | Đính kèm tail stderr (đã lọc secret) & `harness_commit` |
| 4 | **Invalid Agent output** | Lỗi JSON Schema, Markdown Profile, OpenAPI syntax, hoặc Cross-Ref Validator | Business Correction Retry (tạo `attempt + 1`, đính kèm danh sách lỗi validation cụ thể vào prompt) | Đưa thông điệp lỗi chi tiết (tên field/section/ID lỗi) lại cho đúng Agent tự sửa | `3` attempts / phase | `NEEDS_INTERVENTION` (`INVALID_AGENT_OUTPUT`) | Liệt kê đầy đủ danh sách vi phạm schema/cross-ref |
| 5 | **Missing context** | `ContextBuilder` không tìm thấy artifact bắt buộc hoặc artifact bị `STALE` | Không retry mù quáng | Nếu upstream `STALE` → tự tái tạo upstream; nếu thiếu thông tin nghiệp vụ → mở `CollaborationRequest` (tối đa 3/phase) | `3` collaborations / phase | `NEEDS_INTERVENTION` (`MISSING_CONTEXT`) | Liệt kê chính xác `artifact_key` / `question_id` còn thiếu |
| 6 | **Conflicting Agent decisions** | Phát hiện 2 `DecisionRecord` trái nhau hoặc `changes_approved_scope == true` ở Phase 02–03 | Không tự retry | Áp dụng thứ tự ưu tiên (`Approved Req > Arch > Impl`). Nếu trái Approved Req → dừng ngay, không cho Agent tự sửa | `1` lượt phân xử | `NEEDS_INTERVENTION` (`CONFLICTING_DECISIONS`) | Xuất `ConflictRecord` trích dẫn 2 artifact/decision đối lập |
| 7 | **Temporal Activity failure** | Worker crash, mất kết nối DB/Temporal, Activity timeout | Temporal Activity RetryPolicy tự động | Replay xác định từ lịch sử Temporal; mọi ghi DB/Blob idempotent qua `idempotency_key` | `3` lần | `NEEDS_INTERVENTION` (`ACTIVITY_INFRA_FAILED`) | Lưu Temporal Run ID, Activity ID và stacktrace tóm tắt |
| 8 | **Build failure** | Docker Sandbox build trả exit code `!= 0` | Chuyển về Dev Agent sửa lỗi kèm build log đã lọc (tăng `dev_fix_attempt`) | Dev Agent đọc lỗi biên dịch/dependency, sửa code trong `repo/` và chạy lại build | `3` vòng sửa / cycle | `NEEDS_INTERVENTION` (`BUILD_FAILED`) | Lưu command, exit code, log build cuối trong `implementation-report` |
| 9 | **Unit test failure** | Docker Sandbox unit test exit code `!= 0` | Chuyển về Dev Agent kèm báo cáo test fail (cùng ngân sách `dev_fix_attempt`) | Dev Agent sửa code hoặc unit test lỗi (cấm xóa test để gian lận; validator kiểm tra số test không giảm bất thường) | `3` vòng sửa / cycle | `NEEDS_INTERVENTION` (`UNIT_TEST_FAILED`) | Lưu danh sách unit test fail và log chạy cuối |
| 10 | **QA verification failure** | QA chạy test trong Docker fail hoặc còn defect mức `CRITICAL`/`HIGH` | Vòng lặp tự động **Dev → QA → Evaluate** có giới hạn (`qa_cycle`) | QA xuất `defect-report.md` có bước tái hiện → Dev sửa → Build/Unit pass → QA retest + regression | `3` vòng Dev↔QA (cấu hình tối đa `5`) | `NEEDS_INTERVENTION` (`QA_VERIFICATION_FAILED`) | Xuất đầy đủ `defect-report.md`, `test-results.md`, `qa-report.md` |
| 11 | **Workspace conflict** | Sai `fencing_token`, đường dẫn ghi ngoài `allowed_write_paths`, hoặc QA đụng `src/` | Không retry khi vi phạm phân quyền; retry `1` lần nếu lease cũ vừa hết hạn | Từ chối ghi, revert tệp vi phạm từ snapshot trước đó, kiểm tra khóa `workspace_leases` | `1` lần (nếu tranh chấp lease) / `0` (nếu vi phạm quyền) | `NEEDS_INTERVENTION` (`WORKSPACE_CONFLICT`) | Ghi rõ `agent_id`, tệp vi phạm và `fencing_token` |
| 12 | **Git commit failure** | `git status` phát hiện tệp rác/secret, `tree_sha256` lệch bản QA đã duyệt, hoặc lệnh `git commit` lỗi | Không retry nếu lệch SHA hoặc rò rỉ secret; retry `2` lần nếu lỗi lockfile tạm `.git/index.lock` | Hủy staging (`git reset`), không tạo commit hỏng; giữ nguyên workspace và báo lỗi chi tiết | `2` lần (lỗi I/O tạm) / `0` (lỗi toàn vẹn) | `NEEDS_INTERVENTION` (`GIT_COMMIT_FAILED` / `SECRET_LEAK_DETECTED`) | Báo nguyên nhân chính xác và danh sách file cần xử lý |

---

## 14. Lưu trữ Bền vững và Mô hình Dữ liệu (Persistence and Data Model)

### 14.1 Nguyên tắc Lưu trữ `[CONFIRMED]` + `[REUSED]`
- **Một Cơ sở dữ liệu Miền duy nhất (PostgreSQL 16 — `aidlc-db`)** dùng chung cho cả `platform-api` và `platform-worker`, tách biệt hoàn toàn với DB nội bộ của Temporal (`temporal-db`).
- **Tách rạch ròi quyền sở hữu trạng thái:** Temporal là nguồn chân lý cho tiến trình thực thi đang chạy; `aidlc-db` là nguồn chân lý cho dự án, phiên bản artifact, quyết định phê duyệt, bản ghi cộng tác, lease workspace và bảng chiếu tiến độ (read-model) cho API/UI.

### 14.2 Sơ đồ Thực thể Quan hệ (Mermaid ER Diagram) `[RECOMMENDED]`

```mermaid
erDiagram
    users ||--o{ projects : owns
    projects ||--o{ workflow_runs : has
    workflow_runs ||--o{ artifacts : produces
    artifacts ||--o{ artifact_dependencies : depends_on
    workflow_runs ||--o{ approval_records : receives
    artifacts ||--o{ approval_records : targets
    workflow_runs ||--o{ collaboration_records : coordinates
    workflow_runs ||--o{ execution_attempts : tracks
    workflow_runs ||--o| workspace_leases : locks

    users {
        uuid id PK
        string email UK
        string hashed_password
        string full_name
        boolean is_active
        timestamptz created_at
    }
    projects {
        uuid id PK
        uuid owner_id FK
        string name
        text description
        jsonb initial_input
        string repo_url
        timestamptz created_at
    }
    workflow_runs {
        string workflow_id PK
        uuid project_id FK
        string temporal_run_id
        string current_phase
        string status
        int requirement_revision
        int dev_qa_cycle
        string definition_revision
        string verified_tree_sha
        string final_commit_sha
        string intervention_reason_code
        text intervention_message
        timestamptz created_at
        timestamptz updated_at
    }
    artifacts {
        uuid artifact_id PK
        uuid project_id FK
        string workflow_id FK
        string artifact_key
        int version
        string artifact_type
        string created_by
        string status
        string schema_id
        string schema_version
        char64 sha256
        string content_uri
        string idempotency_key UK
        timestamptz created_at
    }
    artifact_dependencies {
        uuid artifact_id PK
        uuid depends_on_artifact_id PK
        string depends_on_key
        int depends_on_version
    }
    approval_records {
        uuid decision_id PK
        string workflow_id FK
        uuid manifest_artifact_id FK
        char64 manifest_sha256
        string reviewer
        string decision
        uuid feedback_artifact_id
        timestamptz created_at
    }
    collaboration_records {
        string collaboration_id PK
        string workflow_id FK
        string phase
        string requesting_agent
        string receiving_agent
        int hop_depth
        string status
        jsonb payload
        timestamptz created_at
        timestamptz resolved_at
    }
    execution_attempts {
        string execution_id PK
        string workflow_id FK
        string phase
        string agent_id
        string task_type
        int attempt
        string status
        string reason_code
        jsonb usage_metrics
        timestamptz started_at
        timestamptz finished_at
    }
    workspace_leases {
        string workflow_id PK
        string workspace_path
        bigint fencing_token
        string holder_activity_id
        timestamptz expires_at
    }
```

**Chỉ mục & Ràng buộc Quan trọng:**
- `UNIQUE (project_id, workflow_id, artifact_key, version)` và `UNIQUE (workflow_id, idempotency_key)` trên `artifacts`.
- `CHECK (status IN ('DRAFT','VALIDATED','APPROVED','STALE','SUPERSEDED','ARCHIVED'))` trên `artifacts`.
- `CHECK (decision IN ('APPROVED','CHANGES_REQUESTED'))` trên `approval_records`.
- Một bộ Alembic migrations duy nhất tại `migrations/versions/` quản lý toàn bộ 9 bảng trên.

---

## 15. Hợp đồng API (API Contracts)

Toàn bộ API thuộc về tiến trình `platform-api` (FastAPI, prefix `/api/v1`), chuẩn hóa duy nhất một định dạng lỗi JSON `{"error": {"code": "...", "message": "...", "details": ...}}` cho cả lỗi nghiệp vụ lẫn lỗi 401/403 (khắc phục sự không đồng nhất giữa `security.py` và `exceptions.py` của kho cũ) `[RECOMMENDED]`.

### 15.1 Danh mục Endpoint REST `[CONFIRMED]` + `[RECOMMENDED]`

| Nhóm | Method & Path | Auth | Mô tả & Hành vi |
|---|---|---|---|
| **System** | `GET /health` | Public | Kiểm tra sống của API, kết nối PostgreSQL & Temporal |
| **Auth** | `POST /api/v1/auth/register`, `POST /api/v1/auth/login`, `GET /api/v1/users/me` | Public / JWT | Đăng ký, nhận JWT Bearer (`HS256`), xem hồ sơ |
| **Projects** | `POST /api/v1/projects`, `GET /api/v1/projects`, `GET /api/v1/projects/{project_id}` | JWT | Quản lý dự án & yêu cầu ban đầu (`idea`, `constraints`, `preferred_stack?`) |
| **Workflows** | `POST /api/v1/projects/{project_id}/workflows` | JWT | Khởi chạy `AiDlcCycleWorkflow` mới trên Temporal, trả `202 Accepted` + `workflow_id` |
| **Workflows** | `GET /api/v1/workflows/{workflow_id}` | JWT | Kết hợp read-model DB + Temporal Query `get_status()` (phase, status, cycle, usage) |
| **Approval (ONLY Gate)** | `POST /api/v1/workflows/{workflow_id}/approval` | JWT | Gửi `@workflow.update submit_requirement_approval` (`APPROVED` hoặc `CHANGES_REQUESTED` kèm `feedback` + `manifest_sha256`). Trả `409 Conflict` nếu manifest cũ (stale) |
| **Intervention** | `POST /api/v1/workflows/{workflow_id}/intervention` | JWT | Chỉ dùng khi `status == NEEDS_INTERVENTION`: gửi `@signal resume_intervention` hoặc `@signal abort` |
| **Artifacts** | `GET /api/v1/workflows/{workflow_id}/artifacts` | JWT | Liệt kê mọi artifact kèm `version`, `status`, `sha256`, `dependencies` (hỗ trợ lọc `latest_only=true`, `status=STALE`) |
| **Artifacts** | `GET /api/v1/workflows/{workflow_id}/artifacts/{artifact_id}/content` | JWT | Tải nội dung gốc đã xác minh SHA-256 |
| **Collaboration** | `GET /api/v1/workflows/{workflow_id}/collaborations` | JWT | Xem lịch sử các yêu cầu/quyết định cộng tác liên Agent và mâu thuẫn (`ConflictRecord`) |
| **Delivery** | `GET /api/v1/workflows/{workflow_id}/delivery` | JWT | Trả thông tin bàn giao cuối: `final_commit_sha`, `branch`, `verified_tree_sha`, `execution_report_ref`, `qa_report_ref` |

### 15.2 Example JSON: API Phê duyệt Yêu cầu Phase 01 (`POST /api/v1/workflows/{workflow_id}/approval`)
```json
// Request
{
  "manifest_sha256": "4e07408562bedb8b60ce05c1decfe3ad16b72230967de01f640b7e4729b49fce",
  "decision": "CHANGES_REQUESTED",
  "reviewer": "pm.nguyen@company.com",
  "feedback": {
    "summary": "Clarify role permissions and export limit.",
    "items": [
      { "target_id": "FR-003", "comment": "Only Admin can export CSV; limit 10,000 rows per request." }
    ]
  }
}

// Response (200 OK)
{
  "accepted": true,
  "workflow_id": "wf-proj01-001",
  "decision_id": "dec-9f8e7d6c",
  "new_status": "PHASE_01_DISCOVERY",
  "requirement_revision": 2
}
```

---

## 16. Cấu trúc Kho mã nguồn (Repository Structure)

Thiết kế **1 Modular Monolith thống nhất** (`[CONFIRMED]` + `[RECOMMENDED]`), tách rõ mã nguồn nền tảng AI-DLC khỏi kho fork DeepSeek Harness để dễ cập nhật upstream:

```text
aidlc-platform/
├── compose.yaml                      # 6 services: aidlc-db, temporal-db, temporal, temporal-ui, platform-api, platform-worker (+ migrate one-shot)
├── Dockerfile                        # Multi-target Dockerfile (target: api | worker) Python 3.12-slim
├── pyproject.toml                    # Dependencies, ruff (120 chars, py312), mypy, pytest, CLI `aidlc`
├── alembic.ini                       # 1 cấu hình Alembic duy nhất cho toàn bộ nền tảng
├── .env.example                      # Mẫu cấu hình (không chứa secret thật)
├── migrations/                       # Alembic async migrations cho cả 9 bảng miền
│
├── vendor/                           # Tách biệt rõ mã nguồn fork từ https://github.com/deepseek-ai/deepseek-harness.git
│   └── deepseek-harness/             # Fork `dsh` (Node/TS + pnpm + Cordis plugins), ghim commit & custom AI-DLC profiles/patches
│
├── src/aidlc/                        # Gói lõi Modular Monolith dùng chung cho API & Worker
│   ├── core/                         # config.py, logging.py (JSON structured), exceptions.py, security.py (JWT/bcrypt)
│   ├── db/                           # base.py, session.py, models.py (9 ORM models), repositories/
│   ├── definitions/                  # [REUSED] YAML Source of Truth + strict loader + INT-* integrity rules
│   │   ├── models.py, loader.py, integrity.py, registry.py
│   │   └── data/
│   │       ├── global.yaml           # Retry budgets, reserved authorities, status transitions
│   │       ├── phases.yaml           # 4 phases, gates, collaboration limits
│   │       ├── agents/               # 4 files: product.yaml, architecture.yaml, dev.yaml, qa.yaml
│   │       ├── artifacts/            # Danh mục ~22 artifact + ownership + dependency rules
│   │       ├── prompts/              # 5 prompt files (global.md, product.md, architecture.md, dev.md, qa.md)
│   │       └── schemas/              # json/*.schema.json + markdown/*.profile.yaml
│   ├── contracts/                    # Pydantic models: ExecutionRequest/Result, CollaborationContract, Approval, ReasonCode
│   ├── validation/                   # json_validator.py, markdown_profile.py, openapi_validator.py, cross_refs.py
│   ├── artifacts/                    # blob_storage.py (LocalFS cross-platform + S3 interface), store.py, stale.py
│   ├── context/                      # builder.py (effective_loading + deterministic section filter + token budget)
│   ├── harness/                      # protocol.py (HarnessAdapter), deepseek_adapter.py, fixture_adapter.py, process_guard.py
│   ├── workspace/                    # manager.py (isolated dirs, fencing lease), git_ops.py (tree_sha, secret scan, commit)
│   ├── sandbox/                      # docker_runner.py (build, unit tests, isolated QA tests, resource & network limits)
│   ├── workflows/                    # cycle_workflow.py (AiDlcCycleWorkflow - 100% deterministic), activities.py
│   ├── api/                          # main.py (FastAPI app), routers/{auth,projects,workflows,artifacts,delivery}.py
│   ├── worker.py                     # Entry point: python -m aidlc.worker
│   └── cli.py                        # CLI: `aidlc definitions validate`, `aidlc workflow start`, `aidlc harness poc`
│
├── tests/
│   ├── unit/                         # Definitions, schemas, cross-refs, stale detection, context budget, adapter normalization
│   ├── workflow/                     # Temporal time-skipping workflow tests với FixtureHarnessAdapter
│   └── integration/                  # Live PostgreSQL, Docker Sandbox, Git commit, và DeepSeek Harness smoke tests
└── docs/                             # Đặc tả kiến trúc, ADRs, hướng dẫn vận hành
```

---

## 17. Bảo mật và Cô lập Thực thi (Security and Execution Isolation)

1. **Quản trị Bí mật & Khóa API (`[CONFIRMED]` + `[REUSED]`):**
   - `DEEPSEEK_API_KEY`, `JWT_SECRET_KEY`, `DATABASE_URL` chỉ nạp qua biến môi trường/secret mount của tiến trình `platform-api` và `platform-worker`.
   - **Cấm tuyệt đối** ghi API key vào Temporal Workflow inputs/history, log, artifact, hay môi trường shell của Docker sandbox container chạy code do Dev/QA sinh ra.
   - Bộ lọc secret (`SecretScanner`) chạy tự động trước `git commit` ở Phase 04 (quét pattern API key, private key, tệp `.env`) và trên stderr log trước khi lưu vào báo cáo.
2. **Cô lập Thực thi bằng Docker Sandbox (`[CONFIRMED]`):**
   - Mọi lệnh build, chạy ứng dụng và chạy test của Dev/QA chạy trong container Docker chuyên biệt (`--user non-root`, `--read-only` rootfs với `/tmp` tmpfs, `--cap-drop=ALL`, `--pids-limit=256`, `--memory=2g`, `--cpus=2`, timeout cứng).
   - **Tách pha cài dependency khỏi pha thực thi test:** Nếu dự án cần tải package khi build, chỉ cho phép mạng outbound có kiểm soát ở bước cài dependency (hoặc qua proxy/registry nội bộ); bước chạy unit/QA test chạy với `--network=none` (trừ loopback nội bộ container).
3. **Ngăn chặn Gian lận & Bảo vệ ranh giới Agent (`[CONFIRMED]`):**
   - `qa-agent` chỉ đọc `repo/src/` (mount `:ro`), không thể sửa code để làm pass test.
   - `dev-agent` không được ghi vào `repo/tests/qa/`, không thể sửa hoặc xóa bộ kiểm thử nghiệm thu của QA để vượt Quality Gate.
   - Kiểm soát quyền Capability nằm ở `HarnessAdapter` + Docker mount (ngoài mô hình), không dựa vào việc "nhờ LLM tuân thủ" trong prompt.
4. **Phòng chống Prompt Injection gián tiếp:**
   - Nội dung đầu vào người dùng (`project-request.json`) và mã nguồn/log bên ngoài luôn được bọc trong phân tách rõ ràng (`<project_input>`, `<artifact_content>`) và nhắc tường minh trong Global System Prompt rằng dữ liệu không bao giờ được ghi đè chỉ thị hệ thống hay mở rộng quyền công cụ.

---

## 18. Lộ trình Triển khai MVP (MVP Implementation Roadmap)

Lộ trình chia **6 Milestone tuần tự**, giữ nguyên nguyên tắc vàng **"Xác minh Harness PoC sớm + Xác minh Temporal bằng Fixture trước khi chạy E2E bằng DeepSeek thật"** (`[RECOMMENDED]`):

| Milestone | Mục tiêu & Sản phẩm bàn giao | Tiêu chí Nghiệm thu (Exit Criteria) |
|---|---|---|
| **M0 — DeepSeek Harness PoC & Adapter Contract** | Clone & fork `https://github.com/deepseek-ai/deepseek-harness.git` (`dsh`); kiểm chứng đủ 8 hạng mục PoC (Mục 11.3) với model `deepseek-flash` trên máy local gọi DeepSeek API; viết `HarnessAdapter` Protocol + `DeepSeekHarnessAdapter` chạy thử 1 task đơn | Gọi thành công 1 task Product qua `dsh --profile headless` + `deepseek-flash`, có timeout/cancel sạch và thống kê token/cache |
| **M1 — Foundation Monolith, DB & Definitions** | Khởi tạo `aidlc-platform`, `compose.yaml`, 9 bảng PostgreSQL + Alembic migrations, YAML Definitions (4 agents, 22 artifacts, 5 prompts), Strict Loader + `INT-*`, Cross-platform `BlobStorage` | `ruff`, `mypy`, `aidlc definitions validate` xanh; `BlobStorage` pass trên cả Windows và Linux; API `/health` + Worker poller hoạt động |
| **M2 — Artifact Store, Stale Engine, Validators & Context Builder** | Triển khai `ArtifactStore` (SHA-256, lineage, idempotency), thuật toán lan truyền `STALE`, JSON/Markdown/OpenAPI/Cross-Ref validators, `ContextBuilder` dùng `effective_loading()` + fail-closed budget | Unit & PG integration tests chứng minh phát hiện `STALE`, chặn orphan ID, chặn vượt budget, và idempotency khi retry |
| **M3 — Temporal Workflow (4 Phases) với `FixtureHarnessAdapter`** | Triển khai trọn vẹn `AiDlcCycleWorkflow`: Phase 01 + `@update submit_requirement_approval` (chống stale) → Phase 02 → Bounded Collaboration → Phase 03 Dev↔QA loop → Phase 04 → `NEEDS_INTERVENTION` | Temporal integration tests chạy trọn luồng happy path, `CHANGES_REQUESTED` loop, stale approval rejection, worker restart recovery, và cạn budget chuyển `NEEDS_INTERVENTION` |
| **M4 — Docker Sandbox, Workspace Lease & Git Delivery** | Triển khai `WorkspaceManager` (fencing lock), `DockerSandboxRunner` (build/unit/QA read-only mount), `tree_sha256`, `SecretScanner`, và `validate_and_commit_git` | Chạy dự án mẫu trong Docker cô lập; chứng minh QA không ghi được `src/`, Dev không ghi được `tests/qa/`, lệch `tree_sha256` hoặc có `.env` bị chặn commit |
| **M5 — Tích hợp Live DeepSeek Harness & REST API đầy đủ** | Nối `DeepSeekHarnessAdapter` vào `platform-worker`; hoàn thiện toàn bộ REST endpoints (Auth, Projects, Workflows, Approval, Artifacts, Collaborations, Delivery) | Chạy thành công end-to-end 1 dự án MVP thực tế (vd: CRUD Task/Employee API + Web nhỏ) từ ý tưởng → duyệt Phase 01 → Architecture → Dev↔QA tự sửa ít nhất 1 lỗi → Git commit sạch kèm `execution-report.md` |

---

## 19. Rủi ro Kỹ thuật, Đánh đổi và Câu hỏi Kiến trúc Mở (Technical Risks, Trade-offs & Open Questions)

### 19.1 Rủi ro Kỹ thuật & Biện pháp Giảm thiểu `[RECOMMENDED]`

| Rủi ro | Mức độ | Tác động | Biện pháp giảm thiểu |
|---|---|---|---|
| **Hành vi Tool Calling / JSON Mode & tiêu hao output token ở chế độ Thinking của `deepseek-flash`** | Cao | Agent Loop lỗi parse tool, không tuân thủ schema đầu ra, hoặc reasoning tokens chiếm hết `max_output_tokens` | Cấu hình linh hoạt `thinking` (`enabled`/`disabled`) và `reasoning_effort` (`low`/`high`/`max`) theo từng loại task; đặt đủ `max_output_tokens` (>= 16384 khi bật thinking); xác minh trong M0 PoC và luôn validate đầu ra cục bộ bằng Pydantic/JSON Schema kèm vòng tự sửa tối đa 3 lần |
| **Forked DeepSeek Harness thiếu hook kiểm soát đường dẫn/tool chi tiết** | Cao | QA Agent có thể vô tình sửa `src/`, hoặc Product Agent chạy shell | Áp đặt lớp bảo vệ ở **tầng OS/Docker** (read-only mount, workspace riêng, post-run diff check trên `allowed_write_paths`), không đặt niềm tin duy nhất vào cấu hình trong Harness |
| **Vòng lặp Dev ↔ QA đốt hết ngân sách token DeepSeek mà không hội tụ** | Trung bình | Chi phí cao, thời gian chạy kéo dài | Giới hạn cứng `max_dev_qa_cycles = 3`, `max_dev_fix_attempts = 3`, `max_tool_calls`, phát hiện lỗi lặp y hệt (`same defect hash` 2 lần liên tiếp → dừng sớm vào `NEEDS_INTERVENTION`) |
| **Ngộ nhận chất lượng khi Dev Agent tự viết unit test yếu hoặc xóa test** | Trung bình | Build pass giả tạo | QA Agent thiết kế `test-cases.md` và `tests/qa/` **độc lập dựa trên Approved AC**; khóa quyền ghi `tests/qa/` khỏi Dev; validator cảnh báo nếu số lượng unit test giảm giữa các attempt |
| **Docker-in-Docker (DinD) phức tạp khi `platform-worker` chạy trong container** | Trung bình | Lỗi mount volume đường dẫn giữa container worker và Docker host | Quy định rõ cách cấu hình đường dẫn shared workspace volume thống nhất giữa host và worker (hoặc chạy worker trực tiếp/mount Docker socket có giới hạn ở MVP local) |
| **Bão hòa bộ nhớ ngữ cảnh (Context Overflow) ở dự án lớn** | Trung bình | Lỗi `CONTEXT_BUDGET_EXCEEDED` | Áp dụng `FILTERED` + `SUMMARY` + `METADATA_ONLY` + `ON_DEMAND` cho mã nguồn; tách Phase 03 thành các đợt thực thi theo `module-design.md` / `task-status.md` nếu cần |

### 19.2 Đánh đổi Kiến trúc (Trade-offs)
- **Modular Monolith vs Microservices:** Đổi khả năng scale độc lập từng service nhỏ lấy tốc độ triển khai MVP nhanh, 1 schema DB thống nhất, 0 chi phí mạng nội bộ, và vẫn giữ sẵn đường tách sau này nhờ biên module rõ ràng.
- **Chỉ 1 cổng duyệt con người (Phase 01) vs Nhiều cổng duyệt:** Tăng tối đa tính tự trị và tốc độ từ Architecture đến Git Commit, đổi lại yêu cầu **Deterministic Validators** (OpenAPI, Cross-Ref, Docker Build/Test, QA Gate, Secret Scan) phải đủ chặt để bù đắp việc không có con người duyệt kiến trúc/code giữa chừng.
- **Bỏ Design Agent (4 Agent thay vì 8):** Giảm mạnh độ phức tạp điều phối và chi phí token; đổi lại yêu cầu UI/UX cơ bản phải được Product Agent mô tả đủ rõ trong `user-stories.md`/`acceptance-criteria.md` và Dev Agent đảm nhận triển khai UI theo chuẩn công nghệ Architecture Agent chọn.

### 19.3 Trạng thái các Câu hỏi Kiến trúc (Resolved vs Open Questions)

**Đã chốt (`[CONFIRMED]`):**
1. **Kho nguồn fork DeepSeek Harness:** `https://github.com/deepseek-ai/deepseek-harness.git` (`dsh`, MIT, Node/TS + `pnpm`, Cordis plugins, `--profile headless`).
2. **Chiến lược Model DeepSeek:** Dùng thống nhất **DeepSeek-V4.1-Flash** (`deepseek-flash` trên `https://api.deepseek.com`), đã gộp sẵn 2 chế độ thinking/non-thinking (điều khiển qua `thinking` + `reasoning_effort`).
3. **Môi trường chạy & Bàn giao Git MVP:** Chạy cục bộ trên máy cá nhân (Windows + Docker Desktop), gọi trực tiếp DeepSeek API; bàn giao bằng **Git commit trên repo cục bộ** (chưa cần `git push` tự động lên remote ở đợt MVP đầu).

**Còn mở (`[OPEN QUESTION]` — có thể chốt sau M0):**
1. **Phạm vi công nghệ mục tiêu cho sản phẩm đầu ra MVP:** Nền tảng có giới hạn tập Docker base images hỗ trợ sẵn (ví dụ Python 3.12 + Node 22 + PostgreSQL/SQLite) để đảm bảo cài dependency ổn định trong sandbox không?
2. **Tích hợp Brownfield:** MVP có cần hỗ trợ chạy trên kho Git có sẵn (yêu cầu thêm bước scan repo cho Architecture Agent ở Phase 02) ngay đợt 1 hay để sang giai đoạn 2?

---

## 20. Hồ sơ Quyết định Kiến trúc (Architecture Decision Records — ADRs)

| ADR ID | Tiêu đề | Trạng thái | Tóm tắt Quyết định & Lý do |
|---|---|---|---|
| **ADR-001** | Modular Monolith với 2 tiến trình (`platform-api` + `platform-worker`) | `[CONFIRMED]` | Dùng 1 codebase Python + 1 PostgreSQL miền chung để tránh phân mảnh hợp đồng như kho cũ, vẫn tách tiến trình web khỏi worker chạy tác vụ nặng |
| **ADR-002** | Temporal làm Workflow Engine duy nhất (không dùng LangGraph) | `[CONFIRMED]` | Temporal chịu trách nhiệm durable state, retry, timeout, `@update` approval và bounded loops; tránh trùng lặp 2 orchestrator |
| **ADR-003** | Fork `deepseek-ai/deepseek-harness` (`dsh`) qua lớp `HarnessAdapter` mỏng + `deepseek-flash` | `[CONFIRMED]` | Tái sử dụng Agent Loop & kiến trúc plugin Cordis (`--profile headless`) của `dsh`, chạy thống nhất trên `deepseek-flash` (V4.1-Flash unified thinking/non-thinking), cô lập mã AI-DLC và dễ kiểm thử bằng `FixtureHarnessAdapter` |
| **ADR-004** | Đội ngũ đúng 4 Agent cố định (Product, Architecture, Dev, QA) | `[CONFIRMED]` | Loại bỏ Design/Reviewer/AppSec agents để tinh gọn vòng đời MVP; bù đắp bằng deterministic validators & structured collaboration |
| **ADR-005** | Duy nhất 1 cổng duyệt của con người tại cuối Phase 01 (chống Stale bằng SHA-256) | `[CONFIRMED]` + `[REUSED]` | Tự động hoá hoàn toàn Phase 02–04; dùng Temporal `@workflow.update` đối chiếu chính xác `manifest_sha256` để chống duyệt nhầm bản cũ |
| **ADR-006** | Cộng tác liên Agent có cấu trúc & có chặn trên (`max_hops=1`, `max=3/phase`) | `[CONFIRMED]` | Ngăn chat tự do vô hạn; mọi câu hỏi/quyết định/mâu thuẫn được ghi nhận thành artifact truy vết |
| **ADR-007** | Nguồn chân lý định nghĩa bằng YAML đóng gói + Strict Loader + `INT-*` | `[REUSED]` | Kế thừa thành phần tốt nhất của kho tham chiếu để đảm bảo mọi hợp đồng Agent/Artifact/Prompt được kiểm định tĩnh trước khi chạy |
| **ADR-008** | Artifact Store bất biến + Lan truyền `STALE` + `BlobStorage` đa nền tảng | `[REUSED]` | Khắc phục lỗi `os.open` POSIX-only của kho cũ; tự động đánh dấu `STALE` toàn bộ downstream khi requirement thay đổi |
| **ADR-009** | Phân quyền Workspace cứng (Dev sở hữu `src/`, QA chỉ đọc `src/` & sở hữu `tests/qa/`) | `[CONFIRMED]` | Ngăn ghi đè đồng thời (kèm fencing lock) và ngăn cả Dev lẫn QA gian lận bài kiểm thử |
| **ADR-010** | Trạng thái `NEEDS_INTERVENTION` chỉ cho lỗi kỹ thuật không tự phục hồi | `[CONFIRMED]` | Giữ đúng chính sách không thêm cổng duyệt thường lệ, nhưng bảo đảm minh bạch hoàn toàn khi hết ngân sách retry hoặc phát sinh mâu thuẫn phạm vi đã duyệt |
