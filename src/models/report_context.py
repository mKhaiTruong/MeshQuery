"""Small models that sit next to a report in ``TicketView`` (split from schemas.py, which re-exports them)."""

from typing import Literal

from pydantic import AwareDatetime, BaseModel, Field

AnalystChange = Literal["channels", "period", "metric", "grain", "threshold"]


class InsightGate(BaseModel):
    """Gate 2: đếm insight; `blocking` > 0 → approve bị 422 (phải verify hoặc remove trước)."""

    total: int = Field(ge=0)
    publishable: int = Field(ge=0)
    blocking: int = Field(ge=0)


class ReportContext(BaseModel):
    """Báo cáo này nói về phạm vi nào và vì sao: 2 báo cáo cùng câu hỏi mà khác số thì đọc đây là hiểu.

    Suy ra từ plan đã duyệt lúc trả view (không lưu) nên ticket cũ cũng có. Không chứa góp ý của Analyst.
    """

    channels: list[str] | None = Field(default=None, description="Chỉ tính các kênh này; null = mọi kênh")
    exclude_channels: list[str] | None = Field(default=None, description="Kênh bị loại; null = không loại")
    changed_by_analyst: list[AnalystChange] = Field(
        default_factory=list, description="Phần Analyst đã đổi so với kế hoạch đầu tiên của ticket",
    )
    asked_channels: list[str] | None = Field(
        default=None, description="Kênh trong kế hoạch đầu tiên (app đọc câu hỏi ra vậy, trước khi Analyst sửa); null = mọi kênh",
    )
    asked_exclude_channels: list[str] | None = Field(default=None, description="Kênh bị loại trong kế hoạch đầu tiên")
    rechecked_at: AwareDatetime | None = Field(
        default=None, description="Câu đã được duyệt trước đó: lúc app chạy lại SQL đã duyệt và ra đúng số cũ",
    )
