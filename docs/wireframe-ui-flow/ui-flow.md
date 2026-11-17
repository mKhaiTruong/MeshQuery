# UI Flow – MeshQuery AI

> Số màn hình (01–07) khớp với [wireframe.md](wireframe.md).

## 1. Sơ đồ điều hướng tổng quan

```mermaid
flowchart LR
    Shell["App Shell<br/>(Sidebar + Top bar)"]

    Shell -->|Trò chuyện / + Cuộc trò chuyện mới| S01["01 Trang chủ<br/>Trò chuyện (trống)"]
    Shell -->|Khám phá dữ liệu| S05["05 Data Catalog"]
    Shell -->|Lịch sử truy vấn| S06["06 Lịch sử truy vấn"]
    Shell -->|Mục GẦN ĐÂY| S03["03 Trò chuyện<br/>kết quả"]
    Shell -->|Tìm kiếm ⌘K| Search["Hộp tìm kiếm nhanh<br/>(hội thoại, bảng, chỉ số)"]
    Shell -.->|"Quản trị domain<br/>(chỉ role Domain Owner)"| S07["07 Quản trị domain<br/>Catalog · Policy · Audit log"]

    S01 -->|Gửi câu hỏi| S02["02 Đang xử lý<br/>(phân tích → lập kế hoạch)"]
    S02 -->|Plan sẵn sàng| S02b["02b Duyệt kế hoạch<br/>plan bằng lời: câu con theo domain + khóa join"]
    S02b -->|Approve| S02r["02 Đang xử lý<br/>(sinh & kiểm tra SQL → chạy truy vấn → tổng hợp)"]
    S02b -->|Sửa| S02
    S02b -->|Reject| Stop["Dừng: không chạy truy vấn<br/>(ở lại hội thoại)"]
    S02r -->|Thành công| S03
    S02 -->|Mơ hồ / ngoài phạm vi / bị từ chối / không có quyền| S04["04 Lỗi / Hỏi lại"]
    S02r -->|Quá rộng / không có quyền (lớp 2) / lỗi nguồn / không ghép được dữ liệu / chưa diễn giải được| S04
    S04 -->|Chọn gợi ý / sửa câu hỏi| S02
    S03 -->|Hỏi tiếp| S02
    S03 -->|Bấm thẻ nguồn dữ liệu| S05
    S05 -->|Hỏi về bảng này| S01
    S06 -->|Mở lại hội thoại| S03
    S06 -->|"Chạy lại (qua cache,<br/>tính vào query budget)"| S02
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
| 4 | Chờ | Hiển thị tiến trình bước ①–③ của Agent (đến khi lập xong kế hoạch). Không có quyền domain trong plan → `04` "Không có quyền truy cập" luôn, không tới 02b | 02 |
| 5 | Xem kế hoạch truy vấn | Agent **dừng lại chờ duyệt**: hiện plan **bằng lời** — câu tóm tắt + từng câu con theo domain (domain, chỉ số, khoảng thời gian, mô tả ngắn) + khóa join **tháng × `region_code`** (mã khu vực dùng chung giữa 2 domain). **Không hiện SQL** (user cuối không đọc SQL); SQL chỉ xem được ở thẻ nguồn màn 03. Chưa sinh SQL, chưa chạy truy vấn nào | 02b |
| 6 | Bấm **Approve** / **Sửa** / **Reject** | Approve → sinh & kiểm tra SQL (④), chạy truy vấn, tiếp tục ⑤–⑥; `EXPLAIN` vượt ngưỡng → `04` "Câu hỏi quá rộng" · Sửa → nhập góp ý, Agent lập lại kế hoạch, quay về bước 5 · Reject → dừng, **không chạy truy vấn**, hiện thông báo "Đã hủy" trong hội thoại | 02b → 02 / 02b / dừng |
| 7 | Đọc kết quả | Câu trả lời, biểu đồ/bảng, thẻ nguồn, định nghĩa chỉ số | 03 |
| 8 | Kiểm chứng (Analyst) | Mở "Xem truy vấn SQL" trong thẻ nguồn, bấm thẻ nguồn để mở Catalog | 03 → 05 |
| 9 | Hỏi tiếp, ví dụ "Chỉ xem miền Bắc" | Agent giữ ngữ cảnh hội thoại, lập kế hoạch mới và chờ duyệt lại | 03 → 02 → 02b → 03 |
| 10 | Đánh giá, xuất CSV | Lưu phản hồi cho bộ đánh giá | 03 |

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
    AG->>AG: ③ Chọn domain phù hợp + check quyền domain (RBAC)
    AG-->>UI: Kế hoạch bằng lời (interrupt — chưa sinh SQL)
    UI-->>U: 02b · Plan bằng lời: câu con theo domain + khóa join
    alt Reject
        U->>UI: Reject
        UI->>AG: Hủy kế hoạch
        UI-->>U: Đã hủy — không truy vấn nào được chạy
    else Sửa
        U->>UI: Sửa + góp ý
        UI->>AG: Lập lại kế hoạch (quay về ①–③)
        AG-->>UI: Kế hoạch mới → 02b
    else Approve
        U->>UI: Approve
        UI->>AG: Tiếp tục (resume)
        UI-->>U: 02 · Tiếp tục hiển thị tiến trình
    end
    Note over AG,RIDE: Chỉ chạy khi kế hoạch đã được Approve
    AG->>AG: ④ Sinh & kiểm tra SQL (READ-ONLY, RBAC, EXPLAIN)
    par Truy vấn song song
        AG->>CAR: SELECT ...
        CAR-->>AG: Kết quả ô tô
    and
        AG->>RIDE: SELECT ...
        RIDE-->>AG: Kết quả gọi xe
    end
    AG->>AG: ⑤ Grain check (1 dòng = 1 tháng × 1 region_code), kết hợp theo tháng × region_code
    AG->>AG: ⑥ Tổng hợp câu trả lời + nguồn
    AG-->>UI: Câu trả lời, số liệu, nguồn (kèm SQL đã chạy)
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
    D -->|Có| B{"Số câu con<br/>≤ query budget?"}
    B -->|"Vượt → Agent tự rút gọn plan"| B
    B -->|Trong budget| P{"Có quyền truy cập<br/>domain? (RBAC)"}
    P -->|Không| PD["04 Không có quyền:<br/>từ chối + ghi audit log"]
    P -->|Có| H{"02b Người dùng<br/>duyệt kế hoạch (bằng lời)?"}
    H -->|Sửa| I
    H -->|Reject| X["Dừng, không chạy truy vấn"]
    H -->|Approve| V{"Validator: SQL hợp lệ,<br/>RBAC lớp 2, EXPLAIN ≤ ngưỡng?"}
    V -->|"RBAC fail"| PD
    V -->|"EXPLAIN vượt ngưỡng"| BU["04 Câu hỏi quá rộng:<br/>đề nghị thu hẹp + gợi ý"]
    BU -->|Người dùng thu hẹp| I
    V -->|Pass| S{"Nguồn dữ liệu sẵn sàng?"}
    S -->|Không| E["04 Banner lỗi nguồn<br/>+ trả lời một phần nếu có thể"]
    S -->|Có| GR{"Grain check: kết quả đúng<br/>tháng × region_code?"}
    GR -->|"Vẫn sai sau k lần viết lại SQL"| GF["04 Không ghép được dữ liệu:<br/>kết quả thô từng domain"]
    GR -->|Đúng| N{"Number check:<br/>số liệu khớp kết quả?"}
    N -->|Khớp| OK["03 Kết quả"]
    N -->|"Vẫn sai sau 1 lần viết lại"| RAW["04 Bảng kết quả thô<br/>+ cảnh báo: chưa diễn giải được"]
```

