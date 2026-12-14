"""V0.1 DEMO 데이터 생성기.

실제 실적이 아닌 가상 수치를 만든다. 출력 형식은 docs/DATA_CONTRACT.md 의
집계 큐브(서빙 JSON) 형식과 같으므로, V0.2 이후 실데이터 파이프라인이 같은
파일명·형식으로 JSON을 내보내면 대시보드는 그대로 동작한다.

실행: python scripts/make_demo_data.py
"""
import json
import os
from datetime import datetime, timezone

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "public")
rng = np.random.default_rng(20261210)

REF_Y, REF_M = 2026, 11  # DEMO 기준월 (2026-11 말)
START_Y = 2022

DIMS = {
    "maker": ["현대엘리베이터", "오티스", "TK엘리베이터", "미쓰비시", "쉰들러", "기타", "미상"],
    "maint": ["현대엘리베이터", "오티스", "TK엘리베이터", "미쓰비시", "쉰들러", "독립 유지보수사", "미상"],
    "region": ["서울", "부산", "대구", "인천", "광주", "대전", "울산", "세종", "경기", "강원",
               "충북", "충남", "전북", "전남", "경북", "경남", "제주"],
    "btype": ["공동주택", "근린생활시설", "업무시설", "판매시설", "의료시설", "숙박시설",
              "교육연구시설", "공장·창고", "기타"],
    "etype": ["승객용", "화물용", "침대용", "에스컬레이터", "기타"],
    "speed": ["60 이하", "61~105", "106~150", "151~240", "240 초과"],
    "floors": ["6층 이하", "7~15층", "16~25층", "26~40층", "41층 이상"],
    "load": ["750kg 이하", "751~1,000kg", "1,001~1,600kg", "1,600kg 초과"],
    "age": ["5년 미만", "5~10년", "10~15년", "15~17년", "18~20년", "21~23년", "24년 이상"],
    "origin": ["최초설치일=설치일", "최초설치일≠설치일"],
    "mod_hist": ["MOD 이력 없음", "M kit 이력", "T kit 이력"],
    "status": ["운행중", "휴지", "폐지"],
    "kind": ["NI", "RM", "MOD_M", "MOD_T", "UNCLASSIFIED"],
}
REGION_W = [.19, .07, .05, .06, .03, .03, .02, .01, .27, .03, .03, .04, .03, .03, .05, .07, .01]
BTYPE_W = [.48, .15, .10, .05, .04, .04, .05, .04, .05]
ETYPE_W = [.83, .06, .03, .05, .03]
# 건물용도별 제조사 가중치 (현대, 오티스, TKE, 미쓰비시, 쉰들러, 기타, 미상)
MAKER_W = {
    0: [.46, .19, .17, .05, .02, .10, .01],
    1: [.26, .12, .17, .06, .04, .34, .01],
    2: [.33, .27, .22, .08, .05, .04, .01],
    3: [.31, .28, .26, .07, .04, .03, .01],
    4: [.38, .24, .24, .06, .03, .04, .01],
    5: [.35, .21, .29, .06, .03, .05, .01],
    6: [.40, .17, .18, .06, .03, .15, .01],
    7: [.30, .10, .12, .04, .02, .41, .01],
    8: [.32, .15, .15, .05, .03, .29, .01],
}
FLOORS_BY_BT = {
    0: [.05, .25, .50, .17, .03], 1: [.60, .35, .05, 0, 0], 2: [.10, .40, .30, .15, .05],
    3: [.30, .50, .15, .05, 0], 4: [.20, .50, .25, .05, 0], 5: [.25, .45, .22, .07, .01],
    6: [.40, .50, .10, 0, 0], 7: [.80, .20, 0, 0, 0], 8: [.55, .35, .10, 0, 0],
}
SPEED_BY_FL = [[.85, .15, 0, 0, 0], [.20, .65, .15, 0, 0], [0, .35, .55, .10, 0],
               [0, .05, .35, .55, .05], [0, 0, .05, .45, .50]]
LOAD_BY_BT = {0: [.15, .65, .18, .02], 7: [.05, .15, .30, .50]}
LOAD_DEFAULT = [.25, .40, .28, .07]


