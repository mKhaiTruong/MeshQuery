# Soát số: mọi con số app in ra có đúng không ($0, không LLM, không Postgres)

`audit.py` dựng plan như Planner dựng, chạy SQL đã duyệt trong DuckDB, rồi so báo cáo (bảng **và** chữ) với số tính lại từ dòng thô bằng Python viết riêng. Hai bên không dùng chung dòng code nào.

- **Dữ liệu:** bộ 0 = seed trong `db/`; các bộ khác sinh ngẫu nhiên, cố ý nhiều ca ở mép: hoàn tiền ngày 29 / 30 / 31, hoàn sau ngày chốt, đơn ngày cuối tháng, 1 đơn chia nhiều chiến dịch, đơn không của chiến dịch nào, chi phí 0, số lẻ.
- **Câu hỏi:** 5 chỉ số × (1 số, từng chiến dịch, từng kênh, xếp hạng, lọc, so sánh, chuỗi kỳ) × tháng / tuần × lọc kênh, và báo cáo chênh ROAS. ~310 báo cáo mỗi bộ.
- **`--break-it`:** cài 9 lỗi đã biết vào SQL, mỗi lần 1 lỗi. Bộ soát phải bắt đủ 9; im lặng trước SQL hỏng thì im lặng trước SQL thật cũng không nói lên gì.

```bash
python eval/numbers/audit.py --datasets 40 --seed 3 --workers 7 --note "trước khi sửa X"   # ~1 phút
python eval/numbers/audit.py --datasets 3 --workers 7 --break-it                           # ~40 giây
```

`tests/test_numbers_audit.py` chạy một mẫu nhỏ ở mọi push.

## Lần đầu chạy (2026-12-27)

| | @766ea40 | Sau khi sửa |
|---|---|---|
| Báo cáo có vấn đề (24 bộ, seed 1, 7.453 báo cáo) | **460** | **0** |
| Dữ liệu mới (40 bộ, seed 3, 12.335 báo cáo) | – | **0**, 0 lần sập |
| Lỗi cài vào bị bắt | – | 9/9 |

Không có phép tính nào sai. 460 báo cáo kia là do 2 lỗi ở phần chữ:
1. So sánh 2 kỳ (chỉ số 1 nguồn) in thêm "Cộng 2 tháng", dù 2 tháng có thể không liền nhau. Lỗi mới có từ 766ea40.
2. Báo cáo chênh ROAS in `38.09378487616059`. Seed toàn số tròn nên chưa ai thấy. Nay 2 chữ số thập phân.

Nhìn ảnh lúc bấm thử thì thấy thêm: tiền in cả phần lẻ (`37.703.218,91634585 VND`) → nay làm tròn tới đồng. Bảng số vẫn giữ nguyên độ chính xác.

**Chưa kiểm được ở đây:** Planner đọc câu hỏi có đúng không (các bộ `ar12`, `ho1`… lo), khác biệt giữa DuckDB và Postgres, biểu đồ trên web.