Các trạng thái của màn 04:

| Trường hợp | Khi nào (theo architecture) | Giao diện hiển thị | Hành động của người dùng |
|---|---|---|---|
| Từ chối yêu cầu ghi/xóa | Guardrail an toàn | Thông báo: chỉ hỗ trợ truy vấn đọc | Đặt lại câu hỏi |
| Hỏi lại | Ý định chưa rõ | Câu hỏi làm rõ + chip lựa chọn | Chọn chip / sửa câu hỏi |
| Ngoài phạm vi | Không có domain phù hợp | Danh sách domain đang hỗ trợ | Đặt câu hỏi khác |
| **Câu hỏi quá rộng** | Sau Approve: Validator chạy `EXPLAIN`, ước lượng cost vượt ngưỡng (vượt số câu con thì Agent tự rút gọn plan trước 02b, không báo lỗi) | Báo câu hỏi cần quá nhiều truy vấn + gợi ý thu hẹp (giới hạn thời gian, khu vực, chỉ số) | Chọn gợi ý / sửa câu hỏi → quay lại 02 |
| **Không có quyền truy cập** | Agent kiểm tra RBAC mức domain ngay khi lập plan (trước 02b): vai trò không được cấp domain trong plan. Validator kiểm tra lại sau Approve (lớp 2, hiếm khi xảy ra) | Báo domain bị từ chối (vd. "Bạn chưa được cấp quyền domain Bán ô tô"), ghi chú "Yêu cầu đã được ghi vào audit log", gợi ý liên hệ Domain Owner. Không chạy truy vấn nào tới domain đó | Hỏi lại trong domain được phép |
| Lỗi nguồn | Nguồn dữ liệu không sẵn sàng | Banner lỗi + trả lời một phần nếu có thể | Thử lại sau |
| **Không ghép được dữ liệu** | Grain check fail quá k lần: kết quả của một domain không đúng dạng 1 dòng = 1 tháng × 1 `region_code` (thiếu cột, trùng khóa, mã khu vực không có trong bảng mã chung) | Cảnh báo "Không ghép được dữ liệu giữa các domain" + bảng kết quả thô **riêng từng domain** (không join), SQL và nguồn. Không có câu trả lời bằng lời | Đọc bảng / xuất CSV / hỏi lại với phạm vi hẹp hơn |
| **Chưa diễn giải được** | Number check fail 2 lần (sau 1 lần viết lại) | Cảnh báo "Chưa diễn giải được kết quả, dưới đây là số liệu thô" + bảng kết quả thô, SQL và nguồn. Không hiện câu trả lời bằng lời | Đọc bảng / xuất CSV / hỏi lại |