def pick(w, size):
    w = np.asarray(w, float)
    return rng.choice(len(w), size=size, p=w / w.sum())


def attrs(n):
    """건물·제품 속성 묶음을 n개 생성."""
    bt = pick(BTYPE_W, n)
    rg = pick(REGION_W, n)
    et = pick(ETYPE_W, n)
    fl = np.empty(n, int); sp = np.empty(n, int); ld = np.empty(n, int); mk = np.empty(n, int)
    for b in range(len(BTYPE_W)):
        idx = np.where(bt == b)[0]
        fl[idx] = pick(FLOORS_BY_BT[b], len(idx))
        ld[idx] = pick(LOAD_BY_BT.get(b, LOAD_DEFAULT), len(idx))
        mk[idx] = pick(MAKER_W[b], len(idx))
    for f in range(5):
        idx = np.where(fl == f)[0]
        sp[idx] = pick(SPEED_BY_FL[f], len(idx))
    return dict(maker=mk, region=rg, btype=bt, etype=et, speed=sp, floors=fl, load=ld)


def months():
    out = []
    for y in range(START_Y, REF_Y + 1):
        for m in range(1, 13):
            if (y, m) > (REF_Y, REF_M):
                break
            out.append(f"{y}-{m:02d}")
    return out


def cube(cols, arrays):
    """속성 배열들을 차원 조합별 건수(n)로 집계."""
    stacked = np.stack([arrays[c] for c in cols], axis=1)
    keys, counts = np.unique(stacked, axis=0, return_counts=True)
    data = {c: keys[:, i].astype(int).tolist() for i, c in enumerate(cols)}
    data["n"] = counts.astype(int).tolist()
    return {"format": "columnar", "length": int(len(counts)), "columns": cols + ["n"], "data": data}


# 1) 설치 기반(스냅샷): 기준월 말 시점 승강기 대수
N_BASE = 893_000
years = np.arange(1985, REF_Y + 1)
yw = np.interp(years, [1985, 1995, 2005, 2015, 2020, 2026], [8, 14, 22, 30, 32, 28])
first_year = rng.choice(years, size=N_BASE, p=yw / yw.sum())
age_years = (REF_Y - first_year) + rng.random(N_BASE)
age_band = np.digitize(age_years, [5, 10, 15, 18, 21, 24])
base = attrs(N_BASE)
base["age"] = age_band
base["status"] = pick([.976, .0236, .0004], N_BASE)
# 설치 이력 구분: 15년 이상 승강기 일부는 RM(최초설치일≠설치일)으로 가정
p_rm = np.clip((age_years - 15) / 40, 0, 0.45)
base["origin"] = (rng.random(N_BASE) < p_rm).astype(int)
# MOD 이력(가상): NI 승강기 중 15년 이상 일부 M kit, 24년 이상 일부 T kit
mh = np.zeros(N_BASE, int)
ni_mask = base["origin"] == 0
mh[ni_mask & (age_years >= 15) & (rng.random(N_BASE) < 0.10)] = 1
# T kit: 24년 경과 + 수시검사 없음 + 정밀검사 4차 이상 통과 (가상: 대부분 통과, 일부 미통과)
mh[ni_mask & (age_years >= 24) & (mh == 0) & (rng.random(N_BASE) < 0.80)] = 2
base["mod_hist"] = mh
# 유지관리업체: 제조사 계열 비중 + 독립업체, 노후일수록 독립업체 비중 증가
maint = base["maker"].copy()
RETAIN = np.array([0.0, 0.08, -0.06, 0.04, -0.1, 0, 0])  # 제조사별 자사 관리 성향(가상)
p_indep = np.clip(0.12 + age_years / 70 - RETAIN[base["maker"]], 0, 0.7)
indep = rng.random(N_BASE) < p_indep
maint[indep] = 5
maint[base["maker"] == 5] = 5
maint[(base["maker"] == 6)] = 6
maint[rng.random(N_BASE) < 0.008] = 6
base["maint"] = maint
base_cube = cube(["status", "origin", "mod_hist", "maker", "maint", "region", "btype", "etype", "speed", "floors", "load", "age"], base)

