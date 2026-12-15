# MeshQuery

**Hỏi số liệu bằng tiếng Việt, nhận lại con số đã đối soát giữa Marketing và Sales, kèm bằng chứng.**

![Reported ROAS vs Reconciled ROAS](web/public/landing/roas-reconcile.webp)

## 😣 Ai đau

**Manager ở shop bán lẻ / thương mại điện tử** chạy quảng cáo trên Facebook, TikTok, Google.
Nền tảng nói chiến dịch lời (ROAS 6.5), nhưng tiền thật về sau khi trừ đơn huỷ, hoàn tiền thì chỉ còn ROAS 2.6.
Họ đang dồn tiền vào chiến dịch lỗ mà không biết.

## 🧱 Bottleneck

- Số quảng cáo nằm ở **Marketing**, đơn hàng và hoàn tiền nằm ở **Sales**: 2 nguồn, 2 team, không chung bảng.
- Manager không viết được SQL → mỗi câu hỏi là 1 ticket cho Analyst → chờ vài ngày.
- Analyst ghép tay 2 nguồn trên Excel → dễ dính bẫy: lệch kỳ, tính cả đơn huỷ, chiến dịch chỉ có ở 1 bên, chia cho chi phí 0.
- Để AI tự viết SQL thì nhanh, nhưng không ai dám tin con số.

## ✅ MeshQuery giúp gì

| | |
|---|---|
| 💬 **Hỏi như nói chuyện** | "Tháng 10, campaign nào ROAS báo cáo cao mà thực tế thấp?" (có dấu, không dấu, viết tắt đều được) |
| 🔒 **AI không viết SQL** | LLM chỉ đọc câu hỏi ra tham số; SQL lấy từ ngân hàng mẫu đã duyệt, chạy bằng tài khoản chỉ đọc |
| ⚖️ **Đối soát tự động** | Ghép Marketing × Sales theo kỳ × chiến dịch, tính ROAS thật bằng code, gắn cờ chiến dịch lệch |
| 👀 **Người duyệt 2 cửa** | Analyst duyệt kế hoạch truy vấn trước khi chạy và duyệt báo cáo trước khi gửi; con số không khớp dữ liệu → bị chặn |
| 🤔 **Biết hỏi lại, biết từ chối** | Thiếu kỳ → hỏi lại kèm gợi ý; hỏi ngoài dữ liệu / đòi xoá dữ liệu → từ chối |

## 📊 Số đo

| | |
|---|---|
| Đúng trạng thái trên câu chưa thấy (26 câu) | **53.8% → 96.2%** sau RAG 2 tầng |
| Eval live 213 câu (2 bộ) | 210 / 213 hành xử đúng |
| Chi phí | ~**$0.001** mỗi câu |
| Độ trễ | p50 ~5s · p95 < 9s |

Cách đo và giới hạn: [eval/ar12](eval/ar12/README.md) · [eval/ho1](eval/ho1/BASELINE_HO1.md) · [GO_LIVE.md](GO_LIVE.md) · [Known limitations](docs/KNOWN_LIMITATIONS.md)

## 🚀 Chạy thử

```bash
cp .env.example .env && cp .env.db.example .env.db
echo "PLANNER_LLM=stub" >> .env   # LLM giả, không cần API key, không tốn tiền
docker compose --env-file .env.db up -d marketing_db sales_db
pip install -r requirements.txt && uvicorn src.main:app --reload    # http://localhost:8000/docs
cd web && npm ci && npm run dev                                      # http://localhost:3000
```

Cài đặt chi tiết: [docs/SETUP.md](docs/SETUP.md) · Kiến trúc: [ARCHITECTURE.md](ARCHITECTURE.md)

**Stack:** FastAPI · LangGraph · OpenAI · PostgreSQL · Next.js · OpenTelemetry. Giấy phép [MIT](LICENSE).
