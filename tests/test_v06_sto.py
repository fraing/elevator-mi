"""V0.6 경쟁사·STO 검산 (2026-12-15).
건물당 호기수 구간 차원(bunits)이 세그먼트 판정과 맞는지, 큐브 합계가 기준일·이벤트 대조값과 같은지 확인한다.
실행: python tests/test_v06_sto.py  (data/public, data/processed/reconciliation.json 필요)"""
import json, os, sys
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PUB = os.path.join(ROOT, "data", "public")
M = json.load(open(os.path.join(PUB, "metadata.json"), encoding="utf-8"))
B = json.load(open(os.path.join(PUB, "base_cube.json"), encoding="utf-8"))
E = json.load(open(os.path.join(PUB, "events_cube.json"), encoding="utf-8"))
R = json.load(open(os.path.join(ROOT, "data", "processed", "reconciliation.json"), encoding="utf-8"))
D = M["dims"]
fails = 0


def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + (f" {detail}" if detail != "" else ""))
    fails += 0 if ok else 1


def rows(c):
    d = c["data"]
    for i in range(c["length"]):
        yield {k: d[k][i] for k in c["columns"]}


BU, SP, SEG = D["bunits"], D["speed"], D["bseg"]
check("bunits 라벨", BU == ["1대", "2대", "3~4대", "5~9대", "10대 이상", "주소 없음"], BU)
STO, RUN = SEG.index("STO"), D["status"].index("운행중")
STO_BU = {BU.index("1대"), BU.index("2대")}
STO_SP = {SP.index("60 이하"), SP.index("60 초과~105 이하")}

# 1) 기준일 운행중: 호기수 × 속도 = metadata 대조표, STO = STO 규칙 칸
mat, seg_run, sto_cells, bad = Counter(), Counter(), 0, 0
for r in rows(B):
    if r["status"] != RUN:
        continue
    mat[(r["bunits"], r["speed"])] += r["n"]
    seg_run[r["bseg"]] += r["n"]
    in_cell = r["bunits"] in STO_BU and r["speed"] in STO_SP
    sto_cells += r["n"] if in_cell else 0
    if (r["bseg"] == STO) != in_cell:
        bad += r["n"]
meta_mat = M["building_segment"]["running_bunits_speed"]
same = all(meta_mat[BU[u]][SP[s]] == mat.get((u, s), 0) for u in range(len(BU)) for s in range(len(SP)))
check("운행중 호기수×속도 = metadata.running_bunits_speed", same)
run_total = R["building_segment"]["running"]["total"]
check("호기수×속도 칸 합계 = 운행중 전체", sum(mat.values()) == run_total, f"{sum(mat.values()):,} / {run_total:,}")
OV = M["building_segment"].get("overrides", {}).get("running", 0)  # 2026-12-22 config/segment_overrides.csv 개별 지정 (속도 미상 → STO)
check("STO 규칙 칸 합계 + 개별 지정 = 운행중 STO", sto_cells + OV == R["building_segment"]["running"]["STO"], f"{sto_cells:,} + {OV}")
check("base: STO ⇔ (호기수 ≤2 그리고 속도 ≤105) 예외 = 개별 지정 대수", bad == OV, (bad, OV))

# 2) 이벤트: STO 행은 모두 STO 규칙 칸, 연도×유형×세그먼트 = recon events_by_year (bunits 추가로 합계 불변)
ev_bad, ey, ev_ovr_ok = 0, Counter(), True
for r in rows(E):
    if r["bseg"] == STO and not (r["bunits"] in STO_BU and r["speed"] in STO_SP):
        ev_bad += r["n"]
        ev_ovr_ok = ev_ovr_ok and r["speed"] == SP.index("미상") and r["bunits"] in STO_BU
    ey[(M["months"][r["ym"]][:4], D["kind"][r["kind"]], SEG[r["bseg"]])] += r["n"]
check("events: STO 규칙 칸 밖 STO 행은 개별 지정(속도 미상·호기수 ≤2)뿐", ev_ovr_ok and (ev_bad == 0 or OV > 0), ev_bad)
eby = R["building_segment"]["events_by_year"]
same = all(ey.get((y, k, s), 0) == v for y, kk in eby.items() for k, ss in kk.items() for s, v in ss.items())
check("events 연도×유형×세그먼트 = reconciliation", same)

# 3) 제조사 합계: Top 8 + 기타 + 미상 = 운행 전체 (Competitor 분모)
mk = Counter()
for r in rows(B):
    if r["status"] == RUN:
        mk[r["maker"]] += r["n"]
check("제조사 차원 = Top 8 + 기타 + 미상", len(D["maker"]) == 10 and D["maker"][-2:] == ["기타", "미상"], D["maker"][-2:])
check("운행 제조사 합계 = 운행 전체", sum(mk.values()) == run_total)

# 4) GPT V0.6 검수 추가 인수 조건: 경계값(2/3대, 105/105 초과)·결측
bc = R["building_segment"]["boundary_check"]
check("경계: 호기수 3 중 STO 0", bc["호기수 = 3 · 속도 ≤105 중 STO(0이어야 함)"] == 0, bc)
check("경계: 속도 105 초과 · 호기수 ≤2 중 STO 0", bc["속도 105 초과 · 호기수 ≤2 중 STO(0이어야 함)"] == 0)
check("경계: 호기수 = 2 · 속도 ≤105는 STO 포함", bc["호기수 = 2 · 속도 ≤105 → STO"] > 0, bc["호기수 = 2 · 속도 ≤105 → STO"])
check("경계: 속도 = 105 · 호기수 ≤2는 STO 포함", bc["속도 = 105 · 호기수 ≤2 → STO"] > 0, bc["속도 = 105 · 호기수 ≤2 → STO"])
# 결측: 속도 미상 또는 주소 없음 칸에는 STO가 없다
miss = sum(r["n"] for r in rows(B) if r["status"] == RUN and r["bseg"] == STO and (r["speed"] == SP.index("미상") or r["bunits"] == BU.index("주소 없음")))
check("결측: 속도 미상·주소 없음 중 STO = 개별 지정 대수", miss == OV, (miss, OV))
# metadata 안내 문구 (V0.5 정의 반영)
check("metadata.notice M kit 2019-03-28 기준", "2019-03-28" in M.get("notice", "") and "최신 검사 파일" not in M.get("notice", ""), M.get("notice", "")[:80])

print("ALL MATCH" if not fails else f"{fails} FAIL")
sys.exit(1 if fails else 0)
