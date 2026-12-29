# POC

Thử nhỏ trước khi làm thật. Mỗi thư mục 1 thẻ: giả thuyết, mốc so sánh và ngưỡng **viết trước khi đo**, rồi số đo và kết luận. Trượt ngưỡng thì không gộp.

## ✅ Đã vào app

| Ý | Trước → sau |
|---|---|
| [Nút bấm mỗi lần hỏi lại](2026-12-27-ask-back-buttons/README.md) | không có nút: 26% → 5% |
| [Gõ tay câu trả lời như bấm nút](2026-12-27-typed-answers/README.md) | 3 → 13 / 14 cuộc |
| [Đổi kỳ giữa lúc trả lời](2026-12-27-changed-period/README.md) | 0 → 8 / 8 |
| [Đổi chỉ số, kênh giữa lúc trả lời](2026-12-28-changed-subject/README.md) | 0 → 12 / 12 |
| [Gõ cả câu mới vào ô trả lời](2026-12-28-whole-question/README.md) | 8 → 24 / 28, kế hoạch sai ý 6 → 0 |
| [Tab để sửa câu app hiểu](2026-12-28-tab-sentence/README.md) | 8 → 26 / 28, kế hoạch sai ý 6 → 0 |
| [Hỏi thứ app không có thì nói thẳng](2026-12-27-out-of-scope/README.md) | 0 → 53 / 60 câu, chấm lần đầu |
| [Model chọn 1 đáp án để kiểm AI](2026-12-27-one-pass-decisions/README.md) | đúng hơn, nhanh hơn 14–16% |
| [Danh sách ticket chỉ đọc dòng đã đổi](2026-12-28-ticket-list/README.md) | nhanh hơn 44–65 lần ở 1.000 ticket |
| [Danh sách không đổi thì không tải lại](2026-12-29-unchanged-list/README.md) | 2.407 → 0,3 KB mỗi lần hỏi, 1.000 ticket |
| [Tìm câu đã hỏi mà không đọc lại mọi ticket](2026-12-29-reuse-lookup/README.md) | 423 → 10 ms mỗi câu hỏi, 1.000 ticket |
| [Nhớ khung câu, chỉ thay tháng](2026-12-25-question-frames/README.md) | câu cũ, tháng khác: 0 lời gọi AI |
| [Hai file CSV là đủ dựng lại dữ liệu](2026-12-28-csv-roundtrip/README.md) | 12.664 báo cáo, 0 sai |
| [Đọc file của shop lạ](2026-12-28-csv-demo-shop/README.md) | bắt 19 / 36 chiến dịch lỗ, 0 bị oan |
| [Trang tiền rò](2026-12-28-shop-page/README.md) · [nằm trong `/manager`](2026-12-28-shop-in-manager/README.md) | thả 2 file → ra trang trong ~12 giây |
| [Trang thử `/try`, không đăng nhập](2026-12-29-try-page/README.md) | mở link → thấy tiền rò sau 1 giây trên 4G chậm |
| [Lọc câu nhảm](2026-12-14-junk-input-filter/README.md) | từ khoá + AI được, embedding không |

Cách nói quen thuộc: [từng kênh](2026-12-27-per-channel/README.md) · [kênh nào tốn nhất](2026-12-27-rank-channels/README.md) · [một khoảng tháng](2026-12-27-recent-months-total/README.md) · [tuần trước](2026-12-27-relative-periods/README.md) · [tiêu tiền](2026-12-27-spending-words/README.md) · [tháng 10 - 2026](2026-12-28-month-year-spelling/README.md)

## ❌ Bỏ

| Ý | Vì |
|---|---|
| [Cho Planner nghĩ từng bước](2026-12-27-chain-of-thought/README.md) | vẫn 114 / 160 |
| [Dùng thẳng model mạnh](2026-12-27-strong-planner/README.md) | làm rớt câu đang đúng |
| [Ép AI trả đúng schema](2026-12-27-structured-outputs/README.md) | không có lỗi nào để chữa |
| [Câu đơn giản thì code tự lập kế hoạch](2026-12-25-plan-without-llm/README.md) | không sai, nhưng phủ quá ít câu |
| [Báo động khi loại câu hỏi lệch](2026-12-27-intent-drift/README.md) | câu bình thường cũng kêu |
| [Cố tình làm hỏng code để thử test](2026-12-27-mutation-tests/README.md) | chậm, vướng bộ nhớ dùng chung |
| [Đoán hiệu quả từ giờ quảng cáo tắt](2026-12-28-ads-off-hours/README.md) | khen nhầm 5 chiến dịch lỗ |
| [Khớp sản phẩm với chiến dịch](2026-12-28-product-match/README.md) | không bắt thêm được cái nào |

## ⏸️ Dở dang hoặc chỉ đo

[Máy nhại giọng Manager](2026-12-28-manager-voice/README.md) · [Câu người thật gõ, AI thật](2026-12-27-ladder-live/README.md) · [Manager trả lời lộn xộn](2026-12-27-messy-answers/README.md) · [Nói rõ kỳ chính](2026-12-27-restated-period/README.md) · [Ước lượng câu quá nặng](2026-12-28-explain/README.md) · [Few-shot có lấy nhầm ví dụ không](2026-12-29-few-shot-recall/README.md) · [MLflow tìm lỗi](2026-12-21-mlflow-issue-detection/README.md) · [Dạy model nhỏ thay Planner](2026-12-21-planner-distill-qwen/README.md)
