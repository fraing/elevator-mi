"""V0.2~V0.3 실데이터 파이프라인: 설치 현황 CSV + 검사 결과 CSV → data/public/*.json (LIVE)

기준
- 결합: 검사결과이력조회코드 (검사 → 설치, many-to-one). 대수: 승강기고유번호.
- 두 ID 모두 문자열로 읽어 선행 0 보존 (앞뒤 공백만 제거).
- origin: NI = 최초설치일자 = 설치일자, RM = 다름. 날짜·ID가 무효면 판정 불가.
- V0.3 (2026-12-14): NI·RM·분류 불가 월별 이벤트를 2018-01(공개 검사 관측창 시작)부터 기록. 유형별 기간 = metadata.event_coverage.
  metadata.ni_validation = 설치 스냅샷 NI·RM ↔ 설치검사 원본 대조 (설치일자 = 설치검사 합격일, 설치수시구분 × origin).
- 월별 MOD_M 이벤트 (2026-12-15 Frank 결정): NI origin + 현 설치주기 관측창 max(설치일자, 2018-01-01)~기준일의 첫 수시검사일 월, 승강기당 1회.
  수시검사 사유(용도변경·민원요청·부분교체 등)를 구분하지 않고 모두 MOD로 본다. 2018-01부터 공개(전년 동기 비교는 2019년부터).
- 기준일 분류 mclass (2026-12-14 NI·RM 공통, HISTORY_COVERAGE_REVIEW.md):
  운행중 NI·RM, cycle_age = 설치일자 기준 만 경과연수, 관측창 = max(설치일자, 2018-01-01) ~ 기준일 '검사종류 = 수시'.
  RM은 설치일 당일 수시(교체 검사)를 제외하고 그 뒤의 수시만 RM 후 MOD로 본다 (2026-12-14 Frank 확정).
  15~23년 + 수시 관측 → M kit / 미관측 + 만 15년 도달일 이후 공개 범위 확보 → 잠재 추정 / 그 외 → 확인 필요.
  24년 이상 + 미관측 → T kit 추정(잠재 제외), 24년 이상 + 관측 → 별도 진단.
  공개 파일 미관측은 설치주기 전체 부재 입증이 아니다 (mod_hist 0 을 부여하지 않음).
- T kit은 기준일 추정 물량만 (정밀검사 누적 회차 조건 폐기). MOD_T 월별 이벤트는 생성하지 않는다.
- 월별 중복 제거: (승강기고유번호, 이벤트월, 유형). 유형 간 귀속 없음(V0.5 검수, 12-15). 설치 API 안의 NI·RM·분류 불가는 (고유번호, 월) 1건.
- 월별 시장 실적에는 운행 상태 필터를 적용하지 않는다.
- 검사 원본은 파일별로 공란 행(모든 열 공백) 제외, 인코딩(UTF-8 BOM / CP949)·날짜 형식(YYYY-MM-DD / YYYYMMDD)·
  열 구성·결합 행 수를 전국 설치 스냅샷(제품 범위 적용 전) 기준으로 기록한다.

실행
  python scripts/build_live_data.py --install data/raw/install.zip --inspect data/raw/inspect_2026H1.csv
  (--install / --inspect 는 여러 개 가능, ZIP이면 안의 CSV를 모두 읽음)
"""
import argparse
import io
import re
import json
import os
import sys
import unicodedata
import zipfile
from datetime import date, datetime, timezone

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = os.path.join(ROOT, "config")

# ---------- 원본 컬럼 ----------
COL = {
    "id": "승강기고유번호", "code": "검사결과이력조회코드", "first": "최초설치일자", "inst": "설치일자",
    "status": ["승강기상태", "운행상태"], "maker": "제조업체", "maint": "유지관리업체",
    "sido": "시도", "sigungu": "시군구", "bt_l": "건물용도(대)", "bt_s": "건물용도(소)",
    "etype": ["승강기종류", "승강기 종류", "종류"], "speed": "정격속도", "floors": "운행층수",
    "addr": ["건물주소"],
    "load": ["적재하중", "적재하중(kg)", "정격하중"],
    "ekind": ["승강기구분"],
    "itype": "검사종류", "isub": "설치수시구분", "attempt": "검사차수", "result": "검사결과", "idate": "검사일자",
}
OCC = "수시"
PREC = "정밀"
SETUP = "설치"
SETUP_PASS = ("합격", "보완후합격")   # 설치검사 검증용 합격 허용 목록 (공단 공식 코드표는 확인 필요)
KINDS = ["NI", "RM", "MOD_M", "MOD_T", "UNCLASSIFIED"]
PRECEDENCE = {"RM": 0, "MOD_M": 1, "MOD_T": 2, "NI": 3, "UNCLASSIFIED": 4}

AGE_LABELS = ["5년 미만", "5~9년", "10~14년", "15~17년", "18~20년", "21~23년", "24년 이상", "미상"]
SPEED_LABELS = ["60 이하", "60 초과~105 이하", "105 초과~150 이하", "150 초과~240 이하", "240 초과", "미상"]
FLOOR_LABELS = ["6층 이하", "6층 초과~15층 이하", "15층 초과~25층 이하", "25층 초과~40층 이하", "40층 초과", "미상"]
LOAD_LABELS = ["750kg 이하", "750kg 초과~1,000kg 이하", "1,000kg 초과~1,600kg 이하", "1,600kg 초과", "미상"]
ORIGIN_LABELS = ["최초설치일=설치일", "최초설치일≠설치일", "판정 불가"]
MODH_LABELS = ["MOD 이력 없음", "수시검사 이력 관측", "T kit 이력", "확인 필요", "해당 없음"]
# 기준일 시장 분류 (2026-12-14): 운행중 NI·RM만, 그 외는 0
MCLS_LABELS = ["해당 없음", "M kit", "잠재 추정", "확인 필요", "T kit 추정 · 공개 이력 미관측", "24년 이상 M kit"]
# mclass → (적용 추정, RM 잠재, MOD 잠재). 만 24년 이상은 적용 추정(M kit/T kit)과 RM 잠재가 동시에 성립 (2026-12-15)
MCLS_META = [{"apply": None, "rm_potential": False, "mod_potential": False},
             {"apply": "M kit", "rm_potential": False, "mod_potential": False},
             {"apply": "공개 이력 미관측", "rm_potential": True, "mod_potential": True},
             {"apply": "확인 필요", "rm_potential": False, "mod_potential": False},
             {"apply": "T kit", "rm_potential": True, "mod_potential": False},
             {"apply": "M kit", "rm_potential": True, "mod_potential": False}]
ARCHIVE_FLOOR = "2018-01-01"   # 공개 검사 파일 관측창 하한
# 2026-12-15 MOD 판정 개편 (GPT·Frank): M kit 적격 수시검사는 이 날짜 포함 이후만. 그 전 수시는 원본에 보존하되 판정에 쓰지 않음
MKIT_FROM = "2019-03-28"
# 프로젝트 제품 범위 (2026-12-11 Frank 확정): 승강기구분 또는 승강기종류가 정확히 이 값이면 제외
EXCLUDED_PRODUCTS = {"에스컬레이터", "무빙워크"}
TOP_MAKERS = 8
# 건물용도별 물량 세그먼트 (V0.6·V0.7, 2026-12-14 Frank 확정): 판정 우선순위 STO → APT → APT外
# STO = 건물당 호기수 ≤ 2 그리고 정격속도 ≤ 105 m/min. 나머지 중 공동주택 = APT, 그 밖의 확인된 용도 = APT外
SEG_LABELS = ["APT", "APT外", "STO", "확인 필요"]
STO_MAX_UNITS = 2
STO_MAX_SPEED_MMIN = 105
# V0.6 (2026-12-15): 건물당 호기수 구간 (STO 조건 분석용 큐브 차원). 경계 2대를 따로 둔다.
BUNIT_LABELS = ["1대", "2대", "3~4대", "5~9대", "10대 이상", "주소 없음"]


def bunit_band(n):
    """건물당 호기수(실수, NaN = 주소 없음) → BUNIT_LABELS 인덱스."""
    v = pd.to_numeric(pd.Series(n), errors="coerce").to_numpy(dtype=float)
    out = np.searchsorted([1, 2, 4, 9], np.nan_to_num(v, nan=0), side="left")
    out = np.where(np.isnan(v), len(BUNIT_LABELS) - 1, out)
    return out.astype(np.int64)


SEG_REASONS = ["STO 조건 충족", "공동주택", "그 밖의 확인된 용도", "STO 판정 불가 · 속도 없음", "STO 판정 불가 · 건물 주소 없음", "용도 결측", "용도 미매핑"]
TOP_MAINT = 10
# V0.5 Service: 업체명이 아니라 상태를 적은 것으로 보이는 표준명 (진단·표시만, 집계 분류는 매핑표 그대로 · 확인 필요)
SERVICE_NON_COMPANY_HINTS = ["보수안함", "자체보수", "확인불가"]


def log(*a):
    print(*a, file=sys.stderr)


# ---------- 읽기 ----------
def _read_csv_bytes(b, name):
    for enc in ("utf-8-sig", "cp949"):
        try:
            df = pd.read_csv(io.BytesIO(b), dtype=str, keep_default_na=False, encoding=enc)
            df.columns = [c.strip() for c in df.columns]
            df.attrs["source"] = name
            df.attrs["encoding"] = "utf-8-sig" if (enc == "utf-8-sig" and b[:3] == b"\xef\xbb\xbf") else ("utf-8" if enc == "utf-8-sig" else enc)
            log(f"  read {name}: {len(df):,} rows ({df.attrs['encoding']})")
            return df
        except UnicodeDecodeError:
            continue
    raise ValueError(f"인코딩을 읽을 수 없음: {name}")


def read_sources(paths):
    frames = []
    for p in paths:
        if p.lower().endswith(".zip"):
            with zipfile.ZipFile(p) as z:
                for n in sorted(z.namelist()):
                    if n.lower().endswith(".csv"):
                        frames.append(_read_csv_bytes(z.read(n), f"{os.path.basename(p)}:{n}"))
        else:
            with open(p, "rb") as f:
                frames.append(_read_csv_bytes(f.read(), os.path.basename(p)))
    return frames


def pick_col(df, key, required=True):
    cands = COL[key] if isinstance(COL[key], list) else [COL[key]]
    for c in cands:
        if c in df.columns:
            return c
    if required:
        raise KeyError(f"컬럼 없음: {cands} / 실제 헤더: {list(df.columns)}")
    return None


def parse_date(s):
    """YYYY-MM-DD (또는 YYYYMMDD) 만 유효. 그 외 NaT."""
    s = s.str.strip()
    s2 = s.where(~s.str.fullmatch(r"\d{8}"), s.str[:4] + "-" + s.str[4:6] + "-" + s.str[6:8])
    ok = s2.str.fullmatch(r"\d{4}-\d{2}-\d{2}")
    return pd.to_datetime(s2.where(ok), format="%Y-%m-%d", errors="coerce")


def completed_years(d0, d1):
    """만 경과연수 (d0 → d1). 둘 중 NaT면 NaN."""
    y = d1.dt.year - d0.dt.year
    before = (d1.dt.month < d0.dt.month) | ((d1.dt.month == d0.dt.month) & (d1.dt.day < d0.dt.day))
    return (y - before.astype(int)).where(d0.notna() & d1.notna())


def nfkc(s):
    return s.map(lambda x: " ".join(unicodedata.normalize("NFKC", x).split()))


# ---------- 매핑 ----------
def load_mapping(fname, src_col, dst_col):
    m = pd.read_csv(os.path.join(CFG, fname), dtype=str, keep_default_na=False, encoding="utf-8-sig")
    return dict(zip(m[src_col], m[dst_col]))


def map_names(raw, mapping, quality, label):
    """원본 표기 그대로 먼저 매핑, 없으면 NFKC·공백 정리 후 매핑, 그래도 없으면 정리된 원본 이름 유지."""
    out = raw.map(mapping)
    miss = out.isna()
    if miss.any():
        norm_map = {" ".join(unicodedata.normalize("NFKC", k).split()): v for k, v in mapping.items()}
        cleaned = nfkc(raw[miss])
        out.loc[miss] = cleaned.map(norm_map)
        still = out.isna()
        unknown = cleaned[still[miss].values]
        quality[f"{label}_unmapped_names"] = int(unknown.nunique())
        quality[f"{label}_unmapped_rows"] = int(len(unknown))
        if len(unknown):
            quality[f"{label}_unmapped_sample"] = unknown.value_counts().head(10).to_dict()
        out.loc[still] = cleaned[still[miss].values].replace("", "미상").values
    else:
        quality[f"{label}_unmapped_names"] = 0
        quality[f"{label}_unmapped_rows"] = 0
    return out


# ---------- 구간 ----------
def building_key(addr):
    """건물 단위 키: 주소의 괄호(법정동·단지명 등)를 빼고 공백을 한 칸으로. 도로명 주소 = 건물. 빈 주소는 빈 키."""
    return pd.Series(addr).fillna("").astype(str).str.replace(r"\(.*?\)", "", regex=True).str.replace(r"\s+", " ", regex=True).str.strip()