# 2) 이벤트: 월별 NI / MOD
ms = months()
season = np.array([0.82, 0.85, 1.05, 1.02, 1.0, 1.08, 0.98, 0.92, 1.02, 1.05, 1.06, 1.15])
ev_cols = {k: [] for k in ["ym", "kind", "maker", "region", "btype", "etype", "speed", "floors", "load"]}
trend_ni = {2022: 2250, 2023: 2150, 2024: 1980, 2025: 2050, 2026: 2010}
trend = {"RM": {2022: 560, 2023: 610, 2024: 660, 2025: 720, 2026: 790},
         "MOD_M": {2022: 240, 2023: 255, 2024: 270, 2025: 285, 2026: 300},
         "MOD_T": {2022: 45, 2023: 55, 2024: 62, 2025: 70, 2026: 82},
         "UNCLASSIFIED": {2022: 60, 2023: 55, 2024: 50, 2025: 48, 2026: 45}}
YEAR_DRIFT = {(ni, y): rng.dirichlet([8, 4, 4, 2, 1, 3, 0.3]) for ni in (True, False) for y in range(START_Y, REF_Y + 1)}
for i, ym in enumerate(ms):
    y, m = int(ym[:4]), int(ym[5:])
    for kind_i, kind in enumerate(DIMS["kind"]):
        lam = (trend_ni[y] if kind == "NI" else trend[kind][y]) * season[m - 1]
        n = int(rng.poisson(lam))
        a = attrs(n)
        # 연도별 제조사 변동(가상): 일부 물량을 연도별 무작위 가중치의 제조사로 재배정
        drift = YEAR_DRIFT[(kind == "NI", y)]
        moved = rng.random(n) < 0.12
        a["maker"][moved] = pick(drift, int(moved.sum()))
        if kind != "NI":
            # RM·MOD 가상 제조사 비중을 연도별로 조금씩 현대 쪽으로 이동
            shift = rng.random(n) < (0.03 * (y - START_Y))
            a["maker"][shift] = 0
        if kind == "NI":
            shift = rng.random(n) < (0.012 * (y - START_Y))
            a["maker"][shift] = 2
        ev_cols["ym"] += [i] * n
        ev_cols["kind"] += [kind_i] * n
        for k, v in a.items():
            ev_cols[k] += list(v)
ev = {k: np.asarray(v) for k, v in ev_cols.items()}
event_cube = cube(list(ev_cols.keys()), ev)

now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
metadata = {
    "mode": "DEMO",
    "notice": "가상 수치입니다. 실제 시장 실적이나 공단 공식 통계가 아닙니다.",
    "generated_at": now,
    "reference_month": f"{REF_Y}-{REF_M:02d}",
    "data_as_of": None,
    "last_success_at": None,
    "months": ms,
    "dims": DIMS,
    "sources": [
        {"id": "install_csv", "name": "승강기 설치 현황 CSV", "source_date": "2026-06-30",
         "status": "확보 · 미연동", "rows": 893715, "note": "파일 2개 합산 실측 행 수 (GPT 원본 검토)"},
        {"id": "inspect_csv", "name": "승강기 검사 결과 CSV", "source_date": "2026-01-01~2026-06-30",
         "status": "확보 · 미연동", "rows": 621528, "note": "포털 표시 641,721행과 차이, 실측 기준"},
        {"id": "install_api", "name": "설치정보 API", "source_date": None,
         "status": "미연동", "rows": None, "note": "인증 호출 미확인"},
        {"id": "inspect_api", "name": "안전검사이력 API", "source_date": None,
         "status": "미연동", "rows": None, "note": "명세상 최대 7일 조회, 과거 범위 미확인"},
        {"id": "kesi_stats", "name": "공단 공식 통계", "source_date": "2026-09",
         "status": "참고 · 미연동", "rows": None, "note": "운행중 897,497대 공표 (기준월 상이)"},
    ],
    "explorer": {"connected": False},
}

os.makedirs(OUT, exist_ok=True)
for name, obj in [("metadata.json", metadata), ("events_cube.json", event_cube), ("base_cube.json", base_cube)]:
    with open(os.path.join(OUT, name), "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
    print(name, os.path.getsize(os.path.join(OUT, name)), "bytes",
          obj.get("length", ""))
