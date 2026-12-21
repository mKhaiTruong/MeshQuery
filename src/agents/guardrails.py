"""Injection markers (input, log-only) + banned output patterns: one place to audit.

- ``guardrails.log_injection_markers`` logs prompt-injection signs in user text before it reaches a
  prompt (Planner, plan revision, report regeneration). It never blocks: valid input like
  "bỏ qua kênh facebook" sits too close to "bỏ qua mọi chỉ dẫn"; the real block is code checking output.
- ``BANNED_OUTPUT_PATTERNS`` is what ``pipeline_monitor.inspect_output`` scans for in text about to reach a user.
"""

from __future__ import annotations

import logging
import re
import unicodedata

logger = logging.getLogger("ai20k.guardrails")


# Dấu hiệu prompt injection tiếng Anh phổ biến — chỉ để LOG (như bản tiếng Việt bên dưới).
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
    """Log-only input guard; each marker has a type string so tests and eval can count by kind."""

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


# Instance dùng chung toàn app (một chỗ để monkeypatch khi test).
guardrails = Guardrails()
