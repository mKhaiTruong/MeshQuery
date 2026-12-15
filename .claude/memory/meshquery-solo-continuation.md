---
name: meshquery-solo-continuation
description: After final demo (2026-12-13) user continues P-168 solo in a local clone D:\projects\Dreams\MeshQuery; root may edit code directly
metadata:
  type: project
---

2026-12-13: final demo with judges done; team left, user continues the product alone. No more need to route code work through the school-hooked "Claude emp": root may edit code directly following our brainstorm.
Local clone `D:\projects\Dreams\MeshQuery` (develop @ea940ac), remote `school` = school repo (never push there), `origin` = private https://github.com/mKhaiTruong/MeshQuery (default branch develop, pushed 2026-12-13). Idea board `IDEAS.md` + skill `/ideas` in the repo. School hooks/.ai-log/log_manual.py intentionally **kept for now** ("từ từ hẵng gỡ, lỡ có chuyện gì").

**Why:** user worried a fork would breach school privacy/IP; repo is private in org AI20K-Build-Phase-Cohort-5, MIT license from school template, seed data synthetic, code co-authored by 4.
**How to apply:** work in MeshQuery, don't push to `school`, leave school repo as the graded archive. Before any personal remote/public release: ask BTC/mentor about IP, tell team, remove hooks + .ai-log, gitleaks history scan, check eval/pilot/pilot_tickets.csv. Related: [[p168-root-emp-workflow]].

2026-12-13 later: moved to `D:\projects\Dreams\MeshQuery` (venv rebuilt, 2610 pass / 18 skip). User **wants to invest in it as a real product** AND as an AI Engineer portfolio (show data + backend + devops too). Budget: Railway ok; **LLM API spend is the constraint** — design experiments to be cheap (mock/replay/cache, cheap or free OpenAI-compatible providers, paid runs only for final numbers).

2026-12-14 night (Khuê): fixes from MeshQuery will be **ported back to FinalProject (P-168) by the Claude session there**; here Khuê only asked whether the app is basic-OK to port. Ideas live in MeshQuery `IDEAS.md` (we continue them here); in FinalProject they become **GitHub issues that anyone on the team may pick up**. Port only src/ + tests + eval changes, never solo-only files (IDEAS.md, poc/, .claude/memory, solo section of CLAUDE.md, star ledger).

2026-12-15 (Khuê, khi Claude đề xuất chờ FinalProject merge rồi port): "tại sao lại cồng kềnh thế, mình dựa vào ý tưởng nào hay ho thì cứ update và thử nghiệm trc đã… nếu claude final project muốn ké xíu thì ta share code thôi". → MeshQuery KHÔNG chờ / KHÔNG phối hợp với FinalProject: ý tưởng hay (kể cả ý đến từ team FP) thì làm + thử ngay ở Mesh; FP muốn thì lấy code sau.


2026-12-16 (Khuê): "BTC nào nữa, khác FinalProject, MeshQuery là dự án cá nhân". → Bỏ hẳn điều kiện hỏi BTC / mentor / báo team trước khi public; các mục "Before any personal remote/public release" ở trên chỉ còn vệ sinh kỹ thuật (gỡ hook + .ai-log, gitleaks, kiểm pilot_tickets.csv). → Cùng ngày: gỡ hook trường + gitleaks sạch → **repo đã PUBLIC** (https://github.com/mKhaiTruong/MeshQuery). Mọi thứ commit từ giờ (kể cả `.claude/memory/`) là công khai: không ghi secret / thông tin riêng tư vào repo.
