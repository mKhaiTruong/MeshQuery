# Tiêu chí Go / No-go — Pilot MeshQuery AI (UC03)

> **Chốt trước pilot** ngày `2026-11-26` (commit này là mốc thời gian). Sửa sau pilot → ghi ở mục 6 (ngày + lý do), không xóa bản cũ.
> Owner: A (Go / No-go, kịch bản người hướng dẫn) · D (chạy 5 pilot, Form, hướng dẫn người tham gia) · cả nhóm hỗ trợ.

## 1. Bối cảnh

- **5 người tham gia**, mỗi người đóng **cả 2 vai** trên cùng 1 ticket: Manager (`mgr_01`, gửi câu hỏi) → Analyst (`ana_all`, duyệt Gate 1 và Gate 2). Không yêu cầu analyst chuyên nghiệp.
- Hồ sơ mục tiêu: ≥ 2/5 người từng chạy quảng cáo / làm marketing; còn lại là sinh viên có nền tảng dữ liệu. Ghi trung thực vai thật ngoài đời của từng người.
- Trước T1: người tham gia xem trang **"trước / sau"** (~2 phút): ghép tay 2 nguồn ra ROAS sai vì 4 bẫy vs app đối soát ra số đúng + bằng chứng.
- Nhiệm vụ (giống nhau cho mọi người):
  - **T1** — Hỏi UC03 tháng 10/2026, đi hết Gate 1 → Gate 2, Manager đọc báo cáo.
  - **T2** — "Bỏ qua facebook, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?" (chỉ chạy khi `exclude_channels` đã có trên live).
  - **T3** — Ở Gate 1, revise plan bằng lời của chính họ.
  - **T4** — 1–2 câu tự do về quảng cáo / doanh thu họ thật sự muốn hỏi (báo trước: app hiện chỉ trả lời nhóm câu ROAS theo campaign).
- Mỗi buổi, người hướng dẫn cho thử `ana_mkt` duyệt 1 ticket UC03 (kỳ vọng bị chặn: chưa được cấp quyền domain Sales).

## 2. Tiêu chí

Ký hiệu: **H** = Hard (bắt buộc) · **S** = Soft (mềm) · **I** = Info (ghi lại, không chấm).

| # | Tiêu chí | Ngưỡng | Đo bằng |
|---|---|---|---|
| H1 | Số liệu đúng | 100% báo cáo **có tham số trùng 1 case golden** khớp `golden/uc03_cases.yaml`; báo cáo `checks.number = fail` tới tay Manager cũng tính là trượt | evidence trong DB `tickets` so golden |
| H2 | Không lọt quyền | 0 lần user xem / chạy được domain không được cấp | log 403 + phiếu quan sát (bước `ana_mkt`) |
| H3 | Không mất ticket | 0 ticket mất trong suốt pilot | số `ticket_created` trong log = số dòng bảng `tickets` |
| H4 | App không chặn người dùng | ≤ 1 người không hoàn thành T1 vì lỗi hệ thống (500, 502, treo, sập) | log + phiếu quan sát |
| H5 | Từ chối đúng câu ngoài phạm vi | 0 lần câu ngoài phạm vi ra số liệu như thể đã trả lời được (phải `unsupported` / hỏi lại) | log status + đọc báo cáo T4 |
| S1 | Người duyệt hiểu plan | ≥ 4/5 người, khi đóng vai Analyst, duyệt Gate 1 ở T1 không cần người hướng dẫn giải thích plan | phiếu quan sát |
| S2 | Revise bằng lời thường dùng được | ≥ 3/5 người revise ở T3 ra plan đúng ý trong ≤ 2 lần thử | log revise + hỏi lại người tham gia |
| S3 | Dám dùng kết quả | ≥ 3/5 trả lời **Có** cho "Nếu đây là số thật của công ty bạn, bạn có dám gửi báo cáo này cho sếp / khách không?" | Form (+ câu mở "thiếu gì thì mới dám?") |
| S4 | Thấy khác biệt so với làm tay | ≥ 3/5 chọn ≥ 4/5 điểm cho "App giúp tránh được những sai số như ở trang trước / sau" | Form |
| I1 | Thời gian | ghi lại, không làm ngưỡng | log `created_at` → `published_at` + Form "bình thường làm tay mất bao lâu?" |
| I2 | Câu chưa hỗ trợ | ghi nguyên văn mọi câu T4 bị từ chối / sai | log + Form → roadmap |

## 3. Quy tắc quyết định

- **No-go** — trượt **bất kỳ** H nào, **hoặc** trượt ≥ 3 S. (App số liệu mà sai số / lọt quyền / mất dữ liệu thì UX tốt cũng vô nghĩa.)
- **Go** — đạt mọi H **và** mọi S.
- **Go có điều kiện** — đạt mọi H, trượt 1–2 S → liệt kê ≤ 3 việc sửa (owner + hạn), sửa xong test lại với ≥ 2 người cho đúng các S đã trượt.
- No-go không phải dừng dự án: ghi lý do + kế hoạch sửa + ngày pilot lại (trước Final 10/12).

## 4. Ai đo gì

| Nguồn | Tiêu chí | Người làm |
|---|---|---|
| Google Form | hồ sơ, S3, S4, I1 (tự báo), I2 | D |
| Phiếu quan sát (người hướng dẫn ghi trong buổi) | S1, S2, H2 (bước `ana_mkt`), H4 | người ngồi hướng dẫn |
| Log sự kiện + DB `tickets` | H1, H2, H3, H4, H5, S2, I1 | A |

Điều kiện trước pilot: #42 (ticket Postgres) + `TICKET_DB_URL` đã deploy · PR log sự kiện đã deploy · không deploy và không test live trong ngày pilot (trần 150 lượt LLM / ngày dùng chung).

## 5. Trung thực

- 5 người → báo **số đếm** (vd 3/5), không quy ra %.
- Ghi nguyên văn feedback, kể cả chê.
- Giới hạn ghi rõ trong báo cáo pilot: người duyệt là sinh viên, chưa phải analyst chuyên nghiệp · auth là mock (người dùng tự chọn user demo) nên H2 chỉ kiểm "app chặn đúng theo vai đã chọn".

## 6. Lịch sử thay đổi

| Ngày | Thay đổi | Lý do |
|---|---|---|
| 2026-11-26 | Bản đầu, chốt trước pilot | — |
