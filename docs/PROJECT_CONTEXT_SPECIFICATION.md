# PROJECT_CONTEXT_SPECIFICATION — Đặc tả Ngữ cảnh Kiến trúc Dự án AI-DLC

> **Mục đích tài liệu:** Tài liệu Đặc tả Ngữ cảnh Dự án (Project Context Specification) được trích xuất trực tiếp từ mã nguồn và hệ thống tài liệu của kho lưu trữ `d:\SDSV\AIDLC\AI-DLC` nhằm làm đầu vào chuẩn để thiết kế một dự án AI-DLC mới từ đầu, tách biệt rõ ràng các **mẫu kiến trúc tái sử dụng (Reusable Patterns)** khỏi **logic đặc thù dự án (Project-Specific Logic)** và chỉ rõ các **khoảng trống thực thi**.
>
> **Ngày phân tích:** 2026-12-29  
> **Quy ước nhãn độ tin cậy (Confidence Labels):**
> - `VERIFIED`: Xác nhận trực tiếp từ mã nguồn thực tế (Python, YAML, JSON Schema, Dockerfile, Compose, migrations, tests).
> - `DOCUMENTED`: Được mô tả trong tài liệu thiết kế/yêu cầu nhưng chưa được triển khai hoặc chưa thể xác minh chạy thực tế trong mã nguồn.
> - `INFERRED`: Suy luận hợp lý từ cấu trúc, chữ ký mã nguồn và hành vi thực thi quan sát được.
> - `UNKNOWN`: Không đủ bằng chứng trong kho lưu trữ hiện tại.

---

## 1. Tóm tắt điều hành (Executive Summary)

Kho lưu trữ `d:\SDSV\AIDLC\AI-DLC` triển khai **ATC AI-DLC / ADLC (AI-Driven / Agentic Development Life Cycle)** — một nền tảng tự động hoá vòng đời phát triển phần mềm có kiểm soát bởi con người (Human-in-the-Loop, Spec-Driven, Agile) (`VERIFIED`: `README.md`, `project_requirement.md`, `agent_runtime/src/adlc/`).

Về mặt thực thi thực tế, kho lưu trữ gồm **3 thành phần tách biệt rõ rệt về mức độ hoàn thiện** (`VERIFIED`):

1. **`agent_runtime/` (Lõi kiến trúc trưởng thành nhất — Milestone M1–M4 Foundation + M5 In Progress):**
   - **Nguồn chân lý dạng YAML có kiểu nghiêm ngặt (`agent_runtime/src/adlc/definitions/data/`):** 108 tệp định nghĩa gồm **8 Agent**, **36 Task** (trải trên **17 LLM stages** thuộc **6 Phase**), **101 Artifact** (84 `ART-*`, 14 `X-*` control, 3 `X-*` internal), **12 Capability**, **18 Check** (11 `implemented`, 7 `pending`), **2 Skill mẫu**, **19 JSON Schema Draft 2020-12**, và **32 Markdown Profile**.
   - **Strict Loader & 14 nhóm luật toàn vẹn `INT-*`** (`definitions/loader.py`, `definitions/integrity.py`) kèm hash `revision` SHA-256 chuẩn hoá và `Registry` bất biến (`registry.py`) cùng `ContractBundle` (`contract_spec.py`, `contract_catalog.py`).
   - **Artifact Store bất biến content-addressed (SHA-256)** & **State Store** trên PostgreSQL với 8 Alembic migrations (`artifacts/store.py`, `artifacts/state.py`, `artifacts/models.py`).
   - **Temporal Durable Workflow (`workflows/cycle.py`, `workflows/activities.py`, `workflows/review.py`)** và **Execution Runtime với `FixtureHarness` mô phỏng (`runtime/execute.py`, `runtime/context.py`, `runtime/harness.py`)** đã chạy được luồng fixture greenfield/brownfield qua Ideation → Inception → Human Review (chặn stale approval, hỗ trợ revision loop) → Construction Design (`3.1`–`3.3`), và **chặn có chủ đích** tại bước khóa Baseline (`lock_baseline`) do chưa có `baseline-validator` và chưa triển khai thực thi LLM/sandbox thật (`VERIFIED`: `workflows/activities.py:lock_baseline`, `tests/test_fixture_activities_integration.py`).
2. **`backend/` (Portal / Outer Backend Scaffold độc lập — chưa tích hợp với `agent_runtime/`):**
   - FastAPI + SQLAlchemy 2 Async + PyJWT + bcrypt cung cấp 11 endpoint REST cơ bản cho `user` (đăng ký/đăng nhập JWT), `project`, `connection`, `notification` (`VERIFIED`: `backend/app/main.py`, `backend/app/modules/*`).
   - **Khoảng trống lớn:** Chưa có migration Alembic (`backend/migrations/versions/` trống), chưa có test (`backend/tests/` trống), `models.py` và `repository.py` ở từng module là tệp 0 byte, không có `Dockerfile` hay service trong `compose.yaml`, và **hoàn toàn chưa có code kết nối tới Temporal hay `agent_runtime`** (`VERIFIED`).
3. **`frontend/` (Placeholder tối thiểu — M6 chưa bắt đầu):**
   - Ứng dụng React 19 + Vite 6 gồm đúng 8 dòng (`frontend/src/main.jsx`), chỉ hiển thị chuỗi tĩnh `"Agent workflow đang được phát triển."` (`VERIFIED`).

**Giá trị tái sử dụng cốt lõi cho dự án AI-DLC mới:** Thiết kế **Contract-First YAML Source of Truth + Strict Integrity Validator + Artifact-Only Immutable Communication + Temporal Durable Orchestration + Fail-Closed Provenance & Human Checkpoints** là nền tảng kiến trúc cực kỳ vững chắc và độc lập với nhà cung cấp LLM (`VERIFIED` + `INFERRED`). Tuy nhiên, khi thiết kế hệ thống mới cần xử lý dứt điểm các khoản nợ nối dây (`RT-001`..`RT-010`), hợp nhất ranh giới giữa `backend/` và `agent_runtime/`, định nghĩa schema cho 35 artifact Construction (`ART-3.*`), và xây dựng lớp Sandbox + Real Harness Adapter.

---

## 2. Tổng quan dự án (Project Overview)

### 2.1 Mục đích và mục tiêu chính
- **Mục đích (`VERIFIED` / `DOCUMENTED`):** Xây dựng nền tảng nội bộ tự động hoá vòng đời phát triển phần mềm có kiểm soát (controlled software delivery), biến yêu cầu nghiệp vụ (từ Jira, Confluence, mô tả dự án hoặc repo có sẵn) thành đặc tả đã duyệt, mã nguồn, bộ kiểm thử, bằng chứng thực thi và Pull Request sẵn sàng cho con người review (`project_requirement.md:§1–§2`, `docs/agent_implementation_plan.md`).
- **Triết lý thiết kế (`VERIFIED`):**
  - Không xây dựng một coding agent đa dụng mới từ đầu mà xây dựng lớp điều phối & kiểm soát hợp đồng đặt phía trên một harness có sẵn (`project_requirement.md:§1, §5`).
  - Hỗ trợ cả **Greenfield** (dự án mới) và **Brownfield** (mã nguồn sẵn có, thêm stage `2.1` reverse engineering tạo `codekb/`) (`VERIFIED`: `phases.yaml`, `workflows/activities.py:prepare_cycle`).
  - **Không tự động triển khai production, không cấp phát hạ tầng, không tự merge PR** (`VERIFIED`: `global.yaml:reserved_authorities`, `project_requirement.md:§2`).

### 2.2 Khả năng cốt lõi và trạng thái thực tế

| Khả năng / Nhóm tính năng | Trạng thái thực tế | Bằng chứng nguồn | Nhãn |
|---|---|---|---|
| Quản lý danh mục Agent / Task / Artifact / Phase / Skill / Check bằng YAML | Đã triển khai đầy đủ + CLI | `agent_runtime/src/adlc/definitions/*`, `registry.py`, `cli.py` | `VERIFIED` |
| Xác thực nội dung JSON Schema 2020-12, Markdown Profile (`PREFIX-NNN`), Bundle (`codekb/`), Cross-ref | Đã triển khai (cho Ideation + Inception + Controls); Cross-ref chưa nối vào `execute.py` | `agent_runtime/src/adlc/schemas/*`, `docs/contracts/09-runtime-integration-guide.md` | `VERIFIED` |
| Lưu trữ Artifact bất biến Content-Addressed (SHA-256) + Lineage + Idempotency | Đã triển khai trên PostgreSQL + local filesystem | `agent_runtime/src/adlc/artifacts/{store,state,models}.py` | `VERIFIED` |
| Điều phối chu kỳ bền vững (Temporal Workflow + Durable Review Wait + Retry) | Đã triển khai lõi `CycleWorkflow` cho mô phỏng fixture; thiếu Unit DAG & 3.6 Triage Routing | `agent_runtime/src/adlc/workflows/{cycle,activities,review,fixtures}.py` | `VERIFIED` |
| Quản lý User/Auth JWT, Project, Connection, Notification | Đã triển khai API scaffold trong `backend/` (chưa có migrations/tests) | `backend/app/modules/{user,project,connection,notification}/*` | `VERIFIED` |
| Mô phỏng tích hợp MCP (Confluence/Jira/GitHub) | Mới định nghĩa Schema (`X-INTAKE@2.0.0`, `X-MCP-OUTBOUND@1.0.0`) và `sample_content()` | `definitions/data/schemas/json/adlc.mcp.*.schema.json`, `contracts.py` | `VERIFIED` |
| Web UI tạo cycle, theo dõi tiến độ, duyệt Inception, xuất delivery (M6) | Chưa triển khai (mới có stub 8 dòng) | `frontend/src/main.jsx`, `status.md` | `VERIFIED` |
| Sandbox cô lập, Baseline Validator, Same-commit Quality Gate, 35 Schema Construction (M7) | Chưa triển khai (fail-closed) | `workflows/activities.py:prepare_delivery`, `artifacts/construction.yaml` | `VERIFIED` |
| Real LLM Provider & Harness Adapter (Claude Code / OpenHands) (M8) | Chưa triển khai (`FixtureHarness` bắt buộc) | `runtime/execute.py:25`, `status.md` | `VERIFIED` |

### 2.3 Công nghệ và framework chính (`VERIFIED`)

| Thành phần | Công nghệ / Thư viện | Phiên bản ghim | Nguồn |
|---|---|---|---|
| Ngôn ngữ Backend & Runtime | Python | `>=3.12,<3.13` | `backend/.python-version`, `backend/pyproject.toml`, `agent_runtime/pyproject.toml` |
| Web Framework | FastAPI + Uvicorn (`standard`) | `fastapi>=0.115,<1`, `uvicorn>=0.30,<1` | `backend/pyproject.toml`, `agent_runtime/pyproject.toml` |
| Orchestration Engine | Temporal (`temporalio` SDK + Server + UI) | SDK `>=1.8,<2`; Server `1.27.2`; UI `2.38.0` | `agent_runtime/pyproject.toml`, `compose.yaml` |
| Database & ORM | PostgreSQL 16 (2 instance riêng trong Compose), SQLite (`aiosqlite` mặc định ở `backend`), SQLAlchemy 2 Async, `asyncpg`, Alembic | `sqlalchemy>=2.0`, `asyncpg>=0.29`, `alembic>=1.13`, `postgres:16` | `compose.yaml`, `agent_runtime/pyproject.toml`, `backend/pyproject.toml` |
| Validation & Serialization | Pydantic v2, `pydantic-settings`, `jsonschema` (Draft 2020-12), `PyYAML` | `pydantic>=2.7`, `jsonschema>=4.23`, `pyyaml>=6` | `agent_runtime/pyproject.toml`, `backend/pyproject.toml` |
| Auth & Security (`backend/`) | `PyJWT` (`HS256`), `bcrypt`, `OAuth2PasswordBearer` | `pyjwt>=2.8`, `bcrypt>=4.0` | `backend/app/core/security.py`, `backend/pyproject.toml` |
| Frontend (`frontend/`) | React 19 + Vite 6 + Node 22 Alpine | `react@^19.0.0`, `vite@^6.0.0`, `node:22-alpine` | `frontend/package.json`, `frontend/Dockerfile` |
| Lint / Format / Type / Test | `ruff` (line-length 120, py312), `mypy` (`backend/`), `pytest`, `pytest-asyncio`, `httpx` | `ruff>=0.5`, `pytest>=8`, `httpx>=0.27` | `backend/pyproject.toml`, `agent_runtime/pyproject.toml` |

### 2.4 Phong cách kiến trúc tổng thể (`VERIFIED` + `INFERRED`)
- **Modular Monolith (cho `backend/`)** kết hợp với **Contract-Driven Durable Workflow Runtime (cho `agent_runtime/`)** trong một **Monorepo đa dịch vụ** (`VERIFIED`: `compose.yaml`, `backend/app/`, `agent_runtime/src/adlc/`).
- **Workflow-Centric / Artifact-Driven Architecture:** Temporal Workflow là nguồn chân lý cho trình tự thực thi và durable wait; mọi agent là persona logic vô trạng thái giao tiếp hoàn toàn qua `ArtifactStore` bất biến (`communication: artifact_only`) (`VERIFIED`: `global.yaml`, `workflows/cycle.py`, `artifacts/store.py`).
- **Fail-Closed Policy Enforcement:** Các quyết định về quyền, schema, kiểm chứng baseline và chất lượng nằm ở mã xác định (deterministic code) bên ngoài LLM; mọi thành phần chưa triển khai đều trả về `blocked` thay vì cho qua (`VERIFIED`: `runtime/execute.py`, `workflows/activities.py`, `contract_spec.py`).

### 2.5 Các module chính và dịch vụ ngoài
- **Các module chính (`VERIFIED`):**
  - `backend/app/core` (config, security, logging, exceptions), `backend/app/db` (ORM models, async session), `backend/app/modules/{user,project,connection,notification}` (REST CRUD & Auth).
  - `agent_runtime/src/adlc/definitions` (YAML data + strict loader + 14 `INT-*` integrity rules).
  - `agent_runtime/src/adlc/{registry,contracts,contract_spec,contract_catalog}` (typed Registry, legacy shims, Pydantic envelopes/models, `ContractBundle` snapshot).
  - `agent_runtime/src/adlc/schemas` (JSON Schema / Markdown profile / Bundle / Cross-ref validators & deterministic sample generator).
  - `agent_runtime/src/adlc/artifacts` (content-addressed `ArtifactStore`, `StateStore`, ORM `ArtifactRevision`/`CycleRecord`/`CycleTransition`/`ReviewDecisionRecord`).
  - `agent_runtime/src/adlc/runtime` (context resolver, task executor, `Harness` Protocol, `FixtureHarness`/`FixturePolicy`, output policy).
  - `agent_runtime/src/adlc/workflows` (`CycleWorkflow`, `CycleActivities`, `ReviewPackages`, `BaselinePolicy`, `prepare_plan`, fixture runners).
- **Dịch vụ bên ngoài & phụ thuộc (`VERIFIED` / `DOCUMENTED`):**
  - Đang chạy thực tế trong Compose (`VERIFIED`): `postgres` (Temporal DB), `adlc-db` (ADLC domain DB), `temporal` (1.27.2), `temporal-ui` (2.38.0).
  - Dự kiến tích hợp (`DOCUMENTED` trong `project_requirement.md`, `capabilities.yaml`, `docs/architect.xml`): Internal LLM Gateway, Harness thật (Claude Code / OpenHands SDK), MCP Servers (Confluence, Jira, GitHub), SAST/SCA Scanners, RabbitMQ (hiện **chưa có** trong `compose.yaml` hay mã nguồn).

---

## 3. Cấu trúc mã nguồn (Repository Structure)

### 3.1 Cây thư mục và trách nhiệm (`VERIFIED`)

```text
d:\SDSV\AIDLC\AI-DLC\
├── AGENTS.md                         # Quy tắc làm việc cho coding agents (có 1 số mục cũ so với repo)
├── README.md                         # Giới thiệu dự án (chủ yếu mô tả backend/)
├── compose.yaml                      # Docker Compose 8 services: adlc-db, postgres, temporal, temporal-ui, migrate, agent-api, agent-worker, web
├── project_requirement.md            # Yêu cầu kỹ thuật & biên kiến trúc tổng thể (v0.2)
├── status.md                         # Bảng tiến độ Milestone M1–M9 và kết quả kiểm chứng
├── .gitignore / .gitattributes       # Quy tắc Git & EOL (LF chung, CRLF cho .ps1/.bat/.cmd)
├── .vscode/settings.json             # Cấu hình Python env manager cho VS Code
│
├── agent_runtime/                    # [LÕI HỆ THỐNG AGENT] Gói Python `adlc-agent-runtime` (pyproject.toml)
│   ├── Dockerfile                    # Build python:3.12-slim, chạy uvicorn adlc.api:app:8001
│   ├── .env.example                  # Mẫu biến môi trường ADLC_*
│   ├── alembic.ini                   # Trỏ migrations/ và prepend_sys_path = src
│   ├── pyproject.toml                # Khai báo dependencies, CLI entry point `adlc = adlc.cli:main`, package-data YAML/JSON/MD
│   ├── README.md                     # Hướng dẫn chạy Compose & CLI (lưu ý: đoạn cuối bị lỗi thời)
│   ├── migrations/                   # Alembic async migrations (env.py + 8 versions: 0001..0008)
│   ├── scripts/
│   │   ├── smoke.sh                  # Smoke test HTTP (8001, 3000), Temporal readiness & DB SELECT 1
│   │   └── render_contract_reference.py # Script chạy lại render_reference_docs()
│   ├── src/adlc/
│   │   ├── api.py                    # FastAPI app tối thiểu (chỉ có GET /health)
│   │   ├── cli.py                    # CLI `adlc definitions {validate,show,blockers,render-docs}` & `adlc contracts`
│   │   ├── config.py                 # Pydantic BaseSettings với env_prefix="ADLC_"
│   │   ├── database.py               # Async SQLAlchemy engine/session factory & CLI check_database()
│   │   ├── readiness.py              # Kiểm tra Temporal activity poller trên task_queue
│   │   ├── worker.py                 # Entry point Temporal Worker (đăng ký CycleWorkflow + 9 activities)
│   │   ├── contracts.py              # Pydantic models: ExecutionRequest/Result, ArtifactEnvelope, Controls, MCP, Bundles
│   │   ├── contract_spec.py          # Immutable ContractBundle, GlobalContract, Task/Agent/PhaseContract, authorize_capability()
│   │   ├── contract_catalog.py       # Biên dịch Registry -> ContractBundle snapshot + current_contract_revision() + authority/content checks
│   │   ├── registry.py               # Typed immutable Registry + legacy shims (load_catalog, get_execution_plan, get_task)
│   │   ├── definitions/              # Strict YAML/JSON loader, Pydantic DefinitionModel, 14 luật INT-*
│   │   │   ├── models.py, loader.py, integrity.py
│   │   │   └── data/                 # [SINGLE SOURCE OF TRUTH] 108 tệp: global, phases, capabilities, checks, 8 agents, 36 tasks, 5 artifact catalogs, 2 skills, 19 JSON schemas, 32 MD profiles
│   │   ├── schemas/                  # SchemaRegistry, markdown_profile.py, bundle_validator.py, cross_refs.py, samples.py
│   │   ├── artifacts/                # models.py (4 ORM tables), store.py (ArtifactStore), state.py (StateStore)
│   │   ├── runtime/                  # context.py, execute.py, harness.py, output_policy.py
│   │   └── workflows/                # cycle.py, activities.py, fixtures.py, review.py, plan.py, baseline.py
│   └── tests/                        # 21 tệp pytest (75 hàm test / 77 test cases: 70 unit + 7 integration)
│
├── backend/                          # [OUTER BACKEND SCAFFOLD] Gói `atc-ai-dlc-backend` (chưa có trong compose.yaml)
│   ├── pyproject.toml, requirements*.txt, alembic.ini, .editorconfig, .env.example, .python-version, README.md
│   ├── scripts/setup.ps1, setup.sh   # Tự tạo .venv Python 3.12, cài deps, copy .env, chạy alembic
│   ├── app/
│   │   ├── main.py                   # create_app(): FastAPI + CORS + exception handlers + 4 routers (/api/v1) + /health
│   │   ├── core/                     # config.py, exceptions.py, logging.py, security.py; contracts/ (thư mục RỖNG)
│   │   ├── db/                       # base.py (Base, TimestampMixin), session.py (get_db), models.py (4 ORM models)
│   │   ├── temporal/                 # Thư mục RỖNG (dự định tích hợp Temporal client)
│   │   └── modules/                  # user/, project/, connection/, notification/ (mỗi module có router, schemas, service; models.py & repository.py 0 byte)
│   ├── migrations/versions/          # Thư mục RỖNG (thiếu cả migrations/env.py!)
│   └── tests/                        # Thư mục RỖNG
│
├── frontend/                         # [WEB UI STUB] adlc-web (React 19 + Vite 6)
│   ├── Dockerfile, package.json, package-lock.json, index.html
│   └── src/main.jsx                  # 8 dòng React stub
│
└── docs/                             # Tài liệu thiết kế chuẩn, nghiệp vụ gốc, sơ đồ và hướng dẫn đóng góp
    ├── README.md, CONTRIBUTING.md, USER_STORY_TEMPLATE.md
    ├── agent_definition.md, task_definition.md, artifact_definition.md  # Văn xuôi đồng bộ ID với YAML qua test_docs_sync.py
    ├── agent_implementation_plan.md, implementation_references.md, demo_employee_management_requirements.md, branch_summary_agent-flow-hai.md
    ├── architect.xml, diagrams/*.drawio.xml
    └── contracts/                    # 01..09 + README.md + reference/*.md (6 bảng auto-generated)
```

