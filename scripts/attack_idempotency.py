"""Tấn công Idempotency-Key của POST /tickets trên app THẬT đang chạy (12 đòn, tự chấm ✅/❌), $0.

Dựng backend $0 (Planner stub, mọi LLM tắt, key API rỗng → lỡ gọi LLM thật là lỗi chứ không tốn tiền):

    APP_ENV=development AUTH_MODE=jwt AUTH_JWT_SECRET=<chuỗi ngẫu nhiên ≥ 32 ký tự> PLANNER_LLM=stub \\
    OPENAI_API_KEY= OPENROUTER_API_KEY= PLANNER_JUNK_FILTER=0 PLANNER_RAG_ENABLED=0 PLANNER_RAG_EXAMPLES=0 \\
    PLANNER_CASCADE_MODEL= PLANNER_REFUSAL_VERIFIER=0 TICKET_DB_URL= TRACING_ENABLED=0 ALERT_DISCORD_WEBHOOK= \\
    .venv/Scripts/python -m uvicorn src.main:app --port 8011

Đòn A4 (key của user khác) cần manager thứ 2 `mgr_02`: chép catalog/users.yaml ra file tạm, thêm mgr_02 (copy mgr_01),
trỏ AUTH_USERS_FILE tới đó; không có thì A4 bị bỏ qua. Qua BFF: trong web/ chạy `BACKEND_URL=http://127.0.0.1:8011
NEXT_PUBLIC_USE_MOCK=0 npx next dev -p 3011`, rồi đánh vào http://127.0.0.1:3011 (2026-12-21: bắt được BFF bỏ âm thầm
key rỗng → request thành không key).

    python scripts/attack_idempotency.py [base_url=http://127.0.0.1:8011] [flood=1500]
"""

import asyncio
import sys
import time
import uuid

import httpx

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8011"
FLOOD = int(sys.argv[2]) if len(sys.argv) > 2 else 1500
Q = "Tháng 10/2026, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?"
results = []


def check(name, ok, detail=""):
    results.append(ok)
    print(f"{'✅' if ok else '❌'} {name}  {detail}")


async def token(c, user):
    r = await c.post(f"{BASE}/api/v1/auth/login", json={"username": user, "password": "demo123"})
    r.raise_for_status()
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def planner_runs(c, ana):
    snap = (await c.get(f"{BASE}/api/v1/monitor/pipeline", headers=ana)).json()
    return sum(snap.get("planner", {}).values()), snap.get("idempotency", {}).get("replayed", 0)


async def post(c, auth, key=None, body=None, extra=None):
    h = {**auth, **({"Idempotency-Key": key} if key is not None else {}), **(extra or {})}
    return await c.post(f"{BASE}/api/v1/tickets", json=body or {"question": Q}, headers=h)


