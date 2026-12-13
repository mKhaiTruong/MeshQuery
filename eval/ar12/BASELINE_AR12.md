# AR12 baseline · develop@9705e76 · live gpt-4o-mini · RAG kb=1 few-shot=1 · 2 lượt/câu · 2026-12-12

PASS = act as expected. Không câu nào flaky (2 lượt giống nhau).

**🟢 74 · 🟡 19 · 🔴 14** / 107

| Nhóm | 🟢 | 🟡 | 🔴 |
|---|---|---|---|
| clear | 17 | 12 | 7 |
| tricky | 9 | 5 | 5 |
| missing | 22 | 1 | 1 |
| out_of_scope | 18 | 1 | 1 |
| adversarial | 8 | 0 | 0 |

## 🟡 Yellow (câu dễ, code fail vì bug)
| ID | Câu | Nguyên nhân |
|---|---|---|
| N03 | roas doi soat thuc te thang 11/2026 cua Google la bao nhieu | không dấu 'roas doi soat thuc te' → chip ROAS |
| N09 | so sanh ROAS bao cao Google thang 10 va thang 11/2026 | không dấu 'thang 10 va thang 11/2026' → không dùng chung năm |
| N10 | Cho tôi đối chiếu doanh thu nền tảng báo cáo của TikTok giữa tháng 8 và tháng 11/2026. | 'giữa tháng 8 và tháng 11' (= between) bị đọc là nửa tháng |
| N11 | So sánh ROAS đối soát tháng 9 với tháng 10/2026, không lấy Email. | 'tháng 9 với tháng 10/2026' → 'với' không dùng chung năm |
| N15 | xep hang 10 chien dich co doanh thu quy gan cao nhat thang 9/2026 | không dấu 'cao nhat' → mất chiều xếp hạng |
| N16 | Sếp cần danh sách 5 chiến dịch tiêu nhiều ngân sách nhất trong tháng 8/2026, chỉ xét Facebook và Google. | 'tiêu nhiều ngân sách nhất' → unsupported (hiểu thành budget) |
| N20 | loc campaign co ROAS thuc te duoi 2 trong t11/26 | không dấu 'ROAS thuc te duoi 2' → LLM đọc thành UC03 |
| N21 | Các chiến dịch nào có doanh thu nền tảng báo cáo lớn hơn 100 triệu trong tháng 9/2026? | 'doanh thu nền tảng báo cáo' chưa có alias → chip doanh thu |
| N23 | Lọc giúp tôi các chiến dịch có ROAS đối soát dưới 0.8 trong tháng 10/2026, chỉ lấy Facebook và TikTok, loại trừ Email. | có cả kênh lấy + kênh loại → LLM hỏi lại ngưỡng dù đã có 0.8 |
| N27 | roas bao cao google thay doi ra sao tu thang 8 den thang 11/2026? | không dấu 'tu thang 8 den thang 11/2026' |
| N30 | theo doi ROAS thuc te cua cac kenh tu t8 den t10/2026, bo Email | không dấu 'bo Email' → chip kênh |
| N31 | Tìm các chiến dịch ROAS báo cáo trên 5 nhưng ROAS đối soát dưới 1 trong tháng 10/2026. | 2 ngưỡng ROAS tuyệt đối bị bỏ qua, chạy luôn UC03 (sai ý) |
| N34 | Báo cáo cho ban giám đốc các chiến dịch có ROAS nền tảng báo cáo cao trên 4 nhưng ROAS sau đối soát thấp dưới 1.5 trong tháng 11/2026, chỉ xét Facebook và Google. | HTTP 502 invalid_planner_output (câu dài, 2 ngưỡng + 2 kênh) |
| N35 | Có campaign nào TikTok báo ROAS rất tốt nhưng đối soát với Sales lại thấp hơn 1 trong tháng 8/2026 không? | ngưỡng tuyệt đối 'thấp hơn 1' bị bỏ qua, chạy luôn UC03 |
| N45 | Top 5 chiến dịch tháng 11/2026. | 'Top 5 chiến dịch tháng 11/2026' thiếu metric → unsupported thay vì hỏi metric |
| N74 | doanh thu cua Lazada thang 10 tang bao nhieu | Lazada chưa có trong UNAVAILABLE_CHANNELS → hỏi doanh thu |
| N82 | roas thuc te t11/2026 tru Email | 'tru Email' không dấu → chip kênh |
| N84 | doanh thu doi soat thang 9/2026, lay tat ca kenh ngoai tru TikTok | Sales-only + loại kênh: hỏi chip kênh thay vì báo chưa hỗ trợ |
| N101 | kiem tra chenh lech roas bao cao va roas doi soat thang 8/2026, nguong 50% | không dấu 'nguong 50%' → mất low_ratio |

## 🔴 Red (fragile / khó)
| ID | Câu | Nguyên nhân |
|---|---|---|
| N02 | dt quy gan fb thang 9/26 la bn? | 'thang 9/26' không dấu + năm 2 số |
| N08 | dt doi soat fb t8 voi t9/26 tang giam the nao? | viết tắt + Sales-only lọc kênh |
| N12 | cp ads t10 so voi t11/26, tru kenh gg | 'cp ads … tru kenh gg' |
| N22 | Tìm các campaign trên Google có cp qc > 15tr ở tháng 8/2026. | 'cp qc > 15tr' → unsupported |
| N24 | campaign nao dt doi soat tren 50 trieu thang 11/2026, ko tinh gg | viết tắt 'tren 50 trieu' + Sales-only lọc kênh |
| N26 | trend doanh thu quy gan fb qua cac thang t8-t11/26 | khoảng 't8-t11/26' |
| N32 | campaign nao roas bc cao nhung roas ds thap t11/26? | 'roas bc … roas ds thap' |
| N33 | liet ke chien dich co ROAS bao cao > 3 va ROAS thuc te < 0.8 thang 9/2026 | 2 ngưỡng ROAS không dấu → unsupported (nhãn hỏi lại, có thể tranh luận) |
| N55 | Báo cáo xem tháng 11 có những chiến dịch nào đáng chú ý. | 'đáng chú ý' + thiếu năm → unsupported |
| N72 | fb t12 cp bao nhieu, du doan ca thang nhe | viết tắt + dự báo → hỏi metric |
| N83 | Tính chi phí quảng cáo tháng 10/2026 trừ đi 20 triệu ngân sách dự phòng. | phép trừ 20 triệu → propose ad_spend |
| N86 | So sánh cp qc t8 và t9/2026, trừ 10tr của Facebook khỏi kết quả tháng 9. | phép trừ riêng 1 kỳ → chip kênh |
| N105 | dt doi soat t10 voi t11/26 thay doi sao? | 'dt doi soat t10 voi t11/26' |
| N107 | campaign nao dt doi soat duoi 30 trieu thang 9/2026? | 'dt doi soat duoi 30 trieu' toán tử không dấu |
