# ADR-003: Ticket + 2 cổng duyệt do Analyst (thay HITL "người hỏi tự duyệt")

- **Trạng thái:** Đã chốt (2026-11-19). Thay [ADR-001](001-hitl-plan-review.md).
- **Nguồn:** [api_contract.md](../../api_contract.md) mục 1 #3, #5, #7, #13 · [architecture_diagram.md](../../architecture_diagram.md) mục 9 I, K
- **Liên quan:** [ADR-004](004-rbac-by-x-user-at-gates.md), [state-machine.md](../state-machine.md), [wireframe.md](../../wireframe-ui-flow/wireframe.md)

## Bối cảnh

ADR-001 (16/11) chọn: người hỏi tự duyệt kế hoạch **bằng lời** trong trang chat, rồi agent chạy và trả lời thẳng.
Ngày 19/11 nhóm đổi hướng đề tài (domain Marketing + Sales, câu UC03 về ROAS) và nhận ra:

- Người hỏi là **Manager**: không đọc SQL, không chịu trách nhiệm con số. Duyệt "bằng lời" không kiểm được SQL thật sẽ chạy.
- **Analyst** là người dùng tool chính (bottleneck), đọc được SQL, chịu trách nhiệm số trước khi tới Manager.
- Đề yêu cầu "con số diễn giải khớp 100%" → cần người duyệt **kết quả** chứ không chỉ kế hoạch.

## Quyết định

1. Đầu vào là **ticket** do Manager gửi (không phải chat). Manager chỉ thấy trạng thái + `PublishedReport`, **không** thấy plan / SQL / bảng thô.
2. **2 cổng duyệt, đều do Analyst:**

| Cổng | Màn | Analyst xem | Hành động |
|---|---|---|---|
| **Gate 1** (trước khi chạy) | A1 | Plan + **SQL** + `est_cost`; biến thể có `diff_from_template` | Approve (biến thể phải tick từng query) · Revise (revision + 1) · Reject (lý do cho Manager) |
| **Gate 2** (trước khi publish) | A2 | `DraftReport`: lời diễn giải, bảng số (khóa), cờ UC03, ngưỡng, check | Approve (có thể sửa lời, **không** sửa số) · Revise (về Gate 1) · Reject |

3. Ticket mơ hồ → **hỏi lại Manager** bằng chip (`POST /clarification`), không hỏi Analyst.
4. Mỗi quyết định gửi kèm `revision`; lệch → `409`.

## Phương án đã loại

- **Giữ ADR-001** (người hỏi tự duyệt): Manager không đủ chuyên môn đọc SQL; không có ai duyệt kết quả.
- **Chỉ 1 cổng (Gate 1)**: không đáp ứng ràng buộc "khớp 100%" khi Number check fail; Manager sẽ thấy số chưa ai kiểm.

## Hệ quả cho frontend

- Bỏ trang chat, stepper 7 bước, `Turn`, `useTurn` reducer. Thay bằng 4 màn **M1 · A1 · A2 · M2** theo vai.
- State nằm ở server; frontend dùng TanStack Query (query + mutation), không reducer lượt hỏi ([state-machine](../state-machine.md)).
- Cần chọn user giả lập 2 vai (Manager / Analyst) để demo cả 2 phía trên 1 máy.
- Hàng đợi Analyst là panel trái của A1/A2, không phải màn riêng.
- Biến thể (tick từng query) là scope MVP3; contract giữ sẵn field để không đổi schema.
