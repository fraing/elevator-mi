"""V0.5 Service 시장 (2026-12-14) 검사: 기준일 유지관리 대수.

원본 정제 파일(data/processed/installations_clean.csv.gz, 승강기 1대 = 1행)에서 다시 센 값과
대시보드 큐브(data/public/base_cube.json)·metadata.service·reconciliation.service가 일치하는지 본다.

1) 운행중 대수 = 고유번호 수 (중복 없음)
2) Top 10 = 미상 제외 표준 업체명 대수 순, 나머지 = 기타, 공란 = 미상
3) 업체별 대수·전체 = Top 10 + 기타 + 미상
4) 세그먼트·지역별 업체 대수, 각 필터 안 합계 = 같은 필터 전체(분모에 기타·미상 포함)
5) 제조사 선택과 무관하게 분모 불변 (큐브 열에 maker 필터를 걸지 않는 계약 확인)

실행: python tests/test_service.py  (빌드 후)
"""
import json
import os
import sys
from collections import Counter, defaultdict

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P = lambda *a: os.path.join(ROOT, *a)  # noqa: E731
fails = []


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f" · {detail}"))
    if not ok:
        fails.append(name)


meta = json.load(open(P("data", "public", "metadata.json"), encoding="utf-8"))
cube = json.load(open(P("data", "public", "base_cube.json"), encoding="utf-8"))
recon = json.load(open(P("data", "processed", "reconciliation.json"), encoding="utf-8"))
D = meta["dims"]
svc, rsvc = meta["service"], recon["service"]

inst = pd.read_csv(P("data", "processed", "installations_clean.csv.gz"), dtype=str, keep_default_na=False,
                   usecols=["승강기고유번호", "승강기상태", "표준 업체명", "시도", "건물용도 세그먼트"])
run = inst[(inst["승강기상태"] == "운행중") & (inst["승강기고유번호"] != "")]

# 1) 고유번호 1회
check("운행중 고유번호 중복 없음", run["승강기고유번호"].is_unique, int(run["승강기고유번호"].duplicated().sum()))
check(f"운행중 대수 {len(run):,} = metadata.service.running", len(run) == svc["running"], svc["running"])

# 2) Top 10 + 기타 + 미상
vc = run["표준 업체명"].value_counts()
named = vc.drop("미상", errors="ignore")
top = list(named.index[:10])
check("Top 10 = 미상 제외 대수 순", D["maint"] == top + ["기타", "미상"], D["maint"])
check("표준 업체 수(미상 제외)", svc["std_companies"] == len(named), (svc["std_companies"], len(named)))
group = lambda n: n if n in top else ("미상" if n == "미상" else "기타")  # noqa: E731
exp = Counter(group(n) for n in run["표준 업체명"])
check("기타 업체 수", svc["other"]["companies"] == len(named) - 10, svc["other"])
check("기타 대수", svc["other"]["units"] == exp["기타"], (svc["other"]["units"], exp["기타"]))
check("미상 대수", svc["unknown"]["units"] == exp["미상"], (svc["unknown"]["units"], exp["미상"]))
for t in svc["top"]:
    check(f"Top 업체 {t['name']} {t['units']:,}", t["units"] == exp[t["name"]], exp[t["name"]])

# 3) 큐브 집계
cols = cube["columns"]
rows = list(zip(*[cube["data"][c] for c in cols]))
ix = {c: i for i, c in enumerate(cols)}
RUN = D["status"].index("운행중")
by = Counter()
by_seg, by_rg = defaultdict(Counter), defaultdict(Counter)
for r in rows:
    if r[ix["status"]] != RUN:
        continue
    m = D["maint"][r[ix["maint"]]]
    by[m] += r[ix["n"]]
    by_seg[D["bseg"][r[ix["bseg"]]]][m] += r[ix["n"]]
    by_rg[D["region"][r[ix["region"]]]][m] += r[ix["n"]]
check("큐브 업체별 대수 = 원본 재집계", dict(by) == dict(exp), {k: (by[k], exp[k]) for k in exp if by[k] != exp[k]})
check("전체 = Top 10 + 기타 + 미상 (큐브)", sum(by.values()) == len(run), sum(by.values()))
check("reconciliation 검산", rsvc["check"]["top_plus_other_plus_unknown"] == rsvc["check"]["running"] == len(run), rsvc["check"])

# 4) 세그먼트·지역 필터 안 합계 = 같은 필터 전체
seg_exp = run.groupby("건물용도 세그먼트").size()
for s in D["bseg"]:
    tot = sum(by_seg[s].values())
    check(f"세그먼트 {s}: 업체 합 {tot:,} = 전체 {int(seg_exp.get(s, 0)):,}", tot == int(seg_exp.get(s, 0)))
    want = Counter(group(n) for n in run.loc[run["건물용도 세그먼트"] == s, "표준 업체명"])
    check(f"세그먼트 {s}: 업체별 = 원본", dict(by_seg[s]) == dict(want))
    check(f"세그먼트 {s}: reconciliation by_segment", all(rsvc["by_segment"][m][s] == by_seg[s][m] for m in D["maint"]))
rg_exp = run.groupby("시도").size()
bad_rg = [rg for rg in by_rg if sum(by_rg[rg].values()) != int(rg_exp.get(rg if rg != "미상" else "", rg_exp.get(rg, 0)))]
check("지역별 업체 합 = 지역 전체", not bad_rg, bad_rg)

# 5) 분모 계약: 업체 점유율 분모는 maker 필터를 쓰지 않음 → 제조사별 운행 대수 합 = 전체
mk_sum = sum(r[ix["n"]] for r in rows if r[ix["status"]] == RUN)
check("제조사 선택 전후 분모 동일 (전체 운행 대수)", mk_sum == len(run), mk_sum)

# 진단 값
check("업체명 아닌 표기 진단 = 원본", all(svc["non_company_hints"]["values"][k] == int(vc.get(k, 0)) for k in svc["non_company_hints"]["values"]))
check("단일 스냅샷 미제공 항목 3종 확인 필요", [u["status"] for u in svc["unavailable"]] == ["확인 필요"] * 3)

print("ALL MATCH" if not fails else f"{len(fails)} FAIL")
sys.exit(1 if fails else 0)