### 3.2 Điểm khởi chạy (Entry Points) & Bootstrap (`VERIFIED`)

| Thành phần | Entry Point | Cơ chế khởi tạo | Tệp & Symbol |
|---|---|---|---|
| Agent Runtime API | `uvicorn adlc.api:app --host 0.0.0.0 --port 8001` | FastAPI đơn giản chỉ có `GET /health` | `agent_runtime/src/adlc/api.py:app` |
| Agent Temporal Worker | `python -m adlc.worker` | Đọc `Settings()`, kết nối Temporal `Client`, tạo `create_session_factory()`, khởi tạo `ArtifactStore` & `StateStore`, chạy `Worker(workflows=[CycleWorkflow], activities=[...])` vô hạn (`asyncio.Event().wait()`) | `agent_runtime/src/adlc/worker.py:main` |
| Agent CLI | `adlc definitions ...` / `adlc contracts ...` | `argparse` gọi `validate_catalog()`, `get_registry()`, `current_contract_bundle()`, `render_reference_docs()` | `agent_runtime/src/adlc/cli.py:main` |
| Agent DB Migration | `alembic upgrade head` (service `migrate`) | Đọc `Settings().database_url`, chạy async Alembic với `Base.metadata` | `agent_runtime/migrations/env.py:run_async_migrations` |
| Readiness & DB Probe | `python -m adlc.readiness` & `python -m adlc.database` | Gọi `DescribeTaskQueueRequest` (kiểm tra có activity poller) và `SELECT 1` | `adlc/readiness.py:main`, `adlc/database.py:check_database` |
| Outer Backend API | `uvicorn app.main:app --reload` | `create_app()` gắn `lifespan` (`configure_logging()`), `CORSMiddleware`, `register_exception_handlers()`, mount 4 routers tại `/api/v1` | `backend/app/main.py:create_app` |
| Frontend Web | `npm run dev` (`vite --host 0.0.0.0`) | Mount React `App` vào `#root` | `frontend/src/main.jsx` |

### 3.3 Quan hệ phụ thuộc giữa các module trong `agent_runtime` (`VERIFIED`)

```mermaid
flowchart TD
    Data["definitions/data/* (YAML/JSON/MD)"] --> Loader["definitions/loader.py"]
    Models["definitions/models.py"] --> Loader
    Integrity["definitions/integrity.py (14 INT-* rules)"] --> Loader
    Loader --> Registry["registry.py (Registry + legacy shims)"]
    Contracts["contracts.py (Pydantic envelopes/models)"] --> SchemaReg["schemas/registry.py"]
    SchemaHelpers["schemas/{markdown_profile,bundle_validator,cross_refs,samples}.py"] --> SchemaReg
    Registry --> Catalog["contract_catalog.py"]
    Spec["contract_spec.py (ContractBundle)"] --> Catalog
    SchemaReg --> Catalog
    Baseline["workflows/baseline.py"] --> Catalog
    Catalog --> Store["artifacts/store.py (ArtifactStore)"]
    ArtModels["artifacts/models.py"] --> Store
    ArtModels --> State["artifacts/state.py (StateStore)"]
    Store --> Context["runtime/context.py"]
    Catalog --> Context
    Registry --> Context
    Context --> Execute["runtime/execute.py"]
    Harness["runtime/harness.py"] --> Execute
    OutPolicy["runtime/output_policy.py"] --> Execute
    Execute --> Fixtures["workflows/fixtures.py"]
    Plan["workflows/plan.py"] --> Activities["workflows/activities.py"]
    Review["workflows/review.py"] --> Activities
    Fixtures --> Activities
    Store --> Activities
    State --> Activities
    Activities --> Worker["worker.py"]
    Cycle["workflows/cycle.py (CycleWorkflow)"] --> Worker
```

**Nhận xét về biên phụ thuộc (`VERIFIED`):**
- `CycleWorkflow` (`workflows/cycle.py`) **không import** bất kỳ module I/O nào (`sqlalchemy`, `ArtifactStore`, `Registry`) — hoàn toàn replay-safe, gọi Activity bằng tên chuỗi (`"adlc.prepare_cycle"`, `"adlc.execute_step"`, ...).
- `backend/` và `agent_runtime/` **không có bất kỳ import chéo nào** (0 phụ thuộc mã nguồn giữa hai gói).

---

## 4. Kiến trúc hệ thống (System Architecture)

### 4.1 Sơ đồ kiến trúc hiện trạng vs mục tiêu (`VERIFIED` + `DOCUMENTED`)

```mermaid
flowchart LR
    subgraph CurrentCompose["Hạ tầng chạy thực tế trong compose.yaml (VERIFIED)"]
        Web["web (Vite/React Stub :3000)"]
        API["agent-api (FastAPI /health :8001)"]
        Temporal["Temporal Server (:7233) + UI (:8233)"]
        TemporalDB[("postgres:16 (Temporal DB)")]
        Worker["agent-worker (adlc.worker)"]
        DomainDB[("adlc-db postgres:16 (:5433)")]
        BlobVol[("Volume /data/artifacts (SHA-256 blobs)")]
        Migrate["migrate (alembic upgrade head)"]
    end

    subgraph SeparateScaffold["Backend độc lập chưa nối Compose (VERIFIED)"]
        PortalBE["backend/ (FastAPI :8000)\nUser/Project/Connection/Notification"]
        SQLite[("SQLite / Postgres")]
        PortalBE --> SQLite
    end

    subgraph PlannedFuture["Mục tiêu chưa triển khai M6-M8 (DOCUMENTED)"]
        Sandbox["Isolated Sandbox (exec/vcs/SAST/SCA)"]
        RealHarness["Real Harness Adapter (Claude Code / OpenHands)"]
        LLM["Internal LLM Gateway"]
        MCP["External MCP (Confluence/Jira/GitHub)"]
    end

    Temporal --> TemporalDB
    Migrate --> DomainDB
    Worker <--> Temporal
    Worker --> DomainDB
    Worker --> BlobVol
    API -. "chưa nối Temporal/DB" .-> Temporal
    Web -. "chưa gọi API" .-> API
    Worker -. "hiện chỉ dùng FixtureHarness" .-> RealHarness
    RealHarness -.-> LLM
    RealHarness -.-> Sandbox
    RealHarness -.-> MCP
```

### 4.2 Nguyên tắc thiết kế cốt lõi (`VERIFIED`)
1. **Single Source of Truth bằng YAML đóng gói (`importlib.resources`):** Mọi định nghĩa nghiệp vụ nằm trong `agent_runtime/src/adlc/definitions/data/`, được nạp và kiểm định toàn vẹn trước khi sử dụng; tài liệu văn xuôi được kiểm tra đồng bộ qua `tests/test_docs_sync.py`, bảng tham chiếu được sinh tự động (`adlc definitions render-docs`) (`VERIFIED`: `definitions/loader.py`, `cli.py`).
2. **Tách biệt Orchestration (Temporal) và Execution (Runtime/Harness):**
   - Temporal sở hữu trình tự phase/stage, durable waits, cập nhật/tín hiệu từ con người, và retry hạ tầng (`workflows/cycle.py`).
   - Activities (`workflows/activities.py`) sở hữu toàn bộ I/O, truy vấn DB, gọi runtime, kiểm chứng artifact.
   - `ArtifactStore` & `StateStore` sở hữu dữ liệu miền bất biến bên ngoài Temporal history — không đẩy nội dung artifact lớn hay secrets vào Workflow history (`VERIFIED`: `workflows/cycle.py`, `project_requirement.md:§9.2–§9.3`).
3. **Giao tiếp thuần Artifact (`artifact_only`):** Mọi agent trao đổi gián tiếp qua `ScopedArtifactReference` đã pin `(project_id, cycle_id, artifact_id, revision, sha256, schema_id, schema_version)`. Không có luồng chat trực tiếp hoặc chia sẻ lịch sử hội thoại giữa các agent (`VERIFIED`: `global.yaml`, `contracts.py`, `runtime/context.py`).
4. **Quyền hạn tách khỏi mô hình (Policy Outside the Model):** `ContractBundle.authorize_capability()` và `global.yaml:reserved_authorities` (`approve_inception`, `approve_pr`, `lock_baseline`, `pass_quality_gate`, `deploy`) cấm LLM tự thực hiện các hành động phê duyệt/khóa/triển khai (`VERIFIED`: `contract_spec.py:258-274`, `global.yaml`).
5. **Tách biệt tuyệt đối dữ liệu Mô phỏng (`simulation=True`) và Thực (`simulation=False`):** `ArtifactStore._publish()` chặn cứng mọi artifact thực (`simulation=False`) nếu phụ thuộc vào bất kỳ input nào có `simulation != False` (`VERIFIED`: `artifacts/store.py:217-218`).

### 4.3 Đối chiếu: Kiến trúc Đã Triển Khai (`VERIFIED`) vs Chỉ Mới Ghi Tài Liệu (`DOCUMENTED`)

| Khía cạnh kiến trúc | Đã triển khai trong mã nguồn (`VERIFIED`) | Chỉ mới ghi tài liệu (`DOCUMENTED`) |
|---|---|---|
| Nguồn định nghĩa YAML + Loader + 14 luật `INT-*` | Hoàn chỉnh 100% (`definitions/*`, `registry.py`, `cli.py`) | Mở rộng thêm skill catalog cho M8 |
| Xác thực nội dung & Cross-ref | Đã viết đầy đủ cho Ideation + Inception + Controls (`schemas/*`); `store.py` đã gọi `validate_registered_content()` | Chưa nối `validate_cross_references()` vào `execute.py` (`RT-006`); 35 artifact Construction (`ART-3.*`) vẫn là `opaque` |
| Context Loading Optimization | `RefDef.effective_loading()` đã định nghĩa trong `definitions/models.py` và `contract_spec.py` | `runtime/context.py` vẫn đọc `row["loading"]` từ `load_catalog()` (chưa dùng `effective_loading()`, `RT-002`) |
| Temporal Workflow & Human Review | `CycleWorkflow` chạy tuần tự Ideation + Inception, durable `wait_condition`, `@workflow.update review` chống stale manifest, vòng lặp revision giới hạn `business_attempts=3` | Chưa có vòng lặp theo từng Unit (DAG), chưa chạy `feedback_routes` khi 3.6 fail (`RT-008`), chưa có PR Review wait |
| Baseline Lock & Quality Gate | `ReviewPackages.lock()` kiểm tra chặt `X-BASELINE-VALIDATION` + `BaselinePolicy` (6 checks); `prepare_candidate()` kiểm chứng manifest + blob của `3.5a.DEV`, `3.5b.S`, `3.5b.Q` | Chưa có service `baseline-validator` sinh `X-BASELINE-VALIDATION`; `prepare_delivery()` luôn trả `blocked` ("Candidate verification is not implemented") |
| Harness & LLM Provider | `Harness` Protocol + `FixtureHarness` / `FixturePolicy` in-process; chặn cứng nếu không phải `FixtureHarness` | Real Harness Adapter (Claude Code / OpenHands), LLM Gateway, Sandbox execution, `authorize_capability()` tại tool boundary (`RT-003`) |
| Tích hợp Backend Portal & Web UI | `backend/` có CRUD User/Project/Connection/Notification; `agent_runtime/api.py` chỉ có `/health`; `frontend/` chỉ có stub 8 dòng | API tạo cycle/review/artifact/delivery, Web UI (M6), RabbitMQ event bus, đồng bộ OAuth Connection → MCP runtime |

---

## 5. Kiến trúc Agent (Agent Architecture)

### 5.1 Mô hình Persona cố định dùng chung hạ tầng (`VERIFIED`)
Các Agent trong ADLC là **8 logical personas cố định** được khai báo trong `agent_runtime/src/adlc/definitions/data/agents/*.yaml` — **không phải** 8 microservice hay 8 worker riêng biệt (`VERIFIED`: `worker.py`, `runtime/execute.py`, `project_requirement.md:§4, §9.1`). Tất cả 8 persona dùng chung một Temporal Worker, một hàm thực thi `execute_task()`, một `ArtifactStore`, và cùng chuẩn `interaction_boundary: artifact_only`.

### 5.2 Danh mục đầy đủ 8 Agent (`VERIFIED`)

Mỗi tệp `agents/<agent_id>.yaml` có đúng 10 trường bắt buộc theo `AgentDef` (`definitions/models.py:114-125`): `agent_id`, `revision` (đều `1.0.0`), `role`, `objective`, `responsibilities`, `scope`, `constraints`, `interaction_boundary` (`artifact_only`), `capabilities`, `skills`. Danh sách task được phép (`permitted_tasks`) **không khai báo trong file agent** mà được suy dẫn tự động qua `Registry.tasks_of_agent()` từ `task.agent` nhằm tránh trôi dữ liệu hai nguồn (`VERIFIED`: `registry.py:67-68, 107-109`).

| Agent ID | Vai trò (`role`) | Phạm vi (`scope`) | Giới hạn chính (`constraints`) | Capabilities trần (`capabilities`) | Skills được phép | Tasks đảm nhiệm (suy dẫn) |
|---|---|---|---|---|---|---|
| `aidlc-product-agent` | Product Manager / Business Analyst | Yêu cầu nghiệp vụ, phạm vi sản phẩm, giá trị người dùng | Không coi giả định là yêu cầu xác nhận; không mở rộng phạm vi khi chưa duyệt; không quyết định kiến trúc thay Architect | `artifact.read`, `artifact.publish` | `project.requirements-authoring` | 8: `1.1.P`(L), `1.2.P`(L), `1.3.P`(S), `1.4.P`(L), `2.2.P`(L), `2.3.P`(L), `2.4.P`(S), `2.6.P`(S) |
| `aidlc-product-lead-agent` | Independent Product Reviewer | Chỉ review tài liệu nghiệp vụ | Không sửa trực tiếp artifact được review; không thay Product Agent; không duyệt thay con người | `artifact.read`, `artifact.publish` | `project.review-findings` | 2: `1.4.PL`(R), `2.2.PL`(R) |
| `aidlc-design-agent` | UX/UI Designer | Đặc tả UI/UX, không viết code frontend | Tôn trọng phạm vi/story đã duyệt; gắn nhãn giả định thiết kế; không thêm tính năng chưa duyệt | `artifact.read`, `artifact.publish` | `[]` | 4: `1.3.D`(L), `2.3.D`(S), `2.4.D`(L), `2.5.D`(S) |
| `aidlc-architect-agent` | Software / Solution Architect | Thiết kế hệ thống & thiết kế kỹ thuật theo Unit | Không đổi yêu cầu hoặc baseline đã khóa khi chưa được phép; không sở hữu code production | `artifact.read`, `artifact.publish`, `workspace.read` | `[]` | 7: `2.1.A`(S), `2.5.A`(L), `2.6.A`(L), `2.7.A`(L), `3.1.A`(L), `3.2.A`(L), `3.3.A`(L) |
| `aidlc-architecture-reviewer-agent` | Independent Architecture Reviewer | Chỉ review, tập trung vào phân rã Unit ở MVP | Không sửa trực tiếp thiết kế; không tự chuyển phase; không duyệt thay con người | `artifact.read`, `artifact.publish` | `project.review-findings` | 1: `2.6.AR`(R) |
| `aidlc-developer-agent` | Senior Fullstack Developer | Phân tích codebase, lập trình, unit test, sửa lỗi trong workspace được cấp | Không làm yếu assertion đã khóa hay tự đổi API contract; không tự merge hay deploy | `artifact.read`, `artifact.publish`, `workspace.read`, `workspace.write`, `workspace.exec`, `vcs.commit` | `[]` | 3: `2.1.DEV`(L), `3.1.DEV`(S), `3.5a.DEV`(L) |
| `aidlc-quality-agent` | Senior QA / Test Engineer | Thiết kế test, thực thi, kiểm chứng tích hợp, đánh giá chất lượng | Không sửa assertion đã khóa để pass test; không bỏ qua lỗi bảo mật; báo cáo phải gắn commit được đánh giá | `artifact.read`, `artifact.publish`, `workspace.read`, `workspace.write`, `workspace.exec` | `[]` | 6: `2.3.Q`(S), `3.1.Q`(S), `3.2.Q`(S), `3.5b.Q`(L), `3.6.Q`(L), `3.6.QF`(L) |
| `aidlc-appsec-agent` | Senior Application Security Engineer | Bảo mật ứng dụng và kiểm định bảo mật (trừ hạ tầng/vận hành) | Không quét ngoài phạm vi cấp phép; không làm yếu security baseline hay bỏ qua quality gate | `artifact.read`, `artifact.publish`, `workspace.read`, `workspace.write`, `workspace.exec`, `scan.sast`, `scan.sca` | `[]` | 5: `2.5.S`(S), `2.7.S`(S), `3.2.S`(S), `3.5b.S`(S), `3.6.S`(S) |

*(Ký hiệu vai trò trong task: `(L)` = `lead`, `(S)` = `support`, `(R)` = `reviewer`. Chú ý: không có agent nào được cấp quyền `mcp.*` ở MVP.)*

### 5.3 Cấu trúc Prompt / Chỉ dẫn & Hệ thống Skill (`VERIFIED` + `DOCUMENTED`)
- **Hiện trạng mã nguồn (`VERIFIED`):** Không có tệp system prompt cứng hay bộ template prompt nào trong `agent_runtime/`. Thay vào đó, thông tin persona (`agent`: `role`, `objective`, `responsibilities`, `scope`, `constraints`), đặc tả task (`task`), danh sách input đã phân giải (`inputs`), và nội dung skill (`skills: dict[str, str]`) được đóng gói vào `HarnessInput` (`runtime/harness.py:67-73`) và truyền cho `Harness.execute(input)`.
- **Cơ chế Skill (`VERIFIED`):**
  - Lưu tại `agent_runtime/src/adlc/definitions/data/skills/<skill_id>/{skill.yaml, SKILL.md}`.
  - Loader tính `revision = sha256(SKILL.md bytes)` (`definitions/loader.py:194-200`).
  - Hiện có **2 skill mẫu** (`layer: project`): `project.requirements-authoring` (áp dụng `2.2.P`) và `project.review-findings` (áp dụng `1.4.PL`, `2.2.PL`, `2.6.AR`).
  - Khi thực thi, `FixturePolicy.resolve_skills()` kiểm tra `skill.revision == sha256(content)` và chống trùng lặp ID (`runtime/harness.py:34-46`).
  - Luật toàn vẹn `INT-AGT-001` và `INT-AGT-002` buộc `task.skills ⊆ agent.skills` và `skill.requires_capabilities ⊆ task.capabilities` (`definitions/integrity.py:114-142`).

