"""건물용도별 물량 세그먼트 (V0.6·V0.7, 2026-12-14) 검사.

1) 판정 함수 단위 사례 (원천 파일 없이 실행)
2) 원천 대·소분류 전 조합 매핑 확인 (설치 CSV·설치정보 API가 있으면)
3) 빌드 결과: 전체 = APT + APT外 + STO + 확인 필요, V0.7 검산 기준(운행중 836,876 · 7월 NI 1,403(V0.5 검수 유형별 보존, 이전 1,397) · RM 1,219 · M kit 831, 2026-12-15 MOD 개편: NI·RM, 6월까지 적격 수시 있던 ID 제외 · 변경 전 785)

실행: python tests/test_building_segment.py
"""
import json
import os
import sys

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_live_data as B  # noqa: E402

P = lambda *a: os.path.join(ROOT, *a)  # noqa: E731
fails = []


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f" · {detail}"))
    if not ok:
        fails.append(name)


# ---- 1) 판정 사례 ----
# STO = 건물당 호기수 ≤ 2 그리고 속도 ≤ 105 m/min (용도 무관). 나머지 중 공동주택 = APT, 그 밖의 확인된 용도 = APT外
cases = [
    # (대, 소, 호기수, 속도 m/min, 기대 세그먼트, 기대 사유)
    ("공동주택", "분양", 2, 60, "STO", "STO 조건 충족"),                 # 소규모 공동주택(다세대형)도 STO
    ("단독주택", "다가구주택", 1, 60, "STO", "STO 조건 충족"),
    ("제1종근린생활시설", "기타", 2, 105, "STO", "STO 조건 충족"),         # 경계값 105 포함
    ("제2종근린생활시설", "기타", 3, 60, "APT外", "그 밖의 확인된 용도"),   # 호기수 3 → STO 아님
    ("제2종근린생활시설", "기타", 1, 120, "APT外", "그 밖의 확인된 용도"),  # 속도 초과 → STO 아님
    ("공동주택", "분양", 40, 150, "APT", "공동주택"),                     # 일반 공동주택
    ("공동주택", "공공임대(LH공사 시영 SH공사 등)", 2, 150, "APT", "공동주택"),
    ("업무시설", "기타", 6, 150, "APT外", "그 밖의 확인된 용도"),          # 기타 확인된 용도
    ("기타", "기타(육교, 지하도 등)", 4, 60, "확인 필요", "용도 미매핑"),  # 설치정보 API 별칭: GPT 검수대로 매핑 미추가(원천 동일성 확인 필요)
    ("기타", "기타(육교, 지하도 등)", 1, 60, "STO", "STO 조건 충족"),
    ("공동주택", "분양", 2, None, "확인 필요", "STO 판정 불가 · 속도 없음"),
    ("공동주택", "분양", 9, None, "APT", "공동주택"),                     # 호기수 > 2면 속도 없어도 STO 아님
    ("업무시설", "기타", None, 60, "확인 필요", "STO 판정 불가 · 건물 주소 없음"),
    ("", "", 5, 60, "확인 필요", "용도 결측"),                           # 미상
    ("", "", 1, 60, "STO", "STO 조건 충족"),                              # 용도가 없어도 STO 조건은 판정
    ("오피스텔", "기타", 10, 60, "확인 필요", "용도 미매핑"),
]
seg, why = B.building_segment([c[0] for c in cases], [c[1] for c in cases], [c[2] for c in cases], [c[3] for c in cases])
for c, s_, w in zip(cases, seg, why):
    check(f"판정 {c[0] or '(결측)'}/{c[1] or '(결측)'}/{c[2]}대/{c[3]} → {c[4]}", B.SEG_LABELS[s_] == c[4] and B.SEG_REASONS[w] == c[5],
          (B.SEG_LABELS[s_], B.SEG_REASONS[w]))
key = B.building_key(["서울특별시 마포구 창전로 35  (창전동)", "서울특별시 마포구 창전로 35 (창전동, 래미안)", ""])
check("건물 키: 괄호·공백 정규화", key[0] == key[1] == "서울특별시 마포구 창전로 35" and key[2] == "", list(key))

# ---- 2) 원천 조합이 모두 매핑에 있는지 ----
segmap = pd.read_csv(P("config", "building_segment_mapping.csv"), dtype=str, keep_default_na=False, encoding="utf-8-sig")
btmap = pd.read_csv(P("config", "building_type_mapping.csv"), dtype=str, keep_default_na=False, encoding="utf-8-sig")
keys = set(zip(segmap["건물용도(대)"], segmap["건물용도(소)"]))
check("세그먼트 매핑 ⊇ 건물용도 매핑", set(zip(btmap["건물용도(대)"], btmap["건물용도(소)"])) <= keys)
check("비STO 세그먼트 값", set(segmap["비STO 세그먼트"]) <= {"APT", "APT外"}, set(segmap["비STO 세그먼트"]))
api = P("data", "api_staging", "install_records.csv.gz")
if os.path.exists(api):
    A = pd.read_csv(api, dtype=str, keep_default_na=False)
    miss = set(zip(A["buldPrposLclas"].str.strip(), A["buldPrposSclas"].str.strip())) - keys
    check("설치정보 API 미매핑 = 알려진 별칭 1조합뿐", miss <= {("기타", "기타(육교, 지하도 등)")}, miss)