def building_segment(bt_l, bt_s, n_units, speed_mmin):
    """(건물용도 대·소, 건물당 호기수, 정격속도 m/min) → (세그먼트 인덱스, 사유 인덱스) 배열.
    - STO: 호기수 ≤ STO_MAX_UNITS 그리고 속도 ≤ STO_MAX_SPEED_MMIN (용도와 무관).
    - 둘 중 하나라도 확실히 넘으면 STO 아님 → config/building_segment_mapping.csv (대, 소) 정확 일치로 APT(공동주택) / APT外.
    - 호기수 ≤ 2인데 속도가 없거나, 속도 ≤ 105인데 건물 주소가 없으면 STO 여부를 모름 → 확인 필요.
    - STO가 아니고 용도가 결측·미매핑이면 확인 필요."""
    m = pd.read_csv(os.path.join(CFG, "building_segment_mapping.csv"), dtype=str, keep_default_na=False, encoding="utf-8-sig")
    smap = {(a.strip(), b.strip()): v.strip() for a, b, v in zip(m["건물용도(대)"], m["건물용도(소)"], m["비STO 세그먼트"])}
    L = pd.Series(bt_l).fillna("").astype(str).str.strip().to_numpy()
    Sx = pd.Series(bt_s).fillna("").astype(str).str.strip().to_numpy()
    n = pd.to_numeric(pd.Series(n_units), errors="coerce").to_numpy(dtype=float)
    sp = pd.to_numeric(pd.Series(speed_mmin), errors="coerce").to_numpy(dtype=float)
    raw = np.array([smap.get((a, b), "") for a, b in zip(L, Sx)], dtype=object)
    small, slow = n <= STO_MAX_UNITS, sp <= STO_MAX_SPEED_MMIN
    big, fast = n > STO_MAX_UNITS, sp > STO_MAX_SPEED_MMIN
    sto = small & slow
    not_sto = big | fast
    seg = np.full(len(raw), 3, dtype=np.int64)
    why = np.zeros(len(raw), dtype=np.int64)
    seg[sto] = 2
    apt, oth = not_sto & (raw == "APT"), not_sto & (raw == "APT外")
    seg[apt], why[apt] = 0, 1
    seg[oth], why[oth] = 1, 2
    und = ~sto & ~not_sto
    why[und & np.isnan(sp)] = 3
    why[und & ~np.isnan(sp) & np.isnan(n)] = 4
    empty = (L == "") & (Sx == "")
    why[not_sto & (raw == "") & empty] = 5
    why[not_sto & (raw == "") & ~empty] = 6
    return seg, why


def band(values, edges, labels):
    """edges: 상한 포함 경계 [e1, e2, ...] → (≤e1, (e1,e2], ..., >e_last), NaN → 마지막 라벨(미상)."""
    v = pd.to_numeric(values.str.strip().str.replace(",", ""), errors="coerce")
    idx = np.searchsorted(np.asarray(edges, float), v.to_numpy(float), side="left")
    idx = np.where(np.isnan(v.to_numpy(float)), len(labels) - 1, idx)
    return idx.astype(np.int64), v


def age_band(age):
    a = age.to_numpy(float)
    out = np.full(len(a), 7)
    for lo, hi, k in [(0, 4, 0), (5, 9, 1), (10, 14, 2), (15, 17, 3), (18, 20, 4), (21, 23, 5), (24, 999, 6)]:
        out[(a >= lo) & (a <= hi)] = k
    return out