### 5.4 Vòng đời thực thi của một Agent Task (`VERIFIED`: `runtime/execute.py`)
Mọi lượt gọi agent chạy qua `execute_or_block()` → `execute_task(request, store, harness)` theo chuỗi 12 bước kiểm định nghiêm ngặt:
1. **Kiểm tra Harness:** Từ chối ngay với `ReasonCode.CAPABILITY_UNAVAILABLE` nếu `type(harness) is not FixtureHarness` hoặc `not harness.simulation` (`execute.py:25-26`).
2. **Kiểm tra Policy & Scope (`FixturePolicy.permits`):** Khớp `configuration_revision`, `project_id`, `cycle_id`, `unit_id`, `workspace_id`, `base_revision`, `skills` (khớp SHA-256), `allowed_paths` rỗng (trong chế độ fixture), và mọi input thuộc cùng `project_id` và `cycle_id` (hoặc `allowed_prior_cycles`) (`execute.py:27-28`, `harness.py:48-63`).
3. **Kiểm tra Contract & Definition Snapshot:** `request.contract_revision == current_contract_revision()`, chặn `baseline`/`candidate` trực tiếp trên request (chưa cài đặt ở lớp execute), kiểm tra `task["agent"] == request.agent_id`, kiểm tra `definition_revision` (`execute.py:29-42`).
4. **Kiểm tra Execution Plan & Điều kiện Step:** Xác nhận `(task_id, step)` có trong `plan["stages"][stage]` và `condition` của step phải `True` (`execute.py:43-50`).
5. **Kiểm tra Input Binding & Conditional Skip:** Không trùng `artifact_id`; `supplied == bound_ids`; không có tên row lạ; mọi row `C:` phải có khai báo `True/False` trong `conditional_inputs`; nếu `False` thì kiểm tra `required_input_rules` (ví dụ `final` bắt buộc phải có input review) và bắt buộc có `input_skip_reasons` khác rỗng; mọi row `R` (hoặc `C:` bật `True`) phải khớp regex `` `(?:ART|X)-[^`]+` `` và đủ `input_bundles` (`execute.py:51-99`).
6. **Xác thực Decision Fingerprint:** `FixturePolicy.decision_fingerprint(request)` (SHA-256 của `task, step, conditions, conditional_inputs, skips`) phải nằm trong `policy.authorized_decisions` (`execute.py:100-101`).
7. **Phân giải Ngữ cảnh (`resolve_context`):** Xác minh schema, metadata (`envelope_version == "1.0.0"`, đúng `producer_task`, đúng `unit_id`), `authorized_inputs`, `approved_views` (cho `FILTERED`/`SUMMARY`), đọc nội dung blob và kiểm tra **ngân sách byte bảo thủ** (`size <= max_input_tokens`) (`context.py:25-102`).
8. **Gọi Harness (`harness.execute(HarnessInput)`):** Trả về `HarnessOutput(artifacts, simulation, clarifications, findings, reviews)` (`execute.py:106-116`).
9. **Kiểm chứng bằng chứng & đầu ra có cấu trúc:** Mọi `evidence` trong `clarifications`/`findings` và mọi `reviewed`/`evidence` trong `reviews` phải nằm trong `pinned_inputs`; `affected_artifacts` phải là artifact đã đăng ký (`execute.py:117-131`).
10. **Kiểm tra Ngân sách Đầu ra & Output Policy:** Tổng byte output `<= max_output_tokens`; `validate_outputs()` kiểm tra mọi output thuộc quyền sở hữu của `task_id` và đủ mọi output `required` / `conditional` cho `step` hiện tại (`execute.py:132-134`, `output_policy.py:6-28`).
11. **Xuất bản nguyên tử theo lô (`store.publish_batch`):** Tạo khóa idempotency xác định `sha256("{task_instance_id}:{step}:{attempt}:{artifact_id}")` cho từng artifact (`status="final"` nếu `step=="final"` else `"draft"`) **và** một bản ghi nội bộ `X-EXECUTION-MANIFEST` (`status="final"`) chứa `request`, digest các `outputs`, `clarifications`, `findings`, `reviews` (`execute.py:135-188`).
12. **Trả về `ExecutionResult`:** `status=SUCCEEDED`, `simulation=True`, danh sách `outputs` (bỏ `X-EXECUTION-MANIFEST` ở cuối), `clarifications`, `findings`, `reviews` (`execute.py:189-197`).

---

## 6. Hợp đồng Agent và Task (Agent & Task Contracts)

### 6.1 Global Contract (`global.yaml` & `GlobalContract`) (`VERIFIED`)
Tệp `agent_runtime/src/adlc/definitions/data/global.yaml` định nghĩa các bất biến toàn hệ thống:
- `version: "1.0.0"`, `communication: "artifact_only"`, `unknown_inputs: "block_or_queue"`, `approval_authority: "human_only"`.
- `retries`: `infrastructure: 3` (retry cùng identity), `business_attempts: 3` (retry tạo attempt/revision mới).
- `reserved_authorities` (5 hành động cấm LLM): `approve_inception`, `approve_pr`, `lock_baseline`, `pass_quality_gate`, `deploy`.
- `external_inputs` (4 artifact do ngoài LLM cung cấp): `X-INTAKE`, `X-HISTORY`, `X-POLICY`, `X-QUESTIONS`.
- `artifact_statuses` (9 trạng thái với danh sách `writers` hợp lệ) và `transitions` (20 cung chuyển trạng thái hợp lệ).

### 6.2 Task Contract (`tasks/<task_id>.yaml` & `TaskDef`) (`VERIFIED`)
Mỗi tệp trong 36 tệp `tasks/*.yaml` tuân theo model đóng băng `TaskDef` (`extra="forbid"`, `definitions/models.py:173-192`):
- **Định danh & vai trò:** `task_id` (khớp tên tệp), `stage`, `agent`, `assignment` (`lead | support | reviewer`), `title`, `objective`, `responsibilities[]`, `dependencies`, `acceptance_criteria[]`, `context_requirements`, `execution_condition`.
- **Thực thi & quyền:** `steps[]` (tập con của `draft | review | contribute | revise | final | triage`), `capabilities[]`, `skills[]`.
- **Inputs (`InputDef`):** `name`, `source`, `availability` (`required | conditional | optional`), `availability_text`, `condition`, `loading` (`EAGER | FILTERED | SUMMARY | ON_DEMAND | METADATA_ONLY`), `required_steps[]`, `required_when`, `validation`, `retry_loop` (cho phép bỏ qua kiểm tra thứ tự stage `INT-PH-004`), `legacy_bundle`, và `refs[]`.
- **Per-Ref Optimization (`RefDef` — `definitions/models.py:128-141`):**
  - `artifact`: mã `ART-*` hoặc `X-*`.
  - `role`: `content | authority | discovery | evidence`.
  - `presence`: `required | if_available`.
  - `loading`: override tuỳ chọn; nếu `None`, `effective_loading(row_loading)` tự trả `METADATA_ONLY` cho `role == authority` và `ON_DEMAND` cho `role == discovery`.
- **Outputs (`OutputDef`):** `artifact`, `requirement` (`required | conditional | optional`), `steps[]`, `condition`, `decision_required_steps[]`.
- **Preconditions / Postconditions:** Danh sách ID kiểm tra tham chiếu `checks.yaml` (stage `pre` / `post`).

### 6.3 Bảng hợp đồng đầy đủ 36 Task (`VERIFIED`)

*(Viết tắt Capabilities: `A`=`artifact.read, artifact.publish`; `WR`=`workspace.read`; `WW`=`workspace.write`; `WE`=`workspace.exec`; `VC`=`vcs.commit`; `SAST`=`scan.sast`; `SCA`=`scan.sca`. Lưu ý: không có stage `3.4`.)*

| Task ID | Phase / Stage | Agent (`assignment`) | Steps | Capabilities & Skills | Inputs chính (`R` / `C`) | Outputs (`req`: steps) | Điều kiện / Ghi chú |
|---|---|---|---|---|---|---|---|
| `1.1.P` | ideation / `1.1` | `aidlc-product-agent` (`lead`) | `final` | `A` | R: `X-INTAKE`, `X-WORKSPACE+X-STATE`; C: `X-HISTORY`, `X-QUESTIONS`(retry) | `ART-1.1.P-01`(R), `-02`(R), `-03`(O) | Mọi dự án; xếp hàng câu hỏi |
| `1.2.P` | ideation / `1.2` | `aidlc-product-agent` (`lead`) | `final` | `A` | R: `1.1.P-01,-02`, `X-STATE+X-POLICY(if_avail)`; C: `X-QUESTIONS`(retry) | `ART-1.2.P-01`(R), `-02`(R), `-03`(O) | Sau `1.1.P` |
| `1.3.D` | ideation / `1.3` | `aidlc-design-agent` (`lead`) | `draft, final` | `A` | R: `1.1.P-01,-02`, `1.2.P-01,-02`; C: `1.3.P-01`(final) | `ART-1.3.D-01`(R:d/f), `-02`(R:d/f), `-03`(R:f) | Stage `ui_applicable` |
| `1.3.P` | ideation / `1.3` | `aidlc-product-agent` (`support`) | `review` | `A` | R: `1.3.D-01,-02`, `1.1.P-01,-02`, `1.2.P-01,-02` | `ART-1.3.P-01`(R:rev) | Stage `ui_applicable` |
| `1.4.P` | ideation / `1.4` | `aidlc-product-agent` (`lead`) | `draft, final` | `A` | R: `1.1.P-01,-02`, `1.2.P-01,-02`, `X-QUESTIONS+X-HISTORY+X-STATE`; C: `1.3.D-01..03`, `1.4.PL-01`(final) | `ART-1.4.P-01..03`(R:d/f) | Bàn giao `X-IDEATION` (không phải duyệt người) |
| `1.4.PL` | ideation / `1.4` | `aidlc-product-lead-agent` (`reviewer`) | `review` | `A`; `project.review-findings` | R: `1.4.P-01..03`, `1.1.P-01`, `1.2.P-01,-02`, `X-QUESTIONS`; C: `1.3.D-01,-02` | `ART-1.4.PL-01`(R:rev) | Review độc lập `ready/not_ready` |
| `2.1.DEV` | inception / `2.1` | `aidlc-developer-agent` (`lead`) | `final` | `A, WR` | R: `X-IDEATION`, `X-WORKSPACE+X-STATE`, `1.2.P-01` | `ART-2.1.DEV-01`(R:f) | Stage `brownfield` |
| `2.1.A` | inception / `2.1` | `aidlc-architect-agent` (`support`) | `final` | `A, WR` | R: `2.1.DEV-01`, `X-WORKSPACE`; C: `X-HISTORY` | `ART-2.1.A-01`(R:f) [bundle 9 files] | Stage `brownfield`; tạo `codekb/` |
| `2.2.P` | inception / `2.2` | `aidlc-product-agent` (`lead`) | `draft, final` | `A`; `project.requirements-authoring` | R: `X-IDEATION`, `X-INTAKE`, `1.1.P-01+1.2.P-01,-02+1.4.P-02`; C: `X-QUESTIONS`(retry), `X-POLICY`, `2.1.A-01`, `2.2.PL-01`(final) | `ART-2.2.P-01,-02`(R:d/f), `-03`(O:d/f), `-04`(R:f) | Sinh FR/NFR + `traceability.json` |
| `2.2.PL` | inception / `2.2` | `aidlc-product-lead-agent` (`reviewer`) | `review` | `A`; `project.review-findings` | R: `2.2.P-01,-02`, Ideation refs, `X-INTAKE+X-POLICY+2.1.A-01(if_avail)` | `ART-2.2.PL-01`(R:rev) | Review yêu cầu độc lập |
| `2.3.P` | inception / `2.3` | `aidlc-product-agent` (`lead`) | `draft, final` | `A` | R: `2.2.P-01,-02`, `1.1.P-02+1.2.P-01+X-IDEATION`; C: `2.3.D-01+2.3.Q-01`(final) | `ART-2.3.P-01..03`(R:d/f), `-04`(R:f) | Sinh `stories.md`, `personas.md`, `story-traceability` |
| `2.3.D` | inception / `2.3` | `aidlc-design-agent` (`support`) | `contribute` | `A` | R: `2.3.P-01,-02`, `2.2.P-01`; C: `1.3.D-01,-02` | `ART-2.3.D-01`(R:c) | Góp ý UX (`FindingSet`) |
| `2.3.Q` | inception / `2.3` | `aidlc-quality-agent` (`support`) | `contribute` | `A` | R: `2.3.P-01`, `2.2.P-01,-02`; C: `X-POLICY` | `ART-2.3.Q-01`(R:c) | Góp ý AC kiểm thử được (`FindingSet`) |
| `2.4.D` | inception / `2.4` | `aidlc-design-agent` (`lead`) | `draft, final` | `A` | R: `2.3.P-01..03`, `2.2.P-01`; C: `1.3.D-01,-02`, `2.4.P-01`(final) | `ART-2.4.D-01..03`(R:d/f), `-04`(R:f) | Stage `ui_applicable` |
| `2.4.P` | inception / `2.4` | `aidlc-product-agent` (`support`) | `review` | `A` | R: `2.4.D-01..03`, `2.3.P-01,-03`, `2.2.P-01` | `ART-2.4.P-01`(R:rev) | Stage `ui_applicable` |
| `2.5.A` | inception / `2.5` | `aidlc-architect-agent` (`lead`) | `draft, final` | `A` | R: `2.2.P-01,-02`, `2.3.P-01,-03`; C: `2.4.D-01,-02`, `2.1.A-01`, `X-POLICY+X-STATE`, `2.5.D-01+2.5.S-01`(final) | `ART-2.5.A-01..03`(R:d/f), `-04`(R:f) | Stage `new_or_materially_changed_components` (có `reuse_on_skip`) |
| `2.5.D` | inception / `2.5` | `aidlc-design-agent` (`support`) | `contribute` | `A` | R: `2.4.D-01,-02`, `2.5.A-01`, `2.3.P-01` | `ART-2.5.D-01`(R:c) | Step `ui_applicable` |
| `2.5.S` | inception / `2.5` | `aidlc-appsec-agent` (`support`) | `contribute` | `A` | R: `2.5.A-01,-03`, `2.2.P-01`; C: `X-POLICY` | `ART-2.5.S-01`(R:c) | Đóng góp ràng buộc bảo mật |
| `2.6.A` | inception / `2.6` | `aidlc-architect-agent` (`lead`) | `draft, revise, final` | `A` | R: `2.5.A-01..03`, `2.2.P-01`, `2.3.P-01,-03`; C: `2.4.D-01`, `2.6.P-01`, `2.6.AR-01`(final) | `ART-2.6.A-01..04`(R:d/r/f), `-05`(R:f) | Duy nhất có 3 bước (`draft -> 2.6.P -> revise -> 2.6.AR -> final`) |
| `2.6.P` | inception / `2.6` | `aidlc-product-agent` (`support`) | `contribute` | `A` | R: `2.6.A-01,-03,-04`, `1.2.P-02+X-IDEATION`, `2.3.P-01` | `ART-2.6.P-01`(R:c) | Đề xuất ưu tiên Unit |
| `2.6.AR` | inception / `2.6` | `aidlc-architecture-reviewer-agent` (`reviewer`) | `review` | `A`; `project.review-findings` | R: `2.6.A-01..04`, `2.5.A-01,-02`, `2.2.P-01+2.3.P-01,-03` | `ART-2.6.AR-01`(R:rev) | Review phân rã Unit & DAG độc lập |
| `2.7.A` | inception / `2.7` | `aidlc-architect-agent` (`lead`) | `draft, final` | `A, WR` | R: `2.6.A-01..04`, `2.5.A-01..03`, `2.2.P-01`; C: `2.1.A-01+X-WORKSPACE`, `2.7.S-01`(final khi `interfaces_applicable`) | `ART-2.7.A-01`(R:d/f), `-02`(C:d/f)[bundle], `-03`(C:f) | Cuối Inception → gói `X-INCEPTION` chờ người duyệt |
| `2.7.S` | inception / `2.7` | `aidlc-appsec-agent` (`support`) | `review` | `A` | R: `2.7.A-01+-02`, `2.2.P-01`, `2.5.S-01`; C: `X-POLICY` | `ART-2.7.S-01`(R:rev) | Step `interfaces_applicable` |
| `3.1.A` | construction / `3.1` | `aidlc-architect-agent` (`lead`) | `draft, final` | `A, WR` | R: `X-INCEPTION`, `2.6.A-01,-03,-04`, `2.3.P-01,-03+2.2.P-01`, `2.5.A-01,-02+2.7.A-01`; C: `2.7.A-02`, `2.4.D-01,-02`, `3.1.DEV-01..03+3.1.Q-01..03` | `ART-3.1.A-01..03`(R:d/f), `-04`(R:f) [opaque] | Per Unit; đích route `contract_or_ac_invalid` |
| `3.1.DEV` | construction / `3.1` | `aidlc-developer-agent` (`support`) | `draft, final` | `A, WR, WW, WE` | R: `3.1.A-01,-02`, `X-WORKSPACE+2.5.A-02`; C: `X-WORKSPACE`, `2.7.A-02`, `3.1.Q-03` | `ART-3.1.DEV-01..03`(R:d/f) [opaque] | Chuẩn bị mock & test runner |
| `3.1.Q` | construction / `3.1` | `aidlc-quality-agent` (`support`) | `final` | `A, WR, WW` | R: `3.1.A-01,-02`, `2.3.P-01,-03`; C: `3.1.DEV-01,-02`, `X-WORKSPACE+2.1.A-01` | `ART-3.1.Q-01..03`(R:f) [opaque] | Tạo file `.feature` & step bindings |
| `3.2.A` | construction / `3.2` | `aidlc-architect-agent` (`lead`) | `draft, final` | `A, WR` | R: `3.1.A-01,-02+3.1.Q-02`, `2.2.P-01`, `X-WORKSPACE+2.5.A-02+X-POLICY`; C: `2.1.A-01`, `3.2.S-01+3.2.Q-01` | `ART-3.2.A-01,-02`(R:d/f), `-03`(R:f) [opaque] | Đặc tả NFR cấp Unit |
| `3.2.S` | construction / `3.2` | `aidlc-appsec-agent` (`support`) | `contribute` | `A, WR` | R: `3.2.A-01`, `3.1.A-01,-02`, `X-POLICY+X-INCEPTION`, `2.2.P-01`; C: `2.7.A-02` | `ART-3.2.S-01`(R:c) [opaque] | `appsec-rules.md` |
| `3.2.Q` | construction / `3.2` | `aidlc-quality-agent` (`support`) | `contribute` | `A, WR` | R: `3.2.A-01`, `3.1.A-01,-02+3.1.Q-02`, `X-POLICY+X-INCEPTION`, `X-WORKSPACE` | `ART-3.2.Q-01`(R:c) [opaque] | `quality-thresholds.md` |
| `3.3.A` | construction / `3.3` | `aidlc-architect-agent` (`lead`) | `final` | `A, WR` | R: `3.1.*`, `3.2.*`, `2.7.A-01`, `X-WORKSPACE`; C: `2.7.A-02` | `ART-3.3.A-01,-02`(R:f) [opaque] | Đề xuất baseline; ADLC khóa `X-BASELINE` sau validate |
| `3.5a.DEV` | construction / `3.5a` | `aidlc-developer-agent` (`lead`) | `final` | `A, WR, WW, WE, VC` | R: `X-BASELINE`, `2.6.A-01,-04+2.7.A-01+X-INCEPTION`, `X-WORKSPACE`; C: `3.6.QF-02+X-RETRY`(retry) | `ART-3.5a.DEV-01..05`(R:f) [opaque] | Task duy nhất có `vcs.commit`; đích `implementation_defect` |
| `3.5b.S` | construction / `3.5b` | `aidlc-appsec-agent` (`support`) | `final` | `A, WR, WW, WE` | R: `X-BASELINE`, `3.1.DEV-01,-02`; C: `3.6.QF-02+X-RETRY`(retry) | `ART-3.5b.S-01,-02`(R:f) [opaque] | Step `authorization_tests_required`; chạy tuần tự sau `3.5a` ở MVP |
| `3.5b.Q` | construction / `3.5b` | `aidlc-quality-agent` (`lead`) | `final` | `A, WR, WW, WE` | R: `X-BASELINE`, `3.1.DEV-01,-02`, `X-WORKSPACE`; C: `3.5b.S-01,-02`, `X-WORKSPACE`, `3.6.QF-02+X-RETRY`(retry) | `ART-3.5b.Q-01..03`(R:f) [opaque] | Đích `test_suite_defect` |
| `3.6.Q` | construction / `3.6` | `aidlc-quality-agent` (`lead`) | `final` | `A, WR, WE` | R: `X-CANDIDATE`, `X-BASELINE`, `X-WORKSPACE`; C: `3.6.QF-02+X-RETRY`(rerun) | `ART-3.6.Q-01..03`(R:f) [opaque] | Build & chạy integration test trên `X-CANDIDATE` |
| `3.6.S` | construction / `3.6` | `aidlc-appsec-agent` (`support`) | `final` | `A, WR, WE, SAST, SCA` | R: `X-CANDIDATE`, `X-BASELINE`, `X-WORKSPACE`; C: `3.5b.S-01,-02`, `X-POLICY`, `3.6.Q-01,-02` | `ART-3.6.S-01..03`(R:f) [opaque] | Task duy nhất có `scan.sast`, `scan.sca` |
| `3.6.QF` | construction / `3.6` | `aidlc-quality-agent` (`lead`) | `triage` | `A, WR` | R: `X-GATE(if_avail)`, `3.6.Q-01+3.6.S-01`, `X-BASELINE+X-CANDIDATE`, `X-RETRY`; C: `X-GATE+X-WORKSPACE+X-BASELINE` | `ART-3.6.QF-01,-02`(R:triage) [opaque] | Step `gate_failed_or_blocked`; phân loại lỗi & đề xuất route |

### 6.4 Ma trận 12 Capability, 18 Check và 14 Luật toàn vẹn `INT-*` (`VERIFIED`)

- **12 Capability (`capabilities.yaml`):** `artifact.read` (runtime), `artifact.publish` (store), `workspace.read/write/exec`, `vcs.commit`, `scan.sast`, `scan.sca` (sandbox), `mcp.confluence.read/write`, `mcp.jira.write`, `mcp.github.pr` (mcp — chưa gán cho task LLM nào ở MVP).
- **18 Check (`checks.yaml`):**
  - **11 `implemented`:** `inputs.bound`, `inputs.pinned`, `inputs.authority`, `stage.condition_met` (`pre`, runtime); `outputs.required_present` (`post`, runtime), `outputs.owned` (`post`, store), `outputs.content_valid` (`post`, definitions); `handoff.initialization_resolved` (`entry`, workflow), `handoff.ideation_reviewed`, `handoff.inception_manifest_built`, `human.inception_approved` (`exit`, workflow).
  - **7 `pending`:** `review.no_blocking_findings_for_final` (`pre`, runtime — gắn trên 11 task), `inputs.no_conflicts` (`pre`, runtime), `outputs.cross_refs_resolve` (`post`, runtime — gắn trên 23 task Ideation+Inception), `baseline.mandatory_checks_pass` (`exit`, workflow), `gate.same_commit_evidence` (`exit`, workflow), `human.pr_reviewed` (`exit`, workflow), `operations.policy_authorized` (`entry`, workflow).
- **14 nhóm luật toàn vẹn `INT-*` (`definitions/integrity.py:validate_integrity`):**
  - `INT-ID-001` (trùng ID; transition/external_input hợp lệ; `ART-<producer>-NN`), `INT-SKL-001` (SHA-256 skill & capability tồn tại), `INT-AGT-001` (`task.agent`, `task.capabilities ⊆ agent`, `task.skills ⊆ agent`), `INT-AGT-002` (`skill.requires_capabilities ⊆ task`), `INT-TASK-001..004` (input refs tồn tại/không trùng, `required_steps ⊆ steps`, duy nhất 1 producer mỗi artifact, `output.steps`, pre/post check khớp `stage`), `INT-ART-001` (không artifact mồ côi trừ `terminal: true`), `INT-ART-002` (schema khớp `kind`, đủ 9 profile `codekb/`, Draft 2020-12 hợp lệ và **cấm external `$ref`**), `INT-PH-001..004` (mọi task thuộc 1 stage, mọi stage thuộc 1 phase, `review`/`contribute` đứng sau `draft`, mọi `condition` khai báo trong `phases.yaml:conditions`, thứ tự producer <= consumer trừ `retry_loop: true`).

---

## 7. Luồng công việc và Chu trình thực thi (Workflow and Execution Flow)

### 7.1 Tổng quan chu trình 6 Phase và 17 LLM Stages (`VERIFIED`: `phases.yaml`, `workflows/cycle.py`)

```mermaid
flowchart TD
    P0["Phase 0: Initialization (Deterministic)\nX-INTAKE, X-WORKSPACE, X-STATE"] --> P1
    subgraph P1["Phase 1: Ideation (Stages 1.1 - 1.4)"]
        S11["1.1: 1.1.P (final)"] --> S12["1.2: 1.2.P (final)"]
        S12 --> C13{"ui_applicable?"}
        C13 -- Yes --> S13["1.3: 1.3.D(draft) -> 1.3.P(review) -> 1.3.D(final)"]
        C13 -- No --> S14
        S13 --> S14["1.4: 1.4.P(draft) -> 1.4.PL(review) -> 1.4.P(final)\n-> X-IDEATION"]
    end
    P1 --> P2
    subgraph P2["Phase 2: Inception (Stages 2.1 - 2.7)"]
        C21{"brownfield?"}
        C21 -- Yes --> S21["2.1: 2.1.DEV(final) -> 2.1.A(final) [codekb/]"]
        C21 -- No --> S22
        S21 --> S22["2.2: 2.2.P(draft) -> 2.2.PL(review) -> 2.2.P(final)"]
        S22 --> S23["2.3: 2.3.P(draft) -> 2.3.D(contrib) -> 2.3.Q(contrib) -> 2.3.P(final)"]
        S23 --> C24{"ui_applicable?"}
        C24 -- Yes --> S24["2.4: 2.4.D(draft) -> 2.4.P(review) -> 2.4.D(final)"]
        C24 -- No --> C25
        S24 --> C25{"new_or_materially_changed?"}
        C25 -- Yes --> S25["2.5: 2.5.A(draft) -> [2.5.D] -> 2.5.S -> 2.5.A(final)"]
        C25 -- "No (reuse verified)" --> S26
        S25 --> S26["2.6: 2.6.A(draft) -> 2.6.P -> 2.6.A(revise) -> 2.6.AR(review) -> 2.6.A(final)"]
        S26 --> S27["2.7: 2.7.A(draft) -> [2.7.S(review)] -> 2.7.A(final)"]
    end
    P2 --> HR["Human Inception Review Gate\nX-INCEPTION-MANIFEST -> @update review()"]
    HR -- "changes_requested (attempt < 3)\n+ X-QUESTIONS (human)" --> P1
    HR -- "changes_requested (attempt >= 3)" --> BLK["BLOCKED: retry_budget_exhausted"]
    HR -- "approved -> X-INCEPTION" --> P3A
    subgraph P3A["Phase 3a: Construction Design & Baseline Lock"]
        S31["3.1: 3.1.A(d) -> 3.1.DEV(d) -> 3.1.Q(f) -> 3.1.DEV(f) -> 3.1.A(f)"] --> S32["3.2: 3.2.A(d) -> 3.2.S(c) -> 3.2.Q(c) -> 3.2.A(f)"]
        S32 --> S33["3.3: 3.3.A(final) -> ART-3.3.A-02"]
        S33 --> LOCK["Deterministic Baseline Lock\nX-BASELINE-VALIDATION -> X-BASELINE (locked)"]
    end
    P3A --> P3B
    subgraph P3B["Phase 3b: Construction Build, Candidate & Quality Gate"]
        S35A["3.5a: 3.5a.DEV(final)"] --> S35B["3.5b: [3.5b.S(final)] -> 3.5b.Q(final)"]
        S35B --> CAND["adlc.prepare_candidate -> X-CANDIDATE"]
        CAND --> S36["3.6: 3.6.Q(final) -> 3.6.S(final) -> X-GATE"]
        S36 --> GATE{"Gate Passed?"}
        GATE -- "No -> 3.6.QF(triage) [DOCUMENTED/RT-008]" --> ROUTE["feedback_routes:\n3.5a / 3.5b / 3.1(relock) / 3.6 / inception_review"]
        GATE -- Yes --> P4["Phase 4: PR Review (X-PR, X-MCP-OUTBOUND) [PENDING]"]
    end
    P4 --> P5["Phase 5: Operations (Future / Out of MVP)"]
```

### 7.2 Biểu đồ tuần tự thực thi `CycleWorkflow` hiện hành (`VERIFIED`: `workflows/cycle.py`, `workflows/activities.py`)

```mermaid
sequenceDiagram
    participant Caller as Temporal Client
    participant WF as CycleWorkflow (Temporal)
    participant Act as CycleActivities (Worker)
    participant RT as execute_task / FixtureHarness
    participant Store as ArtifactStore & StateStore (PG+FS)
    participant Human as Human Reviewer

    Caller->>WF: start_workflow(CycleWorkflow.run, cycle)
    WF->>Act: adlc.prepare_cycle(cycle)
    Act->>Store: state.create_cycle(project, cycle, workflow_id)
    Act-->>WF: {status: succeeded, inception[], construction[], contract_revision, inception_attempt_limit: 3}
    loop Từng step trong plan["inception"] (Stages 1.1..2.7)
        WF->>Act: adlc.execute_step({**cycle, step})
        Act->>RT: run_fixture_step -> execute_or_block
        RT->>Store: resolve_context() & publish_batch(outputs + X-EXECUTION-MANIFEST)
        Act-->>WF: {status: succeeded | blocked}
        Note over WF: Nếu blocked -> status="blocked", wait_condition(resume_requested)
    end
    WF->>Act: adlc.prepare_review(cycle)
    Act->>Store: ReviewPackages.build() -> publish X-INCEPTION-MANIFEST
    Act-->>WF: {manifest}
    Note over WF: status="awaiting_review", wait_condition(decision != None)
    Human->>WF: @update review({manifest, decision, reviewer, feedback_ref?})
    WF-->>Human: {accepted: true | false, reason?}
    WF->>Act: adlc.record_review({**cycle, review})
    Act->>Store: verify manifest & X-QUESTIONS (if changes_requested) -> state.record_review()
    alt decision == "changes_requested"
        Note over WF: Nếu revision+1 >= 3 -> return blocked (retry_budget_exhausted); ngược lại tăng revision += 1 và chạy lại toàn bộ plan["inception"]
    else decision == "approved"
        WF->>Act: adlc.verify_inception -> publish X-INCEPTION
        WF->>Act: run_steps(stages 3.1, 3.2, 3.3)
        WF->>Act: adlc.lock_baseline -> kiểm tra ART-3.3.A-02 & X-BASELINE-VALIDATION
        Note over Act: Hiện tại luôn BLOCKED vì chưa có baseline-validator!
        opt Khi baseline đã khóa (đã viết code trong CycleWorkflow)
            WF->>Act: run_steps(stages 3.5a, 3.5b) -> adlc.prepare_candidate -> X-CANDIDATE
            WF->>Act: run_steps(stage 3.6) -> adlc.prepare_delivery (luôn BLOCKED: chưa triển khai)
        end
    end
```

### 7.3 Đặc tả chi tiết 7 mục cho từng Workflow chính

#### Workflow A: Chu kỳ chính `CycleWorkflow` (`VERIFIED`: `agent_runtime/src/adlc/workflows/cycle.py`)
1. **Trigger:** Temporal Client gọi `client.start_workflow(CycleWorkflow.run, cycle, id=..., task_queue="adlc")` (hiện chỉ có trong integration tests; chưa có HTTP API trigger).
2. **Input:** `cycle: dict` gồm `project_id`, `cycle_id`, `scenario` (`"greenfield"` hoặc `"brownfield"`), tuỳ chọn `contract_revision`, `revision` (mặc định `0`). Trước khi chạy, các artifact khởi tạo (`X-INTAKE`, `X-STATE`, `X-WORKSPACE`, và `X-HISTORY` nếu brownfield) phải đã tồn tại trong `ArtifactStore` với `producer_task="intake"`, `status="final"`, `simulation=True`.
3. **Execution steps:**
   - Gọi `adlc.prepare_cycle` (`prepare_plan(conditions)` + `StateStore.create_cycle()`). Nếu `workflow.patched("contract-snapshot-v1")`, gắn `contract_revision` vào `cycle`.
   - Vòng lặp Inception: chạy tuần tự toàn bộ `plan["inception"]` qua `adlc.execute_step`, gọi `adlc.prepare_review`, chờ `@workflow.update review`, gọi `adlc.record_review`; lặp lại khi `changes_requested` tối đa `inception_attempt_limit` (3).
   - Gọi `adlc.verify_inception` (sinh `X-INCEPTION`).
   - Chạy tuần tự `design_steps` (`3.1`, `3.2`, `3.3`), chuyển `status="locking_baseline"`, gọi `adlc.lock_baseline` (sinh `X-BASELINE`).
   - Chạy tuần tự `build` (`3.5a`, `3.5b`), gọi `adlc.prepare_candidate` (sinh `X-CANDIDATE`), chạy `evaluate` (`3.6`), gọi `adlc.prepare_delivery`.
4. **Output:** Dict kết quả từ `adlc.prepare_delivery` (hoặc `{"status": "blocked", "reason": ..., "reason_code": "retry_budget_exhausted"}` nếu hết ngân sách review).
5. **State transitions (`CycleWorkflow.status`):** `created` → `running` → `blocked` (khi activity trả `blocked`, chờ `@signal resume`) ↔ `running` → `awaiting_review` → (`running` nếu sửa hoặc `blocked` nếu hết ngân sách) → `locking_baseline` → `running` → `delivery["status"]`. *(Lưu ý: `StateStore.change_status()` tồn tại trong `artifacts/state.py` nhưng **chưa được gọi** bởi `CycleActivities` — hiện `CycleRecord.status` trong DB luôn giữ `"created"` sau `create_cycle`! `VERIFIED`)*
6. **Failure scenarios:**
   - Lỗi hạ tầng/tạm thời trong activity → Temporal retry tối đa `maximum_attempts=3`, `start_to_close_timeout=5 phút` (`cycle.py:51-56`).
   - Activity trả `status == "blocked"` (thiếu input, stale manifest, thiếu `X-BASELINE-VALIDATION`, chưa triển khai delivery) → Workflow dừng chờ tín hiệu `resume`.
   - Activity trả status khác `succeeded`/`blocked` → ném `ValueError` (workflow failure).
7. **Recovery mechanisms:**
   - Replay xác định của Temporal khôi phục biến trạng thái workflow sau khi worker tắt/khởi động lại (`VERIFIED`: `test_cycle_workflow_integration.py`).
   - Mọi ghi artifact và review đều dùng `idempotency_key` xác định (`task_instance_id`, `review_id`) nên retry an toàn không tạo bản ghi trùng.
   - Sau khi xử lý nguyên nhân block bên ngoài, caller gửi `@workflow.signal resume()` để workflow gọi lại đúng activity đang bị block (`call_until_ready`).

#### Workflow B: Luồng Duyệt & Sửa đổi Inception (`ReviewPackages` & `@workflow.update review`) (`VERIFIED`: `workflows/cycle.py:29-42`, `workflows/review.py`, `workflows/activities.py:85-153`)
1. **Trigger:** Tự động sau khi hoàn tất bước cuối `plan["inception"]` (`2.7.A:final`), sau đó chờ con người gửi Temporal Update `CycleWorkflow.review(decision)`.
2. **Input:** `decision: dict` gồm `manifest` (khớp chính xác `self.manifest`), `decision` (`"approved" | "changes_requested"`), `reviewer` (khác rỗng), và `feedback_ref` (bắt buộc khi `changes_requested`, phải trỏ tới `X-QUESTIONS` do `producer_task="human"` xuất bản).
3. **Execution steps:**
   - `adlc.prepare_review` gọi `ReviewPackages.build()`: kiểm tra từng step trong `plan["inception"]` có đúng 1 `X-EXECUTION-MANIFEST` hợp lệ (khớp `contract_revision`, `task_instance_id`, `outputs` đủ theo `validate_outputs()`, mọi blob đọc được không hỏng), rồi xuất bản `X-INCEPTION-MANIFEST`.
   - `@workflow.update review()` xác thực đồng bộ trạng thái `awaiting_review`, khớp `manifest` (chống stale approval), tính hợp lệ của `decision`/`reviewer`/`feedback_ref`, và chưa nhận quyết định nào trước đó.
   - `adlc.record_review` kiểm tra lại manifest hiện hành chưa đổi, kiểm tra `feedback_ref` trong `ArtifactStore` (`artifact_id == "X-QUESTIONS"` và `producer_task == "human"`), ghi `ReviewDecisionRecord` vào `StateStore` (`review_id = sha256([project, cycle, revision])`).
   - Nếu `approved`: `adlc.verify_inception` đối chiếu `ReviewDecisionRecord` và xuất bản `X-INCEPTION`. Nếu `changes_requested`: tăng `revision += 1` (nếu `< 3`) và chạy lại toàn bộ `plan["inception"]` với `X-QUESTIONS` được bind vào `1.1.P`, `1.2.P`, `2.2.P`.
4. **Output:** `X-INCEPTION-MANIFEST`, `ReviewDecisionRecord` (DB), và `X-INCEPTION` (khi được duyệt).
5. **State transitions:** `running` → `awaiting_review` → (`running` vòng revision mới | `blocked` nếu hết 3 lượt | `running` sang Construction).
6. **Failure scenarios:** Stale manifest bị từ chối ở cả Update lẫn `record_review`; `feedback_ref` không phải `X-QUESTIONS` do `human` tạo bị chặn; `StateConflict` nếu cùng `decision_id` ghi đè quyết định khác; hết `business_attempts=3` → `retry_budget_exhausted`.
7. **Recovery mechanisms:** Update bị từ chối không làm đổi trạng thái workflow (`self.decision` giữ `None`), người dùng có thể gửi lại quyết định đúng manifest mới nhất; `ReviewPackages.build()` và `record()` idempotent theo `(project, cycle, revision)`.

#### Workflow C: Kiểm chứng và Khóa Baseline (`adlc.lock_baseline`) (`VERIFIED`: `workflows/activities.py:155-210`, `workflows/review.py:194-323`, `workflows/baseline.py`)
1. **Trigger:** Tự động sau khi hoàn tất các bước thiết kế `3.1`, `3.2`, `3.3` (`3.3.A:final` xuất bản `ART-3.3.A-02`).
2. **Input:** `cycle` chứa `inception` (`X-INCEPTION`), kết hợp truy vấn DB tìm đúng 1 `ART-3.3.A-02` (từ `3.3.A:final`) và đúng 1 `X-BASELINE-VALIDATION` (từ `producer_task="baseline-validator"`).
3. **Execution steps:**
   - Xác minh lại `X-INCEPTION` vẫn khớp quyết định `approved` trong `StateStore`.
   - Kiểm tra `ART-3.3.A-02` có `required_checks` là bao hàm tập `DEFAULT_BASELINE_POLICY.required_checks` (6 checks: `artifact_integrity`, `requirements_traceability`, `acceptance_scenarios`, `interface_contracts`, `policy_constraints`, `runner_discovery`).
   - Kiểm tra `X-BASELINE-VALIDATION` khớp `inception_sha256`, `proposal_sha256`, `policy_id == "adlc.baseline.v1"`, `policy_revision`, mọi check đều `status == "passed"`, mọi `evidence` đọc được trong cùng cycle, và toàn bộ `inception`, `proposal`, `evidence` đều có mặt trong `input_refs` (lineage).
   - Xuất bản `X-BASELINE` với `status="locked"`, `producer_task="workflow"`.
4. **Output:** `X-BASELINE` (`BaselineHandoff`, `status="locked"`).
5. **State transitions:** `running` → `locking_baseline` → (`blocked` nếu thiếu/hỏng validation | `running` sang `3.5a`/`3.5b`).
6. **Failure scenarios:** Trong bản hiện tại chưa có `baseline-validator` sinh `X-BASELINE-VALIDATION` → luôn trả `blocked` (`"Baseline validation evidence is missing or ambiguous"`). Ngoài ra chặn nếu proposal/inception cũ, check failed, hoặc thiếu lineage.
7. **Recovery mechanisms:** Chờ tạo `X-BASELINE-VALIDATION` hợp lệ rồi gửi `@signal resume`; `ReviewPackages.lock()` idempotent theo `sha256("{cycle}:baseline:{revision}")`.

#### Workflow D: Lắp ráp Candidate & Delivery (`adlc.prepare_candidate`, `adlc.prepare_delivery`) (`VERIFIED`: `workflows/activities.py:212-320`)
1. **Trigger:** Sau khi hoàn tất `3.5a` và `3.5b` (gọi `prepare_candidate`), và sau `3.6` (gọi `prepare_delivery`).
2. **Input:** `cycle` kèm `baseline` (`X-BASELINE` đã `locked`), kết quả DB từ `3.5a.DEV`, `3.5b.S`, `3.5b.Q`.
3. **Execution steps:**
   - `prepare_candidate`: xác minh `X-BASELINE` đang `locked` (`simulation=True`); duyệt 3 task (`3.5a.DEV`, `3.5b.S`, `3.5b.Q`), xác minh `X-EXECUTION-MANIFEST`, khớp `contract_revision`, `validate_outputs()`, đọc từng blob để chống tham nhũng dữ liệu, rồi xuất bản `X-CANDIDATE` (`CandidateHandoff`).
   - `prepare_delivery`: hiện là stub trả ngay `{"status": "blocked", "reason": "Candidate verification is not implemented"}`.
4. **Output:** `X-CANDIDATE` (`status="final"`); delivery hiện luôn `blocked`.
5. **Failure & Recovery:** Nếu một task bị thiếu, hỏng blob (`ArtifactConflict`), sai schema/provenance → trả `blocked` (`VERIFIED`: `test_candidate_validation.py`). *(Lưu ý kỹ thuật: vòng lặp `for stage, task in (("3.5a", "3.5a.DEV"), ("3.5b", "3.5b.S"), ("3.5b", "3.5b.Q"))` hardcode bắt buộc `3.5b.S` dù `phases.yaml` khai báo `3.5b.S` là conditional theo `authorization_tests_required`! `VERIFIED`: `activities.py:224`)*

#### Workflow E: Định tuyến phản hồi 3.6 Triage (`feedback_routes`) (`DOCUMENTED` + `VERIFIED` ở tầng định nghĩa, **CHƯA nối vào Temporal `RT-008`**)
1. **Trigger:** Khi Quality Gate (`X-GATE`) tại stage `3.6` trả `failed` hoặc `blocked`, kích hoạt `3.6.QF (triage)` (`condition: gate_failed_or_blocked`).
2. **Input:** `X-GATE`, `ART-3.6.Q-01`, `ART-3.6.S-01`, `X-BASELINE`, `X-CANDIDATE`, `X-RETRY`.
3. **Execution steps (khai báo trong `phases.yaml:263-288`, tra cứu qua `Registry.feedback_route(cause, origin)`):**
   - `implementation_defect` → quay lại `3.5a` (`relock_baseline=False`, `reopen_inception=False`).
   - `test_suite_defect` → quay lại `3.5b` (`relock_baseline=False`, `reopen_inception=False`).
   - `contract_or_ac_invalid` → quay lại `3.1` (`relock_baseline=True`, `reopen_inception=False`).
   - `environment_or_evidence` → chạy lại `3.6` (`relock_baseline=False`, `reopen_inception=False`).
   - `business_scope_change` (từ `any`) → mở lại `inception_review` (`relock_baseline=True`, `reopen_inception=True`).
4. **Output:** `ART-3.6.QF-01` (`release_decision.yaml`), `ART-3.6.QF-02` (Remediation request), `X-RETRY`.
5. **Failure & Recovery:** Giới hạn bởi `retries.business_attempts=3`; hết ngân sách sẽ dừng/escalate cho con người (`DOCUMENTED`: `project_requirement.md:§9.5`).

#### Workflow F: Thực thi Song song vs Tuần tự (`VERIFIED`)
- **Hiện trạng mã nguồn:** 100% **tuần tự (sequential)** — `CycleWorkflow.run_steps()` lặp `for step in steps: await self.call_until_ready(...)` (`cycle.py:58-62`).
- **Quyết định tài liệu:** MVP cố tình chạy tuần tự (kể cả `3.5a`/`3.5b` và các Unit of Work) để tránh độ phức tạp song song sớm; song song theo Unit DAG / Child Workflows để dành sau MVP (`DOCUMENTED`: `project_requirement.md:§2, §9.2`).

---

## 8. Hợp đồng API và Dữ liệu (API and Data Contracts)

### 8.1 Outer Backend REST API (`VERIFIED`: `backend/app/main.py`, `backend/app/modules/*`)

Prefix mặc định: `/api/v1` (`backend/app/core/config.py:16`). Xác thực: `Authorization: Bearer <JWT>` (`HS256`, hết hạn 60 phút, `sub = str(user.id)` — `backend/app/core/security.py`).

| Method & Path | Auth | Request Schema | Response Schema (Status) | Producer / Consumer & Quy tắc kiểm tra |
|---|---|---|---|---|
| `GET /health` | Không | — | `{"status": "ok", "version": "0.1.0"}` (`200`) | Health probe |
| `POST /api/v1/auth/register` | Không | `UserCreate` (`email: EmailStr`, `password: 8..72`, `full_name?: <=255`) | `UserRead` (`id, email, full_name, is_active, created_at`) (`201`) | Trùng email → `409 ConflictError`; hash bằng `bcrypt` |
| `POST /api/v1/auth/login` | Không | `OAuth2PasswordRequestForm` (`username`, `password`) | `Token` (`access_token`, `token_type="bearer"`) (`200`) | Sai mật khẩu hoặc `!is_active` → `401 UnauthorizedError` |
| `GET /api/v1/users/me` | JWT | — | `UserRead` (`200`) | Kiểm tra `User` tồn tại & `is_active` |
| `POST /api/v1/projects` | JWT | `ProjectCreate` (`name: 1..255`, `description?`) | `ProjectRead` (`id, name, description, owner_id, created_at, updated_at`) (`201`) | Gán `owner_id = current_user.id` |
| `GET /api/v1/projects` | JWT | — | `list[ProjectRead]` (`200`) | Chỉ trả dự án của `current_user.id`, sắp `created_at DESC` |
| `POST /api/v1/connections` | JWT | `ConnectionCreate` (`project_id: UUID`, `name: 1..255`, `provider: 1..100`, `config: dict`) | `ConnectionRead` (`201`) | Xác minh quyền sở hữu dự án qua `get_owned_project()` (nếu không → `404 NotFoundError`) |
| `GET /api/v1/projects/{project_id}/connections` | JWT | Path `project_id: UUID` | `list[ConnectionRead]` (`200`) | Xác minh quyền sở hữu dự án |
| `POST /api/v1/notifications` | JWT | `NotificationCreate` (`title: 1..255`, `message: >=1`) | `NotificationRead` (`id, title, message, is_read, created_at`) (`201`) | Tạo thông báo cho chính `current_user.id` |
| `GET /api/v1/notifications` | JWT | Query `unread_only: bool = False` | `list[NotificationRead]` (`200`) | Lọc theo `user_id` (+ `is_read == False` nếu bật) |
| `PATCH /api/v1/notifications/{notification_id}/read` | JWT | Path `notification_id: UUID` | `NotificationRead` (`200`) | Xác minh `notification.user_id == current_user.id`, đặt `is_read = True` |

**Chuẩn lỗi JSON (`backend/app/core/exceptions.py`):**
`{"error": {"code": "<app_error|not_found|conflict|unauthorized|internal_error>", "message": "...", "details": ...}}`. *(Chú ý: `get_current_user()` ném `fastapi.HTTPException(401)` chuẩn FastAPI `{"detail": ...}` thay vì `UnauthorizedError`, tạo 2 định dạng lỗi 401 khác nhau! `VERIFIED`: `security.py:17-22` vs `user/service.py:38-41`)*

### 8.2 Agent Runtime HTTP API & Temporal Interfaces (`VERIFIED`)
- **HTTP API (`agent_runtime/src/adlc/api.py`):** Hiện chỉ có duy nhất `GET /health` → `{"status": "ok"}` trên cổng `8001`. Chưa có endpoint start cycle, submit review hay đọc artifact.
- **Temporal Workflow Contract (`agent_runtime/src/adlc/workflows/cycle.py`):**
  - `@workflow.run run(cycle: dict) -> dict`
  - `@workflow.query progress() -> {status, current_step, manifest, blocked_reason, blocked_code}`
  - `@workflow.update review(decision: dict) -> {accepted: bool, reason?: str}`
  - `@workflow.signal resume() -> None`
- **Temporal Activity Contracts (`agent_runtime/src/adlc/worker.py`, `workflows/activities.py`):**
  - `health_check` (đăng ký trong `worker.py:16`), `adlc.prepare_cycle`, `adlc.execute_step`, `adlc.prepare_review`, `adlc.record_review`, `adlc.verify_inception`, `adlc.lock_baseline`, `adlc.prepare_candidate`, `adlc.prepare_delivery`.

### 8.3 Hợp đồng Thực thi & Handoff Pydantic (`VERIFIED`: `agent_runtime/src/adlc/contracts.py`)

| Model | Mục đích | Producer → Consumer | Trường bắt buộc chính | Quy tắc Validation nổi bật |
|---|---|---|---|---|
| `ArtifactReference` / `ScopedArtifactReference` | Con trỏ bất biến tới 1 revision artifact | Store / Activities → Runtime / Workflow | `artifact_id`, `revision`, `sha256` (`^[0-9a-f]{64}$`), `project_id`, `cycle_id`; cặp `schema_id` & `schema_version` (semver) | `schema_id` và `schema_version` phải đi cặp cùng có hoặc cùng `None` |
| `ArtifactEnvelope` (`schema_version="1.0.0"`) | Siêu dữ liệu bất biến bao ngoài nội dung artifact | `ArtifactStore._prepare` → DB & Consumers | `reference`, `producer_task`, `task_instance_id`, `step`, `attempt >= 1`, `status: ArtifactStatus`, `simulation: StrictBool`, `inputs[]` | `reference` và mọi `inputs` đều phải pin `schema_id`; mọi `inputs` phải cùng `project_id` |
| `ExecutionRequest` (`schema_version="1"`) | Yêu cầu thực thi 1 step của 1 task | Workflow Activity → `execute_task()` → `Harness` | `project_id`, `cycle_id`, `task_instance_id`, `task_id`, `step`, `attempt`, `agent_id`, `definition_revision`, `contract_revision` (64-hex), `configuration_revision`, `workspace`, `budget` | Kèm `skills[]`, `inputs[]`, `input_bindings`, `conditional_inputs`, `input_skip_reasons`, `conditions`, `baseline?`, `candidate?` |
| `ExecutionResult` (`schema_version="1"`) | Kết quả chuẩn hoá từ runtime | `execute_or_block()` → Workflow Activity | `status: ExecutionStatus`, `simulation: bool`; `outputs[]`, `evidence[]`, `validation[]`, `clarifications[]`, `findings[]`, `reviews[]`, `usage` | `BLOCKED`/`FAILED` bắt buộc có `error` + `reason_code`; `SUCCEEDED` cấm có `reason_code` |
| `ClarificationQueue` | Hàng đợi câu hỏi làm rõ & câu trả lời xác nhận | Product/Workflow/Human → Review & Revision | `questions[]`, `answers[]`, `feedback[]` (`extra="forbid"`) | Không được rỗng hoàn toàn; `question_id` duy nhất; mọi `answer` phải khớp `question_id` tồn tại và có `source.schema_id` |
| `ReviewReport` | Báo cáo review độc lập (`1.4.PL`, `2.2.PL`, `2.6.AR`) | Reviewer Agent → Lead Agent & Workflow | `reviewed[]` (>=1), `verdict: ready\|not_ready`, `findings[]` | Cấm `verdict == "ready"` nếu tồn tại bất kỳ finding `severity == "blocking"` |
| `HumanDecision` & `PhaseHandoff` | Quyết định duyệt người & biên bản chuyển phase | Human / Workflow → Downstream Phase | `decision_id`, `reviewer`, `target`, `decision`; `phase_id`, `artifacts[]`, `checks[]`, `simulation` | `changes_requested` bắt buộc có `feedback` cùng cycle; `GateCheck(passed)` bắt buộc có `evidence`; `decision.target` phải nằm trong `artifacts` |
| `QualityGateRecord` (`X-GATE`) | Biên bản đánh giá Quality Gate xác định | Gate Validator → Workflow / `3.6.QF` / PR | `simulation`, `baseline`, `candidate`, `candidate_commit`, `mandatory_checks[]`, `checks[]`, `result` | `result == "passed"` bắt buộc mọi check trong `mandatory_checks` đều có mặt và `result == "passed"` |
| `McpIntakePayload` (`X-INTAKE@2.0.0`) | Đầu vào chuẩn hoá mô phỏng từ MCP/Manual | Intake/Human → `1.1.P`, `2.2.P`, `2.2.PL` | `initiative_id`, `project_description`, `sources[]` (`SRC-\d{3,}`, `provider`, `fetched_via: mcp_simulated\|manual`) | Tương thích chuyển đổi sang MCP thật mà không đổi schema consumer |
| `McpOutboundPayload` (`X-MCP-OUTBOUND@1.0.0`) | Payload dry-run xuất ra Confluence/Jira/GitHub | Workflow → MCP Bridge (tương lai) | `simulation=True`, `dry_run: Literal[True]`, `operations[]` (`target: confluence.publish_doc \| jira.sync_backlog \| github.create_pr`) | `dry_run` khóa cứng `True` trong MVP |

### 8.4 Toàn bộ 19 JSON Schema (`Draft 2020-12`) và 32 Markdown Profile (`VERIFIED`)

- **19 JSON Schema (`agent_runtime/src/adlc/definitions/data/schemas/json/*.schema.json`):**
  - *6 Control Handoff `1.0.0` (`additionalProperties: false`):* `adlc.artifact.X-IDEATION@1.0.0`, `X-INCEPTION@1.0.0`, `X-BASELINE@1.0.0`, `X-CANDIDATE@1.0.0`, `X-GATE@1.0.0`, `X-QUESTIONS@1.0.0`.
  - *4 Control & MCP `1.0.0`/`2.0.0`:* `adlc.control.state@1.0.0`, `adlc.control.retry@1.0.0`, `adlc.control.pr@1.0.0`, `adlc.mcp.intake@2.0.0`, `adlc.mcp.outbound-payload@1.0.0` (5 tệp).
  - *8 Structured Artifact `2.0.0`:* `adlc.bundle-manifest@2.0.0`, `adlc.clarification-queue@2.0.0` *(lưu ý: `schema_version` bên trong vẫn ghi `const: "1.0.0"` dù tên tệp `@2.0.0`)*, `adlc.feedback-disposition@2.0.0`, `adlc.finding-set@2.0.0`, `adlc.handoff-manifest@2.0.0`, `adlc.review-report@2.0.0`, `adlc.story-traceability@2.0.0`, `adlc.traceability@2.0.0`.
  - Mọi JSON Schema đều được ánh xạ 1-1 tới Pydantic model trong `SCHEMA_CONTENT_MODELS` (`schemas/registry.py:29-49`), kiểm tra bằng `Draft202012Validator` với `FormatChecker()`, từ chối khóa JSON trùng (`unique_keys`) và `NaN`/`Infinity` (`reject_constant`), và **cấm external `$ref`**.
- **32 Markdown Profile (`agent_runtime/src/adlc/definitions/data/schemas/markdown/*.profile.yaml`, đều `@2.0.0`):**
  - **23 profile Ideation + Inception:** `intent-statement` (`GOAL, SC, SRC`), `stakeholder-map` (`STK`), `scope-document` (`SCP, EXC, CON` → must_ref `GOAL`), `intent-backlog` (`BL` → must_ref `GOAL`), `wireframes` (`SCR`), `user-flow` (`FLOW`), `initiative-brief` (`RISK`), `decision-log` (`DEC`), `developer-scan`, `requirements` (`FR, NFR` → must_ref `GOAL`), `stories` (`US, AC` → must_ref `FR`), `personas` (`PER`), `mockups` (`SCR`), `interaction-spec` (`INT`), `accessibility-checklist` (`A11Y`), `components` (`CMP`), `decisions` (`ADR`), `domain-data-model` (`ENT`), `unit-of-work` (`UNIT`), `unit-of-work-dependency`, `unit-of-work-story-map`, `unit-plan`, `contract-summary` (`CTR`).
  - **9 profile thành viên `codekb/` (`ART-2.1.A-01`):** `adlc.codekb.{business-overview, architecture, code-structure, api-documentation, component-inventory, technology-stack, dependencies, code-quality-assessment, reverse-engineering-timestamp}@2.0.0` (mỗi file yêu cầu section `## Summary`).

### 8.5 Lược đồ Cơ sở dữ liệu (Database Schemas) (`VERIFIED`)

Hệ thống có **2 lược đồ DB hoàn toàn độc lập**:

**1. Agent Runtime DB (`adlc-db`, PostgreSQL 16 — `agent_runtime/src/adlc/artifacts/models.py` + 8 Alembic migrations `0001..0008`):**
- **`artifact_revisions`:**
  - PK ghép: `(project_id, cycle_id, artifact_id, revision)`.
  - Unique constraint: `uq_artifact_idempotency(project_id, cycle_id, idempotency_key)`.
  - Check constraints: `ck_artifact_status` (9 giá trị `ArtifactStatus`), `ck_artifact_schema_pair` (`(schema_id IS NULL) = (schema_version IS NULL)`).
  - Cột khác: `sha256(64)`, `schema_id(256)?`, `schema_version(32)?`, `envelope_version(32)?`, `producer_task(128)`, `task_instance_id(128)`, `step(64)`, `attempt(int)`, `unit_id(128)?`, `input_refs(JSON)`, `status(32)`, `simulation(bool)?`, `created_at(timestamptz)`.
- **`cycles`:** PK `(project_id, cycle_id)`, `workflow_id(256, unique)`, `status(32)`.
- **`cycle_transitions`:** PK `(project_id, cycle_id, transition_id)`, FK → `cycles`, `previous_status(32)`, `next_status(32)`.
- **`review_decisions`:** PK `decision_id(128)`, FK `(project_id, cycle_id, artifact_id, revision)` → `artifact_revisions`, `sha256(64)`, `reviewer(128)`, `decision(32)`, `created_at(timestamptz)`.

**2. Outer Backend DB (`backend/app/db/models.py` — chưa có migrations):**
- **`users`:** `id(UUID PK)`, `email(255, unique, idx)`, `hashed_password(255)`, `full_name(255)?`, `is_active(bool=True)`, `created_at`, `updated_at`.
- **`projects`:** `id(UUID PK)`, `name(255)`, `description(Text)?`, `owner_id(FK users.id CASCADE, idx)`, `created_at`, `updated_at`.
- **`connections`:** `id(UUID PK)`, `name(255)`, `provider(100)`, `config(JSON)`, `project_id(FK projects.id CASCADE, idx)`, `created_at`, `updated_at`.
- **`notifications`:** `id(UUID PK)`, `title(255)`, `message(Text)`, `is_read(bool=False)`, `user_id(FK users.id CASCADE, idx)`, `created_at`, `updated_at`.

### 8.6 Lược đồ Cấu hình (Configuration Schemas) (`VERIFIED`)
- **`agent_runtime/src/adlc/config.py:Settings`** (`env_prefix="ADLC_"`, `extra="ignore"`):
  - `ADLC_TEMPORAL_ADDRESS` (`localhost:7233`), `ADLC_TEMPORAL_NAMESPACE` (`default`), `ADLC_TASK_QUEUE` (`adlc`), `ADLC_DATABASE_URL` (`postgresql+asyncpg://adlc:adlc@localhost:5433/adlc`), `ADLC_ARTIFACT_ROOT` (`.adlc/artifacts`).
- **`backend/app/core/config.py:Settings`** (`env_file=".env"`, `extra="ignore"`):
  - `APP_NAME`, `APP_VERSION`, `ENVIRONMENT`, `DEBUG`, `API_V1_PREFIX`, `LOG_LEVEL`, `SECRET_KEY`, `JWT_ALGORITHM`, `ACCESS_TOKEN_EXPIRE_MINUTES`, `DATABASE_URL`, `CORS_ORIGINS`.

---

## 9. Quản lý Artifact (Artifact Management)

### 9.1 Phân loại 101 Artifact (`VERIFIED`: `artifacts/*.yaml`, `docs/contracts/reference/artifacts.md`)

| Tệp danh mục | Số lượng | Kind chính | `content_validation` | `scope` | Ghi chú |
|---|---|---|---|---|---|
| `artifacts/ideation.yaml` | 14 | 8 `markdown`, 6 `json` | 14 `structured` | `initiative` | `ART-1.*`, đều schema `2.0.0` |
| `artifacts/inception.yaml` | 35 | 15 `markdown`, 18 `json`, 2 `bundle` | 35 `structured` | `initiative` | `ART-2.*`, đều schema `2.0.0`; `ART-2.1.A-01` gồm 9 file `codekb/` |
| `artifacts/construction.yaml` | 35 | 35 `opaque` | 35 `unavailable` | `unit` | `ART-3.*`, schema `1.0.0`, fail-closed cho chế độ non-simulation |
| `artifacts/controls.yaml` | 14 | 14 `control` | 11 `structured`, 3 `unavailable` (`X-WORKSPACE`, `X-POLICY`, `X-HISTORY`) | `initiative/unit/candidate` | Dùng `allowed_producers` thay cho `producer` |
| `artifacts/internal.yaml` | 3 | 3 `internal` | 3 `unavailable` | `initiative/unit/attempt` | `X-INCEPTION-MANIFEST`, `X-BASELINE-VALIDATION`, `X-EXECUTION-MANIFEST` |
| **Tổng cộng** | **101** | **35 opaque, 24 json, 23 md, 14 control, 3 internal, 2 bundle** | **60 structured, 41 unavailable** | — | **31 `terminal: true`** (mọi artifact không có task consumer đều đánh dấu `terminal: true`) |

### 9.2 Cơ chế Lưu trữ Content-Addressed & Tính bất biến (`VERIFIED`: `artifacts/store.py`)
- **Lưu trữ hai lớp:**
  1. **Metadata + Lineage + Idempotency** trong bảng PostgreSQL `artifact_revisions` (transaction `self.sessions.begin()`).
  2. **Blob nội dung** lưu trên filesystem tại `{artifact_root}/{sha256}` (`_write_blob`).
- **Quy trình ghi nguyên tử và chống race condition (`store.py:32-58`):**
  - Ghi nội dung vào tệp tạm `.upload-*` trong `self.root`, `flush()` + `os.fsync(fd)`.
  - Dùng `os.link(temporary, target)` (hardlink nguyên tử); nếu `FileExistsError` (đồng thời có worker khác ghi cùng digest), kiểm chứng lại `sha256(target) == digest` rồi bỏ qua; sau đó `fsync` thư mục và xóa tệp tạm.
  - Khi đọc (`store.read()`), luôn tính lại `sha256(content)` và ném `ArtifactConflict` nếu blob bị sửa đổi/tham nhũng.
- **Publish nguyên tử theo lô (`publish_batch`):** Sắp xếp các item theo `idempotency_key` để tránh deadlock DB, dùng `INSERT ... ON CONFLICT DO NOTHING` của PostgreSQL, rồi truy vấn lại đối chiếu từng cột (`any(getattr(existing, k) != v)`) — nếu trùng khóa nhưng khác nội dung/metadata thì rollback toàn batch và ném `ArtifactConflict`. *(Ghi chú trong docstring `store.py:106`: batch lỗi có thể để lại blob mồ côi chưa được tham chiếu trên đĩa.)*

### 9.3 Bốn tầng kiểm định & Quản trị trạng thái (`VERIFIED` + `DOCUMENTED`)
1. **Tầng 1 — Thẩm quyền xuất bản (`validate_publication_authority` trong `contract_catalog.py:263-278`):**
   - Artifact phải tồn tại trong `Registry`; `producer` phải khớp `art.producer` hoặc thuộc `art.allowed_producers`.
   - Chỉ `producer == "human"` mới được ghi `status == "human_approved"`; chỉ `producer == "workflow"` mới được ghi `status == "locked"`.
2. **Tầng 2 — Schema nội dung (`validate_registered_content` → `SchemaRegistry.validate_content`):**
   - Đã nối vào `ArtifactStore._prepare()` cho mọi artifact `structured` (`json`, `markdown`, `bundle`, `control`).
   - Với `simulation == False`, `_publish()` gọi thêm `bundle.validate_artifact_content()` để chặn cứng mọi artifact `opaque` (`content_validation == "unavailable"`).
3. **Tầng 3 — Lineage & Provenance (`store.py:194-218`):**
   - Mọi `inputs` phải thuộc cùng `project_id`, tồn tại trong `artifact_revisions` với đúng `sha256` và `(schema_id, schema_version)`.
   - Mọi `cited_references()` của control artifact (`X-QUESTIONS`, `X-IDEATION`, `X-INCEPTION`, `X-BASELINE`, `X-CANDIDATE`, `X-GATE`) **bắt buộc** phải có mặt trong `inputs` (lineage).
   - Artifact thực (`simulation=False`) bị cấm tuyệt đối phụ thuộc vào input `simulation != False`.
4. **Tầng 4 — Chuyển trạng thái (`global.yaml:transitions`):** 9 `ArtifactStatus` được ràng buộc bằng PostgreSQL `CHECK` (`ck_artifact_status`), nhưng **20 luật chuyển trạng thái trong `global.yaml:transitions` chưa được enforce trong `ArtifactStore`** (`RT-010`, `DOCUMENTED`).

---

## 10. Quản lý Ngữ cảnh và Phối hợp liên Agent (Context Management and Inter-Agent Collaboration)

### 10.1 Cơ chế phối hợp liên Agent (`VERIFIED`)
- **Mô hình Lead → Support/Reviewer → Lead Finalize (`phases.yaml`):**
  - Không có chat trực tiếp hay hàng đợi tin nhắn agent-to-agent (`communication: artifact_only`).
  - Lead xuất bản bản nháp (`step: draft`) → Support (`step: contribute`) hoặc Reviewer (`step: review`) xuất bản artifact riêng (`FindingSet` hoặc `ReviewReport`) tham chiếu chính xác `ScopedArtifactReference` của bản nháp → Lead xử lý góp ý (`step: revise` / `step: final`) và xuất bản `FeedbackDisposition` ánh xạ từng `finding_id` sang `resolved | escalated | deferred_with_rationale`.
  - Luật `INT-PH-002` cấm tuyệt đối `review`/`contribute` chạy trước `draft` trong cùng stage.

### 10.2 Phân giải ngữ cảnh & Chính sách nạp (`VERIFIED`: `runtime/context.py`)
- **5 chính sách nạp (`LoadingPolicy`):**
  - `EAGER`, `FILTERED`, `SUMMARY`: `resolve_context()` đọc toàn bộ byte nội dung từ `ArtifactStore` và cộng vào tổng kích thước ngân sách; riêng `FILTERED` và `SUMMARY` yêu cầu có mặt trong `policy.approved_views` (chặn nếu chưa có view đáng tin cậy) (`context.py:72-85`).
  - `METADATA_ONLY`, `ON_DEMAND`: chỉ truyền `reference` + `metadata`, **không đọc blob nội dung** vào prompt (`context.py:86-87`).
- **Tối ưu token theo từng Ref (`RefDef.effective_loading()`):**
  - Đã định nghĩa trong `definitions/models.py:135-141` và `contract_spec.py:98-105`: `role == "authority"` tự về `METADATA_ONLY` (0 byte nội dung vào prompt), `role == "discovery"` tự về `ON_DEMAND`.
  - **Khoảng trống hiện tại (`VERIFIED` — `RT-002`):** `runtime/context.py:71` vẫn đọc `loading = row["loading"]` từ legacy `load_catalog()` thay vì gọi `ref.effective_loading(row.loading)`, do đó tối ưu cấp từng ref chưa có hiệu lực khi chạy runtime!
- **Ngân sách ngữ cảnh bảo thủ (`context.py:89-101`):** Tính `size = tổng bytes(skills) + tổng bytes(loaded contents) + len(json.dumps(envelope))` và so sánh với `request.budget.max_input_tokens`. Nếu vượt quá, **block ngay** với `ReasonCode.CONTEXT_BUDGET_EXCEEDED` — **tuyệt đối không cắt xén âm thầm (never silently truncate)**.

### 10.3 Hệ thống định danh chéo `PREFIX-NNN` & Cross-Reference Validation (`VERIFIED`: `schemas/markdown_profile.py`, `schemas/cross_refs.py`)
- **25 tiền tố ID chuẩn:** `SRC`, `GOAL`, `SC`, `STK`, `SCP`, `EXC`, `CON`, `BL`, `SCR`, `FLOW`, `DEC`, `Q`, `FND`, `FR`, `NFR`, `PER`, `US`, `INT`, `A11Y`, `CMP`, `ADR`, `ENT`, `UNIT`, `CTR`, `RISK` (`PREFIX-\d{3,}`), cộng thêm chuẩn Acceptance Criteria `US-\d{3,}.AC-\d{2,}`.
- **7 kiểm định liên kết chéo trong `validate_cross_references()` (`schemas/cross_refs.py`):**
  1. `XREF-UNKNOWN-ID`: Mọi ID được tham chiếu trong Markdown phải được định nghĩa trong pinned inputs hoặc chính tài liệu đó.
  2. `XREF-DAG-CYCLE`: Phát hiện chu trình đồ thị (DFS 3 màu) trên các dòng `UNIT-NNN -> UNIT-MMM` / `depends on` trong `ART-2.6.A-02`.
  3. `XREF-UNMAPPED-STORY`: Mọi `US-*` phải được ánh xạ trong `ART-2.6.A-03`.
  4. `XREF-ORPHAN-REQ` / `XREF-UNKNOWN-REQ` / `XREF-UNKNOWN-GOAL` / `XREF-UNKNOWN-SOURCE`: Kiểm tra `TraceabilityMatrix` (`ART-2.2.P-02`).
  5. `XREF-UNCOVERED-REQ` / `XREF-MISSING-STORY-LINK` / `XREF-UNKNOWN-STORY` / `XREF-UNKNOWN-AC`: Kiểm tra `StoryTraceability` (`ART-2.3.P-03`).
  6. `XREF-UNREVIEWED-EVIDENCE`: Mọi finding trong `ReviewReport` / `FindingSet` phải trích dẫn bằng chứng thuộc tập `reviewed`.
  7. `XREF-UNRESOLVED-FINDING`: Mọi `finding_id` từ review/contribution phải xuất hiện trong `FeedbackDisposition`.
- *(Lưu ý: `validate_cross_references()` đã được cài đặt và unit-test đầy đủ trong `tests/test_cross_refs.py`, nhưng **chưa được gọi từ `runtime/execute.py`** — `RT-006`, `VERIFIED`.)*

---

## 11. Hạ tầng và Môi trường thực thi (Infrastructure and Runtime)

### 11.1 Kiến trúc Container & Biên tiến trình (`VERIFIED`: `compose.yaml`)

| Service Compose | Image / Build | Command | Ports (Host:Container) | Biến môi trường & Volumes chính | Healthcheck / Phụ thuộc |
|---|---|---|---|---|---|
| `adlc-db` | `postgres:16` | mặc định | `127.0.0.1:5433:5432` | `POSTGRES_USER/PASSWORD/DB=adlc`; vol `adlc-domain` | `pg_isready` (5s×12) |
| `postgres` | `postgres:16` | mặc định | nội bộ | `POSTGRES_USER/PASSWORD/DB=temporal`; vol `adlc-postgres` | `pg_isready` (5s×12) |
| `temporal` | `temporalio/auto-setup:1.27.2` | mặc định | `7233:7233` | `DB=postgres12`, `POSTGRES_SEEDS=postgres` | depends `postgres: healthy` |
| `temporal-ui` | `temporalio/ui:2.38.0` | mặc định | `8233:8080` | `TEMPORAL_ADDRESS=temporal:7233` | depends `temporal` |
| `migrate` | `./agent_runtime` | `alembic upgrade head` | — | `ADLC_DATABASE_URL=...@adlc-db:5432/adlc` | depends `adlc-db: healthy` (one-shot) |
| `agent-api` | `./agent_runtime` | `uvicorn adlc.api:app --host 0.0.0.0 --port 8001` | `8001:8001` | `ADLC_DATABASE_URL`, `ADLC_ARTIFACT_ROOT=/data/artifacts`; vol `adlc-artifacts` | HTTP `/health`; depends `migrate: completed_successfully` |
| `agent-worker` | `./agent_runtime` | `python -m adlc.worker` | — | `ADLC_TEMPORAL_ADDRESS=temporal:7233`, `ADLC_DATABASE_URL`, `ADLC_ARTIFACT_ROOT=/data/artifacts`; vol `adlc-artifacts` | `restart: on-failure`; depends `temporal: started`, `migrate: completed_successfully` |
| `web` | `./frontend` (`node:22-alpine`) | `npm run dev` | `3000:5173` | — | Không có healthcheck |

*(Lưu ý: `backend/` không có mặt trong `compose.yaml` và không có `Dockerfile` riêng.)*

### 11.2 Thiết lập môi trường phát triển & Lệnh Build/Test/Run (`VERIFIED`)
- **Chạy toàn bộ stack Agent Runtime:**
  ```sh
  docker compose up --build
  bash agent_runtime/scripts/smoke.sh   # Kiểm tra HTTP 8001/health, 3000/, 3000/src/main.jsx, readiness poller, DB SELECT 1
  ```
- **Chạy kiểm định & CLI trong `agent_runtime/` (Python 3.12):**
  ```sh
  python -m pytest -q                   # 70 unit tests (7 integration tests tự skip nếu thiếu env)
  ADLC_TEST_DATABASE=1 ADLC_TEST_TEMPORAL=1 python -m pytest -q  # Chạy đủ 77 test cases
  python -m ruff check .
  python -m ruff format --check .
  adlc definitions validate
  adlc definitions show 2.2.P
  adlc definitions blockers 2.2.P
  adlc definitions render-docs --check
  ```
- **Thiết lập `backend/` cục bộ:**
  - Linux: `bash backend/scripts/setup.sh --skip-migrations` (vì `backend/migrations/env.py` chưa có).
  - Windows: `backend/scripts/setup.ps1` hiện gọi thẳng `alembic upgrade head` không có cờ `-SkipMigrations` nên sẽ dừng tại bước migration (`VERIFIED`: `backend/scripts/setup.ps1:63`).
  - Khởi động API: `uvicorn app.main:app --reload` (cổng `8000`, Swagger tại `/docs`).
- **Ràng buộc hạ tầng doanh nghiệp (`DOCUMENTED`: `project_requirement.md:§10`):** Mạng nội bộ hạn chế GitHub và outbound internet; ưu tiên `pip`/PyPI nội bộ (tránh phụ thuộc `uv` hay toolchain tải ngoài không được duyệt); máy phát triển chủ yếu là Windows chạy Docker.

---

## 12. Quy ước kỹ thuật (Engineering Conventions)

| Khía cạnh | Quy ước thực tế trong mã nguồn (`VERIFIED`) | Đối chiếu tài liệu |
|---|---|---|
| Phiên bản Python & Format | Python `3.12` (`>=3.12,<3.13`), UTF-8, LF (CRLF cho `.ps1/.bat/.cmd`), 4 spaces Python, 2 spaces YAML/JSON/MD, độ dài dòng tối đa **120 ký tự**, cuối tệp có newline | Khớp `backend/.editorconfig`, `backend/pyproject.toml`, `agent_runtime/pyproject.toml` |
| Linting & Type Checking | `ruff` (`E, F, I, UP, B`, bỏ qua `B008` cho FastAPI `Depends` ở `backend/`); `mypy` + `pydantic.mypy` cấu hình ở `backend/` (`agent_runtime/` chưa cấu hình mypy) | Khớp `pyproject.toml` |
| Đặt tên (Naming) | `snake_case` cho module/hàm/biến; `PascalCase` cho class/Pydantic/ORM; ID thực thể theo chuẩn cố định: `aidlc-<role>-agent`, `<stage>.<AGENT_CODE>`, `ART-<task>-NN`, `X-<CONTROL>`, `<schema_id>@<semver>` | Khớp `AGENTS.md`, `definitions/integrity.py` |
| Tổ chức Module `backend/` | Chia theo domain (`user`, `project`, `connection`, `notification`) với `router.py`, `schemas.py`, `service.py`; toàn bộ ORM nằm chung tại `app/db/models.py`; không truy vấn DB trong router | **Xung đột nhỏ:** `backend/README.md` & `docs/CONTRIBUTING.md` đặt truy vấn DB trong `service.py` (đúng với code), trong khi `AGENTS.md` nhắc `repository.py` (thực tế 4 tệp `repository.py` & `models.py` đều 0 byte) |
| Logging & Observability | `backend/app/core/logging.py` cấu hình `StreamHandler(sys.stdout)` theo định dạng `%(asctime)s \| %(levelname)-8s \| %(name)s \| %(message)s`. `agent_runtime/` **chưa có cấu hình structured logging hay OpenTelemetry/metrics** (`VERIFIED`) | Khoảng trống observability ở `agent_runtime/` |
| Bảo mật | Mật khẩu hash bằng `bcrypt` (giới hạn 72 bytes ở `UserCreate`); JWT `HS256` kèm `iat`/`exp`; chặn quyền ở cấp sở hữu resource (`get_owned_project`, `notification.user_id`); `agent_runtime` cấm lộ secrets vào Temporal history, pin SHA-256 cho artifact/skill/contract, chặn external JSON `$ref`, chặn duplicate YAML/JSON keys | Khớp `security.py`, `definitions/loader.py`, `schemas/registry.py`, `project_requirement.md` |
| Git & PR Workflow | Nhánh `feature/<US-ID>`, `fix/<desc>`, `docs/<desc>`, `chore/<desc>`; Conventional Commits (`feat/fix/docs/refactor/test/chore/perf`); chạy `ruff` + `pytest` + kèm migration khi đổi DB | `DOCUMENTED`: `docs/CONTRIBUTING.md`, `AGENTS.md` |

---

## 13. Xử lý lỗi và Khôi phục (Error Handling and Recovery)

### 13.1 Phân loại lỗi (`VERIFIED`)
1. **Tầng Agent Runtime (`contracts.py:ReasonCode`, `runtime/context.py:ContextBlocked`, `runtime/execute.py:execute_or_block`):**
   - Mọi lỗi điều kiện tiên quyết dự kiến ném `ContextBlocked(message, code: ReasonCode)` và được `execute_or_block()` chuyển thành `ExecutionResult(status=BLOCKED, simulation=True, error=..., reason_code=...)` để Activity trả về sạch cho Temporal mà không trigger infra retry vô ích.
   - **7 mã `ReasonCode`:** `input_unavailable`, `context_budget_exceeded`, `not_authorized`, `capability_unavailable`, `retry_budget_exhausted`, `execution_failed`, `blocked_unspecified`.
   - *Hiện trạng:* mới có 3 điểm trong `context.py`/`execute.py` gắn mã chi tiết (`INPUT_UNAVAILABLE`, `CONTEXT_BUDGET_EXCEEDED`, `CAPABILITY_UNAVAILABLE`, `NOT_AUTHORIZED`); các nhánh còn lại mặc định rơi về `BLOCKED_UNSPECIFIED` (`RT-005`).
2. **Tầng Định nghĩa (`DefinitionError`, `DefinitionIntegrityError`):**
   - Loader ném `DefinitionError(path, rule_id, message)` với 4 mã `LOAD-YAML-001`, `LOAD-JSON-001`, `LOAD-SCHEMA-001`, `LOAD-FILE-001/002`.
   - Integrity gom **toàn bộ** vi phạm `INT-*` rồi mới ném một lần `DefinitionIntegrityError(violations)` để kỹ sư sửa hết trong một lượt (`definitions/integrity.py:36-464`).
3. **Tầng Lưu trữ (`ArtifactConflict`, `StateConflict`):**
   - Xung đột dữ liệu trên cùng khóa idempotency/revision hoặc hỏng digest SHA-256 ném `ArtifactConflict`; xung đột trạng thái cycle hoặc quyết định review ném `StateConflict`.
4. **Tầng Backend HTTP (`backend/app/core/exceptions.py`):**
   - Hệ phân cấp `AppException` (`400`) → `NotFoundError` (`404`), `ConflictError` (`409`), `UnauthorizedError` (`401`); mọi ngoại lệ không bắt khác được log stacktrace và trả `500 internal_error` không lộ chi tiết nội bộ.

### 13.2 Chiến lược Retry, Idempotency và Khôi phục (`VERIFIED`)
- **Tách bạch Infra Retry vs Business Attempt:**
  - **Infra retry:** Temporal `RetryPolicy(maximum_attempts=3)` với `start_to_close_timeout=5m` (`workflows/cycle.py:51-56`). Giữ nguyên `task_instance_id:step:attempt` và `idempotency_key`; `ArtifactStore` và `StateStore` dùng `ON CONFLICT DO NOTHING` + kiểm tra toàn vẹn cột để đảm bảo chạy lại không sinh bản ghi trùng.
  - **Business attempt:** Tăng `revision` (Inception review loop) hoặc `attempt` (Construction triage), giới hạn bởi `global.yaml:retries.business_attempts = 3`. Vượt quá sẽ dừng và trả `retry_budget_exhausted` (`workflows/cycle.py:97-101`).
- **Khôi phục khi Worker chết hoặc khởi động lại:** Đã kiểm chứng thực tế trên Temporal (`test_cycle_workflow_integration.py`): khi tắt Worker lúc Workflow đang ở `awaiting_review`, khởi động Worker mới khôi phục nguyên trạng `manifest` và tiếp nhận `@update review` bình thường.
- **Khóa đồng thời trong DB:** `StateStore.change_status()` dùng `SELECT ... FOR UPDATE` (`with_for_update()`) trên dòng `CycleRecord` để đảm bảo chuyển trạng thái tuyến tính và idempotent qua bảng `cycle_transitions` (`artifacts/state.py:36-62`).

---

## 14. Chiến lược kiểm thử (Testing Strategy)

### 14.1 Kiến trúc bộ kiểm thử hiện hành (`VERIFIED`)
- **`agent_runtime/tests/`:** Gồm **21 tệp pytest**, **75 hàm `def test_*`**, thu thập **77 test cases** (**70 unit/contract** chạy offline không cần dịch vụ ngoài + **7 integration** cần PostgreSQL và/hoặc Temporal cục bộ).
- **Cơ chế phân tách Unit vs Integration:**
  - Không dùng `conftest.py` hay `pytest-asyncio`; mọi test bất đồng bộ chạy qua `asyncio.run(...)` thủ công.
  - Unit tests dùng `MemoryStore` in-memory, `FixtureHarness`, `sample_content()` (sinh byte hợp lệ tối thiểu cho mọi artifact), và bản sao thư mục tạm (`tmp_path`) để chạy mutation testing kiểm tra loader/integrity.
  - Integration tests gắn `@pytest.mark.integration` và chỉ chạy khi bật `ADLC_TEST_DATABASE=1` (PostgreSQL đã migrate) và/hoặc `ADLC_TEST_TEMPORAL=1` (Temporal cục bộ cổng 7233). Mỗi integration test dùng `uuid4()` làm `cycle_id`/queue và dọn dữ liệu trong khối `finally`.
- **`backend/tests/`:** **Trống hoàn toàn (0 test)** mặc dù `backend/pyproject.toml` đã cấu hình `pytest-asyncio` (`asyncio_mode = "auto"`) (`VERIFIED`).

### 14.2 Danh mục toàn bộ 21 tệp test trong `agent_runtime/tests/` (`VERIFIED`)

| Tệp kiểm thử | Loại | Cases | Phạm vi kiểm chứng chính |
|---|---|---|---|
| `test_definitions_loader.py` | Unit | 5 | SHA-256 revision xác định, số lượng thực thể (8/36/101/2), chặn `LOAD-YAML-001`, `LOAD-SCHEMA-001`, `LOAD-FILE-001/002` |
| `test_definition_integrity.py` | Unit | 10 | Mutation testing cho `INT-ID-001`, `INT-AGT-001/002`, `INT-TASK-001/004`, `INT-ART-001/002` (`codekb/` & external `$ref`), `INT-PH-001/002/004` |
| `test_registry.py` | Unit | 6 | Typed `Registry` API, legacy shims, deduplicated `real_execution_blockers`, `select_stage_steps` & `reuse_on_skip` |
| `test_legacy_catalog_compat.py` | Unit | 2 | Tương thích ngược cấu trúc & số lượng của `load_catalog()` (8/36/84/14) và `get_execution_plan()` (17 stages) |
| `test_contracts.py` | Unit | 4 | Ràng buộc Pydantic: `ExecutionRequest`, `ExecutionResult`, `ClarificationRequest`, `ReviewReport`, `GateCheck`, `HumanDecision`, `PhaseHandoff`, `QualityGateRecord` |
| `test_contract_catalog.py` | Unit | 5 | `ContractBundle` snapshot isolation, `execution_plan_revision`, `X-QUESTIONS`, `authorize_capability`, mở rộng thêm agent/task/artifact động |
| `test_artifact_json_schemas.py` | Unit | 3 | Khớp 1-1 giữa 19 JSON Schema Draft 2020-12 với Pydantic `model_json_schema()`, `sample_content()` hợp lệ, authority `X-QUESTIONS` |
| `test_markdown_profiles.py` | Unit | 6 | Kiểm định 23 Markdown + 2 Bundle (`sample_content`), front-matter, thứ tự H2, trùng ID, `must_reference` trên từng dòng, trùng `member.path` |
| `test_cross_refs.py` | Unit | 5 | `validate_cross_references()`: `XREF-ORPHAN-REQ`, `XREF-DAG-CYCLE`, `XREF-UNMAPPED-STORY`, `XREF-UNRESOLVED-FINDING`, `XREF-UNREVIEWED-EVIDENCE` |
| `test_docs_sync.py` | Unit | 2 | `docs/contracts/reference/*.md` khớp YAML (`render_reference_docs(check=True)`) và ID trong `docs/{agent,task,artifact}_definition.md` khớp YAML |
| `test_runtime.py` | Unit (13) + Integ (1) | 14 | `execute_task`/`execute_or_block`: input binding, evidence pinning, budget block, unit/schema/view/skill/contract checks + 1 integration test retry idempotency |
| `test_candidate_validation.py` | Unit | 1 | `CycleActivities.prepare_candidate()` chặn khi blob output bị tham nhũng (`ArtifactConflict`) |
| `test_workflow_plan.py` | Unit | 2 | `prepare_plan()` cho greenfield vs brownfield và chặn khi thiếu condition / chưa xác minh reuse |
| `test_cli.py`, `test_config.py`, `test_health.py`, `test_readiness.py` | Unit | 6 | CLI `adlc`, `Settings`, `/health`, Temporal poller readiness (parametrize × 2) |
| `test_artifact_store_integration.py` | Integration (`DB`) | 1 | `ArtifactStore` & `StateStore` trên PG thật: idempotency đồng thời, batch rollback, lineage, chặn real-on-simulated, chống sửa blob |
| `test_review_packages_integration.py` | Integration (`DB`) | 1 | `ReviewPackages` trên PG thật: chống manifest thiếu/sai contract, chống stale SHA, chính sách khóa `BaselinePolicy` |
| `test_cycle_workflow_integration.py` | Integration (`TEMPORAL`) | 1 | `CycleWorkflow` trên Temporal thật: activity retry, durable wait qua worker restart, revision loop, chống stale approval |
| `test_fixture_activities_integration.py` | Integration (`DB` + `TEMPORAL`) | 3 | `run_fixture_step` trên PG + chu kỳ Temporal đầy đủ cho `greenfield` & `brownfield` tới bước chặn `lock_baseline` |

*(Cảnh báo lỗi tiềm ẩn phát hiện trong mã nguồn — `VERIFIED`: trong `agent_runtime/tests/test_runtime.py:455-460`, bài integration test bị skip `test_fixture_retry_publishes_one_immutable_execution` vẫn truyền byte thô `b"scope"`, `b"backlog"`, `b"extra"` thay vì `sample_content(...)`, sẽ lỗi schema `2.0.0` khi chạy live trên PostgreSQL.)*

---

## 15. Quyết định kiến trúc và Ràng buộc (Architectural Decisions and Constraints)

### 15.1 Quyết định kiến trúc tường minh (Explicit Architectural Decisions)

| Mã | Quyết định | Lý do & Bằng chứng | Trạng thái |
|---|---|---|---|
| ADR-01 | **YAML đóng gói là nguồn chân lý duy nhất (bỏ regex parse Markdown)** | Tránh parser mong manh, hỗ trợ strict schema & 14 luật `INT-*`, tính SHA-256 `revision` chuẩn hoá (`definitions/loader.py`, `docs/contracts/README.md`) | `VERIFIED` |
| ADR-02 | **Temporal cho điều phối chu kỳ; KHÔNG dùng LangGraph ở MVP** | Tránh trùng lặp hai workflow engine; Temporal sở hữu durable wait/replay/retry; bước trong Activity chỉ cần hàm Python + harness (`project_requirement.md:§9.1, §9.6`, `workflows/cycle.py`) | `VERIFIED` |
| ADR-03 | **Giao tiếp thuần Artifact bất biến (`artifact_only`) & Pin toàn bộ phiên bản** | Tránh Context Rot, bảo toàn truy vết nhân quả, ngăn sửa ngầm tài liệu đã duyệt (`global.yaml`, `artifacts/store.py`, `contracts.py`) | `VERIFIED` |
| ADR-04 | **Tách chính sách ra ngoài LLM (Policy Outside the Model)** | LLM không thể tự phê duyệt, khóa baseline, qua quality gate hay mở rộng quyền tool (`global.yaml:reserved_authorities`, `contract_spec.py:authorize_capability`) | `VERIFIED` |
| ADR-05 | **Chiến lược Schema lai (Hybrid: JSON + Markdown Profile + Bundle + Opaque fail-closed)** | JSON Schema 2020-12 cho dữ liệu máy đọc; Markdown profile (`PREFIX-NNN`) giữ khả năng con người đọc/review dễ dàng; `opaque` fail-closed cho Construction chờ M7 (`docs/contracts/05-artifact-schema.md`, `schemas/`) | `VERIFIED` |
| ADR-06 | **Tái sử dụng Harness sẵn có qua Adapter mỏng, không tự xây Agent Loop** | Ưu tiên Claude Code hoặc OpenHands SDK cho M8; xây `Harness` Protocol mỏng với `FixtureHarness` ở M4–M5 (`project_requirement.md:§5`, `runtime/harness.py`) | `VERIFIED` / `DOCUMENTED` |
| ADR-07 | **Mô phỏng MCP có cấu trúc ở MVP (`X-INTAKE@2.0.0`, `X-MCP-OUTBOUND@1.0.0`)** | Giữ ranh giới dữ liệu chuẩn cho Confluence/Jira/GitHub mà không cần kết nối mạng ngoài hay cấp `mcp.*` cho LLM ở MVP (`docs/contracts/02-agent-contract.md`, `schemas/json/adlc.mcp.*.schema.json`) | `VERIFIED` |
| ADR-08 | **Thực thi tuần tự toàn bộ Construction ở MVP; bỏ stage `3.4`** | Chứng minh một đường thực thi sạch trước khi phân tán/song song hóa theo Unit DAG (`project_requirement.md:§2–§3`, `phases.yaml`, `workflows/cycle.py`) | `VERIFIED` |
| ADR-09 | **Tách riêng DB Agent Runtime (`adlc-db`) khỏi Temporal DB và Outer Backend DB** | Cách ly vòng đời migration và quyền sở hữu dữ liệu giữa team Agent Subsystem và team Backend (`compose.yaml`, `agent_runtime/migrations/`, `backend/app/db/`) | `VERIFIED` |

### 15.2 Quyết định ngầm định suy luận từ mã nguồn (Implicit Design Decisions — `INFERRED`)
- **Hash nội dung xác định làm khóa Idempotency:** Mọi `revision` và `idempotency_key` được sinh bằng `sha256` từ danh tính logic (`task_instance_id:step:attempt:artifact_id`, `review_id`, `cycle:baseline:revision`), giúp retry không cần bảng ánh xạ riêng (`INFERRED` từ `runtime/execute.py:137-140`, `workflows/review.py:19-26`).
- **Tách `X-EXECUTION-MANIFEST` làm commit marker nguyên tử:** `execute_task()` xuất bản `X-EXECUTION-MANIFEST` cùng batch với outputs; `ReviewPackages.build()` và `prepare_candidate()` dựa vào sự tồn tại duy nhất của manifest này để xác nhận một bước đã hoàn tất nguyên vẹn (`INFERRED` từ `runtime/execute.py:157-187`, `workflows/review.py:55-97`).
- **Ngân sách ngữ cảnh tính theo byte thô (conservative byte budget) thay vì tokenizer riêng của model:** `runtime/context.py` đếm độ dài byte UTF-8 và so sánh trực tiếp với `max_input_tokens` để giữ tính độc lập hoàn toàn với nhà cung cấp LLM ở giai đoạn trước M8 (`INFERRED` từ `runtime/context.py:98-101`).
- **Gom toàn bộ ORM vào `backend/app/db/models.py`:** Mặc dù tạo sẵn `models.py`/`repository.py` ở từng module, team `backend/` thực tế tập trung toàn bộ ORM để dễ đăng ký `Base.metadata` và tránh circular import (`INFERRED` từ `backend/app/db/models.py`).

### 15.3 Ràng buộc kỹ thuật, Đánh đổi & Rủi ro Mở rộng (`VERIFIED` + `INFERRED`)
- **Ràng buộc:** Python 3.12 cứng; mạng doanh nghiệp chặn GitHub/outbound; không triển khai production hay tự merge PR; toàn bộ `ART-3.*` là `opaque` không thể chạy non-simulation trước M7.
- **Đánh đổi (Trade-offs):**
  - *Bất biến + lưu toàn bộ lịch sử revision:* Tăng dung lượng ổ đĩa (cả blob mồ côi khi batch lỗi) nhưng đổi lại khả năng audit và replay tuyệt đối (`store.py:106`).
  - *Chạy lại toàn bộ `plan["inception"]` khi `changes_requested`:* `CycleWorkflow.run()` lặp lại toàn bộ 11 stage Ideation+Inception khi con người yêu cầu sửa (`cycle.py:86-103`) thay vì chỉ chạy lại các task bị ảnh hưởng như tài liệu `phases.yaml` mô tả (`"Reopen targeted Ideation or Inception tasks"`). Đơn giản hóa code nhưng tốn token & thời gian đáng kể khi chạy LLM thật (`VERIFIED`).
- **Rủi ro ghép nối & mở rộng (Coupling & Scalability):**
  - **Blob store dùng local filesystem (`Path`):** Khi scale ngang nhiều `agent-worker` trên nhiều máy chủ, local volume (`adlc-artifacts`) sẽ không chia sẻ được nếu không thay bằng Object Storage (S3/MinIO) hoặc shared POSIX storage (`INFERRED` từ `store.py:32-58`, `compose.yaml`).
  - **Ghép nối cứng với legacy shims:** `execute.py`, `context.py`, `output_policy.py`, `fixtures.py`, `review.py`, `activities.py` vẫn dùng `load_catalog()` / `get_execution_plan()` + regex `` `(?:ART|X)-[^`]+` `` thay vì dùng trực tiếp `Registry` có kiểu (`VERIFIED`).
  - **Lịch sử sự kiện Temporal (Event History Growth):** Chạy tuần tự 36 task × nhiều bước + nhiều Unit + nhiều vòng retry trong 1 Workflow Execution duy nhất có thể tiệm cận giới hạn kích thước lịch sử Temporal khi có nhiều Unit (`INFERRED` từ `workflows/cycle.py`, đã cảnh báo trong `project_requirement.md:§9.2, §9.7`).

---

## 16. Các mẫu kiến trúc có thể tái sử dụng (Reusable Patterns)

Đây là các thành phần **độc lập nghiệp vụ**, đã được kiểm chứng tốt trong kho lưu trữ và **nên tái sử dụng làm xương sống cho dự án AI-DLC mới**:

1. **Contract-First Packaged YAML Definitions + Strict Loader + Integrity Suite (`definitions/`):**
   - Khai báo toàn bộ đồ thị Agent/Task/Artifact/Phase/Capability/Check/Skill bằng YAML đóng gói qua `importlib.resources`.
   - Loader chống khóa trùng (`_UniqueKeySafeLoader`), chống trường lạ (`extra="forbid"`, `frozen=True`), kiểm khớp tên tệp ↔ ID, tính SHA-256 `revision` cho toàn bộ bộ định nghĩa, và chạy bộ kiểm định toàn vẹn thu thập mọi lỗi trong 1 lần (`INT-*`).
   - Tự động sinh bảng tài liệu tham chiếu (`render-docs --check`) + test đồng bộ tài liệu (`test_docs_sync.py`) để chống trôi tài liệu.
2. **Derived Ownership & Least-Privilege Capability Ceiling:**
   - Không khai báo `permitted_tasks` ở hai nơi (suy dẫn từ `task.agent`).
   - Ràng buộc 3 tầng: `skill.requires_capabilities ⊆ task.capabilities ⊆ agent.capabilities`, tách `reserved_authorities` ra khỏi mọi agent, kiểm tra quyền bên ngoài model (`authorize_capability`).
3. **Artifact-Only Immutable Collaboration & Content-Addressed Store (`artifacts/`):**
   - Mọi trao đổi đi qua `ScopedArtifactReference` pin đầy đủ `(project_id, cycle_id, artifact_id, revision, sha256, schema_id, schema_version)`.
   - Tách metadata/lineage (PostgreSQL + `ON CONFLICT DO NOTHING` + đối chiếu cột) khỏi nội dung (content-addressed blob + xác minh digest khi đọc), kèm cô lập tuyệt đối `simulation` vs `real`.
   - Xuất bản `X-EXECUTION-MANIFEST` cùng batch với outputs để đánh dấu hoàn tất nguyên tử và hỗ trợ kiểm chứng downstream.
4. **Hybrid Schema Validation + Structured Cross-Reference Verification (`schemas/`):**
   - JSON Schema Draft 2020-12 (cấm external `$ref`, cấm trùng khóa/NaN) + Pydantic model cho dữ liệu có cấu trúc.
   - Markdown Profile (YAML front-matter + thứ tự H2 + định danh `PREFIX-NNN` + `must_reference`) cho tài liệu người đọc.
   - Kiểm định đồ thị tham chiếu chéo độc lập (`validate_cross_references`: orphan check, coverage check, DAG cycle detection, finding disposition).
5. **Per-Reference Context Loading Optimization (`RefDef.effective_loading`):**
   - Phân loại từng tham chiếu input theo `role` (`content`, `authority`, `discovery`, `evidence`) và `presence` (`required`, `if_available`), tách siêu dữ liệu xác thực (`METADATA_ONLY`) và khám phá repo (`ON_DEMAND`) khỏi nội dung bơm vào prompt.
   - Fail-closed theo ngân sách ngữ cảnh (`CONTEXT_BUDGET_EXCEEDED`) thay vì cắt xén ngầm.
6. **Temporal Durable Orchestration + Revision-Bound Human Checkpoints (`workflows/`):**
   - Workflow thuần túy không I/O; Activity sở hữu mọi side-effect với idempotency key xác định; tách biệt rõ ràng Infra Retry vs Business Attempt.
   - Dùng Temporal `@workflow.update` ràng buộc chính xác `manifest` revision/SHA-256 để chống stale approval và từ chối đồng bộ ngay tại biên API.
   - Bật/tắt thay đổi tương thích ngược workflow đang chạy bằng `workflow.patched(...)`.
7. **Harness Protocol + Deterministic Fixture-First Verification (`runtime/harness.py`, `schemas/samples.py`):**
   - Kiểm chứng toàn bộ đường ống điều phối, lưu trữ, review và retry bằng `FixtureHarness` + `sample_content()` trước khi gắn LLM tốn chi phí và bất định.
8. **Chuẩn hóa Kỹ thuật (`pyproject.toml`, `.editorconfig`, `AppException`):**
   - Ruff 120 ký tự, Python 3.12, Conventional Commits, phân lớp lỗi miền có mã chuẩn hoá (`ReasonCode` / `AppException`), và mutation testing trên bộ định nghĩa.

---

## 17. Logic đặc thù dự án (Project-Specific Logic)

Các yếu tố dưới đây gắn với nghiệp vụ cụ thể của **ATC AI-DLC** và **cần thiết kế lại hoặc cấu hình mới** tùy mục tiêu dự án mới (không sao chép mù quáng):

1. **Tập 8 Persona, 36 Task & 17 Stage cụ thể (`definitions/data/{agents,tasks,phases.yaml}`):**
   - Bộ phân rã đặc thù theo AWS AI-DLC / Kiro (`1.1`–`1.4` Ideation, `2.1`–`2.7` Inception, `3.1`–`3.3`, `3.5a`, `3.5b`, `3.6` Construction, bỏ trống `3.4`).
   - Vai trò cố định gồm Product, Product Lead, Design, Architect, Architecture Reviewer, Developer, Quality, AppSec — nếu dự án mới hướng tới domain khác (ví dụ Data Pipeline, Mobile, ML Ops) cần tùy biến tập persona/stage.
2. **Danh mục 84 Artifact `ART-*` và 32 Markdown Profile cụ thể (`definitions/data/artifacts/*`, `schemas/markdown/*`):**
   - Cấu trúc `codekb/` cứng 9 tệp (`ART-2.1.A-01`), các kiểm tra hardcode theo `artifact_id` cụ thể trong `integrity.py:303`, `bundle_validator.py:24,38`, `cross_refs.py:85-98`, và `activities.py:166,224` (`ART-3.3.A-02`, `3.5a.DEV`, `3.5b.S`, `3.5b.Q`).
3. **2 Skill mẫu và Quy trình Demo Quản lý Nhân viên (`skills/*`, `docs/demo_employee_management_requirements.md`):**
   - Kịch bản demo nội bộ 5 yêu cầu FR-01..FR-05 (quản lý danh sách nhân viên không đăng nhập/phân quyền) và fixture hardcode cho `1.1.P`, `1.2.P`, `1.4.P` trong `workflows/fixtures.py`.
4. **Chính sách 6 Check Baseline mặc định (`workflows/baseline.py:DEFAULT_BASELINE_POLICY`):**
   - `adlc.baseline.v1` với 6 tên check đặc thù BDD (`artifact_integrity`, `requirements_traceability`, `acceptance_scenarios`, `interface_contracts`, `policy_constraints`, `runner_discovery`).
5. **Outer Backend CRUD cho Portal nội bộ (`backend/app/modules/{user,project,connection,notification}`):**
   - Mô hình sở hữu đơn giản 1-user-1-owner (`Project.owner_id`, không có Organization/Team/RBAC), `Connection.config` dạng JSON tự do (chưa tích hợp secret vault), và `Notification` chỉ đọc/tạo cho chính mình.
6. **Quy ước giả lập MCP 3 đích (`contracts.py:McpOutboundOperation`):**
   - Cố định 3 đích doanh nghiệp nội bộ: `confluence.publish_doc`, `jira.sync_backlog`, `github.create_pr`.

---

## 18. Điểm cần cải thiện (Potential Improvements)

Mọi mục dưới đây đều dựa trên bằng chứng trực tiếp trong mã nguồn (`VERIFIED`) để tránh lặp lại khi xây dựng dự án mới:

1. **Ranh giới tách rời & thiếu cầu nối giữa `backend/`, `agent_runtime/api.py` và `frontend/`:**
   - Hiện có 2 ứng dụng FastAPI tách biệt (`backend/app/main.py` cổng 8000 không nằm trong `compose.yaml`; `agent_runtime/src/adlc/api.py` cổng 8001 chỉ có `/health`), thư mục `backend/app/temporal/` và `backend/app/core/contracts/` trống rỗng, và chưa có API nào để khởi động `CycleWorkflow` hay gửi quyết định duyệt Inception.
2. **Nợ nối dây Runtime (`RT-001`..`RT-010` trong `docs/contracts/09-runtime-integration-guide.md`):**
   - `execute.py`, `context.py`, `output_policy.py`, `review.py`, `activities.py`, `fixtures.py` vẫn dùng legacy `load_catalog()` / `get_execution_plan()` + parse regex chuỗi Markdown thay vì dùng `get_registry()` (`RT-001`).
   - `context.py` chưa dùng `ref.effective_loading()` (`RT-002`) nên các manifest `role: authority` vẫn có nguy cơ bị nạp nguyên nội dung vào prompt.
   - `validate_cross_references()` (`RT-006`), `real_execution_blockers()` (`RT-004`), `authorize_capability()` (`RT-003`), `global.yaml:transitions` (`RT-010`), `X-QUESTIONS` consolidation (`RT-007`), `feedback_routes` (`RT-008`), và `X-MCP-OUTBOUND` (`RT-009`) đều đã thiết kế/viết helper nhưng **chưa được nối vào vòng thực thi chính**.
   - Nhiều nhánh `ContextBlocked` trong `context.py` và `execute.py` rơi về `blocked_unspecified` (`RT-005`).
3. **Lỗi khả năng di chuyển trên Windows trong `ArtifactStore._sync_directory` (`store.py:53-58`):**
   - Gọi `os.open(path, os.O_RDONLY)` + `os.fsync(directory)` lên thư mục sẽ ném `PermissionError` khi chạy trực tiếp trên Windows (chỉ chạy được trên Linux/Docker), mặc dù dự án phát triển trên máy Windows. Cần trừu tượng hóa `BlobStore` (hỗ trợ S3/MinIO cho đa worker và fallback an toàn trên Windows).
4. **35 Artifact Construction (`ART-3.*`) chưa có schema & hardcode trong Workflow/Validators:**
   - Toàn bộ 35 artifact `ART-3.*` là `opaque` (`content_validation: unavailable`), khiến không thể chạy thực thi thật cho Phase 3.
   - `activities.py:224` hardcode bắt buộc `3.5b.S` khi lắp ráp `X-CANDIDATE` dù `phases.yaml` khai báo `3.5b.S` có điều kiện `authorization_tests_required`.
   - `activities.py:29-36` và `fixtures.py:194-201` hardcode toàn bộ `conditions` (`ui_applicable=True`, `interfaces_applicable=True`, ...) thay vì đọc từ `X-STATE` / intake.
   - `CycleWorkflow.run()` chạy lại **toàn bộ** `plan["inception"]` khi có `changes_requested`, thay vì chạy lại có chọn lọc các task bị ảnh hưởng.
   - `StateStore.change_status()` được cài đặt đầy đủ nhưng không bao giờ được `CycleActivities` gọi — bảng `cycles.status` luôn kẹt ở `"created"`.
5. **Bất nhất nhỏ trong Schema & Hợp đồng dữ liệu:**
   - `adlc.clarification-queue@2.0.0.schema.json` đặt `"schema_version": {"const": "1.0.0"}` dù tên schema là `@2.0.0` (do tái dùng chung Pydantic model `ClarificationQueue` với `X-QUESTIONS@1.0.0`).
   - 6 JSON Schema `1.0.0` cũ có `additionalProperties: false`, trong khi 13 JSON Schema `2.0.0` / `control` mới bỏ qua `additionalProperties` (ngầm cho phép trường thừa nếu chỉ validate ở tầng JSON Schema).
   - `backend/app/core/security.py` trả lỗi `401` theo định dạng `{"detail": ...}` của FastAPI, lệch với định dạng chuẩn `{"error": {"code", "message", "details"}}` của `backend/app/core/exceptions.py`.
6. **Khoảng trống hạ tầng `backend/` & Lỗi kiểm thử:**
   - `backend/` thiếu `migrations/env.py`, thiếu toàn bộ migration scripts, thiếu 100% unit/integration tests, chứa 8 tệp 0-byte (`models.py`, `repository.py`), và `setup.ps1` bị lỗi ngay vì không có cờ `-SkipMigrations` như `setup.sh`.
   - `agent_runtime/tests/test_runtime.py:455-460` có bug ngầm truyền byte thô `b"scope"` / `b"backlog"` / `b"extra"` trong bài integration test đang bị skip.
   - `agent_runtime/` chưa có structured logging, correlation ID (request/workflow/task_instance_id), hay metrics/tracing.
7. **Độ trôi tài liệu so với mã nguồn (Doc Drift):**
   - `05-artifact-schema.md` và `branch_summary_agent-flow-hai.md` ghi `"33 artifact Construction"` (thực tế `construction.yaml` có **35**), `branch_summary` ghi `"16 file test"` (thực tế **21**), `AGENTS.md` ghi `"No frontend"` và `"persistence in repository.py"`, `agent_runtime/README.md` vẫn ghi `"Workflow execution and persistence are not implemented yet"`, `README.md` gốc bỏ qua toàn bộ `agent_runtime/` và `compose.yaml`.

---

## 19. Thông tin còn thiếu và Giả định chưa kiểm chứng (Missing Information and Unverified Assumptions)

Các thành phần sau **không có đủ bằng chứng triển khai trong kho lưu trữ** (`UNKNOWN` hoặc chỉ mới `DOCUMENTED`) và cần quyết định thiết kế rõ ràng khi khởi tạo dự án mới:

| Hạng mục | Nhãn | Chi tiết khoảng trống |
|---|---|---|
| **Real Harness & LLM Gateway (M8)** | `DOCUMENTED` / `UNKNOWN` | Chưa chốt chính thức giữa Claude Code harness, OpenHands SDK hay giải pháp khác; chưa có giao thức IPC/subprocess, quản lý vòng đời tiến trình con, xử lý cancel/heartbeat, cơ chế prompt assembly, hay cấu hình model cho từng agent |
| **Isolated Sandbox & Tool Execution (M7)** | `DOCUMENTED` / `UNKNOWN` | Chưa có thiết kế vật lý cho cô lập container/worktree, giới hạn `allowed_paths`, thực thi `workspace.exec` / `vcs.commit` / `scan.sast` / `scan.sca`, hay chống ghi đè đồng thời giữa các attempt cũ/mới |
| **Deterministic `baseline-validator` & Same-Commit Quality Gate (M5/M7)** | `DOCUMENTED` | Chưa có implementation sinh `X-BASELINE-VALIDATION` và `X-GATE`, cũng như kiểm định 35 artifact `ART-3.*` |
| **Cơ chế phân rã & chạy nhiều Unit of Work (Unit DAG)** | `DOCUMENTED` / `UNKNOWN` | `CycleWorkflow` hiện chạy 1 tuyến Construction phẳng (`unit_id=None`), chưa có cơ chế parse `ART-2.6.A-01`/`02` để sinh vòng lặp tuần tự hoặc Child Workflows theo từng Unit và quản lý phụ thuộc revision giữa các Unit |
| **Tích hợp Portal Backend ↔ Agent Runtime ↔ Web UI (M6)** | `UNKNOWN` | Chưa định nghĩa hợp đồng REST/WebSocket/SSE giữa `frontend/`, `backend/`, và `agent-api`; chưa rõ vai trò của `RabbitMQ` (được vẽ trong `docs/architect.xml` nhưng loại khỏi MVP ở `project_requirement.md:§9.7`) |
| **Quản trị người dùng, RBAC & Secret Vault** | `UNKNOWN` | `backend/` mới có JWT cho người dùng đơn lẻ (`owner_id`), chưa có phân quyền Reviewer/Admin/Org hay cơ chế giải mã/lưu trữ bí mật OAuth cho `Connection.config` (hiện lưu JSON trơn trong DB) |
| **Cổng quản lý Skill động (Portal Skill Management)** | `DOCUMENTED` | `project_requirement.md:§6` yêu cầu kỹ sư cao cấp tạo/sửa/gán Skill qua Portal không cần sửa code, nhưng hiện Skill chỉ được đọc tĩnh từ thư mục đóng gói `definitions/data/skills/` |
| **Thực thi live bộ 7 Integration Tests** | `UNKNOWN` | Chưa có bằng chứng log chạy live 7 integration tests trên phiên bản schema `2.0.0` mới nhất (thậm chí phát hiện lỗi tiềm ẩn ở `test_runtime.py:455-460`) |

---

## 20. Danh mục tham chiếu mã nguồn (Source Code Reference Index)

| Nhóm kiến trúc | Đường dẫn tệp (tương đối từ `d:\SDSV\AIDLC\AI-DLC\`) | Symbol / Thành phần cốt lõi |
|---|---|---|
| **Hạ tầng & Compose** | `compose.yaml`, `agent_runtime/Dockerfile`, `agent_runtime/scripts/smoke.sh`, `frontend/Dockerfile` | 8 services Docker Compose, healthcheck, migration one-shot |
| **Entry Points Runtime** | `agent_runtime/src/adlc/{api,worker,cli,readiness,database,config}.py` | `app`, `worker.main`, `cli.main`, `render_reference_docs`, `Settings`, `create_session_factory` |
| **YAML Source of Truth** | `agent_runtime/src/adlc/definitions/data/{global,phases,capabilities,checks}.yaml`, `agents/*.yaml` (8), `tasks/*.yaml` (36), `artifacts/*.yaml` (5), `skills/*` (2), `schemas/json/*.schema.json` (19), `schemas/markdown/*.profile.yaml` (32) | 108 tệp định nghĩa chuẩn (8 agents, 36 tasks, 101 artifacts, 6 phases, 17 stages, 12 capabilities, 18 checks) |
| **Loader & Integrity** | `agent_runtime/src/adlc/definitions/{models,loader,integrity}.py` | `DefinitionModel`, `AgentDef`, `TaskDef`, `RefDef.effective_loading`, `ArtifactDef`, `load_definitions`, `_UniqueKeySafeLoader`, `validate_integrity`, `DefinitionIntegrityError` |
| **Registry & Contracts** | `agent_runtime/src/adlc/{registry,contracts,contract_spec,contract_catalog}.py` | `Registry`, `get_registry`, `load_catalog`, `get_execution_plan`, `ExecutionRequest`, `ExecutionResult`, `ArtifactEnvelope`, `ReasonCode`, `ArtifactStatus`, `ContractBundle`, `authorize_capability`, `real_execution_blockers`, `validate_publication_authority`, `validate_registered_content` |
| **Schema Validators** | `agent_runtime/src/adlc/schemas/{registry,markdown_profile,bundle_validator,cross_refs,samples}.py` | `SchemaRegistry`, `SCHEMA_CONTENT_MODELS`, `parse_and_validate_markdown`, `validate_bundle_content`, `validate_cross_references`, `sample_content` |
| **Artifact & State Store** | `agent_runtime/src/adlc/artifacts/{models,store,state}.py`, `agent_runtime/migrations/versions/0001..0008_*.py` | `ArtifactRevision`, `CycleRecord`, `CycleTransition`, `ReviewDecisionRecord`, `ArtifactStore`, `ArtifactConflict`, `StateStore`, `StateConflict` |
| **Execution Runtime** | `agent_runtime/src/adlc/runtime/{context,execute,harness,output_policy}.py` | `resolve_context`, `ContextBlocked`, `execute_task`, `execute_or_block`, `Harness`, `FixtureHarness`, `FixturePolicy`, `HarnessInput`, `HarnessOutput`, `validate_outputs` |
| **Temporal Workflows** | `agent_runtime/src/adlc/workflows/{cycle,activities,fixtures,review,plan,baseline}.py` | `CycleWorkflow`, `CycleActivities`, `prepare_cycle`, `run_fixture_step`, `run_ideation_fixture`, `ReviewPackages`, `task_instance_id`, `review_id`, `prepare_plan`, `BaselinePolicy`, `DEFAULT_BASELINE_POLICY` |
| **Outer Backend** | `backend/app/main.py`, `backend/app/core/{config,security,exceptions,logging}.py`, `backend/app/db/{base,session,models}.py`, `backend/app/modules/{user,project,connection,notification}/{router,schemas,service}.py` | `create_app`, `Settings`, `get_current_user`, `AppException`, `User`, `Project`, `Connection`, `Notification` |
| **Frontend Stub** | `frontend/package.json`, `frontend/index.html`, `frontend/src/main.jsx` | `App` (Vite 6 + React 19 placeholder) |
| **Kiểm thử** | `agent_runtime/tests/test_*.py` (21 tệp) | 75 hàm test / 77 cases (70 unit + 7 integration) |
| **Tài liệu chuẩn** | `project_requirement.md`, `status.md`, `docs/contracts/{README,01..09}.md`, `docs/contracts/reference/*.md`, `docs/{agent,task,artifact}_definition.md`, `docs/CONTRIBUTING.md`, `docs/agent_implementation_plan.md` | Đặc tả hợp đồng, lộ trình M1–M9, `RT-001`..`RT-010`, quy ước đóng góp |
