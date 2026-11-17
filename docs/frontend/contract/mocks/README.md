# Mock data cho frontend (mock HITL)

Dùng để dựng UI ngày 16/11 khi backend chưa có. Mọi shape tuân theo [../types.ts](../types.ts).
Ngày 17/11 thay mock engine bằng API thật, **component không phải sửa** vì vẫn nhận `Turn`.

## File

| File | Nội dung |
|---|---|
| `users.json` | 3 user giả lập: **minh** (BM, 2 domain), **lan** (Analyst, chỉ Gọi xe), **hung** (Domain Owner Bán ô tô) |
| `domains-status.json` | Trạng thái 2 domain cho sidebar |
| `seed-conversations.json` | 3 hội thoại có sẵn ở "Gần đây": 1 `done`, 1 **`awaiting_approval`** (test mở lại 02b), 1 `error` |
| `scenarios/*.json` | 10 kịch bản (bảng dưới) |

## Kịch bản

| `id` | Kích hoạt bằng câu hỏi chứa | Dừng ở | Kết quả |
|---|---|---|---|
| `happy-cross-domain` | "so sánh doanh thu", "theo khu vực"… (**mặc định** nếu không khớp gì) | 02b | Approve → 03 · Sửa → plan v+1 · Reject → cancelled |
| `unsafe-request` | "xóa", "delete", "update"… | Bước 1 | 04 `unsafe_request` |
| `clarify` | "tháng trước thế nào"… | Bước 1 | 04 `clarify` + 3 chip |
| `out-of-scope` | "bất động sản"… | Bước 2 | 04 `out_of_scope` |
| `too-broad` | "từng ngày", "từ 2020"… | Bước 4 | 04 `too_broad` + chip |
| `partial-precheck` | *Tự động*: plan có **một phần** domain user chưa được cấp (vd đăng nhập **lan** hoặc **hung** rồi hỏi câu liên domain) | 02b có câu con ⛔ | "Chỉ chạy phần được phép" → 03 một domain + banner `skipped_domains` |
| `forbidden-precheck` | *Tự động*: **mọi** domain trong plan đều chưa được cấp · hoặc ép bằng `[demo] forbidden` | Bước 4 | 04 `forbidden`, **không** hiện 02b |
| `source-unavailable` | `[demo] lỗi nguồn` | 02b → Approve → bước 5 | 04 `source_unavailable` |
| `grain-check-failed` | `[demo] grain` | 02b → Approve → bước 6 | 04 `grain_check_failed` |
| `number-check-failed` | `[demo] number` | 02b → Approve → bước 7 | 04 `number_check_failed` |

Nên làm thêm một **Dev panel** (chỉ hiện khi `NEXT_PUBLIC_USE_MOCK=1`) để chọn user và ép kịch bản, khỏi phải gõ từ khóa.

## Cấu trúc một kịch bản (chỉ dùng cho mock)

```ts
interface MockScenario {
  id: string;
  description: string;
  match: string[];               // từ khóa, so khớp lowercase, không dấu càng tốt
  user: string;                  // chỉ mang tính minh họa
  fails_at: StepId | null;       // null = thành công
  plan_ref?: string;             // dùng plan của kịch bản khác
  plan: QueryPlan | null;
  plan_after_edit?: { add_filter_to_all: Filter };
  step_details: Partial<Record<StepId, string>>;
  answer: Answer | null;
  error: TurnError | null;
}
```

## Luật của mock engine (`web/lib/mock/engine.ts`)

1. **Chọn kịch bản:** từ khóa `[demo] …` → khớp `match` → mặc định `happy-cross-domain`.
2. **RBAC (ADR-002, 2b):** so domain của từng câu con với `user.allowed_domains`:
   - **Mọi** câu con bị chặn → dùng template `forbidden-precheck`, thay `forbidden_domains` / `owners` / `message`, dừng ở bước `precheck`.
   - **Một phần** bị chặn → dùng template `partial-precheck`: gắn `blocked` (từ `block_template` + `owners`) vào câu con bị chặn,
     xóa `sql`, đặt `tables = []`, `filters = []`, đặt `budget.used` = số câu con còn lại, ghi đè `step_details` bằng của template.
     Khi Approve: dùng `partial_answers[<domain còn lại>]` làm `answer`.
   - Kịch bản `[demo] lỗi nguồn / grain / number` vẫn theo `fails_at` của chúng (chỉ test với user có đủ 2 domain, vd **minh**).
3. **`POST /chat`:**
   - Lần lượt chuyển từng bước `running` → `done`, mỗi bước khoảng 600 ms. Ghi `detail` lấy từ `step_details`.
   - Nếu `fails_at` thuộc bước 1–4: bước đó `failed`, các bước sau `skipped`, `status = "error"`.
   - Ngược lại: `status = "awaiting_approval"`, gắn `plan`.
4. **`POST /chat/resume`:**
   - Request phải có `plan_id` và `plan_version` khớp, nếu không thì trả 409 `plan_stale`.
   - `approve`: chạy bước 5–7. Nếu `fails_at` thuộc bước 5–7 thì dừng ở bước đó với `error`, ngược lại `status = "done"` và gắn `answer`.
   - `edit`: `edits_used + 1` (quá 3 thì trả 422), chạy lại bước 1–4, `plan.version + 1`, gán `feedback_applied`, áp `plan_after_edit`.
   - `reject`: `status = "cancelled"`, bước 5–7 `skipped`.
5. **Giới hạn đã biết:** câu trả lời mock giống nhau dù plan đã Sửa. Mock chỉ để test luồng UI, không mô phỏng dữ liệu.
6. Lưu session trong `Map` ở module scope để "Gần đây" và việc mở lại hội thoại hoạt động. Reload server thì mất, giống MemorySaver.
