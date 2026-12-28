"""Try the rule on every conversation already in the repo and on 1,918 generated phrasings ($0). Run from the repo root."""
import itertools,re,sys,logging,pathlib
sys.stdout.reconfigure(encoding="utf-8"); logging.disable(50); sys.path.insert(0,".")
from src.agents.changed_subject import replace_changed_subject as r
from src.agents.planner_patterns import _strip_accents
# 1. every existing conversation in the repo: which ones does the rule touch?
import yaml
def walk(x):
    if isinstance(x,dict):
        if "q" in x and isinstance(x.get("a"),list): yield "\n".join([str(x["q"]),*map(str,x["a"])])
        for v in x.values(): yield from walk(v)
    elif isinstance(x,list):
        for v in x: yield from walk(v)
    elif isinstance(x,str) and "\n" in x.strip(): yield x.strip()
seen=set()
for p in [*pathlib.Path("eval").rglob("*.y*ml"),*pathlib.Path("poc").rglob("*.y*ml")]:
    if "changed-subject" in str(p): continue
    try: seen|={t for d in yaml.safe_load_all(p.read_text(encoding="utf-8")) for t in walk(d)}
    except Exception as e: print("bỏ qua",p,type(e).__name__)
touched=[(t,r(t)) for t in seen if r(t)!=t]
print(len(seen),"câu nhiều dòng có sẵn, luật đụng vào",len(touched)); [print("  ",repr(a)[:120],"→",repr(b)[:110]) for a,b in touched[:12]]
# 2. generated: every change of mind × every pair, with and without accents
M={"chi phí quảng cáo":"chi phí","doanh thu đối soát":"doanh thu đối soát","doanh thu quy gán quảng cáo":"doanh thu quy gán","ROAS báo cáo":"roas bc","ROAS đối soát":"roas đối soát"}
C=["facebook","google","tiktok","email"]
OPEN=["thôi {}","thôi, {} đi","à thôi {} nhé","nhầm, {}","à nhầm {}","lộn, {} cơ","không, {}","à không, {}","đổi sang {}","thôi đổi sang {}","chuyển qua {} đi","ừm nhầm rồi, {}"]
KEEP=["và {}","không phải {}","thêm {}","trừ {}","{} thì sao","{} cao thế","đừng đổi sang {}","không {}","so với {}","đổi sang {} thì sao?","chưa cần {}","thôi khỏi {}","thôi bỏ {}","không, cả {} nữa","nhầm, không phải {}","thôi không lấy {}"]
good=bad=0; fails=[]
def expect(q,want):
    global good,bad
    for a,b in ((q,want),(_strip_accents(q),_strip_accents(want))):
        got=_strip_accents(r(a)).lower(); ok=got==_strip_accents(b).lower(); good+=ok; bad+=not ok
        if not ok: fails.append((a,r(a)))
for (new,said),old in itertools.product(M.items(),["roas","doanh thu","chi phí quảng cáo","ROAS báo cáo","doanh thu đối soát"]):
    if _strip_accents(new).lower()==_strip_accents(old).lower(): continue
    for o in OPEN: expect(f"{old} facebook tháng 10/2026\n{o.format(said)}",f"{new} facebook tháng 10/2026")
    for k in KEEP: q=f"{old} facebook tháng 10/2026\n{k.format(said)}"; expect(q,q)
for a,b in itertools.permutations(C,2):
    for o in OPEN: expect(f"chi phí quảng cáo {a} tháng 10\n{o.format(b)}\ntháng 10/2026",f"chi phí quảng cáo {b} tháng 10\ntháng 10/2026")
    for k in KEEP: q=f"chi phí quảng cáo {a} tháng 10\n{k.format(b)}"; expect(q,q)
for q in ["so sánh chi phí quảng cáo facebook tháng 9 với tháng 10\nthôi tiktok","chi phí quảng cáo trừ facebook tháng 10\nđổi sang tiktok","chi phí quảng cáo facebook và google tháng 10\nđổi sang tiktok","chi phí quảng cáo tháng 10\nđổi sang tiktok","xu hướng roas theo tháng\nthôi xem chi phí","chi phí và doanh thu tháng 10\nthôi roas báo cáo","chi phí quảng cáo facebook tháng 10\nthôi facebook"]: expect(q,q)
print(good,"đúng,",bad,"sai"); [print("  ",repr(a),"→",repr(b)) for a,b in fails[:14]]
