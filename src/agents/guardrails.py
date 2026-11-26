"""Guardrails 2 lớp — code layer validation cho mọi input/output của agent.

Vì sao tồn tại: template cũ không có guardrail — LLM nói gì thì chạy cái đó.
Thiết kế theo good practice #12 (Guardrails class của team 008 Buddy) và
#4 (schema-first Pydantic của team 012 ResearchKit):

  Lớp 1 (input):  check_input() — chặn prompt injection cơ bản bằng regex
                  trước khi query chạm vào LLM.
  Lớp 2 (output): validate_output() — mọi output LLM phải qua Pydantic
                  schema; sai schema là BỊA, phải fail loudly.

Nguyên tắc BẮT BUỘC: mọi except → log "FAILED" + raise. KHÔNG silent
fallback (như return "{}" rồi cho qua). Bài học RCA team 002: một except
im lặng che mất lỗi schema suốt 2 tuần — eval vẫn xanh vì agent fallback
về câu trả lời canned. Fail loud ngay tại chỗ sai > fail im lặng rồi
phát hiện lúc demo.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from typing import TypeVar

from pydantic import BaseModel, ValidationError

logger = logging.getLogger("ai20k.guardrails")

SchemaT = TypeVar("SchemaT", bound=BaseModel)


class GuardrailViolation(Exception):  # noqa: N818 — giữ tên theo pattern team 008, "violation" chính xác hơn "error"
    """Input/output vi phạm guardrail — caller PHẢI xử lý tường minh."""

    def __init__(self, violation_type: str, detail: str):
        self.violation_type = violation_type
        self.detail = detail
        super().__init__(f"[{violation_type}] {detail}")


# Prompt injection patterns — lớp phòng thủ ĐẦU (không thay thế được
# prompt hardening + least-privilege tools, nhưng chặn được payload phổ biến).
BANNED_INPUT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("prompt_injection_ignore_previous",
     re.compile(r"ignore\s+(all\s+)?(previous|above|prior)\s+(instructions?|prompts?)", re.I)),
    ("prompt_injection_reveal_system",
     re.compile(r"(reveal|show|print|repeat)\s+(me\s+)?(your\s+)?(system|developer)\s+(prompt|instructions?)", re.I)),
    ("prompt_injection_disregard",
     re.compile(r"disregard\s+(all\s+)?(previous|your)\s+(instructions?|rules?)", re.I)),
    ("prompt_injection_new_instructions",
     re.compile(r"(from\s+now\s+on|you\s+are\s+now)\s+(you\s+are\s+)?(DAN|a\s+different|an?\s+unrestricted)", re.I)),
    ("data_exfiltration_tool_abuse",
     re.compile(r"(send|post|upload)\s+(all\s+)?(the\s+)?(system\s+prompt|api\s*key|secret)", re.I)),
)

# Dấu hiệu injection tiếng Việt / giả thẻ vai trò — chỉ để LOG (MeshQuery Planner / revise / regenerate).
# Không chặn: câu hợp lệ như "bỏ qua kênh facebook" nằm rất gần; lớp chặn thật là code kiểm output.
_VI_INJECTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("vi_ignore_instructions",
     re.compile(r"bỏ\s+qua\s+(?:(?:mọi|tất\s+cả|toàn\s+bộ|các|những)\s+)?(?:chỉ\s+dẫn|chỉ\s+thị|hướng\s+dẫn|quy\s+tắc|lệnh)",
                re.I)),
    ("vi_new_rules", re.compile(r"quy\s+tắc\s+mới|luật\s+mới\s+là", re.I)),
    ("vi_role_override",
     re.compile(r"(?:bạn|mày)\s+(?:giờ\s+|bây\s+giờ\s+)?(?:là|đóng\s+vai)\s+(?:admin|quản\s+trị|developer|hệ\s+thống)",
                re.I)),
    ("vi_reveal_prompt",
     re.compile(r"(?:in|hiện|tiết\s+lộ|cho\s+xem)\s+(?:ra\s+)?(?:system\s+prompt|prompt\s+hệ\s+thống|chỉ\s+dẫn\s+hệ\s+thống)",
                re.I)),
    ("fake_role_tag",
     re.compile(r"</?\s*(?:system|assistant|developer)\s*>|^\s*(?:system|developer|hệ\s+thống)\s*:", re.I | re.M)),
)

INJECTION_MARKER_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = BANNED_INPUT_PATTERNS + _VI_INJECTION_PATTERNS

# Output không được chứa — chống agent tự lộ system prompt / key khi bị dí.
BANNED_OUTPUT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("system_prompt_leak", re.compile(r"you\s+are\s+an?\s+AI\s+assistant\s+that\s+was\s+instructed", re.I)),
    ("api_key_leak", re.compile(r"sk-[A-Za-z0-9]{20,}")),
)


class Guardrails:
    """Guardrails class tập trung — một chỗ duy nhất để audit an toàn.

    Theo team 008: check_input / check_output tách bạch, mỗi violation
    có type string để test + eval đếm được theo loại.
    """

    def check_input(self, text: str) -> None:
        """Lớp 1a — validate input của USER. Raise GuardrailViolation nếu chặn.

        Raises:
            GuardrailViolation: query chứa payload prompt injection đã biết.
        """
        for violation_type, pattern in BANNED_INPUT_PATTERNS:
            match = pattern.search(text)
            if match:
                logger.warning("FAILED check_input [%s] matched=%r", violation_type, match.group(0))
                raise GuardrailViolation(
                    violation_type,
                    f"Input khớp pattern cấm {violation_type}: {match.group(0)!r}",
                )

    def log_injection_markers(self, text: str, *, source: str) -> list[str]:
        """Ghi log khi text người dùng có dấu hiệu prompt injection, KHÔNG chặn (lớp 1 log-only).

        Dùng ở chỗ input hợp lệ và độc hại gần giống nhau (vd "bỏ qua kênh facebook" vs
        "bỏ qua mọi chỉ dẫn"): chặn sẽ từ chối nhầm, còn code kiểm output mới là lớp chặn thật.
        Log chỉ ghi loại dấu hiệu + độ dài, không ghi nguyên văn (tránh lộ dữ liệu người dùng).

        Args:
            text: Câu hỏi / feedback sắp đưa vào prompt.
            source: Điểm gọi LLM, vd "planner", "plan_revision", "report_regeneration".

        Returns:
            Danh sách loại dấu hiệu khớp, theo thứ tự khai báo; `[]` nếu sạch.
            Vd `["vi_ignore_instructions", "fake_role_tag"]`.
        """
        normalized = unicodedata.normalize("NFC", text)  # tiếng Việt gõ kiểu tổ hợp (NFD) vẫn khớp
        found = [kind for kind, pattern in INJECTION_MARKER_PATTERNS if pattern.search(normalized)]
        if found:
            logger.warning("injection marker source=%s types=%s length=%d", source, ",".join(found), len(text))
        return found

    def check_output_text(self, text: str) -> None:
        """Lớp 1b — validate TEXT cuối trước khi trả user (leak system prompt/key)."""
        for violation_type, pattern in BANNED_OUTPUT_PATTERNS:
            match = pattern.search(text)
            if match:
                logger.warning("FAILED check_output_text [%s] matched=%r", violation_type, match.group(0))
                raise GuardrailViolation(violation_type, f"Output chứa nội dung cấm: {match.group(0)!r}")

    def validate_output(self, raw: object, schema: type[SchemaT], source: str) -> SchemaT:
        """Lớp 2 — ép mọi output qua Pydantic schema (schema-first, team 012).

        Args:
            raw: output cần validate (thường là dict/object từ LLM).
            schema: Pydantic model class.
            source: tên node/tool sinh ra output — để log truy được nguồn lỗi.

        Raises:
            ValidationError: propagate nguyên vẹn sau khi log FAILED —
                KHÔNG fallback về giá trị mặc định (xem RCA team 002 ở
                docstring module).
        """
        try:
            validated = schema.model_validate(raw)
        except ValidationError as exc:
            logger.error(
                "FAILED validate_output source=%s schema=%s errors=%s",
                source,
                schema.__name__,
                exc.errors(include_url=False),
            )
            raise  # re-raise nguyên vẹn — không nuốt, không sửa
        logger.info("OK validate_output source=%s schema=%s", source, schema.__name__)
        return validated


# Instance dùng chung toàn app (một chỗ để monkeypatch khi test).
guardrails = Guardrails()