> Mỗi lần Agent viết lại SQL sau khi Grain check fail đều là một lần chạy lại truy vấn, nên được tính vào query budget.
> Vì vậy nếu hết budget trước khi hết k lần thử, Agent dừng retry và báo luôn "Không ghép được dữ liệu".

## 5. Luồng phụ

### 5.1 Data Analyst kiểm tra định nghĩa chỉ số
`03 Kết quả` → bấm thẻ nguồn `car_sales.orders` → `05 Data Catalog` (mở sẵn bảng `orders`) → xem cột và định nghĩa → bấm **Hỏi về bảng này** → `01` với ô nhập được điền sẵn ngữ cảnh.

### 5.2 Xem lại phân tích cũ
Sidebar **GẦN ĐÂY**, hoặc `06 Lịch sử truy vấn` → chọn hội thoại → `03` → bấm **Chạy lại** để cập nhật số liệu mới.

> **Chạy lại** không gọi thẳng DB mà đi lại luồng Agent từ đầu:
> - **Cache hit** (câu hỏi/plan đã chạy trong thời gian TTL): trả ngay kết quả đã lưu, hiện rõ thời điểm dữ liệu được lấy
>   (vd. "Số liệu lúc 14:05, từ cache"), không chạy truy vấn nào.
> - **Cache miss**: đi đủ luồng 02 → 02b (người dùng duyệt lại kế hoạch) → chạy truy vấn. Các truy vấn này
>   **tính vào query budget** như một câu hỏi mới; `EXPLAIN` vượt ngưỡng sau Approve → `04` "Câu hỏi quá rộng".

### 5.3 Bắt đầu phiên mới
**+ Cuộc trò chuyện mới** → `01` (ô nhập trống, giữ lựa chọn nguồn dữ liệu trước đó).

### 5.4 Domain Owner kiểm tra truy cập vào domain của mình
Sidebar **Quản trị domain** → `07` tab **Audit log** → lọc trạng thái *Bị từ chối* → thấy một truy vấn bị chặn do RBAC
(chính là trường hợp "Không có quyền truy cập" ở `04`) → mở chi tiết (người hỏi, plan, SQL nếu đã sinh, thời gian) →
chuyển sang tab **Access policy** để xem role nào đang được cấp domain. Nếu cần đổi policy hoặc định nghĩa chỉ số:
bấm **Mở file YAML / tạo PR** (sửa qua PR, không sửa trên giao diện).

```mermaid
flowchart LR
    S07a["07 · Audit log"] -->|Lọc: Bị từ chối| D["Chi tiết truy vấn<br/>người hỏi · plan · SQL"]
    D --> S07b["07 · Access policy"]
    S07b -->|Cần thay đổi| PR["Mở YAML / tạo PR<br/>(ngoài giao diện)"]
    S07c["07 · Catalog"] -->|Banner schema drift| PR
```

## 6. Ánh xạ yêu cầu đề bài ↔ giao diện

| Mục tiêu sản phẩm | Thể hiện trên UI |
|---|---|
| Hỏi bằng tiếng Việt, không cần SQL | Ô nhập ngôn ngữ tự nhiên ở 01 |
| Tổng hợp từ ≥ 2 domain | Bộ chọn nguồn, biểu đồ so sánh 2 domain ở 03 |
| Metadata, định nghĩa chỉ số, truy xuất nguồn | Thẻ nguồn + định nghĩa ở 03, màn hình Data Catalog 05 |
| Truy vấn an toàn, chỉ đọc | Nhãn READ-ONLY trên SQL, thông báo từ chối ở 04 |
| Governance, không vượt rào domain | 04 "Không có quyền truy cập": từ chối + ghi audit log |
| Kiểm soát chi phí truy vấn | 04 "Câu hỏi quá rộng": đề nghị thu hẹp khi `EXPLAIN` vượt ngưỡng |
| Con số diễn giải khớp 100% kết quả | 04 "Chưa diễn giải được": chỉ trả bảng kết quả thô khi Number check fail |
| Người dùng xem kế hoạch truy vấn trước khi chạy (HITL) | Trạng thái 02b: plan bằng lời (câu con theo domain + khóa join, không hiện SQL), nút Approve / Sửa / Reject |
| Đánh giá được | Phản hồi 👍/👎 ở 03 và lịch sử truy vấn 06 |
| Data Mesh: mỗi domain có owner, audit được mọi truy vấn | 07 Quản trị domain: catalog, access policy, audit log (chỉ xem) |