# ---- 3) 빌드 결과 ----
pub, rec = P("data", "public", "metadata.json"), P("data", "processed", "reconciliation.json")
if not (os.path.exists(pub) and os.path.exists(rec)):
    print("빌드 결과 없음 → 3) 건너뜀")
else:
    M = json.load(open(pub, encoding="utf-8"))
    R = json.load(open(rec, encoding="utf-8"))["building_segment"]
    check("dims.bseg 순서", M["dims"]["bseg"] == ["APT", "APT外", "STO", "확인 필요"], M["dims"].get("bseg"))
    run = R["running"]
    check("운행중 836,876 = APT+APT外+STO+확인 필요", run["total"] == 836876 and sum(run[k] for k in R["order"]) == 836876, run)
    srcs = R["running_by_source"]
    check("원천 조합별 합 = 운행중", sum(r["units"] for r in srcs) == 836876)
    check("운행중 용도 미매핑 0", "용도 미매핑" not in R["running_check_by_reason"], R["running_check_by_reason"])
    check("확인 필요 = 사유 합", sum(R["running_check_by_reason"].values()) == run["확인 필요"], R["running_check_by_reason"])
    # 대표 사례: 원천 조합별 세그먼트 구성
    def seg_of(a, b):
        return {r["segment"] for r in srcs if r["대"] == a and r["소"] == b}
    check("공동주택>분양 = APT·STO(·확인 필요)", {"APT", "STO"} <= seg_of("공동주택", "분양") and "APT外" not in seg_of("공동주택", "분양"))
    check("단독주택>다가구주택 ⊂ STO·APT外", seg_of("단독주택", "다가구주택") <= {"STO", "APT外", "확인 필요"})
    check("업무시설>기타에 APT 없음", "APT" not in seg_of("업무시설", "기타"))
    bc = R["boundary_check"]
    check("경계값: 호기수 3·속도 105 초과는 STO 0대", bc["호기수 = 3 · 속도 ≤105 중 STO(0이어야 함)"] == 0 and bc["속도 105 초과 · 호기수 ≤2 중 STO(0이어야 함)"] == 0, bc)
    check("경계값: 호기수 2·속도 105 포함", bc["호기수 = 2 · 속도 ≤105 → STO"] > 0 and bc["속도 = 105 · 호기수 ≤2 → STO"] > 0, bc)
    us = R["running_units_speed"]
    check("STO = 호기수≤2·속도≤105", us["호기수 ≤2 · 속도 ≤105"] == run["STO"], (us, run["STO"]))
    # 7월 (V0.7 검산 기준)
    jul = R["events_by_month_recent"].get("2026-07")
    if jul:
        for k, want in (("NI", 1403), ("RM", 1219), ("MOD_M", 831)):
            got = sum(jul[k].values())
            check(f"2026-07 {k} {want:,} = 세그먼트 합", got == want, jul[k])
    # 이벤트 큐브: 세그먼트를 빼고 합치면 기존 차원 합과 같고, 세그먼트 합 = 전체
    E = json.load(open(P("data", "public", "events_cube.json"), encoding="utf-8"))
    D, K = E["data"], M["dims"]
    tot = {}
    for i in range(E["length"]):
        key = (K["kind"][D["kind"][i]], K["bseg"][D["bseg"][i]])
        tot[key] = tot.get(key, 0) + D["n"][i]
    for k in ("NI", "RM", "MOD_M"):
        allk = sum(v for (kk, _), v in tot.items() if kk == k)
        check(f"events {k} 세그먼트 합 = 전체", allk == sum(tot.get((k, s), 0) for s in R["order"]))
    # M kit 7월: 속성(건물용도·세그먼트)이 같은 원천에서 왔는지 — 대분류와 세그먼트가 서로 모순되지 않는다
    bad = 0
    ym = M["months"].index("2026-07") if "2026-07" in M["months"] else None
    for i in range(E["length"]):
        if ym is None or D["ym"][i] != ym:
            continue
        bt, sg = K["btype"][D["btype"][i]], K["bseg"][D["bseg"][i]]
        sp = K["speed"][D["speed"][i]]
        if sg == "STO" and sp not in ("60 이하", "60 초과~105 이하"): bad += D["n"][i]       # STO는 속도 ≤105만
        elif sg == "APT" and bt != "공동주택": bad += D["n"][i]                           # APT는 공동주택만
        elif sg == "APT外" and bt in ("공동주택", "미상"): bad += D["n"][i]
    check("2026-07 이벤트 건물용도·속도↔세그먼트 일관", bad == 0, bad)
    api_info = json.load(open(rec, encoding="utf-8")).get("api_install", {})
    src = (api_info.get("inspect_mkit") or {}).get("attr_source")
    if src:
        check("2026-07 M kit 속성 원천 = 스냅샷 + 설치 API", sum(src.values()) == 831, src)

print("ALL MATCH" if not fails else f"{len(fails)} FAIL: {fails}")
sys.exit(1 if fails else 0)
