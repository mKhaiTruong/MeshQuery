"""Tín hiệu lệch phân phối input (covariate shift): câu hỏi giống few-shot bank tới đâu.

Few-shot search đã tính cosine giữa câu (sau normalizer) và mọi ví dụ trong bank; điểm cao nhất (top-1) = câu này gần
những gì app đã được dạy / đã eval tới đâu. Ghi vùng điểm vào ``pipeline_monitor`` (stage ``input_shift``: ``low`` /
``mid`` / ``high``), alert ``input_shift_low`` (catalog/alerts.yaml) khi tỉ lệ ``low`` vượt mức của eval → người dùng
đang hỏi ra ngoài vùng eval phủ: lấy mẫu câu vùng đó để gán nhãn (vòng DAgger, IDEAS).

Ngưỡng hiệu chuẩn 2026-12-21 (`python eval/input_shift_calibrate.py`, $0 từ embed cache): AR12 (câu mình + AI viết)
high 87% / low 4%; HO1 (kiểu người dùng thật: tắt, lẫn tiếng Anh, typo) high 17% / low 25% — đúng bộ từng thấp hơn
AR12 −19.8 điểm %. Chỉ ghi vùng + điểm (trace), KHÔNG ghi câu hỏi (log không lặp input người dùng).
"""

import logging

from src.services.pipeline_monitor import MONITOR
from src.services.tracing import current_step

logger = logging.getLogger("ai20k.planner")

STAGE = "input_shift"
LOW = 0.45  # dưới: vùng app hầu như chưa gặp
HIGH = 0.60  # từ đây: giống ví dụ đã có


def bucket(score: float) -> str:
    """``low`` (< LOW), ``mid`` (< HIGH) hoặc ``high``."""
    if score < LOW:
        return "low"
    return "mid" if score < HIGH else "high"


def record(score: float) -> None:
    """Đếm vùng điểm top-1 của 1 câu; lỗi ở đây chỉ log, không bao giờ làm hỏng request."""
    try:
        zone = bucket(score)
        MONITOR.record(STAGE, zone)
        current_step().event(STAGE, top1=round(score, 3), bucket=zone)
    except Exception:  # noqa: BLE001 - observability must never break the Planner
        logger.warning("input_shift_record_failed", exc_info=True)