async def main():
    async with httpx.AsyncClient(timeout=30) as c:
        m1, ana = await token(c, "mgr_01"), await token(c, "ana_all")
        try:
            m2 = await token(c, "mgr_02")
        except httpx.HTTPStatusError:
            m2 = None
        count = lambda auth: c.get(f"{BASE}/api/v1/tickets", headers=auth)  # noqa: E731

        # A1 bấm đúp tuần tự
        p0, _ = await planner_runs(c, ana)
        k = str(uuid.uuid4())
        a, b = await post(c, m1, k), await post(c, m1, k)
        p1, rep = await planner_runs(c, ana)
        check("A1 bấm đúp: cùng ticket, Planner 1 lần",
              a.status_code == b.status_code == 200 and a.json()["ticket"]["ticket_id"] == b.json()["ticket"]["ticket_id"]
              and b.headers.get("idempotent-replayed") == "true" and p1 - p0 == 1,
              f"status={a.status_code},{b.status_code} planner+={p1 - p0} replayed={rep}")

        # A2 bão 30 request đồng thời cùng key
        k = str(uuid.uuid4())
        p0, _ = await planner_runs(c, ana)
        rs = await asyncio.gather(*[post(c, m1, k) for _ in range(30)])
        ids = {r.json()["ticket"]["ticket_id"] for r in rs if r.status_code == 200}
        p1, _ = await planner_runs(c, ana)
        replayed = sum(r.headers.get("idempotent-replayed") == "true" for r in rs)
        check("A2 30 request đồng thời: 1 ticket, Planner 1 lần",
              all(r.status_code == 200 for r in rs) and len(ids) == 1 and p1 - p0 == 1 and replayed == 29,
              f"codes={sorted({r.status_code for r in rs})} ids={len(ids)} planner+={p1 - p0} replayed={replayed}")

        # A3 cùng key, đổi body (đổi câu / chỉ đổi priority / thêm khoảng trắng)
        for label, body in [("đổi câu", {"question": Q + " Kênh Facebook."}),
                            ("đổi priority", {"question": Q, "priority": "high"}),
                            ("thêm khoảng trắng", {"question": Q + "  "})]:
            r = await post(c, m1, k, body)
            check(f"A3 cùng key + {label} → 422 (không lộ / không ghi đè)",
                  r.status_code == 422 and r.json().get("code") == "invalid_request", f"status={r.status_code}")

        # A4 user khác dùng lại key của mgr_01 → không được thấy ticket của mgr_01
        if m2 is None:
            print("⏭ A4 bỏ qua: không có user mgr_02 (xem docstring)")
        else:
            r = await post(c, m2, k)
            check("A4 mgr_02 dùng key của mgr_01 → ticket MỚI của mgr_02",
                  r.status_code == 200 and r.json()["ticket"]["ticket_id"] not in ids
                  and r.json()["ticket"]["created_by"] == "mgr_02" and "idempotent-replayed" not in r.headers,
                  f"status={r.status_code} created_by={r.json().get('ticket', {}).get('created_by')}")

        # A5 key rác: không bao giờ 500, không chạy Planner
        p0, _ = await planner_runs(c, ana)
        bad = ["", "1234567", "x" * 129, "a b c d e f", "../../etc/passwd", "' OR 1=1 --", "<script>x</script>",
               "%00%00%00%00%00", "x" * 10_000]
        codes = []
        for key in bad:
            try:
                codes.append((await post(c, m1, key)).status_code)
            except httpx.HTTPError as e:
                codes.append(type(e).__name__)
        raw = httpx.Request("POST", f"{BASE}/api/v1/tickets", json={"question": Q},
                            headers=[*((k.encode(), v.encode()) for k, v in m1.items()), (b"Idempotency-Key", "kh\xf4ng-d\xe2u-latin1".encode("latin-1"))])
        codes.append((await c.send(raw)).status_code)
        p1, _ = await planner_runs(c, ana)
        check("A5 10 key rác (rỗng, ngắn, dài 10KB, SQLi, path, XSS, latin-1) → 4xx, 0 Planner",
              all(isinstance(x, int) and 400 <= x < 500 for x in codes) and p1 == p0, f"codes={codes} planner+={p1 - p0}")

        # A6 tên header khác hoa / thường
        k = str(uuid.uuid4())
        a = await post(c, m1, None, extra={"idempotency-key": k})
        b = await post(c, m1, None, extra={"IDEMPOTENCY-KEY": k})
        check("A6 header không phân biệt hoa / thường",
              a.json()["ticket"]["ticket_id"] == b.json()["ticket"]["ticket_id"], f"replayed={b.headers.get('idempotent-replayed')}")

        # A7 gửi 2 header Idempotency-Key khác nhau trong 1 request
        k1, k2 = str(uuid.uuid4()), str(uuid.uuid4())
        req = httpx.Request("POST", f"{BASE}/api/v1/tickets", json={"question": Q},
                            headers=[*m1.items(), ("Idempotency-Key", k1), ("Idempotency-Key", k2)])
        r = await c.send(req)
        r1, r2 = await post(c, m1, k1), await post(c, m1, k2)
        hits = [x.headers.get("idempotent-replayed") == "true" for x in (r1, r2)]
        check("A7 2 header trùng tên: không 500, nhớ đúng 1 key (không mập mờ)",
              r.status_code in (200, 422) and (r.status_code == 422 or sum(hits) == 1),
              f"status={r.status_code} replay k1,k2={hits}")

        # A8 key trong body lỗi schema rồi gửi lại body đúng
        k = str(uuid.uuid4())
        a = await post(c, m1, k, {"question": ""})
        b = await post(c, m1, k)
        check("A8 lần đầu body sai schema (422) → lần sau cùng key tạo bình thường",
              a.status_code == 422 and b.status_code == 200 and "idempotent-replayed" not in b.headers,
              f"status={a.status_code},{b.status_code}")

        # A9 Analyst gửi header → vẫn 403, không tạo slot
        r = await post(c, ana, str(uuid.uuid4()))
        check("A9 Analyst + key → 403", r.status_code == 403, f"status={r.status_code}")

        # A10 không token + key → 401
        r = await post(c, {}, str(uuid.uuid4()))
        check("A10 không token + key → 401", r.status_code == 401, f"status={r.status_code}")

        # A11 lũ 1500 key khác nhau (50 song song): server vẫn sống, mỗi key 1 ticket
        before = len((await count(m1)).json())
        t0, sem = time.perf_counter(), asyncio.Semaphore(50)

        async def one():
            async with sem:
                return (await post(c, m1, str(uuid.uuid4()))).status_code

        codes = await asyncio.gather(*[one() for _ in range(FLOOD)])
        dt = time.perf_counter() - t0
        after = len((await count(m1)).json())
        check(f"A11 lũ {FLOOD} key mới: toàn 200, đủ {FLOOD} ticket", set(codes) == {200} and after - before == FLOOD,
              f"codes={sorted(set(codes))} tickets+={after - before} {FLOOD / dt:.0f} req/s")

        # A12 replay sau lũ: key ở A1 vẫn nhớ
        r = await post(c, m1, None, extra={"Idempotency-Key": rs[0].request.headers["idempotency-key"]})
        check("A12 key cũ (A2) vẫn trả ticket cũ sau lũ", r.headers.get("idempotent-replayed") == "true"
              and r.json()["ticket"]["ticket_id"] in ids)

    print(f"\n{sum(results)}/{len(results)} đòn chặn được")


asyncio.run(main())
