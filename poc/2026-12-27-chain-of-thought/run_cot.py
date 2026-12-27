"""act_eval with a short chain of thought added to the Planner prompt. src/ is not changed: the prompt and the reader are patched here.

Usage: python run_cot.py run --dataset … --mode live --llm-cache readwrite --repeats 2 --only … --output …     (always 1 worker: act_eval's
own workers are new processes without the patch, so run several of these side by side instead)
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "eval" / "ar12")]
sys.stdout.reconfigure(encoding="utf-8")
import act_eval  # noqa: E402

from src.agents import planner, planner_code_decides  # noqa: E402

THINK = """Suy nghĩ trước khi trả lời: khoá ĐẦU TIÊN của JSON object luôn là `reasoning`, một chuỗi tối đa 60 từ, đi lần lượt:
(1) câu hỏi muốn biết đại lượng nào, có phải một metric đã đăng ký không; (2) kỳ nào được ghi trong câu; (3) kênh nào được lấy hoặc loại;
(4) hệ thống có trả lời được đúng điều được hỏi không, hay còn thiếu thông tin. Sau đó điền các khoá còn lại cho khớp với `reasoning`.
Các ví dụ không ghi `reasoning` cho gọn, câu trả lời của bạn vẫn phải có."""

_build, _relocate, seen = planner._system_prompt, planner_code_decides._relocate_misplaced_fields, [0, 0]


async def with_thinking(*args, **kwargs):
    return f"{await _build(*args, **kwargs)}\n\n{THINK}"


def without_thinking(content: str) -> str:
    try:
        data = json.loads(content)
    except ValueError:
        return _relocate(content)
    seen[0] += 1
    if isinstance(data, dict) and data.pop("reasoning", None):
        seen[1] += 1
        content = json.dumps(data, ensure_ascii=False)
    return _relocate(content)


planner._system_prompt, planner_code_decides._relocate_misplaced_fields = with_thinking, without_thinking
act_eval.main()
print(f"answers with reasoning: {seen[1]}/{seen[0]}")
