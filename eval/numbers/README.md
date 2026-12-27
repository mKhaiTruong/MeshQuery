# Soát số: mọi con số app in ra có đúng không ($0, không LLM, không Postgres)

`audit.py` dựng plan như Planner dựng, chạy SQL đã duyệt trong DuckDB, rồi so báo cáo (bảng **và** chữ) với số tính lại từ dòng thô bằng Python viết riêng. Hai bên không dùng chung dòng code nào.

- **Dữ liệu:** bộ 0 = seed trong `db/`; các bộ khác sinh ngẫu nhiên, cố ý nhiều ca ở mép: hoàn tiền ngày 29 / 30 / 31, hoàn sau ngày chốt, đơn ngày cuối tháng, 1 đơn chia nhiều chiến dịch, đơn không của chiến dịch nào, chi phí 0, số lẻ.
- **Câu hỏi:** 5 chỉ số × (1 số, từng chiến dịch, từng kênh, xếp hạng, lọc, so sánh, chuỗi kỳ) × tháng / tuần × lọc kênh, và báo cáo chênh ROAS. ~310 báo cáo mỗi bộ.
- **`--messy`:** tên chiến dịch như ngoài đời: ngoặc, `|`, trùng tên, xuống dòng, dấu cách cứng của Excel, emoji ghép, tên là "Tổng"; hoàn tiền nhiều hơn giá trị đơn.
- ROAS đối soát: phần doanh thu không tính (nguồn không chạy quảng cáo) cũng được tính lại; báo cáo im lặng, nói sai số hay nói thừa đều bị bắt.
- Mỗi báo cáo cũng phải qua được Gate 2 nguyên văn; không thì Analyst không gửi đi được.
- **`--break-it`:** cài 9 lỗi đã biết vào SQL, mỗi lần 1 lỗi. Bộ soát phải bắt đủ 9; im lặng trước SQL hỏng thì im lặng trước SQL thật cũng không nói lên gì. "App tự chặn" cũng tính là bắt được.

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

## Tên chiến dịch bẩn (cùng ngày)

| 24 bộ, seed 1, 7.453 báo cáo | @8bf129d | Sau khi sửa |
|---|---|---|
| Báo cáo có vấn đề | 420 | **0** |
| Lần sập | 37 | **0** |

- Dấu cách cứng, tab, emoji ghép, tên trống → báo cáo chênh ROAS sập.
- Tên có xuống dòng → giả được dòng `- Tổng: 999.999.999 VND` trong báo cáo.
- Chiến dịch tên "Tổng" đọc y như dòng tổng → nay kèm mã.

Sửa ở `src/services/executor.py::clean_name`, lúc kết quả SQL đi vào app. Dữ liệu mới (30 bộ, seed 4): 9.357 báo cáo, 0 và 0. Đã bấm thử trên UI với các tên này.

## Doanh thu không nằm trong ROAS (issue #7, cùng ngày)

| 28 bộ, seed 11 + 12, 8.717 báo cáo | @88afec6 | Sau khi sửa |
|---|---|---|
| ROAS đối soát bỏ doanh thu ra mà không nói | 490 | **0** |

Dữ liệu mới (36 bộ, seed 21 + 22): 11.069 báo cáo, 0 sai, 0 sập. Bộ soát nhớ truy vấn đã chạy (9/10 câu lặp lại y hệt) nên nhanh hơn ~2 lần (7 bộ: 11 → 6 giây).

**Chưa kiểm được ở đây:** Planner đọc câu hỏi có đúng không (các bộ `ar12`, `ho1`… lo), khác biệt giữa DuckDB và Postgres, biểu đồ trên web.
