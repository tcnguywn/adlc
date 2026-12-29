 # AI-DLC Platform — Báo cáo Tiến độ & Kiến thức Triển khai (M0 → M5)

> **Tài liệu thiết kế gốc:** [AI_DLC_FOUNDATIONAL_SPECIFICATION.md](file:///D:/SDSV/agent-build/docs/AI_DLC_FOUNDATIONAL_SPECIFICATION.md)  
> **Đặc tả System Prompt:** [SYSTEM_PROMPTS_SPECIFICATION.md](file:///D:/SDSV/agent-build/docs/SYSTEM_PROMPTS_SPECIFICATION.md)  
> **Mục đích:** Ghi nhận tuần tự từng Milestone ngay sau khi hoàn tất mã nguồn và kiểm thử (`ruff`, `mypy --strict`, `pytest`), giải thích rõ **cái gì đã làm**, **cơ chế vận hành cụ thể**, **điểm kỹ thuật quan trọng cần nắm**, và **tiến độ tổng thể**.

---

## Bảng Tiến độ Tổng thể

| Milestone | Phạm vi chính | Trạng thái | Kiểm thử (`ruff` / `mypy` / `pytest`) |
|---|---|---|---|
| **M0** | DeepSeek Harness (`dsh`) Fork cục bộ, Adapter Contract, Prompt 5 lớp | **DONE** | `ruff=0`, `mypy=0`, `9/9 PASS` |
| **M1** | Foundation Monolith, 9 bảng DB + Alembic, YAML Definitions (`INT-*`), Cross-platform `BlobStorage`, FastAPI `/health` | **DONE** | `ruff=0`, `mypy=0`, `15/15 PASS` |
| **M2** | `ArtifactStore` bất biến, thuật toán lan truyền `STALE`, Validators 3 tầng (JSON/MD/OpenAPI/Cross-Ref), `ContextBuilder` | **DONE** | `ruff=0`, `mypy=0`, `18/18 PASS` |
| **M3** | Temporal Workflow 4 Phase (`AiDlcCycleWorkflow`), cổng duyệt SHA-256 duy nhất, Dev↔QA loop, `FixtureHarnessAdapter` | **DONE** | `ruff=0`, `mypy=0`, `21/21 PASS` |
| **M4** | `WorkspaceManager` (fencing lease), `DockerSandboxRunner`, `tree_sha256`, `SecretScanner`, `validate_and_commit_git` | **DONE** | `ruff=0`, `mypy=0`, `24/24 PASS` |
| **M5** | Full REST API (`/api/v1/*`), `platform-worker` wiring, E2E integration tests | **DONE** | `ruff=0`, `mypy=0`, `25/25 PASS` |

---

## Milestone M0 — DeepSeek Harness PoC & Adapter Contract (`DONE`)

### 1. Những gì đã triển khai
- **Tách độc lập 5 System Prompt** tại `src/aidlc/definitions/data/prompts/` (`global.md`, `product.md`, `architecture.md`, `dev.md`, `qa.md`) để `PromptAssembler` nạp theo kiến trúc 5 lớp và tính `prompt_bundle_revision` (SHA-256).
- **Kéo & biên dịch mã nguồn `deepseek-ai/deepseek-harness@a27af8b`** vào `vendor/deepseek-harness/` trên **Node `v24.22.3`** + `pnpm@11.28.5` (đủ 483 workspace packages, biên dịch thành công `apps/cli/lib/bin.js`).
- **Hợp đồng thực thi (`src/aidlc/contracts/`):** `AgentExecutionRequest`, `AgentExecutionResult`, `LLMProfile` (mặc định `deepseek-flash` unified thinking/non-thinking), `CollaborationRequest/Response`, `ReasonCode` chuẩn.
- **Lớp `HarnessAdapter` (`src/aidlc/harness/`):**
  - `HarnessAdapter` Protocol (`protocol.py`) + `FixtureHarnessAdapter` (`fixture_adapter.py`) để test toàn bộ workflow không tốn token LLM.
  - `cordis_patch.py`: sinh overlay `--patch` Cordis theo đúng row ID trong `dsh-base` (`system-prompt`, `agent-default-model`, `llm-deepseek`, tắt telemetry/subagent/web, tắt `tool-bash`/`tool-pwsh` cho Product/Architecture).
  - `ndjson_parser.py`: phân tích luồng sự kiện `--profile headless --json` khớp `json-stream.ts` (tích lũy `inputTokens`, `outputTokens`, `cacheReadTokens`, `reasoningTokens`, `tool_calls`).
  - `process_guard.py`: lọc biến môi trường tối thiểu, đặt `PYTHONUTF8=1`, che giấu secret (`sanitize_text`), hủy cây tiến trình sạch trên cả Windows (`CTRL_BREAK_EVENT` + `taskkill /F /T`) và POSIX (`killpg`).
  - `deepseek_adapter.py`: tự nhận diện Node 24 từ `nvm4w`, gọi trực tiếp `vendor/deepseek-harness/apps/cli/lib/bin.js`, gửi heartbeat, chặn vượt `max_tool_calls`, và hậu kiểm `allowed_write_paths` (báo `WORKSPACE_CONFLICT` nếu QA sửa `src/`).

### 2. Điểm kỹ thuật quan trọng cần lưu ý
1. **Ranh giới Adapter vs Harness:** `vendor/deepseek-harness` giữ trọn Agent Loop, tool runtime, compaction và gọi DeepSeek API; `DeepSeekHarnessAdapter` chỉ làm cầu nối dịch hợp đồng và thực thi các rào chắn cứng ngoài mô hình (timeout, `max_tool_calls`, kiểm tra file bị sửa).
2. **Yêu cầu Node 24 trên Windows:** `@deepseek-ai/dsh@0.4.0-rc.1` yêu cầu `node ^24.22.3 || >=26.13.1`. Adapter tự tìm `C:\Users\PC\AppData\Local\nvm\v24.22.3\node.exe` nên không ảnh hưởng Node 22 mặc định của máy.
3. **Bẫy Windows đã khắc phục sẵn:** (a) `shlex.split(..., posix=False)` giữ dấu ngoặc kép quanh path → cần `.strip('"')`; (b) Python subprocess trên Windows mặc định đọc stdin bằng `cp1252` → bắt buộc gắn `PYTHONUTF8=1`; (c) không ghi đè `abort_reason` khi timeout monitor chạy song song lúc hủy tiến trình.
4. **Điều kiện chạy `--mode live`:** Chỉ cần tạo `.env` từ `.env.example` và điền `DEEPSEEK_API_KEY`, sau đó chạy `.\.venv\Scripts\aidlc.exe harness health` và `.\.venv\Scripts\aidlc.exe harness poc --mode live`.

---

## Milestone M1 — Foundation Monolith, DB, YAML Definitions & BlobStorage (`DONE`)

### 1. Những gì đã triển khai
- **Cấu trúc Modular Monolith & Hạ tầng:**
  - [compose.yaml](file:///D:/SDSV/agent-build/compose.yaml) (6 dịch vụ tối giản: `aidlc-db`, `temporal-db`, `temporal`, `temporal-ui`, `migrate`, `platform-api`, `platform-worker`) và multi-target [Dockerfile](file:///D:/SDSV/agent-build/Dockerfile) (`target: api | worker`).
  - Lõi dùng chung `src/aidlc/core/`: [config.py](file:///D:/SDSV/agent-build/src/aidlc/core/config.py) (cấu hình DB/Temporal/JWT/Storage/DeepSeek), [exceptions.py](file:///D:/SDSV/agent-build/src/aidlc/core/exceptions.py) (envelope lỗi JSON thống nhất `{"error": {"code", "message", "details"}}`), [logging.py](file:///D:/SDSV/agent-build/src/aidlc/core/logging.py) (JSON structured logs), [security.py](file:///D:/SDSV/agent-build/src/aidlc/core/security.py) (bcrypt + JWT HS256).
- **YAML Source of Truth & Kiểm định toàn vẹn tĩnh (`src/aidlc/definitions/`):**
  - Toàn bộ định nghĩa đóng gói tại `src/aidlc/definitions/data/`: `global.yaml`, `phases.yaml` (4 phase, chỉ Phase 01 bật `human_approval_gate: true`), `agents/{product,architecture,dev,qa}.yaml`, `artifacts/catalog.yaml` (đủ **22 artifact** chuẩn với quyền sở hữu, schema, prefix ID, phụ thuộc và `default_loading_policy`).
  - [loader.py](file:///D:/SDSV/agent-build/src/aidlc/definitions/loader.py): `_UniqueKeySafeLoader` chặn trùng khóa YAML ngay khi parse.
  - [integrity.py](file:///D:/SDSV/agent-build/src/aidlc/definitions/integrity.py): 8 luật kiểm định `INT-001`..`INT-008` (đúng 4 Agent, chỉ Phase 01 có human gate, cấm Agent giữ reserved authority, kiểm tra tồn tại file prompt, sở hữu artifact duy nhất, đồ thị phụ thuộc không chu trình, phân quyền workspace cứng QA không đụng `src/` & Dev không đụng `tests/qa/`).
  - [registry.py](file:///D:/SDSV/agent-build/src/aidlc/definitions/registry.py): tính `definition_revision` (SHA-256 toàn bộ thư mục `data/`) và lệnh CLI `aidlc definitions validate`.
- **Cơ sở dữ liệu Miền 9 bảng + Alembic (`src/aidlc/db/`, `migrations/`):**
  - [models.py](file:///D:/SDSV/agent-build/src/aidlc/db/models.py) & [0001_initial_aidlc_schema.py](file:///D:/SDSV/agent-build/migrations/versions/0001_initial_aidlc_schema.py): đủ 9 bảng (`users`, `projects`, `workflow_runs`, `artifacts`, `artifact_dependencies`, `approval_records`, `collaboration_records`, `execution_attempts`, `workspace_leases`) kèm `UNIQUE(project_id, workflow_id, artifact_key, version)`, `UNIQUE(workflow_id, idempotency_key)` và `CHECK` constraints.
- **Cross-Platform `BlobStorage` (`src/aidlc/artifacts/blob_storage.py`):**
  - Giao diện `BlobStorage` Protocol (sẵn sàng hoán đổi sang S3) + `LocalFSBlobStorage` ghi tệp tạm cùng thư mục → `fsync(fd)` → `os.replace()` (atomic trên cả Windows và Linux, chỉ `fsync` thư mục khi `os.name == "posix"` — khắc phục triệt để lỗi `os.open` POSIX-only của hệ thống cũ) + tự động kiểm chứng SHA-256 khi đọc.
- **Entrypoints:** [main.py](file:///D:/SDSV/agent-build/src/aidlc/api/main.py) (FastAPI `/health` + unified exception handlers) và [worker.py](file:///D:/SDSV/agent-build/src/aidlc/worker.py).

### 2. Điểm kỹ thuật quan trọng cần lưu ý
1. **Chống trôi hợp đồng bằng `definition_revision`:** Mọi thay đổi nhỏ nhất trong file YAML hoặc System Prompt đều làm đổi SHA-256 `definition_revision`, giúp truy vết chính xác một workflow đã chạy dưới phiên bản luật nào.
2. **Tương thích kép PostgreSQL 16 & SQLite (`aiosqlite`):** Mô hình ORM dùng kiểu chuẩn SQLAlchemy (`JSON`, `String(36)`, `DateTime(timezone=True)`) nên production chạy PostgreSQL 16 qua `asyncpg` còn unit/CI test chạy trực tiếp trên SQLite async không cần dựng container DB.
3. **Sửa lỗi Windows trên `LocalFSBlobStorage`:** Không bao giờ gọi `os.open(dir_path, os.O_RDONLY)` trên Windows; `os.replace()` trên cùng ổ đĩa vẫn đảm bảo thay thế nguyên tử và `get_verified()` phát hiện ngay bit-rot/tampering.

### 3. Kết quả kiểm thử M1
- `ruff check src tests`: **PASS** (0 lỗi)
- `mypy src tests` (`strict = true`): **PASS** (34 files, 0 lỗi)
- `pytest`: **15/15 PASS** (6 test M1 mới tại [test_m1_foundation.py](file:///D:/SDSV/agent-build/tests/unit/test_m1_foundation.py) + 9 test M0)
- `.\.venv\Scripts\aidlc.exe definitions validate`: **valid=true** (4 phases, 4 agents, 22 artifacts)

---

## Milestone M2 — Artifact Store, Stale Engine, 3-Tier Validators & Context Builder (`DONE`)

### 1. Những gì đã triển khai
- **Immutable `ArtifactStore` & Lan truyền `STALE` (`src/aidlc/artifacts/`):**
  - [store.py](file:///D:/SDSV/agent-build/src/aidlc/artifacts/store.py): Xuất bản artifact bất biến (tăng `version = latest + 1`, đánh dấu bản cũ `SUPERSEDED`, liên kết `supersedes_artifact_id`), chặn ghi trùng bằng `(workflow_id, idempotency_key)` khi Temporal Activity retry, kiểm tra quyền sở hữu `owner_agent`, và kiểm soát chuyển trạng thái hợp lệ (`DRAFT → VALIDATED → APPROVED / STALE / SUPERSEDED / ARCHIVED`).
  - [stale.py](file:///D:/SDSV/agent-build/src/aidlc/artifacts/stale.py): Duyệt BFS ngược trên đồ thị `artifact_dependencies` — khi một artifact gốc xuất bản phiên bản mới (`v+1`), mọi artifact downstream đang `VALIDATED`/`APPROVED` phụ thuộc trực tiếp **hoặc bắc cầu** (vd: `requirements.md` → `architecture.md` → `module-design.md`) đều bị đánh dấu `STALE` trong cùng transaction DB.
- **Pipeline Kiểm định Xác định 3 Tầng (`src/aidlc/validation/`):**
  - [json_validator.py](file:///D:/SDSV/agent-build/src/aidlc/validation/json_validator.py): Parse JSON nghiêm ngặt (chặn trùng khóa, chặn `NaN`/`Infinity`) + JSON Schema Draft 2020-12 (cấm external `$ref`).
  - [markdown_profile.py](file:///D:/SDSV/agent-build/src/aidlc/validation/markdown_profile.py): Kiểm tra YAML front-matter bắt buộc, đúng thứ tự các tiêu đề H2 theo catalog, và trích xuất định danh `PREFIX-NNN` duy nhất (báo lỗi nếu trùng ID).
  - [openapi_validator.py](file:///D:/SDSV/agent-build/src/aidlc/validation/openapi_validator.py): Kiểm tra `api-contracts.yaml` bằng strict YAML loader (cấm duplicate key), xác nhận cấu trúc OpenAPI 3.0/3.1 (`openapi`, `info`, `paths`, HTTP methods, `responses`) và trích xuất `API-NNN` + `x-requirement-ids`.
  - [cross_refs.py](file:///D:/SDSV/agent-build/src/aidlc/validation/cross_refs.py) & [pipeline.py](file:///D:/SDSV/agent-build/src/aidlc/validation/pipeline.py): Gộp đủ 3 tầng (Ownership + Schema/Profile + Cross-Ref) phát hiện orphan ID (`FR-999` không tồn tại), kiểm tra bao phủ `US-NNN → AC-NNN` và `AC-NNN → TC-NNN` (100%).
- **`ContextBuilder` (`src/aidlc/context/builder.py`):**
  - Áp dụng đủ 5 mức `LoadingPolicy` (`EAGER`, `FILTERED` theo ID/section, `SUMMARY` front-matter + H2 + IDs, `METADATA_ONLY` 0 byte nội dung, `ON_DEMAND`).
  - Từ chối ngay nếu thiếu đầu vào bắt buộc (`MISSING_CONTEXT`), gặp artifact `STALE` (`STALE_ARTIFACT`), hoặc vượt ngân sách token (`CONTEXT_BUDGET_EXCEEDED` — **fail-closed**, tuyệt đối không cắt xén im lặng).

### 2. Điểm kỹ thuật quan trọng cần lưu ý
1. **Lan truyền `STALE` bắc cầu:** Nếu `requirements.md` lên `v2`, không chỉ `architecture.md` (phụ thuộc trực tiếp) mà cả `module-design.md` (phụ thuộc `architecture.md`) đều chuyển sang `STALE`, ngăn chặn hoàn toàn việc Phase 03/04 chạy trên thiết kế đã lỗi thời.
2. **Fail-closed Token Budget:** Khi ngữ cảnh bắt buộc vượt `max_input_tokens`, `ContextBuilder` trả về `ok=False, reason_code=CONTEXT_BUDGET_EXCEEDED` thay vì cắt cụt chuỗi — buộc Workflow chia nhỏ batch hoặc chuyển `NEEDS_INTERVENTION` minh bạch.

### 3. Kết quả kiểm thử M2
- `ruff check src tests`: **PASS** (0 lỗi)
- `mypy src tests` (`strict = true`): **PASS** (45 files, 0 lỗi)
- `pytest`: **18/18 PASS** (bổ sung [test_m2_artifacts_validation_context.py](file:///D:/SDSV/agent-build/tests/unit/test_m2_artifacts_validation_context.py))

---

## Milestone M3 — Temporal Workflow 4 Phase với `FixtureHarnessAdapter` (`DONE`)

### 1. Những gì đã triển khai
- **Mô hình Payload thuần túy xác định (`src/aidlc/workflows/models.py`):** Các `@dataclass` chuẩn thư viện (không import SQLAlchemy/Docker/OS) cho `CycleWorkflowInput`, `ApprovalSubmission`, `ApprovalAck`, `InterventionAction`, `WorkflowProgress`, `CycleWorkflowResult` và I/O từng Activity.
- **Temporal Workflow 4 Phase (`src/aidlc/workflows/cycle_workflow.py` — `AiDlcCycleWorkflow`):**
  - **Phase 01 (`PHASE_01_DISCOVERY`) + Cổng duyệt Con người Duy nhất:** Chạy `product-agent` kèm retry validation (`max 3`) và bounded collaboration (`max_hops=1`, `max 3/phase`), sau đó dừng ở `AWAITING_REQUIREMENTS_APPROVAL`. `@workflow.update submit_requirement_approval` đối chiếu đồng bộ `manifest_sha256` chống stale approval; xử lý `CHANGES_REQUESTED` (`max 3` vòng) hoặc chuyển sang Phase 02 khi `APPROVED`.
  - **Phase 02 (`PHASE_02_ARCHITECTURE`):** Không có cổng duyệt con người; nếu cộng tác phát hiện cần sửa yêu cầu đã duyệt (`changes_approved_scope=True`), lập tức khóa sang `NEEDS_INTERVENTION` (`CONFLICTING_DECISIONS`).
  - **Phase 03 (`PHASE_03_CONSTRUCTION`):** Vòng lặp tự động có giới hạn `Dev → Build/Unit → QA → Evaluate` (`max_dev_fix_attempts=3`, `max_dev_qa_cycles=3`), đối chiếu khớp `evaluated_tree_sha256 == dev_tree_sha256`, và **dừng sớm vào `NEEDS_INTERVENTION`** nếu `defect_hash` lặp y hệt 2 vòng liên tiếp.
  - **Phase 04 (`PHASE_04_DELIVERY`):** Tự động gọi Activity bàn giao & commit Git khi QA Gate pass, trả `COMPLETED`.
  - **Điều khiển & Quan sát:** `@workflow.query get_status()`, `@workflow.signal resume_intervention`, `@workflow.signal abort`.
- **Activities (`src/aidlc/workflows/activities.py`):** `AiDlcActivities` nối trực tiếp với `HarnessAdapter` (chạy không cần LLM bằng `FixtureHarnessAdapter` và sẵn sàng hoán đổi sang `DeepSeekHarnessAdapter`) kèm `activity.heartbeat(...)`.
- **Kiểm thử Temporal thật (`tests/workflow/test_m3_temporal_workflow.py`):** Chạy trên `WorkflowEnvironment.start_time_skipping()` thật (không mock Temporal!) cho 3 kịch bản: (1) Happy path + từ chối stale SHA-256, (2) `CHANGES_REQUESTED` revision 2 + Dev↔QA tự sửa lỗi ở cycle 2 rồi pass, (3) `defect_hash` lặp → `NEEDS_INTERVENTION` → `@signal abort`.

### 2. Điểm kỹ thuật quan trọng cần lưu ý (Bẫy thực tế của Temporal Python SDK)
1. **Cách ly tuyệt đối `workflows/__init__.py` khỏi I/O:** Temporal Determinism Sandbox thực thi `workflows/__init__.py` trước khi nạp workflow. Nếu `__init__.py` import `activities.py` (vốn kéo theo `Path(__file__).resolve()`), Sandbox lập tức báo lỗi `pathlib.Path.resolve restricted`. Do đó `workflows/__init__.py` **chỉ export Workflow + Models**, còn `AiDlcActivities` luôn import từ `aidlc.workflows.activities`.
2. **Truyền `result_type=` khi gọi Activity theo tên chuỗi:** Gọi `workflow.execute_activity("run_agent_phase_task", ..., result_type=AgentPhaseActivityResult)` bắt buộc kèm `result_type`, nếu không Temporal sẽ trả `dict` thô thay vì dataclass.
3. **Không ném Exception cho lỗi nghiệp vụ:** Mọi lỗi build/test/QA/validation được trả về trong dataclass có cấu trúc để Workflow tự quyết định vòng lặp nghiệp vụ thay vì để Temporal infra-retry mù quáng cùng một đầu vào lỗi.

### 3. Kết quả kiểm thử M3
- `ruff check src tests`: **PASS** (0 lỗi)
- `mypy src tests` (`strict = true`): **PASS** (50 files, 0 lỗi)
- `pytest`: **21/21 PASS** (`7.19s`, gồm 3 bài test Temporal Workflow thật tại [test_m3_temporal_workflow.py](file:///D:/SDSV/agent-build/tests/workflow/test_m3_temporal_workflow.py))

---

## Milestone M4 — Docker Sandbox, Workspace Lease & Git Delivery (`DONE`)

### 1. Những gì đã triển khai
- **Quản lý Workspace & Khóa Fencing đơn điệu (`src/aidlc/workspace/manager.py`):**
  - Cấp phát thư mục cô lập theo từng workflow `<workspaces_root>/<project_id>/<workflow_id>/{repo, .aidlc-runtime, artifacts-stage}`.
  - `WorkspaceManager.acquire_lease` / `assert_valid_lease` / `release_lease` quản lý `fencing_token` tăng đơn điệu trên bảng `workspace_leases` + phản chiếu ra `.aidlc-runtime/lock.json`. Chặn ngay tranh chấp ghi đồng thời và từ chối mọi worker cũ cầm `fencing_token` hết hạn với lỗi `WORKSPACE_CONFLICT`.
- **Giao vận Git xác định & Quét Bí mật (`src/aidlc/workspace/git_ops.py`):**
  - `init_git_repo()`: khởi tạo nhánh `main`, cấu hình tác giả nội bộ và `.gitignore` chuẩn.
  - `compute_tree_sha256()`: băm xác định toàn bộ cây mã nguồn/test (sắp xếp theo POSIX path, bỏ qua `.git/`, `.venv/`, `node_modules/`, `__pycache__/`).
  - `scan_repo_for_secrets()`: chặn các tệp `.env`, `.env.local`, `id_rsa`, `*.pem/*.key` và các mẫu khóa (`sk-...`, `ghp_...`, `BEGIN PRIVATE KEY`, `DEEPSEEK_API_KEY=...`).
  - `validate_and_commit_git()`: đối chiếu `tree_sha256` khớp bản QA đã PASS, quét 0 secret leak, tạo đúng 1 Conventional Commit kèm trailer truy vết (`Workflow-Id`, `Requirements-Approval-SHA`, `Verified-Tree-SHA`, `QA-Report-Version`); nếu lỗi thì `git reset` sạch.
- **Docker Sandbox tăng cường bảo mật (`src/aidlc/sandbox/docker_runner.py`):**
  - `DockerSandboxRunner.build_docker_args()` áp đặt: `--rm`, `--cap-drop=ALL`, `--security-opt=no-new-privileges:true`, `--pids-limit=256`, `--memory=2g`, `--cpus=2`, `--read-only`, `--tmpfs /tmp`, `--network=none` ở pha chạy test.
  - Phân quyền mount cứng theo vai trò: `qa` mount `/workspace:ro` + `/workspace/tests/qa:rw`; `dev` mount `/workspace:rw` + `/workspace/tests/qa:ro`.
  - Lọc bỏ tuyệt đối `DEEPSEEK_API_KEY`, `JWT_SECRET_KEY`, `DATABASE_URL` khỏi biến môi trường container và áp timeout + `terminate_process_tree`.

### 2. Điểm kỹ thuật quan trọng cần lưu ý
1. **Bảo vệ kép chống gian lận test:** Rào chắn nằm ở tầng Docker mount (`:ro`) + hậu kiểm `allowed_write_paths` ở Adapter + đối chiếu `tree_sha256` ở Delivery, không phụ thuộc vào việc "nhờ LLM tuân thủ".
2. **An toàn bàn giao cục bộ trên Windows:** Mọi đường dẫn được chuẩn hóa POSIX khi tính `tree_sha256` nên kết quả hash giống hệt giữa Windows host và Linux container.

### 3. Kết quả kiểm thử M4
- `ruff check src tests`: **PASS** (0 lỗi)
- `mypy src tests` (`strict = true`): **PASS** (56 files, 0 lỗi)
- `pytest`: **24/24 PASS** (`8.00s`, bổ sung [test_m4_workspace_sandbox_git.py](file:///D:/SDSV/agent-build/tests/unit/test_m4_workspace_sandbox_git.py))

---

## Milestone M5 — Full REST API, Worker Wiring & E2E Integration (`DONE`)

### 1. Những gì đã triển khai
- **Cầu nối Temporal cho API (`src/aidlc/api/deps.py`):**
  - Giao diện `WorkflowBridge` Protocol + `TemporalWorkflowBridge` kết nối `platform-api` với Temporal Server (`start_workflow`, `query get_status`, `execute_update submit_requirement_approval`, `signal resume_intervention/abort`).
  - Dependency JWT `get_current_user` xác thực Bearer token và kiểm tra tài khoản active.
- **Đầy đủ bộ REST API `/api/v1/*` (`src/aidlc/api/routers/`):**
  - [auth.py](file:///D:/SDSV/agent-build/src/aidlc/api/routers/auth.py): `POST /api/v1/auth/register`, `POST /api/v1/auth/login`, `GET /api/v1/users/me`.
  - [projects.py](file:///D:/SDSV/agent-build/src/aidlc/api/routers/projects.py): `POST /api/v1/projects`, `GET /api/v1/projects`, `GET /api/v1/projects/{project_id}` (chặn truy cập chéo user).
  - [workflows.py](file:///D:/SDSV/agent-build/src/aidlc/api/routers/workflows.py):
    - `POST /api/v1/projects/{project_id}/workflows` → `202 Accepted` + khởi chạy `AiDlcCycleWorkflow`.
    - `GET /api/v1/workflows/{workflow_id}` → hợp nhất read-model DB + live Temporal query `get_status()`.
    - `POST /api/v1/workflows/{workflow_id}/approval` → chuyển tiếp `@workflow.update submit_requirement_approval`, trả **`409 Conflict` (`STALE_APPROVAL`)** nếu lệch SHA-256, và ghi `ApprovalRecordModel` khi chấp thuận.
    - `POST /api/v1/workflows/{workflow_id}/intervention` → chỉ mở khi workflow ở `NEEDS_INTERVENTION`.
    - `GET /api/v1/workflows/{workflow_id}/artifacts` (hỗ trợ `latest_only`, lọc `status=STALE`) & `GET /api/v1/workflows/{workflow_id}/artifacts/{artifact_id}/content` (xác minh SHA-256 trước khi trả).
    - `GET /api/v1/workflows/{workflow_id}/collaborations` & `GET /api/v1/workflows/{workflow_id}/delivery`.
  - [main.py](file:///D:/SDSV/agent-build/src/aidlc/api/main.py): Gắn đầy đủ các router + chuẩn hóa 1 định dạng lỗi JSON thống nhất `{"error": {"code", "message", "details"}}` cho cả lỗi nghiệp vụ lẫn 401/403/404/409.
- **Nối hoàn chỉnh `platform-worker` (`src/aidlc/worker.py`):**
  - Tự chọn `DeepSeekHarnessAdapter` (`AIDLC_HARNESS_MODE=live`, mặc định) hoặc `FixtureHarnessAdapter` (`AIDLC_HARNESS_MODE=fixture`), đăng ký `AiDlcCycleWorkflow` và đầy đủ 6 Activities lên Temporal `task_queue`.
- **Kiểm thử End-to-End (`tests/integration/test_m5_api_e2e.py`):**
  - Chạy trọn chu trình thật qua HTTP (`httpx.ASGITransport`) + JWT + DB + Temporal `WorkflowEnvironment.start_time_skipping()` + `Worker`: Register → Login → Create Project → Start Workflow (`202`) → chờ Phase 01 Approval → gửi SHA cũ nhận `409 STALE_APPROVAL` → gửi SHA chuẩn nhận `200 OK` → Phases 02–04 tự chạy đến `COMPLETED` → xác minh `/delivery`, `/artifacts`, `/artifacts/{id}/content`, `/collaborations`.

### 2. Điểm kỹ thuật quan trọng cần lưu ý khi vận hành thật
1. **Hai tiến trình runtime tách biệt nhưng chung 1 codebase & 1 DB:**
   - Process 1 (API): `.\.venv\Scripts\uvicorn.exe aidlc.api.main:app --host 127.0.0.1 --port 8000`
   - Process 2 (Worker): `.\.venv\Scripts\python.exe -m aidlc.worker`
2. **Để chạy dự án MVP thật với DeepSeek API:**
   - Bật Docker Desktop và chạy `docker compose up -d aidlc-db temporal-db temporal temporal-ui`.
   - Tạo `.env` từ `.env.example` với `DEEPSEEK_API_KEY=...` và `DATABASE_URL=postgresql+asyncpg://aidlc:aidlc@localhost:5432/aidlc_db`.
   - Chạy `.\.venv\Scripts\alembic.exe upgrade head`, khởi động `platform-worker` và `platform-api`, sau đó tạo project và gọi API `/api/v1/projects/{id}/workflows`.

### 3. Kết quả kiểm thử M5 & Toàn dự án (M0 → M5)
- `ruff check src tests`: **PASS** (0 lỗi)
- `mypy src tests` (`strict = true`): **PASS** (62 files, 0 lỗi)
- `pytest -v`: **25/25 PASS** (`9.45s`) — phủ đủ unit tests, Temporal workflow tests, và full API→Temporal E2E test.
