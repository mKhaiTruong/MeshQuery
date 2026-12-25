"""Số tiền Manager tự đưa vào để cộng / trừ lên 1 con số ("trừ đi 20 triệu ngân sách dự phòng"); không có trong dữ liệu."""

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ManagerAmount(BaseModel):
    """Phép tính đọc từ câu hỏi bằng code, nằm ở ``args["adjustment"]`` của query_metric.

    ``note``: chữ Manager gọi số tiền đó ("ngân sách dự phòng"), chỉ để hiện, không dùng để tính.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)
    op: Literal["add", "subtract"]
    amount: Decimal = Field(gt=0, allow_inf_nan=False)
    note: str | None = Field(default=None, min_length=1, max_length=60)

    def applied_to(self, total: Decimal) -> Decimal:
        return total + self.amount if self.op == "add" else total - self.amount

    @property
    def phrase(self) -> str:
        """"trừ 20.000.000đ" / "cộng 5.000.000đ"."""
        return f"{'cộng' if self.op == 'add' else 'trừ'} {self.amount:,.0f}đ".replace(",", ".")


class AdjustedTotal(ManagerAmount):
    """Phép tính kèm kết quả: ``result`` = ``MetricTable.total`` cộng / trừ ``amount``."""

    result: Decimal = Field(allow_inf_nan=False)