# ---------- 메인 ----------
def build(install_paths, inspect_paths, as_of, out_dir, processed_dir=None, scope="project", api_install=None, api_end=None, api_inspect=None):
    Q = {}
    as_of_ts = pd.Timestamp(as_of)

    # ---- 설치 ----
    inst_frames = read_sources(install_paths)
    hdr = [tuple(f.columns) for f in inst_frames]
    if len(set(hdr)) != 1:
        raise ValueError(f"설치 CSV 헤더가 서로 다름: {hdr}")
    inst = pd.concat(inst_frames, ignore_index=True)
    Q["install_files"] = [{"name": f.attrs["source"], "rows": len(f)} for f in inst_frames]
    Q["install_rows"] = len(inst)

    c = {k: pick_col(inst, k) for k in ["id", "code", "first", "inst", "status", "maker", "maint", "sido",
                                       "bt_l", "bt_s", "speed", "floors"]}
    c["etype"] = pick_col(inst, "etype", required=False)
    c["load"] = pick_col(inst, "load", required=False)
    c["sigungu"] = pick_col(inst, "sigungu", required=False)
    Q["install_columns"] = list(inst.columns)
    for k in ("etype", "load"):
        if c[k] is None:
            Q[f"missing_column_{k}"] = COL[k]

    inst["_id"] = inst[c["id"]].str.strip()
    inst["_code"] = inst[c["code"]].str.strip()
    inst["_first"] = parse_date(inst[c["first"]])
    inst["_inst"] = parse_date(inst[c["inst"]])
    # ---- 제품 범위: 처리 단계에서 먼저 결정 ----
    c["ekind"] = pick_col(inst, "ekind", required=False)
    ex = pd.Series(False, index=inst.index)
    for col in (c["ekind"], c["etype"]):
        if col:
            ex |= inst[col].str.strip().isin(EXCLUDED_PRODUCTS)
    if scope == "all":
        ex[:] = False
    inst["_scope"] = ~ex
    Q["scope"] = "에스컬레이터·무빙워크 제외" if scope != "all" else "전제품"
    Q["scope_excluded_install_rows"] = int(ex.sum())
    for name in sorted(EXCLUDED_PRODUCTS):
        m = pd.Series(False, index=inst.index)
        for col in (c["ekind"], c["etype"]):
            if col:
                m |= inst[col].str.strip() == name
        Q[f"scope_excluded_rows_{name}"] = int((m & ex).sum())

    Q["id_missing_rows"] = int((inst["_id"] == "").sum())
    Q["id_leading_zero_rows"] = int(inst["_id"].str.startswith("0").sum())
    Q["id_unique"] = int(inst.loc[inst["_id"] != "", "_id"].nunique())
    dup_id = inst["_id"].ne("") & inst["_id"].duplicated(keep=False)
    Q["id_duplicate_rows"] = int(dup_id.sum())
    Q["code_unique_install"] = int(inst["_code"].nunique())
    Q["code_duplicate_rows_install"] = int((inst["_code"].ne("") & inst["_code"].duplicated(keep=False)).sum())
    Q["first_date_invalid"] = int(inst["_first"].isna().sum())
    Q["install_date_invalid"] = int(inst["_inst"].isna().sum())
    Q["first_after_install"] = int((inst["_first"] > inst["_inst"]).sum())
    Q["install_after_snapshot"] = int((inst["_inst"] > as_of_ts).sum())
    Q["first_date_range"] = [str(inst["_first"].min().date()), str(inst["_first"].max().date())]
    Q["install_date_range"] = [str(inst["_inst"].min().date()), str(inst["_inst"].max().date())]

    valid = (inst["_id"] != "") & inst["_first"].notna() & inst["_inst"].notna() \
        & (inst["_first"] <= inst["_inst"]) & (inst["_inst"] <= as_of_ts)
    origin = np.where(~valid, 2, np.where(inst["_first"] == inst["_inst"], 0, 1))
    inst["_origin"] = origin
    Q["origin_counts_rows"] = {ORIGIN_LABELS[k]: int((origin == k).sum()) for k in range(3)}

    # 속성
    inst["_status"] = inst[c["status"]].str.strip().replace("", "미상")
    inst["_maker_std"] = map_names(inst[c["maker"]], load_mapping("manufacturer_mapping.csv", "제조업체", "표준 제조사명"), Q, "maker")
    inst["_maint_std"] = map_names(inst[c["maint"]], load_mapping("maintainer_mapping.csv", "유지관리업체", "표준 업체명"), Q, "maint")
    btm = pd.read_csv(os.path.join(CFG, "building_type_mapping.csv"), dtype=str, keep_default_na=False, encoding="utf-8-sig")
    bt_map = {(a, b): v for a, b, v in zip(btm["건물용도(대)"], btm["건물용도(소)"], btm["화면 건물용도"])}
    inst["_btype"] = [bt_map.get((a, b)) for a, b in zip(inst[c["bt_l"]], inst[c["bt_s"]])]
    Q["btype_unmapped_rows"] = int(inst["_btype"].isna().sum())
    inst["_btype"] = inst["_btype"].fillna("미상")
    # 건물용도별 물량 세그먼트: 건물당 호기수 = 같은 건물 키(주소)의 제품 범위 내·폐지 아닌 스냅샷 승강기 수
    c["addr"] = pick_col(inst, "addr", required=False)
    inst["_bkey"] = building_key(inst[c["addr"]]) if c["addr"] else ""
    cnt_mask = inst["_scope"] & (inst["_bkey"] != "") & (inst[c["status"]].str.strip() != "폐지")
    bcnt = inst.loc[cnt_mask].groupby("_bkey").size()
    inst["_bunits"] = inst["_bkey"].map(bcnt).where(inst["_bkey"] != "")
    Q["segment_building_keys"] = int(len(bcnt))
    bctx = (bcnt, set(inst.loc[cnt_mask, "_id"]))
    inst["_region"] = inst[c["sido"]].str.strip().replace("", "미상")
    inst["_etype"] = inst[c["etype"]].str.strip().replace("", "미상") if c["etype"] else "미상"
    # 정격속도: 원천 m/s 로 보고 60을 곱해 m/min (단위는 확인 필요). 반올림 전에 구간 배정.
    sp_raw = pd.to_numeric(inst[c["speed"]].str.strip().str.replace(",", ""), errors="coerce") * 60
    inst["_speed"] = np.where(sp_raw.isna(), 5, np.searchsorted([60, 105, 150, 240], sp_raw.fillna(0).to_numpy(), side="left"))
    Q["speed_missing_rows"] = int(sp_raw.isna().sum())
    inst["_speed_mmin"] = sp_raw
    inst["_bs"], inst["_bs_why"] = building_segment(inst[c["bt_l"]], inst[c["bt_s"]], inst["_bunits"], sp_raw)
    inst["_bu"] = bunit_band(inst["_bunits"])
    inst["_floors"], fl = band(inst[c["floors"]], [6, 15, 25, 40], FLOOR_LABELS)
    Q["floors_non_integer_rows"] = int((fl.notna() & (fl % 1 != 0)).sum())
    if c["load"]:
        inst["_load"], _ = band(inst[c["load"]], [750, 1000, 1600], LOAD_LABELS)
    else:
        inst["_load"] = len(LOAD_LABELS) - 1
    inst["_age"] = completed_years(inst["_first"], pd.Series(as_of_ts, index=inst.index))
    inst["_ageb"] = age_band(inst["_age"])
    # 잠재 RM·MOD 주기 기준 경과연수 (2026-12-11 Frank 확정): NI = 최초설치일(=설치일), RM = 교체 설치일
    inst["_cage"] = completed_years(inst["_inst"], pd.Series(as_of_ts, index=inst.index))

    # ---- 검사 (파일별 검증 후 필요한 열만 보존) ----
    # 결합 (조회코드 → 설치행). 설치 쪽 조회코드가 중복이면 결합하지 않고 품질 항목으로 남긴다.
    # 결합 상대 = 제품 범위·운행 상태 제한 전 전국 설치 스냅샷.
    code_ok = inst[inst["_code"].ne("") & ~inst["_code"].duplicated(keep=False)]
    lk = code_ok.set_index("_code")[["_id", "_origin", "_first", "_inst", "_scope"]]
    Q["inspect_files"] = []
    parts = []
    for p in inspect_paths:
        for f in read_sources([p]):
            name = f.attrs["source"]
            total = len(f)
            stripped = f.apply(lambda x: x.str.strip())
            blank = (stripped == "").all(axis=1)
            del stripped
            f = f[~blank]
            real = len(f)
            dups = int(f.duplicated().sum())
            f = f.drop_duplicates()
            ic = {k: pick_col(f, k, required=k in ("code", "itype", "idate")) for k in ["code", "itype", "isub", "attempt", "result", "idate"]}
            raw_d = f[ic["idate"]].str.strip()
            d = parse_date(f[ic["idate"]])
            code = f[ic["code"]].str.strip()
            typ = f[ic["itype"]].str.strip()
            lnk = code.isin(lk.index)
            m8 = re.search(r"(20\d{6})", name)
            Q["inspect_files"].append({
                "name": name, "base_date": m8.group(1) if m8 else None, "encoding": f.attrs.get("encoding"),
                "columns": len(f.columns), "has_install_occasional_subtype": ic["isub"] is not None,
                "rows_total": total, "blank_rows": int(blank.sum()), "rows": real, "full_row_duplicates": dups,
                "date_format": {"YYYY-MM-DD": int(raw_d.str.fullmatch(r"\d{4}-\d{2}-\d{2}").sum()),
                                "YYYYMMDD": int(raw_d.str.fullmatch(r"\d{8}").sum()), "invalid": int(d.isna().sum())},
                "date_min": str(d.min().date()), "date_max": str(d.max().date()),
                "occasional_rows": int((typ == OCC).sum()),
                "linked_rows": int(lnk.sum()), "linked_codes": int(code[lnk].nunique()),
                "unlinked_rows": int((~lnk).sum()), "unlinked_codes": int(code[~lnk].nunique()),
                "_dates": set(pd.DatetimeIndex(d.dropna().unique()).strftime("%Y-%m-%d")),
            })
            parts.append(pd.DataFrame({"_code": code.to_numpy(), "_date": d.to_numpy(), "_type": typ.astype("category").to_numpy(),
                                       "_att": (f[ic["attempt"]].str.strip() if ic["attempt"] else pd.Series("", index=f.index)).astype("category").to_numpy(),
                                       "_res": (f[ic["result"]].str.strip() if ic["result"] else pd.Series("", index=f.index)).astype("category").to_numpy(),
                                       "_sub": (f[ic["isub"]].str.strip() if ic["isub"] else pd.Series("", index=f.index)).astype("category").to_numpy(),
                                       "_file": len(Q["inspect_files"]) - 1}))
            del f
    insp = pd.concat(parts, ignore_index=True)
    del parts
    for col in ("_type", "_att", "_res", "_sub"):
        insp[col] = insp[col].astype("category")
    Q["inspect_rows"] = int(sum(r["rows"] for r in Q["inspect_files"]))
    Q["inspect_blank_rows"] = int(sum(r["blank_rows"] for r in Q["inspect_files"]))
    Q["inspect_full_row_duplicates"] = int(sum(r["full_row_duplicates"] for r in Q["inspect_files"]))
    Q["inspect_date_invalid"] = int(insp["_date"].isna().sum())
    Q["inspect_key_conflicts"] = int(insp.duplicated(subset=["_code", "_date", "_type", "_att"], keep=False).sum())
    Q["inspect_type_counts"] = {str(k): int(v) for k, v in insp["_type"].value_counts().items()}
    Q["inspect_attempt_values"] = {str(k): int(v) for k, v in insp["_att"].value_counts().items()}
    cov_start, cov_end = insp["_date"].min(), insp["_date"].max()
    Q["inspect_coverage"] = [str(cov_start.date()), str(cov_end.date())]

    # 파일 경계·공백: 명목 기간 = 실제 첫 검사일이 속한 반기 시작 ~ 기준일. 경계 무관측일은 품질 정보로만 남긴다.
    files = sorted(Q["inspect_files"], key=lambda r: (r["date_max"], r["name"]))
    gaps, prev_end, cov_ok_from = [], None, None
    for r in files:
        dmin, dmax = pd.Timestamp(r["date_min"]), pd.Timestamp(r["date_max"])
        nom_s = pd.Timestamp(dmin.year, 1 if dmin.month <= 6 else 7, 1)
        nom_e = pd.Timestamp(r["base_date"]) if r["base_date"] else dmax
        r["nominal"] = [str(nom_s.date()), str(nom_e.date())]
        r["outside_nominal"] = bool(dmin < nom_s or dmax > nom_e)
        bd = list(pd.date_range(nom_s, dmin - pd.Timedelta(days=1))) + list(pd.date_range(dmax + pd.Timedelta(days=1), nom_e))
        r["boundary_days_without_rows"] = [str(x.date()) for x in bd]
        inner = pd.date_range(dmin, dmax)
        r["internal_days_without_rows"] = int(sum(1 for x in inner if x.strftime("%Y-%m-%d") not in r["_dates"]))
        if prev_end is not None and nom_s != prev_end + pd.Timedelta(days=1):
            gaps.append([str((prev_end + pd.Timedelta(days=1)).date()), str((nom_s - pd.Timedelta(days=1)).date())])
            cov_ok_from = nom_s
        if cov_ok_from is None:
            cov_ok_from = nom_s
        prev_end = nom_e if prev_end is None else max(prev_end, nom_e)
    for r in Q["inspect_files"]:
        r.pop("_dates", None)
    arch_start = pd.Timestamp(files[0]["nominal"][0])
    arch_end = prev_end
    arch_floor = max(pd.Timestamp(ARCHIVE_FLOOR), arch_start)
    Q["archive"] = {"nominal": [str(arch_start.date()), str(arch_end.date())], "observed": Q["inspect_coverage"],
                    "gaps": gaps, "covered_from": str(max(cov_ok_from, arch_floor).date()),
                    "covers_as_of": bool(arch_end >= as_of_ts),
                    "boundary_days_without_rows": sorted(x for r in files for x in r["boundary_days_without_rows"])}
    cov_ok_from = max(cov_ok_from, arch_floor)
    # 기존 공개 월별 실적 기간 = 최신 검사 파일의 명목 기간 (과거 파일은 이벤트에 더하지 않음)
    ev_start = pd.Timestamp(files[-1]["nominal"][0])
    Q["event_period"] = [str(ev_start.date()), str(cov_end.date())]

    insp = insp.join(lk, on="_code")
    linked = insp["_id"].notna() & insp["_id"].ne("")
    # 제외 제품에 연결된 검사 행은 이벤트·이력 판정에서 뺀다. 전체 설치 원본에 연결되지 않는 행은 별도 품질 진단.
    excluded_insp = linked & ~insp["_scope"].fillna(False).astype(bool)
    # 기존 대조값(최신 파일 기간)과 13개 파일 전체를 구분해 기록
    Q["scope_excluded_inspect_rows"] = int((excluded_insp & (insp["_date"] >= ev_start)).sum())
    Q["scope_excluded_inspect_rows_all_files"] = int(excluded_insp.sum())
    # 운행중 전제품 대수(과거 대조값 보존용)
    Q["running_units_all_products"] = int(((inst["_id"] != "") & (inst[c["status"]].str.strip() == "운행중")).sum())
    inst = inst[inst["_scope"]].copy()
    Q["inspect_linked_rows"] = int(linked.sum())
    Q["inspect_unlinked_rows"] = int((~linked).sum())
    Q["inspect_unlinked_codes"] = int(insp.loc[~linked, "_code"].nunique())
    evm = insp["_date"] >= ev_start
    Q["inspect_unlinked_rows_event_period"] = int((~linked & evm).sum())
    Q["inspect_unlinked_codes_event_period"] = int(insp.loc[~linked & evm, "_code"].nunique())
    Q["inspect_linked_codes"] = int(insp.loc[linked, "_code"].nunique())
    insp["_ym"] = insp["_date"].dt.strftime("%Y-%m")

    L = insp[linked & ~excluded_insp]
    occ = L[L["_type"] == OCC]
    Q["occasional_before_first_install_rows"] = int((occ["_date"] < occ["_first"]).sum())
    Q["occasional_after_as_of_rows"] = int((occ["_date"] > as_of_ts).sum())
    # (a) 기존 공개 범위 이벤트용: 최신 파일 기간 안의 최초 관측 수시검사일 (최초설치일 ~ 기준일)
    L_ev = L[L["_date"] >= ev_start]
    occ_ev = occ[occ["_date"] >= ev_start]
    occ_ok = occ_ev[(occ_ev["_date"] >= occ_ev["_first"]) & (occ_ev["_date"] <= as_of_ts)]
    first_occ = occ_ok.groupby("_id")["_date"].min()
    inst["_first_occ"] = inst["_id"].map(first_occ)
    # (b) 기준일 분류용: 현 설치주기 관측창 max(설치일자, 2018-01-01) ~ 기준일. RM 교체 전 수시는 이월하지 않음.
    nr_occ = occ[occ["_origin"].isin([0, 1])]
    Q["occasional_before_cycle_rows"] = int((nr_occ["_date"] < nr_occ["_inst"]).sum())
    # RM 설치일 당일 수시검사는 교체 검사로 보고 MOD 흔적에서 제외 (2026-12-14 Frank 확정). RM 이후 다른 날의 수시만 RM 후 MOD로 본다.
    same_day_rm = (nr_occ["_origin"] == 1) & (nr_occ["_date"] == nr_occ["_inst"])
    Q["rm_install_day_occasional_rows_excluded"] = int((same_day_rm & (nr_occ["_date"] >= arch_floor) & (nr_occ["_date"] <= as_of_ts)).sum())
    # 적격 수시 (2026-12-15): NI는 최초설치일 당일부터, RM은 교체 설치일 다음 날부터, 검사일 MKIT_FROM(2019-03-28) 이상 기준일 이하
    mk_from = max(pd.Timestamp(MKIT_FROM), arch_floor)
    win_old = nr_occ[(nr_occ["_date"] >= nr_occ["_inst"]) & ~same_day_rm & (nr_occ["_date"] >= arch_floor) & (nr_occ["_date"] <= as_of_ts)]
    win = win_old[win_old["_date"] >= mk_from]
    Q["mkit_from"] = str(mk_from.date())
    old_ids = set(win_old["_id"]) - set(win["_id"])
    gw = win.groupby("_id")["_date"]
    inst["_hocc"] = pd.to_datetime(inst["_id"].map(gw.min().to_dict()))
    inst["_h1occ"] = pd.to_datetime(inst["_id"].map(win[win["_date"] >= ev_start].groupby("_id")["_date"].min().to_dict()))

    # ---- mod_hist (기준일 스냅샷): 관측 1 / 미관측 3(확인 필요) / 판정 불가 4. 부재 입증(0)은 식별자 연속성 근거가 없어 부여하지 않음 ----
    ni = inst["_origin"] == 0
    rm = inst["_origin"] == 1
    obs = inst["_hocc"].notna()
    modh = np.full(len(inst), 4)
    modh[(ni | rm).to_numpy()] = 3
    modh[((ni | rm) & obs).to_numpy()] = 1
    inst["_modh"] = modh
    Q["full_cycle_absence_proven_units"] = 0

    # ---- 기준일 시장 분류 mclass ----
    run_nr = (inst["_id"] != "") & (inst["_status"] == "운행중") & (ni | rm)
    anniv15 = inst["_inst"] + pd.DateOffset(years=15)
    # 2026-12-15: 관측 시작일이 2019-03-28로 고정되어 2017년 도달 공백만으로는 확인 필요로 두지 않음 (미관측이면 공통 잠재).
    # 확인 필요(3)는 검사 파일 공백으로 필요한 관측 범위가 없는 경우만 남긴다.
    # 필요한 관측 범위 = max(MKIT_FROM, 현 주기 설치일) ~ 기준일이 검사 파일로 빈틈없이 덮이는지 (cov_ok_from = 마지막 공백 다음 날)
    covered = (np.maximum(inst["_inst"], mk_from) >= cov_ok_from) & bool(arch_end >= as_of_ts)
    cage = inst["_cage"]
    mid = run_nr & (cage >= 15) & (cage <= 23)
    old = run_nr & (cage >= 24)
    mc = np.zeros(len(inst), dtype=int)
    mc[(mid & obs).to_numpy()] = 1
    mc[(mid & ~obs & covered).to_numpy()] = 2
    mc[(mid & ~obs & ~covered).to_numpy()] = 3
    mc[(old & ~obs).to_numpy()] = 4
    mc[(old & obs).to_numpy()] = 5
    inst["_mcls"] = mc
    inst["_anniv15"] = anniv15
    pre_only = run_nr & (cage >= 15) & ~obs & inst["_id"].isin(old_ids)
    Q["mkit_pre_cutoff_only_units"] = {"15~23년": int((pre_only & (cage <= 23)).sum()), "24년 이상": int((pre_only & (cage >= 24)).sum()),
                                       "all": int(pre_only.sum())}

    # 관측창 수시 중 만 15년 이전 비율, 2017년 도달군 (검토서 C 대조용)
    wm = win[win["_id"].isin(inst.loc[mid, "_id"])].copy()
    wm["_pre15"] = wm["_date"] < (wm["_inst"] + pd.DateOffset(years=15))
    only_pre = wm.groupby("_id")["_pre15"].all()
    a17 = mid & (anniv15.dt.year == 2017)
    history_checks = {
        "window_occasional_rows_15_23": {"NI": int((wm["_origin"] == 0).sum()), "RM": int((wm["_origin"] == 1).sum()), "all": int(len(wm))},
        "window_occasional_rows_before_15": {"NI": int((wm["_pre15"] & (wm["_origin"] == 0)).sum()), "RM": int((wm["_pre15"] & (wm["_origin"] == 1)).sum()), "all": int(wm["_pre15"].sum())},
        "units_only_before_15": int(only_pre.sum()),
        "anniv_2017_units": {"NI": int((a17 & ni).sum()), "RM": int((a17 & rm).sum())},
        "anniv_2017_unobserved": {"NI": int((a17 & ni & ~obs).sum()), "RM": int((a17 & rm & ~obs).sum())},
    }
    del wm

    inst["_cageb"] = np.where(inst["_origin"] == 2, 7, age_band(inst["_cage"]))

    # ---- 차원 라벨 (빈도순, 제조사·관리업체는 Top-N + 기타 + 미상) ----
    has_id = inst["_id"] != ""
    run = has_id & (inst["_status"] == "운행중")

    def topn(col, n):
        cnt = inst.loc[run & (inst[col] != "미상"), col].value_counts()
        top = list(cnt.index[:n])
        return top + ["기타", "미상"]

    makers = topn("_maker_std", TOP_MAKERS)
    maints = topn("_maint_std", TOP_MAINT)
    inst["_mk"] = inst["_maker_std"].map({k: i for i, k in enumerate(makers)}).fillna(makers.index("기타")).astype(int)
    inst.loc[inst["_maker_std"] == "미상", "_mk"] = makers.index("미상")
    inst["_mt"] = inst["_maint_std"].map({k: i for i, k in enumerate(maints)}).fillna(maints.index("기타")).astype(int)
    inst.loc[inst["_maint_std"] == "미상", "_mt"] = maints.index("미상")

    def labels(col):
        v = inst.loc[has_id, col].value_counts()
        lab = [x for x in v.index if x != "미상"] + (["미상"] if "미상" in v.index else [])
        return lab

    status_l = labels("_status")
    if "운행중" in status_l:
        status_l.remove("운행중"); status_l.insert(0, "운행중")
    region_l, btype_l, etype_l = labels("_region"), labels("_btype"), labels("_etype")
    for col, lab, out in [("_status", status_l, "_st"), ("_region", region_l, "_rg"), ("_btype", btype_l, "_bt"), ("_etype", etype_l, "_et")]:
        inst[out] = inst[col].map({k: i for i, k in enumerate(lab)}).fillna(-1).astype(int)

    dims = {
        "maker": makers, "maint": maints, "region": region_l, "btype": btype_l, "etype": etype_l,
        "speed": SPEED_LABELS, "floors": FLOOR_LABELS, "load": LOAD_LABELS, "age": AGE_LABELS, "cycle_age": AGE_LABELS,
        "status": status_l, "origin": ORIGIN_LABELS, "mod_hist": MODH_LABELS, "mclass": MCLS_LABELS, "kind": KINDS,
        "bseg": SEG_LABELS, "bunits": BUNIT_LABELS,
    }
    for k, v in dims.items():
        assert len(v) < 256, k

    # ---- base 큐브 (유효 ID 승강기, 상태 전체) ----
    B = inst[has_id]
    bcols = {"status": "_st", "origin": "_origin", "mod_hist": "_modh", "maker": "_mk", "maint": "_mt", "region": "_rg",
             "btype": "_bt", "etype": "_et", "speed": "_speed", "floors": "_floors", "load": "_load", "age": "_ageb", "cycle_age": "_cageb", "mclass": "_mcls",
             "bseg": "_bs", "bunits": "_bu"}
    bg = B.groupby([bcols[k] for k in bcols], sort=True).size().reset_index(name="n")
    base_cube = to_cube(bg, list(bcols.keys()), list(bcols.values()))
    Q["base_units"] = int(len(B))
    Q["base_units_running"] = int(run.sum())

    # ---- 이벤트 (월별, 운행 상태 필터 없음) ----
    # V0.3 (2026-12-14): NI·RM·분류 불가는 설치 스냅샷 설치일자로 2018-01부터 기록 (공개 검사 관측창과 같은 시작).
    # MOD_M도 2018-01부터 (2026-12-15 Frank 결정, 수시 사유 전체 = MOD). 유형별 기간은 metadata.event_coverage.
    hist_start = max(pd.Timestamp(ARCHIVE_FLOOR), arch_start)
    # V0.7 (2026-12-14): 설치정보 API(스냅샷 기준일 이후 설치분)가 있으면 NI·RM 월을 api_end까지 늘린다
    api_end_ts = pd.Timestamp(api_end) if (api_install and api_end) else None
    months = month_range(hist_start, max(cov_end, api_end_ts) if api_end_ts is not None else cov_end)
    ev_months = month_range(ev_start, cov_end)
    mset = set(months)
    ev_parts = []
    V = inst[has_id].copy()
    V["_iym"] = V["_inst"].dt.strftime("%Y-%m")
    for k, kind in [(0, "NI"), (1, "RM"), (2, "UNCLASSIFIED")]:
        s = V[(V["_origin"] == k) & V["_iym"].isin(mset)]
        ev_parts.append(pd.DataFrame({"_id": s["_id"], "ym": s["_iym"], "kind": kind}))
    # 2026-12-15 Frank 결정: 수시검사 사유(용도변경·민원·부분교체 등) 구분 없이 MOD로 보고, M kit 월별을 2018-01부터 공개.
    # NI 현 설치주기 관측창 max(설치일자, 2018-01-01)~기준일의 첫 수시검사일 월에 1대 (기준일 분류 M kit와 같은 첫 관측일 _hocc).
    # 2026-12-15 개편: NI·RM 모두, 적격 수시(2019-03-28~, RM 교체 다음 날부터)의 첫 검사일 월
    m = V[V["_origin"].isin([0, 1]) & V["_hocc"].notna()]
    m = m.assign(ym=m["_hocc"].dt.strftime("%Y-%m"))
    m = m[m["ym"].isin(mset)]
    ev_parts.append(pd.DataFrame({"_id": m["_id"], "ym": m["ym"], "kind": "MOD_M"}))
    ev = pd.concat(ev_parts, ignore_index=True)
    ev["_p"] = ev["kind"].map(PRECEDENCE)
    pre = len(ev)
    overlap = ev[ev.duplicated(["_id", "ym"], keep=False)].sort_values("_p")
    Q["event_same_month_overlaps"] = overlap.groupby(["_id", "ym"])["kind"].apply(lambda x: "+".join(sorted(x))).value_counts().to_dict()
    # V0.5 검수(GPT V0.5_REVIEW 2절, Frank 12-15 승인): 유형 간 우선순위 귀속을 하지 않는다.
    # NI·RM = 설치월, M kit = 첫 적격 수시월을 유형별로 각자 센다. 중복 제거 키 = (고유번호, 월, 유형).
    # 같은 (고유번호, 월)의 유형 겹침은 event_same_month_overlaps에 진단으로만 남긴다.
    ev = ev.sort_values("_p").drop_duplicates(["_id", "ym", "kind"], keep="first")
    Q["event_dedup_removed"] = pre - len(ev)
    attrs = inst[has_id].set_index("_id")[["_mk", "_rg", "_bt", "_et", "_speed", "_floors", "_load", "_bs", "_bu"]]
    ev = ev.join(attrs, on="_id")
    api_info = None
    if api_end_ts is not None:
        api_ev, api_info = api_install_events(api_install, as_of_ts, api_end_ts, scope, makers, region_l, btype_l, etype_l, Q, bctx)
        mk_info = None
        if api_inspect:
            mk_ev, mk_info = api_mkit_events(api_inspect, as_of_ts, api_end_ts, scope, V, api_ev, attrs)
            api_ev = pd.concat([api_ev, mk_ev], ignore_index=True)
            pre_n = len(api_ev)
            dup = api_ev[api_ev.duplicated(["_id", "ym"], keep=False)]
            mk_info["same_month_overlaps"] = dup.groupby(["_id", "ym"])["kind"].apply(lambda x: "+".join(sorted(x))).value_counts().to_dict()
            api_ev = api_ev.sort_values("_p").drop_duplicates(["_id", "ym", "kind"], keep="first")
            mk_info["dedup_removed"] = int(pre_n - len(api_ev))
            mk_info["monthly_final"] = {ym: int(((api_ev["ym"] == ym) & (api_ev["kind"] == "MOD_M")).sum()) for ym in api_info["months"]}
            for k in ("NI", "RM", "UNCLASSIFIED"):
                api_info[k + "_after_mkit_dedup"] = int((api_ev["kind"] == k).sum())
            api_info["monthly_after_mkit_dedup"] = {ym: {k: int(((api_ev["ym"] == ym) & (api_ev["kind"] == k)).sum()) for k in ("NI", "RM", "UNCLASSIFIED", "MOD_M")} for ym in api_info["months"]}
            api_info["inspect_mkit"] = mk_info
        ev = pd.concat([ev, api_ev], ignore_index=True)
    ev["_ym"] = ev["ym"].map({m: i for i, m in enumerate(months)})
    ev["_kind"] = ev["kind"].map({k: i for i, k in enumerate(KINDS)})
    ecols = {"ym": "_ym", "kind": "_kind", "maker": "_mk", "region": "_rg", "btype": "_bt", "etype": "_et",
             "speed": "_speed", "floors": "_floors", "load": "_load", "bseg": "_bs", "bunits": "_bu"}
    if api_info is not None:
        api_ids = ev.loc[ev["ym"] > str(as_of_ts.date())[:7], "_id"]
        api_info["linked_to_snapshot_rows"] = int(api_ids.isin(set(inst.loc[has_id, "_id"])).sum())
    eg = ev.groupby(list(ecols.values()), sort=True).size().reset_index(name="n")
    events_cube = to_cube(eg, list(ecols.keys()), list(ecols.values()))

    # 대조용: 월×유형 대수, 유형별 상반기 고유 ID, 대응 검사 원본 행(설치·수시)
    monthly = ev.groupby(["ym", "kind"]).size().unstack(fill_value=0)
    in_evp = ev["ym"].isin(set(ev_months))
    distinct = ev[in_evp].groupby("kind")["_id"].nunique().to_dict()
    # 대응 검사 원본 행: NI·RM = 그 달 '설치' 행, MOD_M = 그 달 '수시' 행 (V0.2_DATA_REVIEW B 표와 같은 기준)
    rows_by = {t: L_ev[L_ev["_type"] == t].groupby(["_id", "_ym"]).size().to_dict() for t in ["설치", OCC]}
    rtype = {"NI": "설치", "RM": "설치", "MOD_M": OCC}
    ev["_rows"] = [rows_by[rtype[k]].get((i, y), 0) if k in rtype else 0 for i, y, k in zip(ev["_id"], ev["ym"], ev["kind"])]
    monthly_rows = ev.groupby(["ym", "kind"])["_rows"].sum().unstack(fill_value=0)

    # ---- 판정 불가 진단 (T kit 후보, 시장 실적에 합산 안 함) ----
    P = L_ev[(L_ev["_type"] == PREC) & (L_ev["_origin"] == 0)].copy()
    P["_age_at"] = completed_years(P["_first"], P["_date"])
    P["_focc"] = P["_id"].map(first_occ)
    P = P[(P["_age_at"] >= 24) & (P["_focc"].isna() | (P["_focc"] > P["_date"]))]
    diag_units = P.groupby("_ym")["_id"].nunique()
    diag_rows = P.groupby("_ym").size()
    U = insp[~linked & (insp["_date"] >= ev_start)]
    un_codes = U.groupby("_ym")["_code"].nunique()
    un_rows = U.groupby("_ym").size()
    diagnostics = [{"ym": ym, "units": int(diag_units.get(ym, 0)), "unlinked_codes": int(un_codes.get(ym, 0)),
                    "rows": int(diag_rows.get(ym, 0) + un_rows.get(ym, 0))} for ym in ev_months]

    # ---- 기준일 분류 대조표 (운행중 NI·RM, cycle_age) ----
    BANDS4 = [("15~17년", 15, 17), ("18~20년", 18, 20), ("21~23년", 21, 23), ("24년 이상", 24, 999)]
    T = inst[run_nr]
    class_table = []
    for lab, lo, hi in BANDS4:
        sb = T[(T["_cage"] >= lo) & (T["_cage"] <= hi)]
        for og, ogl in [(0, "NI"), (1, "RM"), (None, "합계")]:
            x = sb if og is None else sb[sb["_origin"] == og]
            vc = x["_mcls"].value_counts()
            class_table.append({"age": lab, "origin": ogl, "target": int(len(x)), "m_kit": int(vc.get(1, 0)),
                                "potential": int(vc.get(2, 0)), "check": int(vc.get(3, 0)),
                                "t_kit": int(vc.get(4, 0)), "observed_24": int(vc.get(5, 0)), "absence_proven": 0})
    # M kit 최초 관측월 검증 계열: 운행중 15~23년 코호트, 과거 파일로 앞당겨진(moved) / 새로 관측된(new)
    C = T[(T["_cage"] >= 15) & (T["_cage"] <= 23) & T["_hocc"].notna()]
    hym, h1ym = C["_hocc"].dt.strftime("%Y-%m"), C["_h1occ"].dt.strftime("%Y-%m")
    moved = C["_h1occ"].notna() & (hym < h1ym)
    new = C["_h1occ"].isna()
    ser = pd.DataFrame({"ym": hym, "o": np.where(C["_origin"] == 0, "NI", "RM"), "k": np.where(moved, "moved", np.where(new, "new", "same"))})
    mser = ser.groupby(["ym", "o", "k"]).size()
    mkit_series = [{"ym": ym, **{f"{o}_{k}": int(mser.get((ym, o, k), 0)) for o in ("NI", "RM") for k in ("moved", "new", "same")}}
                   for ym in sorted(ser["ym"].unique())]
    ser["y"] = ser["ym"].str[:4]
    ysum = ser.groupby(["y", "o", "k"]).size()
    mkit_by_year = {y: {f"{o}_{k}": int(ysum.get((y, o, k), 0)) for o in ("NI", "RM") for k in ("moved", "new", "same")} for y in sorted(ser["y"].unique())}
    mkit_totals = {f"{o}_{k}": int(((ser["o"] == o) & (ser["k"] == k)).sum()) for o in ("NI", "RM") for k in ("moved", "new", "same")}
    history = {
        "archive": Q["archive"], "files": Q["inspect_files"], "event_period": Q["event_period"],
        "class_table": class_table, "checks": history_checks,
        "mkit_first_observed": {"series": mkit_series, "by_year": mkit_by_year, "totals": mkit_totals,
                                "note": "운행중 만 15~23년 코호트의 최초 관측 수시 월. 기존 공개 월별 실적에 더하지 않는 검증 계열"},
        "rules": {"window": "max(설치일자, 2018-01-01) ~ 기준일, 검사종류 = 수시. RM은 설치일 당일 수시 제외(교체 검사)", "potential_requires": "만 15년 도달일 ≥ " + str(cov_ok_from.date()),
                  "t_kit_label": "T kit 추정 · 공개 이력 미관측", "absence_proven": "공개 파일 미관측은 설치주기 전체 부재 입증이 아님 (입증 0대)"},
    }

    # ---- V0.3 NI 검증: 설치 스냅샷 NI·RM ↔ 설치검사 원본 (2018~) ----
    SU = insp[insp["_type"] == SETUP]
    su_res = SU["_res"].astype(str)
    # 합격 판정 (V0.3 확정, 2026-12-14): 검사종류 == 설치 · 검사결과 ∈ {합격, 보완후합격} 정확 일치. 이전 문자열 규칙은 대조용으로만 계산.
    legacy_pass = su_res.str.contains("합격") & ~su_res.str.contains("불합격")
    exact_pass = su_res.isin(SETUP_PASS)
    Q["setup_pass_rule_check"] = {"rows_setup": int(len(SU)), "exact": int(exact_pass.sum()), "legacy_string": int(legacy_pass.sum()),
                                  "disagree": int((exact_pass != legacy_pass).sum())}
    setup_result_values = {str(k): int(v) for k, v in su_res.value_counts().items()}
    SU = SU.assign(_pass=exact_pass.to_numpy(),
                   _lk=linked.loc[SU.index].to_numpy(), _ex=excluded_insp.loc[SU.index].to_numpy())
    SL = SU[SU["_lk"] & ~SU["_ex"]]
    pass_eq = set(SL.loc[SL["_pass"] & (SL["_date"] == SL["_inst"]), "_id"])
    any_su = set(SL["_id"])
    first_pass = SL[SL["_pass"]].groupby("_id")["_date"].min()
    V2 = inst[has_id & inst["_origin"].isin([0, 1]) & (inst["_inst"] >= hist_start) & (inst["_inst"] <= as_of_ts)]
    v2 = pd.DataFrame({"y": V2["_inst"].dt.year.to_numpy(), "o": np.where(V2["_origin"] == 0, "NI", "RM"),
                       "eq": V2["_id"].isin(pass_eq).to_numpy(), "any": V2["_id"].isin(any_su).to_numpy(),
                       "fp": (pd.to_datetime(V2["_id"].map(first_pass.to_dict())) == V2["_inst"]).to_numpy()})
    snap_by_year = []
    for (y, o), g in v2.groupby(["y", "o"]):
        snap_by_year.append({"year": int(y), "origin": o, "units": int(len(g)), "pass_on_install_date": int(g["eq"].sum()),
                             "first_pass_is_install_date": int(g["fp"].sum()), "any_setup_row": int(g["any"].sum()),
                             "no_setup_row": int((~g["any"]).sum())})
    # 검사 쪽: 설치수시구분(2023~ 파일) 신규설치·교체설치 합격 조회코드를 첫 합격일 연도로, 현재 스냅샷 연결 상태별로 센다
    sub_files = [i for i, r in enumerate(Q["inspect_files"]) if r["has_install_occasional_subtype"]]
    SS = SU[SU["_file"].isin(sub_files) & SU["_pass"] & SU["_sub"].isin(["신규설치", "교체설치"])].sort_values("_date")
    SS = SS.drop_duplicates(["_code", "_sub"], keep="first")
    st = np.where(~SS["_lk"], "unlinked", np.where(SS["_ex"], "excluded",
                  np.where(SS["_origin"] == 0, "NI", np.where(SS["_origin"] == 1, "RM", "invalid"))))
    SS = SS.assign(_st=st, _y=SS["_date"].dt.year)
    SS = SS[SS["_date"] >= hist_start]
    setup_by_year = []
    for (y, sb), g in SS.groupby(["_y", "_sub"], observed=True):
        vc = g["_st"].value_counts()
        setup_by_year.append({"year": int(y), "subtype": str(sb), "codes": int(len(g)),
                              **{k: int(vc.get(k, 0)) for k in ["NI", "RM", "invalid", "excluded", "unlinked"]},
                              "on_install_date": int(((g["_st"].isin(["NI", "RM"])) & (g["_date"] == g["_inst"])).sum())})
    SA = SS[SS["_st"].isin(["NI", "RM"]) & (SS["_date"] == SS["_inst"])]
    agree = {f"{sb}|{o}": int(n) for (sb, o), n in SA.groupby(["_sub", "_st"], observed=True).size().items()}
    sub_from = min((Q["inspect_files"][i]["date_min"] for i in sub_files), default=None)
    ni_validation = {
        "period": [months[0], min(months[-1], str(cov_end.date())[:7])],  # 스냅샷·검사 원본 대조 기간 (API 월 제외)
        "snapshot_by_year": snap_by_year, "setup_by_year": setup_by_year, "origin_agreement": agree,
        "subtype_from": sub_from,
        "pass_values": list(SETUP_PASS), "result_values": setup_result_values, "pass_rule_check": Q["setup_pass_rule_check"],
        "rules": {
            "snapshot": "설치 스냅샷 유효 ID · origin NI/RM · 설치일자 2018-01-01~기준일 · 운행 상태 무관",
            "pass": "검사종류 == 설치 이고 검사결과 ∈ {합격, 보완후합격} 정확 일치 (공백 제거 후). 공단 공식 판정 코드표는 확인 필요",
            "setup_side": "설치수시구분이 있는 파일(2023~)의 신규설치·교체설치 합격 조회코드, 첫 합격일 연도. unlinked = 현재 설치 스냅샷에 없는 코드(철거·폐지 삭제, 코드 변경 등 · 스냅샷 생존 편향 상한)",
            "agreement": "합격일 = 설치일자인 코드만, 설치수시구분 × origin",
        },
    }

    # ---- 건물용도별 물량 세그먼트 대조 (V0.6·V0.7, 2026-12-14) ----
    seg_summary = segment_summary(inst, run, run_nr, ev, months, as_of_ts, c, api_info, api_ev if api_end_ts is not None else None)

    # ---- V0.5 Service: 기준일 유지관리 대수 (2026-12-14) ----
    svc_summary = service_summary(inst, run, c, maints, as_of_ts)

    rm_validation = rm_reconcile(inst[has_id], insp, linked, excluded_insp, SU, sub_files, hist_start, as_of_ts)

    recon = {
        "monthly_units": {ym: {k: int(monthly.loc[ym, k]) if k in monthly.columns and ym in monthly.index else 0
                               for k in KINDS} for ym in months},  # 2026-12-15: 전체 월(M kit 2018~ 포함)
        "monthly_rows": {ym: {k: int(monthly_rows.loc[ym, k]) if k in monthly_rows.columns and ym in monthly_rows.index else 0
                              for k in ["NI", "RM", "MOD_M"]} for ym in ev_months},
        "distinct_units": {k: int(v) for k, v in distinct.items()},
        "diagnostics": diagnostics,
        "class_table": class_table,
        "mkit_first_observed": {"by_year": mkit_by_year, "totals": mkit_totals},
        "history_checks": history_checks,
        "inspect_files": [{k: r[k] for k in ("name", "base_date", "encoding", "columns", "rows_total", "blank_rows", "rows",
                                              "date_min", "date_max", "linked_rows", "linked_codes", "unlinked_rows", "unlinked_codes")}
                          for r in Q["inspect_files"]],
        "inspect_rows": Q["inspect_rows"],
        "ni_history": {"monthly": {ym: {k: int(monthly.loc[ym, k]) if k in monthly.columns and ym in monthly.index else 0
                                        for k in ["NI", "RM", "UNCLASSIFIED"]} for ym in months},
                       "yearly": {y: {k: int(monthly.loc[[m for m in monthly.index if m.startswith(y)], k].sum()) if k in monthly.columns else 0
                                      for k in ["NI", "RM"]} for y in sorted({m[:4] for m in months})}},
        "ni_validation": ni_validation,
        "rm_validation": rm_validation,
        **({"api_install": api_info} if api_info else {}),
        "building_segment": seg_summary,
        "service": svc_summary,
        "scope": Q["scope"], "running_units": Q["base_units_running"],
        "scope_excluded_install_rows": Q["scope_excluded_install_rows"], "scope_excluded_inspect_rows": Q["scope_excluded_inspect_rows"],
        "scope_excluded_inspect_rows_all_files": Q["scope_excluded_inspect_rows_all_files"],
    }

    # ---- metadata ----
    api_range = (api_info['months'][0] if api_info['months'][0] == api_info['months'][-1] else f"{api_info['months'][0]}~{api_info['months'][-1]}") if api_info else ""
    api_note = (f" · {api_range}은 설치정보 API 수집분(자료생성일자 {api_info['query_range'][0]}~{api_info['query_range'][1]}, "
                f"창별 행 합계 = totalCount, 설치일자 월). API 월의 '확정'은 현재 빌드에서 수집·검증을 마쳤다는 뜻이며 늦은 등록·하반기 스냅샷 대조로 바뀔 수 있음. 스냅샷 기준일 이후분이라 운행 상태·관리업체·기준일 분류에는 반영하지 않음") if api_info else ""
    mk = api_info.get("inspect_mkit") if api_info else None
    mk_note = (f" · {api_range}은 안전검사이력 API 수집분(승인일 {mk['query_range'][0]}~{mk['query_range'][1]}, 창별 행 합계 = totalCount)의 검사일 {api_range} 수시 중 "
               f"{Q['event_period'][0]} 이후 첫 수시인 NI. 다음 달 이후 승인될 {api_range} 검사는 아직 없어 늘어날 수 있음") if mk else ""
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    colors = maker_colors(makers + maints)
    metadata = {
        "mode": "LIVE",
        "notice": "공공데이터 원본 집계. NI·RM 월별 실적은 2018-01부터(설치 스냅샷 설치일자" + (f", {api_range}은 설치정보 API" if api_info else "") + "). M kit 월별은 2019-03-28 이후 현 설치 주기 최초 적격 수시검사 관측 기준" + (f"({api_range} 검사 API 포함)" if mk else "") + ". 기준일 분류는 해당 적격 수시 기록을 사용한 추정.",
        "generated_at": now,
        "reference_month": months[-1],
        "data_as_of": str(as_of_ts.date()),
        "last_success_at": (api_info.get("last_success_at") if api_info else None) or now,
        "months": months,
        "event_coverage": {"NI": [months[0], months[-1]], "RM": [months[0], months[-1]], "UNCLASSIFIED": [months[0], months[-1]],
                           "MOD_M": [Q["mkit_from"][:7], (months[-1] if (api_info and api_info.get("inspect_mkit")) else ev_months[-1])]},
        "dims": dims,
        "colors": colors,
        "focus_maker": next((i for i, n in enumerate(makers) if n.startswith("현대엘리베이터")), 0),
        "availability": {
            "NI": {"status": "확정", "basis": f"설치일자 월 ({months[0]}~{months[-1]}), 설치 스냅샷 {as_of_ts.date()} 현존분 · 설치일자 = 설치검사 합격일 확인 · 철거·삭제된 승강기는 빠짐" + api_note},
            "RM": {"status": "확정", "basis": f"최초설치일자 ≠ 설치일자, 설치일자 월의 승강기 대수 · 설치 스냅샷 {as_of_ts.date()} 현존분 {months[0]}~{ev_months[-1]}"
                   + (f" · {api_range} 설치정보 API 수집분 · 추후 변경 가능" if api_info else "") + " · 연도 구간별 검사 근거는 RM 차트 각주"},
            "MOD_M": {"status": "최초 관측월", "basis": f"월별 실적 = NI·RM 현 설치주기의 첫 적격 수시검사일 월, 승강기당 1회. 적격 = 검사종류 수시 · 검사일 {Q['mkit_from']} 이후(그 전 수시는 원본 보존, 판정 미사용) · NI는 최초설치일 당일부터, RM은 교체 설치일 다음 날부터. "
                      f"설치수시구분(용도변경·민원요청·부분교체 등)은 구분하지 않음. 실제 8대 안전부품 교체 여부와 법령·부칙 개별 적용 범위는 확인 필요. {Q['mkit_from'][:7]}은 {Q['mkit_from'][8:]}일부터의 부분 월이라 전년 동월 비교 시 주의. NI·RM 설치와 같은 달이어도 유형별로 각자 셈(유형 간 귀속 없음, 2026-12-15 V0.5 검수)" + mk_note},
            "MOD_T": {"status": "추정", "basis": f"기준일 운행중 NI·RM 만 24년 이상 · {Q['mkit_from']} 이후 현 설치주기 적격 수시 미관측. RM 전용 잠재(MOD 잠재 제외). 정밀검사 차수·통과 조건은 사용하지 않음 (2026-12-15)"},
            "potential": {"status": "추정", "basis": f"운행중 NI·RM(NI 최초설치일·RM 교체일 기준 만 경과연수). 공통 잠재(RM·MOD) = 만 15~23년 · {Q['mkit_from']}~{Q['inspect_coverage'][1]} 현 설치주기 적격 수시 미관측. 만 24년 이상(M kit·T kit 적용 추정)은 RM 전용 잠재. 총량은 공통 물량 1회. 설치주기 전체 부재 입증 아님 (2026-12-15)"},
        },
        "coverage": {"inspection": Q["inspect_coverage"], "files": Q["inspect_files"]},
        "history": history,
        "ni_validation": ni_validation,
        "diagnostics": diagnostics,
        "quality": {k: Q[k] for k in ["install_rows", "id_missing_rows", "id_leading_zero_rows", "id_duplicate_rows",
                                      "first_date_invalid", "install_date_invalid", "first_after_install", "install_after_snapshot",
                                      "inspect_rows", "inspect_full_row_duplicates", "inspect_key_conflicts", "inspect_linked_rows",
                                      "inspect_unlinked_rows", "inspect_unlinked_codes", "occasional_before_first_install_rows",
                                      "occasional_after_as_of_rows", "btype_unmapped_rows", "maker_unmapped_names",
                                      "maint_unmapped_names", "speed_missing_rows", "floors_non_integer_rows",
                                      "base_units", "base_units_running", "event_dedup_removed", "inspect_blank_rows", "occasional_before_cycle_rows",
                                      "full_cycle_absence_proven_units", "rm_install_day_occasional_rows_excluded",
                                      "scope_excluded_install_rows", "scope_excluded_inspect_rows", "running_units_all_products",
                                      "scope_excluded_inspect_rows_all_files", "inspect_unlinked_rows_event_period", "inspect_unlinked_codes_event_period"]},
        "scope": {"label": Q["scope"], "excluded_products": sorted(EXCLUDED_PRODUCTS) if scope != "all" else [],
                  "rule": "승강기구분 또는 승강기종류(앞뒤 공백 제거)가 정확히 일치하면 제외"},
        "sources": [
            {"id": "install_csv", "name": "승강기 설치 현황 CSV", "source_date": str(as_of_ts.date()), "status": "연동",
             "rows": Q["install_rows"], "note": f"파일 {len(inst_frames)}개 · {Q['scope']} (제외 {Q['scope_excluded_install_rows']:,}행) · 범위 내 운행중 {Q['base_units_running']:,}대 (전제품 {Q['running_units_all_products']:,}대)"},
            {"id": "inspect_csv", "name": "승강기 검사 결과 CSV", "source_date": "~".join(Q["inspect_coverage"]), "status": "연동",
             "rows": Q["inspect_rows"], "note": f"파일 {len(Q['inspect_files'])}개 (공란 {Q['inspect_blank_rows']:,}행 제외) · 월별 실적 {Q['event_period'][0]}~ · 제외 제품 연결 {Q['scope_excluded_inspect_rows_all_files']:,}행 · 설치 원본 미결합 {Q['inspect_unlinked_rows']:,}행 / {Q['inspect_unlinked_codes']:,}개 코드"},
            ({"id": "install_api", "name": "설치정보 API", "source_date": "~".join(api_info["query_range"]), "status": "연동 (NI·RM 월별)",
              "rows": api_info["rows"], "note": f"{api_range} 설치분 · 프로젝트 범위 NI {api_info['NI']:,} · RM {api_info['RM']:,} · 판정 불가 {api_info['UNCLASSIFIED']:,} · 수집 성공 {api_info.get('last_success_at') or '—'}"}
             if api_info else {"id": "install_api", "name": "설치정보 API", "source_date": None, "status": "미연동", "rows": None, "note": "인증 호출 미확인"}),
            ({"id": "inspect_api", "name": "안전검사이력 API", "source_date": "~".join(mk["query_range"]), "status": "연동 (M kit 월별)",
              "rows": mk["final"], "note": f"승인일 {mk['query_range'][0]}~{mk['query_range'][1]} {mk['rows_in_files']:,}행 · 검사일 {api_range} 수시 {mk['occ_rows_in_period']:,}행 · M kit {mk['final']:,}대 · 수집 성공 {mk.get('last_success_at') or '—'}"}
             if mk else {"id": "inspect_api", "name": "안전검사이력 API", "source_date": None, "status": "미연동", "rows": None, "note": "명세상 최대 7일 조회, 과거 범위 미확인"}),
            {"id": "kesi_stats", "name": "공단 공식 통계", "source_date": "2026-09", "status": "참고 · 미연동", "rows": None, "note": "운행중 897,497대 공표 (기준월 상이)"},
        ],
        "explorer": {"connected": False},
        "building_segment": {k: seg_summary[k] for k in ("order", "rule", "sto_max_units", "sto_max_speed_mmin", "running", "running_check_by_reason",
                                                                  "bunit_labels", "bunit_rule", "running_bunits_speed")},
        "mclass_meta": MCLS_META, "mkit_from": Q["mkit_from"],
        "service": {k: svc_summary[k] for k in ("as_of", "metric", "rule", "running", "std_companies", "top", "other", "unknown",
                                                "non_company_hints", "unavailable")},
    }

    os.makedirs(out_dir, exist_ok=True)
    for name, obj in [("metadata.json", metadata), ("events_cube.json", events_cube), ("base_cube.json", base_cube)]:
        with open(os.path.join(out_dir, name), "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
        log(f"  wrote {name} {os.path.getsize(os.path.join(out_dir, name)):,} bytes")
    if processed_dir:
        os.makedirs(processed_dir, exist_ok=True)
        keep = inst[[c["id"], c["code"], c["first"], c["inst"], c["status"], c["maker"], c["maint"], c["sido"]]
                    + ([c["sigungu"]] if c["sigungu"] else []) + [c["bt_l"], c["bt_s"]]].copy()
        keep["표준 제조사명"] = inst["_maker_std"]; keep["표준 업체명"] = inst["_maint_std"]; keep["화면 건물용도"] = inst["_btype"]
        keep["origin"] = inst["_origin"]; keep["mod_hist"] = inst["_modh"]; keep["최초 관측 수시검사일"] = inst["_first_occ"].dt.strftime("%Y-%m-%d")
        keep["현 주기 첫 적격 수시검사일(2019-03-28~)"] = inst["_hocc"].dt.strftime("%Y-%m-%d"); keep["mclass"] = inst["_mcls"]
        keep["만 경과연수"] = inst["_age"]; keep["교체 기준 만 경과연수"] = inst["_cage"]
        keep["건물용도 세그먼트"] = np.array(SEG_LABELS, dtype=object)[inst["_bs"].to_numpy()]
        keep["세그먼트 사유"] = np.array(SEG_REASONS, dtype=object)[inst["_bs_why"].to_numpy()]
        keep["건물당 호기수"] = inst["_bunits"]
        keep.to_csv(os.path.join(processed_dir, "installations_clean.csv.gz"), index=False, encoding="utf-8-sig")
        with open(os.path.join(processed_dir, "quality.json"), "w", encoding="utf-8") as f:
            json.dump(Q, f, ensure_ascii=False, indent=1, default=str)
    return {"metadata": metadata, "recon": recon, "quality": Q}


def service_summary(inst, run, c, maints, as_of_ts):
    """V0.5 Service 대조표: 기준일 운행중 프로젝트 범위 승강기를 고유번호로 한 번씩, 표준 업체명별로 센다.
    분모 = 같은 조건 전체 운행 대수(기타·미상 포함). Top-N = 미상 제외 표준명 빈도순, 나머지 표준명은 기타."""
    R = inst[run]
    std = R["_maint_std"]
    vc = std.value_counts()
    top = [m for m in maints if m not in ("기타", "미상")]
    raw = R[c["maint"]].fillna("").astype(str).str.strip()
    nospace = lambda x: "".join(unicodedata.normalize("NFKC", x).split())  # noqa: E731
    top_rows = []
    for m in top:
        rv = raw[std == m].value_counts()
        names = [{"raw": k or "(공란)", "units": int(v), "same_name_prefix": nospace(k).startswith(nospace(m))} for k, v in rv.items()]
        top_rows.append({"name": m, "units": int(vc.get(m, 0)), "raw_names": len(names),
                         "raw_names_other_spelling": sum(1 for n in names if not n["same_name_prefix"]), "raw": names})
    other_names = [k for k in vc.index if k not in top and k != "미상"]
    hints = {h: int(vc.get(h, 0)) for h in SERVICE_NON_COMPANY_HINTS if h in vc.index}
    by_seg = R.groupby([R["_mt"], R["_bs"]]).size()
    seg_tab = {maints[mt]: {SEG_LABELS[b]: int(by_seg.get((mt, b), 0)) for b in range(len(SEG_LABELS))} for mt in range(len(maints))}
    out = {
        "as_of": str(as_of_ts.date()),
        "metric": "기준일 유지관리 대수",
        "rule": "기준일 운행중·프로젝트 범위(에스컬레이터·무빙워크 제외) 승강기를 고유번호로 한 번씩 셈. 업체 = 설치 스냅샷 유지관리업체를 config/maintainer_mapping.csv 표준 업체명으로 매핑(법인 동일성이 확인된 지사 표기만 합침). "
                f"Top {len(top)} = 미상 제외 표준명 대수 순, 나머지 표준명은 기타, 공란은 미상(별도 표기). 점유율 분모 = 같은 기준일·필터의 전체 운행 대수(기타·미상 포함), 분모 0이면 계산 불가",
        "running": int(run.sum()),
        "std_companies": int(sum(1 for k in vc.index if k != "미상")),
        "top": [{k: r[k] for k in ("name", "units", "raw_names", "raw_names_other_spelling")} for r in top_rows],
        "other": {"companies": len(other_names), "units": int(sum(int(vc[k]) for k in other_names))},
        "unknown": {"units": int(vc.get("미상", 0))},
        "non_company_hints": {"values": hints, "units": int(sum(hints.values())),
                              "note": "업체명이 아닌 상태 표기로 보이는 값. 매핑표대로 기타에 포함 · 별도 분류 여부는 확인 필요"},
        "unavailable": [
            {"item": "업체 변경 실적", "status": "확인 필요", "why": "설치 스냅샷 1회분뿐이라 이전 관리업체를 알 수 없음. 후속 스냅샷 또는 변경 이력 원천 필요"},
            {"item": "유지관리 계약 건수", "status": "확인 필요", "why": "공개 원천에 계약 단위 정보 없음 (승강기 대수만 있음)"},
            {"item": "유지관리 매출", "status": "확인 필요", "why": "공개 원천에 금액 정보 없음"},
        ],
        "by_segment": seg_tab,
        "top_raw_names": {r["name"]: r["raw"] for r in top_rows},
    }
    out["check"] = {"top_plus_other_plus_unknown": sum(r["units"] for r in top_rows) + out["other"]["units"] + out["unknown"]["units"],
                    "running": out["running"]}
    return out


def segment_summary(inst, run, run_nr, ev, months, as_of_ts, c, api_info, api_ev):
    """건물용도별 물량 세그먼트 대조표. 모든 표는 전체 = APT + APT外 + STO + 확인 필요가 성립해야 한다."""
    def cnt(x):
        vc = pd.Series(x).value_counts()
        return {lab: int(vc.get(i, 0)) for i, lab in enumerate(SEG_LABELS)}
    R = inst[run]
    out = {"order": SEG_LABELS, "sto_max_units": STO_MAX_UNITS, "sto_max_speed_mmin": STO_MAX_SPEED_MMIN,
           "rule": f"STO → APT → APT外 순 판정. STO = 건물당 호기수 ≤ {STO_MAX_UNITS} 그리고 정격속도 ≤ {STO_MAX_SPEED_MMIN} m/min(원천 m/s × 60). "
                   "나머지 중 공동주택 = APT, 그 밖에 용도가 확인된 값 = APT外. 호기수 = 같은 건물 주소(괄호 제외)의 제품 범위 내·폐지 아닌 스냅샷 승강기 수"
                   "(설치 API 월은 + 스냅샷에 없는 API 신규 ID). STO 여부를 모르거나(속도·주소 없음) 용도 결측·미매핑이면 확인 필요."}
    out["running"] = dict(cnt(R["_bs"]), total=int(len(R)))
    why = R.groupby(["_bs", "_bs_why"]).size()
    out["running_check_by_reason"] = {SEG_REASONS[w]: int(why.get((3, w), 0)) for w in range(len(SEG_REASONS)) if why.get((3, w), 0)}
    out["running_by_reason"] = {f"{SEG_LABELS[s]}|{SEG_REASONS[w]}": int(v) for (s, w), v in why.items()}
    # 원천 대·소분류별 (운행중) → 세그먼트
    g = R.groupby([R[c["bt_l"]].str.strip(), R[c["bt_s"]].str.strip(), "_bs"]).size()
    out["running_by_source"] = [{"대": a, "소": b, "segment": SEG_LABELS[s], "units": int(v)} for (a, b, s), v in g.items()]
    # 건물당 호기수 × 속도 (운행중): STO 조건 분해
    nb = R["_bunits"]; fast = R["_speed_mmin"] > STO_MAX_SPEED_MMIN
    out["running_units_speed"] = {"호기수 ≤2 · 속도 ≤105": int(((nb <= STO_MAX_UNITS) & (R["_speed_mmin"] <= STO_MAX_SPEED_MMIN)).sum()),
                                  "호기수 ≤2 · 속도 >105": int(((nb <= STO_MAX_UNITS) & fast).sum()),
                                  "호기수 ≤2 · 속도 없음": int(((nb <= STO_MAX_UNITS) & R["_speed_mmin"].isna()).sum()),
                                  "호기수 >2": int((nb > STO_MAX_UNITS).sum()), "주소 없음": int(nb.isna().sum())}
    sp_ = R["_speed_mmin"]
    out["boundary_check"] = {"호기수 = 2 · 속도 ≤105 → STO": int(((nb == STO_MAX_UNITS) & (sp_ <= STO_MAX_SPEED_MMIN) & (R["_bs"] == 2)).sum()),
                             "호기수 = 3 · 속도 ≤105 → STO 아님": int(((nb == STO_MAX_UNITS + 1) & (sp_ <= STO_MAX_SPEED_MMIN) & (R["_bs"] != 2)).sum()),
                             "호기수 = 3 · 속도 ≤105 중 STO(0이어야 함)": int(((nb == STO_MAX_UNITS + 1) & (R["_bs"] == 2)).sum()),
                             "속도 = 105 · 호기수 ≤2 → STO": int((np.isclose(sp_, STO_MAX_SPEED_MMIN) & (nb <= STO_MAX_UNITS) & (R["_bs"] == 2)).sum()),
                             "속도 105 초과 · 호기수 ≤2 중 STO(0이어야 함)": int(((sp_ > STO_MAX_SPEED_MMIN) & (nb <= STO_MAX_UNITS) & (R["_bs"] == 2)).sum()),
                             "원천 속도 1.75 m/s 대수": int(np.isclose(sp_, 105).sum())}
    out["running_units_per_building"] = {f"{k}대": int((nb == k).sum()) for k in range(1, 5)} | {"5대 이상": int((nb >= 5).sum())}
    # V0.6 STO 조건 분석: 운행중 호기수 구간 × 정격속도 구간 (큐브 차원 bunits × speed와 같은 값이어야 함)
    bu_sp = R.groupby(["_bu", "_speed"]).size()
    out["running_bunits_speed"] = {BUNIT_LABELS[u]: {SPEED_LABELS[v]: int(bu_sp.get((u, v), 0)) for v in range(len(SPEED_LABELS))}
                                   for u in range(len(BUNIT_LABELS))}
    out["bunit_labels"] = BUNIT_LABELS
    out["bunit_rule"] = ("건물당 호기수 구간 = 세그먼트 판정에 쓴 호기수(같은 건물 주소의 제품 범위 내·폐지 아닌 스냅샷 대수)를 "
                         "1 / 2 / 3~4 / 5~9 / 10대 이상 / 주소 없음으로 나눈 것. STO 경계(2대)와 속도 경계(105 m/min)가 구간 경계와 일치")
    # 운행중 NI·RM 기준일 분류(mclass) × 세그먼트, 경과연수 구간별
    T = inst[run_nr]
    bands = [("15~17년", 15, 17), ("18~20년", 18, 20), ("21~23년", 21, 23), ("24년 이상", 24, 999)]
    pot = {}
    for lab, lo, hi in bands:
        x = T[(T["_cage"] >= lo) & (T["_cage"] <= hi)]
        pot[lab] = {"잠재 추정": cnt(x.loc[x["_mcls"] == 2, "_bs"]), "T kit 추정": cnt(x.loc[x["_mcls"] == 4, "_bs"]),
                    "M kit": cnt(x.loc[x["_mcls"] == 1, "_bs"]), "확인 필요(이력)": cnt(x.loc[x["_mcls"] == 3, "_bs"])}
    out["potential_by_age"] = pot
    out["potential_total"] = cnt(T.loc[(T["_mcls"] == 2) & (T["_cage"] >= 15) & (T["_cage"] <= 23), "_bs"])
    out["t_kit_total"] = cnt(T.loc[T["_mcls"] == 4, "_bs"])
    # 월별 이벤트: 연도 × 유형 × 세그먼트 (최종 events와 같은 행)
    E = ev.assign(y=ev["ym"].str[:4])
    yk = E.groupby(["y", "kind", "_bs"]).size()
    out["events_by_year"] = {y: {k: {SEG_LABELS[s]: int(yk.get((y, k, s), 0)) for s in range(len(SEG_LABELS))}
                                  for k in KINDS if any(yk.get((y, k, s), 0) for s in range(len(SEG_LABELS)))}
                             for y in sorted(E["y"].unique())}
    mk = E.groupby(["ym", "kind", "_bs"]).size()
    out["events_by_month_recent"] = {ym: {k: {SEG_LABELS[s]: int(mk.get((ym, k, s), 0)) for s in range(len(SEG_LABELS))}
                                          for k in ("NI", "RM", "MOD_M")} for ym in months[-7:]}
    if api_ev is not None:
        A2 = api_ev[api_ev["kind"].isin(["NI", "RM", "UNCLASSIFIED"])]
        out["api_install_by_reason"] = {f"{k}|{SEG_LABELS[int(s)]}|{SEG_REASONS[int(w)]}": int(v)
                                        for (k, s, w), v in A2.groupby(["kind", "_bs", "_bs_why"]).size().items()}
    return out


def rm_reconcile(inst, insp, linked, excluded, SU, sub_files, hist_start, as_of_ts):
    """V0.4 RM 교체 실적 검증 (2026-12-14). 서빙 JSON에는 넣지 않고 reconciliation.json 에만 남긴다.
    스냅샷 쪽 = 설치일자 연도, 검사 쪽 = (조회코드별) 최초 관측 합격일 연도. 다른 조회코드를 합치지 않는다."""
    R = inst[(inst["_origin"] == 1) & (inst["_inst"] >= hist_start) & (inst["_inst"] <= as_of_ts)][["_id", "_inst"]].copy()
    R["y"] = R["_inst"].dt.year
    L = insp[linked & ~excluded]
    Lr = L[L["_id"].isin(set(R["_id"]))]
    any_first = Lr.groupby("_id")["_date"].min()
    any_last = Lr.groupby("_id")["_date"].max()
    before = Lr.assign(b=Lr["_date"] < Lr["_inst"]).groupby("_id")["b"].any()
    S = SU[SU["_lk"] & ~SU["_ex"] & SU["_id"].isin(set(R["_id"]))]
    s_any = set(S["_id"])
    s_on = set(S.loc[S["_date"] == S["_inst"], "_id"])
    P = S[S["_pass"]]
    p_on = set(P.loc[P["_date"] == P["_inst"], "_id"])
    p_first = P.groupby("_id")["_date"].min()
    sub_ok = S["_file"].isin(sub_files)
    rep_on = set(P.loc[sub_ok.loc[P.index] & (P["_sub"] == "교체설치") & (P["_date"] == P["_inst"]), "_id"])
    new_on = set(P.loc[sub_ok.loc[P.index] & (P["_sub"] == "신규설치") & (P["_date"] == P["_inst"]), "_id"])
    blank_on = set(P.loc[sub_ok.loc[P.index] & ~P["_sub"].isin(["교체설치", "신규설치"]) & (P["_date"] == P["_inst"]), "_id"])
    i = R["_id"]
    R["rows"] = i.isin(set(Lr["_id"]))
    R["setup"] = i.isin(s_any)
    R["setup_on"] = i.isin(s_on)
    R["pass_on"] = i.isin(p_on)
    R["fp_eq"] = (pd.to_datetime(i.map(p_first.to_dict())) == R["_inst"]).to_numpy()  # 합격 행이 없으면 빈 Series dtype 오류 → dict 매핑
    R["pass_any"] = i.isin(set(p_first.index))
    # 상호 배타 진단 범주
    cat = np.select([~R["rows"], ~R["setup"], ~R["setup_on"] & R["pass_any"], ~R["setup_on"], ~R["pass_on"], R["fp_eq"]],
                    ["no_rows", "rows_no_setup", "setup_pass_other_date", "setup_no_pass_other_date", "setup_on_date_not_pass", "first_pass_on_install"],
                    "pass_on_install_but_earlier_pass")
    R["cat"] = cat
    R["rep"] = i.isin(rep_on); R["new"] = i.isin(new_on); R["blank"] = i.isin(blank_on)
    gap = (i.map(any_first) - R["_inst"]).dt.days
    R["gap"] = gap.to_numpy()
    R["before"] = i.map(before).fillna(False).astype(bool).to_numpy()
    R["first_row_year"] = i.map(any_first).dt.year.to_numpy()
    # 설치일 당일 수시검사 (2018~2019 미연결분 진단: 교체가 '수시'로 검사된 흔적인지)
    O = Lr[Lr["_type"] == OCC]
    occ_on = set(O.loc[O["_date"] == O["_inst"], "_id"])
    occ_after = set(O.loc[O["_date"] > O["_inst"], "_id"])
    R["occ_on"] = i.isin(occ_on); R["occ_after"] = i.isin(occ_after)
    oon = O[O["_date"] == O["_inst"]]
    occ_on_results = {}
    for y, g in oon.groupby(oon["_inst"].dt.year):
        occ_on_results[str(int(y))] = {str(k): int(v) for k, v in g.drop_duplicates("_id")["_res"].astype(str).value_counts().items()}
    Rm = R.assign(m=R["_inst"].dt.strftime("%Y-%m"))
    monthly = [{"ym": m, "snapshot_rm": int(len(g)), "setup_pass_on_install_date": int(g["pass_on"].sum()),
                "occasional_on_install_date_no_setup": int((g["occ_on"] & ~g["setup"]).sum())} for m, g in Rm.groupby("m") if m < "2021-01"]
    sub_from_year = min((int(str(insp.loc[insp["_file"] == f, "_date"].min())[:4]) for f in sub_files), default=None)
    by_year = []
    for y, g in R.groupby("y"):
        vc = g["cat"].value_counts()
        nos = g[g["cat"].isin(["no_rows", "rows_no_setup"])]
        row = {"year": int(y), "snapshot_rm": int(len(g)), "code_has_rows": int(g["rows"].sum()), "setup_linked": int(g["setup"].sum()),
               "setup_on_install_date": int(g["setup_on"].sum()), "pass_on_install_date": int(g["pass_on"].sum()),
               "first_pass_is_install_date": int(g["fp_eq"].sum()), "no_setup_row": int((~g["setup"]).sum()),
               "categories": {k: int(vc.get(k, 0)) for k in ["first_pass_on_install", "pass_on_install_but_earlier_pass", "setup_on_date_not_pass",
                                                            "setup_pass_other_date", "setup_no_pass_other_date", "rows_no_setup", "no_rows"]},
               "subtype_available": bool(sub_from_year is not None and y >= sub_from_year),
               "occasional_on_install_date": int(g["occ_on"].sum()),
               "no_setup_but_occasional_on_install_date": int((~g["setup"] & g["occ_on"]).sum()),
               "occ_on_install_only": int((g["occ_on"] & ~g["occ_after"]).sum())}
        if row["subtype_available"]:
            row.update({"replace_pass_on_install_date": int(g["rep"].sum()), "new_pass_on_install_date": int(g["new"].sum()),
                        "blank_subtype_pass_on_install_date": int(g["blank"].sum())})
        if len(nos):
            gg = nos["gap"]
            row["no_setup_diag"] = {"units": int(len(nos)), "has_rows_before_install": int(nos["before"].sum()),
                                    "first_row_gap_days_median": None if gg.isna().all() else float(gg.median()),
                                    "first_row_after_365d": int((gg > 365).sum()), "first_row_within_365d": int(((gg >= 0) & (gg <= 365)).sum()),
                                    "first_row_before_install": int((gg < 0).sum()), "no_rows": int(gg.isna().sum()),
                                    "install_month": {k: int(v) for k, v in nos["_inst"].dt.strftime("%Y-%m").value_counts().sort_index().items()}}
        by_year.append(row)
    # 미연결 RM과 같은 날짜의 '스냅샷 미결합' 설치 합격 행 (식별 근거 없이 합치지 않음 · 날짜 일치 상한만)
    U = SU[~SU["_lk"] & SU["_pass"]]
    u_by_d = U.groupby(U["_date"].dt.strftime("%Y-%m-%d"))["_code"].nunique()
    miss = R[~R["setup"]]
    m_by_d = miss.groupby(miss["_inst"].dt.strftime("%Y-%m-%d")).size()
    date_pair = {}
    for y in sorted(miss["y"].unique()):
        md = m_by_d[[d for d in m_by_d.index if d.startswith(str(y))]]
        date_pair[str(y)] = {"missing_units": int(md.sum()), "unlinked_setup_pass_codes_same_dates": int(sum(u_by_d.get(d, 0) for d in md.index)),
                             "pairable_upper_bound": int(sum(min(v, u_by_d.get(d, 0)) for d, v in md.items())),
                             "unlinked_setup_pass_codes_year": int(sum(v for d, v in u_by_d.items() if d.startswith(str(y))))}
    # 검사 쪽 교체설치 직접 대조 (구분값 있는 파일)
    T = SU[SU["_file"].isin(sub_files) & (SU["_sub"] == "교체설치")]
    insp_side = []
    for y, g in T.groupby(T["_date"].dt.year):
        insp_side.append({"year": int(y), "rows": int(len(g)), "pass_rows": int(g["_pass"].sum()), "codes": int(g["_code"].nunique()),
                          "pass_codes": int(g.loc[g["_pass"], "_code"].nunique())})
    TP = T[T["_pass"]].sort_values("_date").drop_duplicates("_code", keep="first")
    st = np.where(~TP["_lk"], "unlinked", np.where(TP["_ex"], "excluded", np.where(TP["_origin"] == 1, "RM", np.where(TP["_origin"] == 0, "NI", "invalid"))))
    TP = TP.assign(_st=st, y=TP["_date"].dt.year)
    rmlink = TP["_st"] == "RM"
    TP["_on"] = rmlink & (TP["_date"] == TP["_inst"])
    TP["_yx"] = rmlink & (TP["_date"].dt.year != TP["_inst"].dt.year)
    by_pass_year = []
    for y, g in TP.groupby("y"):
        vc = g["_st"].value_counts()
        by_pass_year.append({"year": int(y), "codes": int(len(g)), **{k: int(vc.get(k, 0)) for k in ["RM", "NI", "invalid", "excluded", "unlinked"]},
                             "rm_on_install_date": int(g["_on"].sum()), "rm_other_date": int((rmlink.loc[g.index] & ~g["_on"]).sum()),
                             "rm_install_year_differs": int(g["_yx"].sum())})
    cross = TP[TP["_yx"]]
    cross_detail = {f"{int(a)}->{int(b)}": int(n) for (a, b), n in cross.groupby([cross["y"], cross["_inst"].dt.year]).size().items()}
    # 같은 조회코드에 설치검사 합격이 2건 이상인 RM (V0.4 후속, 대수 환산 금지 · 진단만)
    PP = P.assign(_subok=sub_ok.loc[P.index].to_numpy())
    multi_ids = PP.groupby("_id").size()
    multi_ids = set(multi_ids[multi_ids >= 2].index)
    MP = PP[PP["_id"].isin(multi_ids)].sort_values(["_id", "_date"])
    multi = []
    for y, g in MP.groupby(MP["_inst"].dt.year):
        per = g.groupby("_id")
        nd = per["_date"].nunique()
        last_eq = per.apply(lambda x: x["_date"].max() == x["_inst"].iloc[0])
        first_eq = per.apply(lambda x: x["_date"].min() == x["_inst"].iloc[0])
        orig_eq = per.apply(lambda x: x["_date"].min() == x["_first"].iloc[0])
        res = per["_res"].apply(lambda x: "+".join(sorted(map(str, x))))
        sub = per.apply(lambda x: "+".join(sorted(str(v) if ok else "미제공" for v, ok in zip(x["_sub"], x["_subok"]))))
        att = per["_att"].apply(lambda x: "+".join(sorted(map(str, x))))
        gap = per["_date"].agg(lambda x: (x.max() - x.min()).days)
        multi.append({"install_year": int(y), "units": int(len(nd)), "pass_rows": int(len(g)),
                      "same_date": int((nd == 1).sum()), "different_dates": int((nd > 1).sum()),
                      "latest_pass_is_install_date": int(last_eq.sum()), "earliest_pass_is_install_date": int(first_eq.sum()),
                      "earliest_pass_is_first_install_date": int(orig_eq.sum()),
                      "gap_days_median": float(gap[nd > 1].median()) if (nd > 1).any() else None,
                      "result_combos": {k: int(v) for k, v in res.value_counts().items()},
                      "subtype_combos": {k: int(v) for k, v in sub.value_counts().items()},
                      "attempt_combos": {k: int(v) for k, v in att.value_counts().items()}})
    return {"by_install_year": by_year, "multi_pass": multi, "transition_monthly": monthly, "occasional_on_install_results": occ_on_results, "same_date_unlinked": date_pair, "replace_inspect_rows_by_year": insp_side,
            "replace_by_first_pass_year": by_pass_year, "replace_cross_year": cross_detail, "subtype_from_year": sub_from_year,
            "rules": {"snapshot": "유효 ID · origin RM(최초설치일자≠설치일자) · 설치일자 2018-01-01~기준일 · 프로젝트 범위 · 운행 상태 무관 · 설치일자 연도",
                      "pass": "검사종류 == 설치 · 검사결과 ∈ {합격, 보완후합격}", "inspect_side": "교체설치 합격 조회코드의 최초 관측 합격일 연도",
                      "no_merge": "다른 조회코드는 식별 근거 없이 합치지 않음. same_date_unlinked는 날짜만 같은 상한"}}


def api_install_events(paths, as_of_ts, api_end_ts, scope, makers, region_l, btype_l, etype_l, Q, bctx=None):
    """V0.7: 설치정보 API 레코드(scripts/api_collect.py normalize 결과) → 스냅샷 기준일 이후 NI·RM 월별 이벤트.
    - 열 이름을 설치 CSV와 맞춘 뒤 같은 매핑·구간 규칙을 쓴다(정격속도 m/s 가정 포함).
    - 대상: 설치일자 ∈ (스냅샷 기준일, api_end]. 기준일 이전 설치일은 스냅샷 몫이라 넣지 않고 건수만 남긴다.
    - origin: NI = 최초설치일자 = 설치일자, RM = 다름, 날짜·ID 무효 = 분류 불가. 제품 범위 제외는 설치 CSV와 같다.
    - 새 지역·용도·종류 라벨은 기존 라벨 뒤에 붙인다(기존 인덱스 불변). 제조사는 기존 Top-N 밖이면 '기타'."""
    ren = {"elevatorNo": COL["id"], "frstInstallationDe": COL["first"], "installationDe": COL["inst"], "companyNm": COL["maker"],
           "sido": COL["sido"], "sigungu": COL["sigungu"], "buldPrposLclas": COL["bt_l"], "buldPrposSclas": COL["bt_s"],
           "elvtrKindNm": "승강기종류", "elvtrDiv": "승강기구분", "ratedSpeed": COL["speed"], "shuttleFloorCnt": COL["floors"],
           "liveLoad": "적재하중"}
    frames = [pd.read_csv(p, dtype=str, keep_default_na=False, encoding="utf-8-sig") for p in paths]
    A = pd.concat(frames, ignore_index=True).rename(columns=ren)
    info = {"files": [os.path.basename(p) for p in paths], "rows_in_files": int(len(A))}
    A = A.drop_duplicates(subset=[c for c in A.columns if not c.startswith("_")])
    A["_id"] = A[COL["id"]].str.strip()
    A["_first"] = parse_date(A[COL["first"]])
    A["_inst"] = parse_date(A[COL["inst"]])
    q = A.get("_query_sdt")
    info["query_range"] = [str(q.min()), str(A["_query_edt"].max())] if q is not None and len(A) else [None, None]
    ex = A["승강기구분"].str.strip().isin(EXCLUDED_PRODUCTS) | A["승강기종류"].str.strip().isin(EXCLUDED_PRODUCTS)
    if scope == "all":
        ex[:] = False
    info["scope_excluded_rows"] = int(ex.sum())
    info["install_before_or_on_snapshot_rows"] = int((A["_inst"] <= as_of_ts).sum())
    info["install_after_api_end_rows"] = int((A["_inst"] > api_end_ts).sum())
    info["id_missing_rows"] = int((A["_id"] == "").sum())
    info["install_date_invalid_rows"] = int(A["_inst"].isna().sum())
    A = A[~ex & (A["_id"] != "") & (A["_inst"] > as_of_ts) & (A["_inst"] <= api_end_ts)].copy()
    valid = A["_first"].notna() & (A["_first"] <= A["_inst"])
    A["kind"] = np.where(~valid, "UNCLASSIFIED", np.where(A["_first"] == A["_inst"], "NI", "RM"))
    A["ym"] = A["_inst"].dt.strftime("%Y-%m")
    A["_p"] = A["kind"].map(PRECEDENCE)
    pre = len(A)
    A = A.sort_values("_p").drop_duplicates(["_id", "ym"], keep="first")
    info["dedup_removed"] = int(pre - len(A))
    qq = {}
    mk_std = map_names(A[COL["maker"]], load_mapping("manufacturer_mapping.csv", "제조업체", "표준 제조사명"), qq, "maker")
    info["maker_unmapped_names"] = qq.get("maker_unmapped_names", 0)
    A["_mk"] = mk_std.map({k: i for i, k in enumerate(makers)}).fillna(makers.index("기타")).astype(int)
    A.loc[mk_std == "미상", "_mk"] = makers.index("미상")
    btm = pd.read_csv(os.path.join(CFG, "building_type_mapping.csv"), dtype=str, keep_default_na=False, encoding="utf-8-sig")
    bt_map = {(a, b): v for a, b, v in zip(btm["건물용도(대)"], btm["건물용도(소)"], btm["화면 건물용도"])}
    bt = pd.Series([bt_map.get((a, b)) for a, b in zip(A[COL["bt_l"]], A[COL["bt_s"]])], index=A.index)
    info["btype_unmapped_rows"] = int(bt.isna().sum())
    vals = {"_rg": A[COL["sido"]].str.strip().replace("", "미상"), "_bt": bt.fillna("미상"),
            "_et": A["승강기종류"].str.strip().replace("", "미상")}
    added = {}
    for col, lab in (("_rg", region_l), ("_bt", btype_l), ("_et", etype_l)):
        for v in vals[col].unique():
            if v not in lab:
                lab.append(v)
                added.setdefault(col, []).append(v)
        A[col] = vals[col].map({k: i for i, k in enumerate(lab)}).astype(int)
    info["labels_added"] = added
    sp = pd.to_numeric(A[COL["speed"]].str.strip().str.replace(",", ""), errors="coerce") * 60
    A["_speed"] = np.where(sp.isna(), 5, np.searchsorted([60, 105, 150, 240], sp.fillna(0).to_numpy(), side="left"))
    A["_floors"], _ = band(A[COL["floors"]], [6, 15, 25, 40], FLOOR_LABELS)
    A["_load"], _ = band(A["적재하중"], [750, 1000, 1600], LOAD_LABELS)
    # 건물용도 세그먼트: 건물 키 = address1(도로명 주소). 호기수 = 스냅샷(제품 범위·폐지 제외) 같은 키 대수
    # + 이 API 기간 행 중 스냅샷에 없는 ID 수(신규 건물·신규 호기). 속도는 위와 같은 m/s × 60
    bkey = building_key(A["address1"]) if "address1" in A.columns else pd.Series("", index=A.index)
    snap_cnt, snap_ids = bctx if bctx else (pd.Series(dtype=int), set())
    new = A[~A["_id"].isin(snap_ids) & (bkey != "")].drop_duplicates("_id")
    new_cnt = bkey.loc[new.index].value_counts()
    bunits = (bkey.map(snap_cnt).fillna(0) + bkey.map(new_cnt).fillna(0)).where(bkey != "")
    A["_bs"], A["_bs_why"] = building_segment(A[COL["bt_l"]], A[COL["bt_s"]], bunits, sp)
    A["_bu"] = bunit_band(bunits)
    info["segment_building_key_linked_rows"] = int(bkey.isin(snap_cnt.index).sum())
    info["months"] = month_range(as_of_ts + pd.Timedelta(days=1), api_end_ts)
    for k in ("NI", "RM", "UNCLASSIFIED"):
        info[k] = int((A["kind"] == k).sum())
    info["monthly"] = {ym: {k: int(((A["ym"] == ym) & (A["kind"] == k)).sum()) for k in ("NI", "RM", "UNCLASSIFIED")} for ym in info["months"]}
    info["linked_to_snapshot_rows"] = None  # build()에서 채움
    st = os.path.join(ROOT, "data", "api_raw", "state.json")
    for p in [os.path.join(os.path.dirname(paths[0]), "state.json"), st]:
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                info["last_success_at"] = (json.load(f).get("install") or {}).get("last_success_at")
            break
    Q["api_install_rows"] = info["rows_in_files"]
    info["rows"] = int(len(A))
    cols = ["_id", "ym", "kind", "_p", "_mk", "_rg", "_bt", "_et", "_speed", "_floors", "_load", "_bs", "_bu", "_bs_why", "_inst"]
    return A[cols].reset_index(drop=True), info


def api_mkit_events(paths, as_of_ts, api_end_ts, scope, V, api_ev, attrs):
    """V0.7: 안전검사이력 API → 스냅샷 기준일 이후 월의 MOD_M(M kit) 이벤트. 기존 월별 규칙을 그대로 늘린다.
    - 같은 검사(승강기고유번호, 검사일, 검사종류)가 여러 번 승인되면 최신 lastChiefApprDt 1건만 쓴다.
    - 검사종류 = 수시, 검사일 ∈ (스냅샷 기준일, api_end], 제품 범위 제외는 설치 CSV와 같다.
    - origin: 같은 기간 설치정보 API에 있는 ID는 그 설치(NI/RM, 최초설치일 = 그 설치일자)를, 없으면 6/30 스냅샷 origin을 쓴다.
    - NI·RM origin(NI 설치일 당일부터, RM 교체 다음 날부터)이고, 현 주기 적격 수시(2019-03-28~기준일)가 없던 승강기만 첫 수시 월에 1대 (2026-12-15 개편).
    - 스냅샷·설치 API 어디에도 없는 ID는 미연결로 세고 넣지 않는다. 속성은 스냅샷, 없으면 설치 API 행."""
    frames = [pd.read_csv(p, dtype=str, keep_default_na=False, encoding="utf-8-sig") for p in paths]
    A = pd.concat(frames, ignore_index=True)
    info = {"files": [os.path.basename(p) for p in paths], "rows_in_files": int(len(A))}
    q = A.get("_query_sdt")
    info["query_range"] = [str(q.min()), str(A["_query_edt"].max())] if q is not None and len(A) else [None, None]
    A = A.drop_duplicates(subset=[c for c in A.columns if not c.startswith("_")])
    info["exact_dup_removed"] = info["rows_in_files"] - int(len(A))
    A["_id"] = A["elevatorNo"].str.strip()
    A["_date"] = parse_date(A["inspctDe"])
    A["_kind"] = A["inspctKindNm"].str.strip()
    A["_appr"] = A["lastChiefApprDt"].str.strip()
    n0 = len(A)
    A = A.sort_values("_appr").drop_duplicates(["_id", "_date", "_kind"], keep="last")
    info["natural_key_dup_removed"] = int(n0 - len(A))
    info["inspect_date_range"] = [str(A["_date"].min().date()), str(A["_date"].max().date())]
    info["before_period_rows"] = int((A["_date"] <= as_of_ts).sum())
    info["after_period_rows"] = int((A["_date"] > api_end_ts).sum())
    A = A[(A["_date"] > as_of_ts) & (A["_date"] <= api_end_ts)]
    info["rows_in_period"] = int(len(A))
    ex = A["elvtrDiv"].str.strip().isin(EXCLUDED_PRODUCTS) | A["elvtrKindNm"].str.strip().isin(EXCLUDED_PRODUCTS)
    if scope == "all":
        ex[:] = False
    info["scope_excluded_rows"] = int(ex.sum())
    A = A[~ex & (A["_id"] != "")]
    O = A[A["_kind"] == OCC].copy()
    info["occ_rows_in_period"] = int(len(O))
    snap = V.drop_duplicates("_id").set_index("_id")[["_origin", "_inst", "_hocc"]]
    apiv = api_ev[api_ev["kind"].isin(["NI", "RM", "UNCLASSIFIED"])].drop_duplicates("_id").set_index("_id")
    in_api = O["_id"].isin(apiv.index)
    in_snap = O["_id"].isin(snap.index)
    info["occ_unlinked_rows"] = int((~in_api & ~in_snap).sum())
    O["_org"] = np.where(in_api, O["_id"].map(apiv["kind"]).map({"NI": 0, "RM": 1, "UNCLASSIFIED": 2}), O["_id"].map(snap["_origin"]))
    # 현 설치주기 시작일: 같은 기간 설치 API 행이면 그 설치일자, 아니면 스냅샷 설치일자 (NI는 최초설치일과 같음)
    O["_firstd"] = O["_id"].map(snap["_inst"]).where(~in_api, O["_id"].map(apiv["_inst"]))
    O["_h1"] = O["_id"].map(snap["_hocc"])  # 2018~기준일 현 주기에 이미 수시가 관측된 승강기는 제외
    O = O[~(~in_api & ~in_snap)]
    info["occ_origin_rows"] = {k: int((O["_org"] == v).sum()) for k, v in (("NI", 0), ("RM", 1), ("UNCLASSIFIED", 2))}
    # 2026-12-15: NI·RM 모두. NI는 설치일 당일부터, RM은 교체 설치일 다음 날부터 적격
    N = O[O["_org"].isin([0, 1])]
    from_snap = ~N["_id"].isin(apiv.index)
    bad_first = (N["_date"] < N["_firstd"]) | ((N["_org"] == 1) & (N["_date"] == N["_firstd"]))
    info["occ_before_first_install_rows"] = int(bad_first.sum())
    had_h1 = from_snap & N["_h1"].notna()
    info["occ_ni_already_mkit_units"] = int(N.loc[had_h1, "_id"].nunique())  # 키 이름 유지: NI·RM 중 6월까지 적격 수시가 이미 있던 대수
    info["origin_units"] = {k: int(N.loc[~bad_first & ~had_h1 & (N["_org"] == v), "_id"].nunique()) for k, v in (("NI", 0), ("RM", 1))}
    N = N[~bad_first & ~had_h1]
    f = N.groupby("_id")["_date"].min()
    E = pd.DataFrame({"_id": f.index, "ym": f.dt.strftime("%Y-%m").values, "kind": "MOD_M"})
    E["_p"] = PRECEDENCE["MOD_M"]
    E["_new_install_api"] = E["_id"].isin(apiv.index)
    info["final"] = int(len(E))
    info["from_install_api_units"] = int(E["_new_install_api"].sum())
    att = attrs[~attrs.index.duplicated()]
    E = E.join(att, on="_id")
    api_att = apiv[["_mk", "_rg", "_bt", "_et", "_speed", "_floors", "_load", "_bs", "_bu"]]
    miss = E["_mk"].isna()
    for c in api_att.columns:
        E.loc[miss, c] = E.loc[miss, "_id"].map(api_att[c])
    for c in api_att.columns:
        E[c] = E[c].astype(int)
    info["monthly"] = E.groupby("ym").size().to_dict()
    info["attr_source"] = {"snapshot": int((~miss).sum()), "install_api": int(miss.sum())}
    st = os.path.join(os.path.dirname(paths[0]), "state.json")
    if os.path.exists(st):
        with open(st, encoding="utf-8") as fh:
            info["last_success_at"] = (json.load(fh).get("inspect") or {}).get("last_success_at")
    return E[["_id", "ym", "kind", "_p", "_mk", "_rg", "_bt", "_et", "_speed", "_floors", "_load", "_bs", "_bu"]], info


def to_cube(g, names, cols):
    data = {n: g[c].astype(int).tolist() for n, c in zip(names, cols)}
    data["n"] = g["n"].astype(int).tolist()
    return {"format": "columnar", "length": int(len(g)), "columns": names + ["n"], "data": data}


def month_range(a, b):
    out, y, m = [], a.year, a.month
    while (y, m) <= (b.year, b.month):
        out.append(f"{y}-{m:02d}")
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return out


def maker_colors(names):
    brand = [("현대엘리베이터서비스", "#4FA7A0"), ("현대엘리베이터", "#007D75"), ("오티스서비스", "#7FA3CF"),
             ("오티스엘리베이터", "#4978AD"), ("티케이엘리베이터", "#9A7DBA"), ("미쓰비시", "#D08C3C"),
             ("쉰들러", "#5FA35A"), ("기타", "#B4BEC8"), ("미상", "#D9DEE3")]
    extra = ["#C76B8B", "#6CB4C9", "#8C7B5E", "#A3A34A", "#7C8B96", "#B5838D", "#5E8C7B"]
    out, j = {}, 0
    for n in dict.fromkeys(names):
        hit = next((col for k, col in brand if k in n.replace(" ", "")), None)
        if hit is None:
            hit = extra[j % len(extra)]; j += 1
        out[n] = hit
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--install", nargs="+", required=True)
    ap.add_argument("--inspect", nargs="+", required=True)
    ap.add_argument("--as-of", default="2026-06-30")
    ap.add_argument("--scope", default="project", choices=["project", "all"], help="project = 에스컬레이터·무빙워크 제외, all = 전제품(과거 대조 재현용)")
    ap.add_argument("--out", default=os.path.join(ROOT, "data", "public"))
    ap.add_argument("--processed", default=os.path.join(ROOT, "data", "processed"))
    ap.add_argument("--recon", default=os.path.join(ROOT, "data", "processed", "reconciliation.json"))
    ap.add_argument("--api-install", nargs="+", help="설치정보 API 레코드 csv.gz (api_collect.py normalize 결과, 완료 창만)")
    ap.add_argument("--api-end", help="API 반영 마지막 날 YYYY-MM-DD (예: 2026-07-31)")
    ap.add_argument("--api-inspect", nargs="+", help="안전검사이력 API 레코드 csv.gz (M kit 월별, --api-install 필요)")
    a = ap.parse_args()
    if bool(a.api_install) != bool(a.api_end):
        ap.error("--api-install 과 --api-end 는 함께 지정")
    if a.api_inspect and not a.api_install:
        ap.error("--api-inspect 는 --api-install 과 함께 지정")
    res = build(a.install, a.inspect, a.as_of, a.out, a.processed, a.scope, a.api_install, a.api_end, a.api_inspect)
    os.makedirs(os.path.dirname(a.recon), exist_ok=True)
    with open(a.recon, "w", encoding="utf-8") as f:
        json.dump(res["recon"], f, ensure_ascii=False, indent=1)
    log(json.dumps(res["recon"], ensure_ascii=False, indent=1)[:4000])


if __name__ == "__main__":
    main()
