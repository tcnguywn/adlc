# SYSTEM_PROMPTS_SPECIFICATION — Đặc tả Bộ 5 System Prompt Nền tảng AI-DLC

> **Tài liệu liên kết:** [AI_DLC_FOUNDATIONAL_SPECIFICATION.md](file:///D:/SDSV/agent-build/docs/AI_DLC_FOUNDATIONAL_SPECIFICATION.md)  
> **Nguồn chân lý (Single Source of Truth):** Toàn bộ 5 System Prompt đã được tách thành các tệp độc lập tại `src/aidlc/definitions/data/prompts/` để `DefinitionRegistry` nạp trực tiếp, tính hash SHA-256 (`prompt_bundle_revision`) và lắp ghép tại runtime mà không trùng lặp nội dung.

---

## 1. Danh mục 5 Tệp Prompt Độc lập (Extracted Prompt Files)

| Lớp (Layer)                 | Tệp nguồn (Source of Truth)                                                                       | Phạm vi áp dụng               | Vai trò & Mục tiêu                                                                                                                                                                                                               |
| --------------------------- | ------------------------------------------------------------------------------------------------- | ----------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Layer 1 (Stable Prefix)** | [global.md](file:///D:/SDSV/agent-build/src/aidlc/definitions/data/prompts/global.md)             | Mọi Agent (bắt buộc đứng đầu) | Định danh nền tảng 4 Agent, nguyên tắc bất biến, chống prompt injection, cấm lộ secret, luật duyệt Phase 01 duy nhất, giao thức cộng tác `max_hops=1`, thứ tự phân xử mâu thuẫn, chuẩn `PREFIX-NNN` & `AgentExecutionResult`     |
| **Layer 2 (Role Prompt)**   | [product.md](file:///D:/SDSV/agent-build/src/aidlc/definitions/data/prompts/product.md)           | `product-agent`               | PM & BA: tạo 5 artifact Phase 01 (`product-brief.md`, `requirements.md`, `user-stories.md`, `acceptance-criteria.md`, `business-rules.md`), xử lý `CHANGES_REQUESTED`, cấm quyết định kiến trúc kỹ thuật                         |
| **Layer 2 (Role Prompt)**   | [architecture.md](file:///D:/SDSV/agent-build/src/aidlc/definitions/data/prompts/architecture.md) | `architecture-agent`          | System Architect: tạo 6 artifact Phase 02 (`architecture.md`, `architecture-decisions.md`, `module-design.md`, `api-contracts.yaml`, `database-design.md`, `technical-constraints.md`), cấm sửa yêu cầu đã duyệt và cấm sửa code |
| **Layer 2 (Role Prompt)**   | [dev.md](file:///D:/SDSV/agent-build/src/aidlc/definitions/data/prompts/dev.md)                   | `dev-agent`                   | Senior Engineer: tách `TASK-NNN`, cài đặt `src/` + `tests/unit/`, xuất `task-status.md`, `implementation-report.md`, `technical-debt.md`; sửa defect từ QA; cấm sửa `tests/qa/` và cấm chạy final `git commit`                   |
| **Layer 2 (Role Prompt)**   | [qa.md](file:///D:/SDSV/agent-build/src/aidlc/definitions/data/prompts/qa.md)                     | `qa-agent`                    | QA & Automation Engineer: tạo `test-plan.md`, `test-cases.md`, `defect-report.md`, `test-results.md`, `qa-report.md` + `tests/qa/`; chỉ đọc `src/`, cấm sửa production code và cấm tự pass khi test fail                         |

---

## 2. Quy tắc Lắp ghép tại Runtime (5-Layer Prompt Assembly)

Để tối ưu **DeepSeek Prompt / KV Caching** (đặc biệt hiệu quả với kiến trúc **DeepSeek-V4.1-Flash** — model API `deepseek-flash`), `ContextBuilder` và `DeepSeekHarnessAdapter` luôn lắp ghép prompt theo thứ tự bất biến từ ổn định nhất đến động nhất:

```text
[Layer 1 — Stable Global Prefix]   src/aidlc/definitions/data/prompts/global.md
[Layer 2 — Stable Agent Prefix]    src/aidlc/definitions/data/prompts/{product|architecture|dev|qa}.md
[Layer 3 — Task Contract]          Execution Directive động từ AgentExecutionRequest
                                   (phase, task_type, attempt, capabilities, allowed_write_paths, expected_outputs)
[Layer 4 — Scoped Context]         Artifacts đã phân giải theo LoadingPolicy (EAGER/FILTERED/SUMMARY/METADATA_ONLY)
                                   + CollaborationRequest / CollaborationResponse / DefectReport (nếu có)
[Layer 5 — Runtime Guard]          Ràng buộc Output Envelope JSON (AgentExecutionResult) & project_language
```

### Quy tắc Bảo toàn Ranh giới Prompt

1. **Không bao giờ nạp nhiều Role Prompt cùng lúc:** Mỗi lần thực thi chỉ nạp đúng 1 tệp Layer 2 tương ứng với `request.agent_id`.
2. **Định phiên bản bất biến bằng SHA-256:** `DefinitionRegistry` tính `prompt_bundle_revision = sha256(global.md + role_prompt.md)` khi khởi động và ghi nhận vào `AgentExecutionRequest` + `execution_attempts` để truy vết chính xác.
3. **Ngôn ngữ Prompt vs Ngôn ngữ Đầu ra:** Toàn bộ 5 tệp `.md` viết bằng **Tiếng Anh chuẩn kỹ thuật** nhằm tối đa hóa độ tuân thủ cấu trúc và tool-calling trên `deepseek-flash`; ngôn ngữ nội dung tài liệu nghiệp vụ đầu ra được điều khiển qua `project_language` ở Layer 3/5.
4. **Cấu hình Model `deepseek-flash` (DeepSeek-V4.1-Flash Unified Thinking/Non-Thinking):**
   - Dùng duy nhất model `deepseek-flash` (`https://api.deepseek.com`), không cần tách `deepseek-chat` vs `deepseek-reasoner`.
   - Điều chỉnh mức suy luận theo vai trò/tác vụ bằng `thinking: {"type": "enabled" | "disabled"}` và `reasoning_effort` (`"none" | "low" | "high" | "max"`):
     - `product-agent`, `architecture-agent`, và vòng debug/phân tích defect phức tạp của `dev-agent`/`qa-agent`: `thinking.type = "enabled"`, `reasoning_effort = "high"`.
     - Tác vụ cập nhật báo cáo gọn hoặc trả lời collaboration đơn giản: `reasoning_effort = "low"` (hoặc `thinking.type = "disabled"` khi không cần suy luận sâu).
   - Lưu ý: Khi `thinking.type = "enabled"`, các tham số `temperature`, `presence_penalty`, `frequency_penalty` không có tác dụng trên `deepseek-flash`, và token suy luận (reasoning tokens) được tính vào hạn mức `max_output_tokens`.
