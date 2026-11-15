# UI Flow – MeshQuery AI

> Số màn hình (01–06) khớp với [wireframe.md](wireframe.md).

## 1. Sơ đồ điều hướng tổng quan

```mermaid
flowchart LR
    Shell["App Shell<br/>(Sidebar + Top bar)"]

    Shell -->|Trò chuyện / + Cuộc trò chuyện mới| S01["01 Trang chủ<br/>Trò chuyện (trống)"]
    Shell -->|Khám phá dữ liệu| S05["05 Data Catalog"]
    Shell -->|Lịch sử truy vấn| S06["06 Lịch sử truy vấn"]
    Shell -->|Mục GẦN ĐÂY| S03["03 Trò chuyện<br/>kết quả"]
    Shell -->|Tìm kiếm ⌘K| Search["Hộp tìm kiếm nhanh<br/>(hội thoại, bảng, chỉ số)"]

    S01 -->|Gửi câu hỏi| S02["02 Đang xử lý"]
    S02 -->|Thành công| S03
    S02 -->|Mơ hồ / lỗi / bị từ chối| S04["04 Lỗi / Hỏi lại"]
    S04 -->|Chọn gợi ý / sửa câu hỏi| S02
    S03 -->|Hỏi tiếp| S02
    S03 -->|Bấm thẻ nguồn dữ liệu| S05
    S05 -->|Hỏi về bảng này| S01
    S06 -->|Mở lại hội thoại| S03
    S06 -->|Chạy lại| S02
    Search --> S03
    Search --> S05
```

## 2. Luồng chính: Business Manager đặt câu hỏi liên domain

**Mục tiêu:** Minh muốn so sánh doanh thu bán ô tô và gọi xe theo khu vực trong quý II mà không cần nhờ đội kỹ thuật.

| Bước | Người dùng | Hệ thống / Giao diện | Màn hình |
|---|---|---|---|
| 1 | Mở ứng dụng | Hiển thị lời chào theo giờ, trạng thái nguồn dữ liệu | 01 |
| 2 | (Tùy chọn) Chọn nguồn dữ liệu | Dropdown: Tất cả / Bán ô tô / Dịch vụ gọi xe | 01 |
| 3 | Gõ câu hỏi và nhấn `Enter` / `➤` | Câu hỏi hiện thành bubble. Tạo mục mới ở **GẦN ĐÂY** | 02 |
| 4 | Chờ | Hiển thị tiến trình 6 bước của Agent | 02 |
| 5 | Đọc kết quả | Câu trả lời, biểu đồ/bảng, thẻ nguồn, định nghĩa chỉ số | 03 |
| 6 | Kiểm chứng (Analyst) | Mở "Xem truy vấn SQL", bấm thẻ nguồn để mở Catalog | 03 → 05 |
| 7 | Hỏi tiếp, ví dụ "Chỉ xem miền Bắc" | Agent giữ ngữ cảnh hội thoại | 03 → 02 → 03 |
| 8 | Đánh giá, xuất CSV | Lưu phản hồi cho bộ đánh giá | 03 |

## 3. Luồng xử lý câu hỏi (giao diện ↔ Agent)

Ánh xạ 6 bước xử lý trong đề bài sang trạng thái hiển thị trên giao diện:

```mermaid
sequenceDiagram
    actor U as Business Manager
    participant UI as Giao diện MeshQuery
    participant AG as AI Agent
    participant DC as Data Catalog
    participant CAR as DB Bán ô tô
    participant RIDE as DB Gọi xe

    U->>UI: Nhập câu hỏi + chọn nguồn
    UI->>AG: Gửi câu hỏi
    UI-->>U: 02 · Bắt đầu hiển thị tiến trình
    AG->>AG: ① Phân tích ý định
    AG->>DC: ② Tra metadata & định nghĩa chỉ số
    DC-->>AG: Schema, định nghĩa "doanh thu"
    AG->>AG: ③ Chọn domain phù hợp
    AG->>AG: ④ Sinh & kiểm tra SQL (READ-ONLY)
    par Truy vấn song song
        AG->>CAR: SELECT ...
        CAR-->>AG: Kết quả ô tô
    and
        AG->>RIDE: SELECT ...
        RIDE-->>AG: Kết quả gọi xe
    end
    AG->>AG: ⑤ Chuẩn hóa thời gian/khu vực, kết hợp
    AG->>AG: ⑥ Tổng hợp câu trả lời + nguồn
    AG-->>UI: Câu trả lời, số liệu, SQL, nguồn
    UI-->>U: 03 · Hiển thị kết quả có thể kiểm chứng
```

## 4. Luồng rẽ nhánh / ngoại lệ

```mermaid
flowchart TD
    Q["Câu hỏi được gửi"] --> G{"Guardrail an toàn"}
    G -->|Yêu cầu ghi / xóa / nhạy cảm| R["04 Từ chối:<br/>chỉ hỗ trợ truy vấn đọc"]
    G -->|Hợp lệ| I{"Ý định rõ ràng?"}
    I -->|Không| C["04 Hỏi lại kèm<br/>chip lựa chọn"]
    C -->|Người dùng chọn| I
    I -->|Có| D{"Có domain phù hợp?"}
    D -->|Không| O["04 Ngoài phạm vi:<br/>liệt kê domain đang hỗ trợ"]
    D -->|Có| S{"Nguồn dữ liệu sẵn sàng?"}
    S -->|Không| E["04 Banner lỗi nguồn<br/>+ trả lời một phần nếu có thể"]
    S -->|Có| OK["03 Kết quả"]
```

## 5. Luồng phụ

### 5.1 Data Analyst kiểm tra định nghĩa chỉ số
`03 Kết quả` → bấm thẻ nguồn `car_sales.orders` → `05 Data Catalog` (mở sẵn bảng `orders`) → xem cột và định nghĩa → bấm **Hỏi về bảng này** → `01` với ô nhập được điền sẵn ngữ cảnh.

### 5.2 Xem lại phân tích cũ
Sidebar **GẦN ĐÂY**, hoặc `06 Lịch sử truy vấn` → chọn hội thoại → `03` → bấm **Chạy lại** để cập nhật số liệu mới.

### 5.3 Bắt đầu phiên mới
**+ Cuộc trò chuyện mới** → `01` (ô nhập trống, giữ lựa chọn nguồn dữ liệu trước đó).

## 6. Ánh xạ yêu cầu đề bài ↔ giao diện

| Mục tiêu sản phẩm | Thể hiện trên UI |
|---|---|
| Hỏi bằng tiếng Việt, không cần SQL | Ô nhập ngôn ngữ tự nhiên ở 01 |
| Tổng hợp từ ≥ 2 domain | Bộ chọn nguồn, biểu đồ so sánh 2 domain ở 03 |
| Metadata, định nghĩa chỉ số, truy xuất nguồn | Thẻ nguồn + định nghĩa ở 03, màn hình Data Catalog 05 |
| Truy vấn an toàn, chỉ đọc | Nhãn READ-ONLY trên SQL, thông báo từ chối ở 04 |
| Đánh giá được | Phản hồi / và lịch sử truy vấn 06 |
