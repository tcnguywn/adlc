# M0 PoC Report — DeepSeek Harness (`dsh`) & Adapter Contract Verification

> **Ngày kiểm chứng:** 2026-12-29  
> **Kho nguồn đã kiểm chứng:** `https://github.com/deepseek-ai/deepseek-harness.git` (`master` @ `a27af8b2726eccfcbdbffc1c79b5100248bb81bc`, MIT, `@deepseek-ai/dsh@0.4.0-rc.1`)  
> **Model mục tiêu:** `deepseek-flash` (**DeepSeek-V4.1-Flash** — gộp thinking/non-thinking) tại `https://api.deepseek.com`

---

## 1. Kết quả Kiểm chứng 8 Hạng mục PoC (Mục 11.3 Đặc tả)

| # | Hạng mục kiểm chứng | Kết quả xác minh thực tế từ mã nguồn `deepseek-harness` (`a27af8b`) | Biện pháp tích hợp trong `DeepSeekHarnessAdapter` |
|---|---|---|---|
| **1** | **Giao thức chạy non-interactive (`dsh --profile headless`)** | **Đạt (Verified in source):** `packages/bundle/headless/src/index.ts` hỗ trợ `dsh --profile headless --json --permission-mode <mode> --approval-policy never --patch <file> -` (đọc task từ `stdin`, xuất NDJSON ra `stdout`, diagnostics ra `stderr`, exit `0`/`1`). | Cài đặt tại [deepseek_adapter.py](file:///D:/SDSV/agent-build/src/aidlc/harness/deepseek_adapter.py) — truyền task Layer 3–5 qua `stdin` (tránh giới hạn độ dài command-line trên Windows). |
| **2** | **Nạp System Prompt 5 lớp qua Cordis `--patch`** | **Đạt (Verified in source):** `packages/bundle/base/cordis.patch.yml` & `@deepseek-ai/dsh-system-prompt` cung cấp `id: system-prompt` với `includeHarnessIdentity: false` và `personaPrefix` (lưu ý `{{variable}}` là strict template). | Cài đặt tại [cordis_patch.py](file:///D:/SDSV/agent-build/src/aidlc/harness/cordis_patch.py) & [prompt_assembler.py](file:///D:/SDSV/agent-build/src/aidlc/harness/prompt_assembler.py) — escape `{{`/`}}`, tính `prompt_bundle_revision` SHA-256 từ 5 tệp prompt độc lập. |
| **3** | **Bật/tắt Tool theo Capability Allowlist** | **Đạt (Verified in source):** Mọi plugin trong `dsh-base` đều có `id` ổn định để tắt bằng `disabled: true` (`tool-bash`, `tool-pwsh`, `tool-jobs`, `tool-fs`, `tool-fs-search`, `tool-web`, `tool-subagent*`, `tool-agent-team`, `tool-goal`, `plan-mode`, `agent-instructions`, `session-log-deepseek`, `session-telemetry-otel`). | [cordis_patch.py](file:///D:/SDSV/agent-build/src/aidlc/harness/cordis_patch.py) tắt toàn bộ tool không nằm trong `request.capabilities` + tắt telemetry/subagent mặc định; kết hợp hậu kiểm snapshot `allowed_write_paths` (báo `WORKSPACE_CONFLICT` nếu vi phạm). |
| **4** | **Hành vi `deepseek-flash` (Thinking / Non-Thinking)** | **Đạt (Verified in source):** `dsh-base` đã cấu hình sẵn `id: agent-default-model` với `provider: deepseek-official`, `model: deepseek-flash`, và tham số `reasoningEffort` (`none` / `low` / `high` / `max`). | [cordis_patch.py](file:///D:/SDSV/agent-build/src/aidlc/harness/cordis_patch.py) ánh xạ `thinking.type == disabled` → `reasoningEffort: "none"`, và truyền `reasoning_effort` từ `LLMProfile`. |
| **5** | **Báo cáo Token & Prompt Cache Hit** | **Đạt (Verified in source):** `packages/bundle/headless/src/json-stream.ts` phát sự kiện `{"type": "status", "phase": "step_end", "usage": {"inputTokens", "outputTokens", "cacheReadTokens", "cacheWriteTokens", "reasoningTokens"}}`. | [ndjson_parser.py](file:///D:/SDSV/agent-build/src/aidlc/harness/ndjson_parser.py) cộng dồn chính xác theo từng step vào `UsageMetrics` (`prompt_tokens`, `cached_prompt_tokens`, `completion_tokens`, `tool_calls`). |
| **6** | **Cô lập `DEEPSEEK_API_KEY` khỏi shell con** | **Đạt (Verified in source):** `packages/subprocess/subprocess-local/src/index.ts` cung cấp *credential-scrubbed environment* (`childEnv`) cho mọi lệnh shell con. | Bổ sung tầng bảo vệ kép tại [process_guard.py](file:///D:/SDSV/agent-build/src/aidlc/harness/process_guard.py): chỉ whitelist biến môi trường tối thiểu khi spawn `dsh` và lọc regex secret (`sanitize_text`) trên `stderr_tail` / `raw_output`. |
| **7** | **Ngắt tiến trình sạch (`SIGTERM` / Windows Job / Tree Kill)** | **Đạt (Verified in source + Windows test):** `apps/cli/src/process-shutdown.ts` có shutdown grace `5s`; trên Windows cần `CREATE_NEW_PROCESS_GROUP` + `CTRL_BREAK_EVENT` + `taskkill /F /T`. | Cài đặt `terminate_process_tree()` đa nền tảng Windows/POSIX tại [process_guard.py](file:///D:/SDSV/agent-build/src/aidlc/harness/process_guard.py). |
| **8** | **Giới hạn `max_tool_calls` trong Agent Loop** | **Đã khắc phục bằng Adapter Guard:** `dsh-agent-loop` chỉ có `maxParallelToolCalls` (không có tham số `maxToolCalls` tổng theo task), nhưng `--json` stream phát từng sự kiện `tool_call` theo thời gian thực. | [deepseek_adapter.py](file:///D:/SDSV/agent-build/src/aidlc/harness/deepseek_adapter.py) đếm `tool_call` trực tiếp trên luồng NDJSON và ngắt cây tiến trình ngay khi vượt `budget.max_tool_calls` (`RETRY_BUDGET_EXHAUSTED`). |

---

## 2. Trạng thái Bản Fork Cục bộ (`vendor/deepseek-harness/`) & Chạy Live Smoke Test

Toàn bộ mã nguồn `deepseek-ai/deepseek-harness@a27af8b` đã được kéo đầy đủ về `vendor/deepseek-harness/`, cài đủ 483 workspace packages bằng `pnpm@11.28.5` và biên dịch thành công trên **Node `v24.22.3`** (`apps/cli/lib/bin.js` chạy trực tiếp `exit code 0` cho `--profile headless --help` và `--patch <aidlc> --dump-config`).

`.\.venv\Scripts\aidlc.exe harness health` đã tự động nhận diện:
- `node_bin`: `C:\Users\PC\AppData\Local\nvm\v24.22.3\node.exe` (`v24.22.3`, không cần đổi Node 22 mặc định của máy)
- `harness_source_present: True`, `harness_built: True`, `harness_deps_installed: True`
- `resolved_command`: trỏ trực tiếp tới `vendor\deepseek-harness\apps\cli\lib\bin.js` (không dùng `npx`)

**Bước duy nhất còn lại để chạy Live Smoke Test:**
Tạo tệp `.env` từ [.env.example](file:///D:/SDSV/agent-build/.env.example) và điền `DEEPSEEK_API_KEY=...` (tệp `.env` đã nằm trong `.gitignore`), sau đó chạy:
```powershell
# 1. Kiểm tra health (sẽ chuyển "healthy": true)
.\.venv\Scripts\aidlc.exe harness health

# 2. Chạy 1 task Product Agent thật qua vendor/deepseek-harness + deepseek-flash
.\.venv\Scripts\aidlc.exe harness poc --mode live
```
