"""Score the rule alone on the locked exam, $0. ``--show`` prints the questions it got wrong: only after the rule is final."""

import argparse
import hashlib
from pathlib import Path

import yaml

from src.agents.planner_guards import run_pre_llm_guards
from src.agents.planner_guards.out_of_scope import out_of_scope_issue
from src.agents.question_aliases import normalize_question

HERE = Path(__file__).parent


def main() -> None:
    """Print how many outside questions are refused and how many inside ones are refused by mistake."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--show", action="store_true")
    show = parser.parse_args().show
    raw = (HERE / "blind.yaml").read_bytes()
    assert hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest() == (HERE / "blind.sha256").read_text().strip(), "the exam changed after it was locked"
    exam = yaml.safe_load(raw)
    for kind, questions in exam.items():
        texts = {q: normalize_question(q) for q in questions}
        new = {q for q, text in texts.items() if out_of_scope_issue(text)}
        every = {q for q, text in texts.items() if (issue := run_pre_llm_guards(text)) and issue.status == "unsupported"}
        print(f"{kind}: {len(questions)} questions, refused by the new rule {len(new)}, by any rule {len(every)}")
        if show:
            for q in questions:
                if (q in every) != (kind == "outside"):
                    print("   ", "new rule" if q in new else "older rule" if q in every else "no rule", "|", q)


if __name__ == "__main__":
    main()
