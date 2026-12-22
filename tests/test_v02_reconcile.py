"""V0.2 대조 테스트.

1) 합성 표본으로 날짜·ID·중복 제거 규칙 확인 (원본 없이 실행 가능)
2) data/processed/reconciliation.json 이 있으면 GPT 대조표(2026 상반기 월별 실적) 수치와 비교
3) 과거 검사 이력 13개 파일 결합·기준일 분류 대조 (HISTORY_COVERAGE_REVIEW.md, 2026-12-14)
   - 예전 H1 전용 이력 범위표(coverage_table*)는 NI·RM 공통 분류(class_table)로 대체되어 더 이상 대조하지 않음

실행: python tests/test_v02_reconcile.py
"""
import io, json, os, sys, tempfile, zipfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import pandas as pd  # noqa: E402
import build_live_data as b  # noqa: E402

EXPECTED = {
    "monthly_units": {  # 월: (NI, RM, M kit)
        "2026-01": (1622, 948, 1256), "2026-02": (1319, 819, 782), "2026-03": (1535, 1045, 951),
        "2026-04": (1556, 1686, 1245), "2026-05": (1420, 1612, 914), "2026-06": (1383, 1679, 1095)},
    "distinct_units": {"NI": 8835, "RM": 7789, "MOD_M": 6243},
    "diagnostics": {"2026-01": (1395, 56), "2026-02": (969, 50), "2026-03": (845, 38),
                    "2026-04": (770, 46), "2026-05": (574, 71), "2026-06": (511, 310)},
    "coverage": {"15~17년": (62186, 82, 0, 62104), "18~20년": (62224, 168, 0, 62056),
                 "21~23년": (62007, 1167, 0, 60840), "24년 이상": (51768, 941, 0, 50827)},
    # 잠재 대상 NI(최초설치일) + RM(교체 설치일) 합산 (2026-12-11 Frank 확정): (대상, 확인된 MOD, 이력 없음 확인, 이력 미확인, 그중 RM)
    "coverage_merged": {"15~17년": (71585, 107, 0, 71478, 9399), "18~20년": (67932, 240, 0, 67692, 5708),
                        "21~23년": (63752, 1297, 0, 62455, 1745), "24년 이상": (52754, 970, 0, 51784, 986)},
    "monthly_rows": {  # 대응 검사 원본 행 (NI·RM=설치, M kit=수시)
        "2026-01": (1985, 1019, 1406), "2026-02": (1520, 904, 868), "2026-03": (1849, 1093, 1111),
        "2026-04": (1863, 1779, 1536), "2026-05": (1650, 1722, 963), "2026-06": (1639, 1771, 1273)},
}

INST_HDR = ["시도", "시군구", "승강기고유번호", "승강기종류", "운행층수", "정격속도", "적재하중", "제조업체", "유지관리업체",
            "건물용도(대)", "건물용도(소)", "최초설치일자", "설치일자", "승강기상태", "검사결과이력조회코드"]
INSP_HDR = ["검사결과이력조회코드", "검사일자", "검사종류", "검사차수", "검사결과", "설치수시구분"]


def synthetic():
    inst = [
        # id(선행0), 최초=설치 → NI 2026-03 설치 + 3/30 수시, 4/8 후속 → M kit 3월 1대 (NI와 같은 월 → M kit 귀속)
        ["서울", "강남구", "0012345", "승객용", "10", "1.5", "1000", "현대엘리베이터(주)", "", "공동주택", "기타", "2026-03-02", "2026-03-02", "운행중", "A1"],
        # 2001년 NI, 4/8 수시만 → M kit 4월, 이력 있음
        ["부산", "해운대구", "0099", "승객용", "5", "1", "750", "", "", "공동주택", "기타", "2001-05-01", "2001-05-01", "운행중", "A2"],
        # RM: 설치 2026-02
        ["서울", "중구", "777", "승객용", "20", "2.5", "1600", "", "", "공동주택", "기타", "1995-01-01", "2026-02-10", "운행중", "A3"],
        # 2000년 NI, 수시 없음, 25년+ 정밀검사 → 진단 1대, mod_hist 확인 필요
        ["서울", "중구", "888", "승객용", "7", "1", "900", "", "", "공동주택", "기타", "2000-01-15", "2000-01-15", "운행중", "A4"],
        # 에스컬레이터 (제품 범위 제외) — NI 2026-04 설치 + 수시검사, 어디에도 집계되면 안 됨
        ["서울", "중구", "555", "에스컬레이터", "2", "0.5", "", "", "", "판매시설", "기타", "2026-04-01", "2026-04-01", "운행중", "A6"],
        # 이력 분류용 (기준일 2026-06-30, 설치일자 기준 만 경과연수)
        # B1: NI 2008 → 18년, 2018 파일에 수시 → M kit (과거 파일로 새로 관측)
        ["서울", "중구", "B1", "승객용", "7", "1", "900", "", "", "공동주택", "기타", "2008-01-01", "2008-01-01", "운행중", "C1"],
        # B2: NI 2005 → 21년, 15년 도달 2020 → 2019~2025 파일 공백이라 확인 필요
        ["서울", "중구", "B2", "승객용", "7", "1", "900", "", "", "공동주택", "기타", "2005-03-01", "2005-03-01", "운행중", "C2"],
        # B3: NI 2011-01-01 → 15년, 15년 도달 2026-01-01 (확보 범위) · 수시 없음 → 잠재 추정
        ["서울", "중구", "B3", "승객용", "7", "1", "900", "", "", "공동주택", "기타", "2011-01-01", "2011-01-01", "운행중", "C3"],
        # B4: RM 교체 2009-05-01 → 17년, 교체 전(2018 이전 아님: 2009 교체 전 수시는 자료에 없음) → 2018 수시는 교체 후라 M kit
        ["서울", "중구", "B4", "승객용", "7", "1", "900", "", "", "공동주택", "기타", "1990-01-01", "2009-05-01", "운행중", "C4"],
        # B5: RM 교체 2018-09-01 → 7년, 2018-03 수시는 교체 전이라 이월 안 함 (mclass 0, mod_hist 확인 필요)
        ["서울", "중구", "B5", "승객용", "7", "1", "900", "", "", "공동주택", "기타", "1995-01-01", "2018-09-01", "운행중", "C5"],
        # B6: RM 교체 2018-05-02, 같은 날 수시검사 → 교체 검사로 보고 MOD 흔적에서 제외 (2026-12-14 Frank 확정)
        ["서울", "중구", "B6", "승객용", "7", "1", "900", "", "", "공동주택", "기타", "1990-01-01", "2018-05-02", "운행중", "C6"],
        # ID 결측
        ["서울", "중구", "", "승객용", "7", "1", "900", "", "", "공동주택", "기타", "2010-01-01", "2010-01-01", "운행중", "A5"],
    ]
    insp = [["A1", "2026-03-02", "설치", "1", "합격", "신규설치"], ["A1", "2026-03-30", "수시", "1", "조건부합격(1개월/서류검사)", "용도변경"],
            ["A1", "2026-04-08", "수시", "2", "조건후합격", "용도변경"], ["A2", "2026-04-08", "수시", "1", "합격", "부분교체"],
            ["A3", "2026-02-10", "설치", "1", "합격", "교체설치"], ["A4", "2026-05-20", "정밀", "1", "합격", ""],
            ["A6", "2026-04-01", "설치", "1", "합격", "신규설치"], ["A6", "2026-04-20", "수시", "1", "합격", "부분교체"],
            ["ZZ", "2026-06-01", "정기", "1", "합격", ""]]
    d = tempfile.mkdtemp()
    zp, cp = os.path.join(d, "i.zip"), os.path.join(d, "s_20260630.csv")
    # 과거 파일: CP949 · 10열(설치수시구분 없음) · YYYYMMDD · 전 열 공란 1행
    hp = os.path.join(d, "s_20181231.csv")
    hist = [["C1", "20180305", "수시", "1", "합격"], ["C4", "20180410", "수시", "1", "합격"], ["C5", "20180320", "수시", "1", "합격"], ["C6", "20180502", "수시", "1", "합격"],
            ["C3", "20180601", "정기", "1", "합격"], ["", "", "", "", ""], ["YY", "20180701", "정기", "1", "합격"]]
    pd.DataFrame(hist, columns=INSP_HDR[:5]).to_csv(hp, index=False, encoding="cp949")
    buf = io.StringIO(); pd.DataFrame(inst, columns=INST_HDR).to_csv(buf, index=False)
    with zipfile.ZipFile(zp, "w") as z:
        z.writestr("a.csv", buf.getvalue().encode("utf-8-sig"))
    pd.DataFrame(insp, columns=INSP_HDR).to_csv(cp, index=False, encoding="utf-8-sig")
    res = b.build([zp], [hp, cp], "2026-06-30", os.path.join(d, "out"))
    r, q = res["recon"], res["quality"]
    mu = r["monthly_units"]
    assert mu["2026-03"]["MOD_M"] == 1 and mu["2026-03"]["NI"] == 1, mu["2026-03"]   # 같은 월 NI·M kit 유형별 보존 (V0.5 검수)
    assert mu["2026-04"]["MOD_M"] == 1, mu["2026-04"]                                # 4/8 후속검사로 이동하지 않음
    assert mu["2026-02"]["RM"] == 1
    assert sum(v["MOD_T"] for v in mu.values()) == 0                                  # T kit 생성 안 함
    dg = {d["ym"]: d for d in r["diagnostics"]}
    assert dg["2026-05"]["units"] == 1 and dg["2026-06"]["unlinked_codes"] == 1, dg
    assert q["id_leading_zero_rows"] == 2 and q["id_missing_rows"] == 1
    assert mu["2026-04"]["NI"] == 0 and q["scope_excluded_install_rows"] == 1 and q["scope_excluded_inspect_rows"] == 2, (mu["2026-04"], q)
    assert q["inspect_unlinked_rows_event_period"] == 1 and q["inspect_unlinked_rows"] == 2  # 설치 원본 미결합(ZZ, 과거 YY)은 제품 제외와 구분
    md = json.load(open(os.path.join(d, "out", "metadata.json"), encoding="utf-8"))
    assert md["availability"]["MOD_T"]["status"] == "추정" and "MOD_K" not in md["availability"] and md["availability"]["potential"]["status"] == "추정"
    # 과거 파일 검증
    f0 = q["inspect_files"][0]
    assert (f0["encoding"], f0["columns"], f0["blank_rows"], f0["rows"], f0["date_format"]["YYYYMMDD"]) == ("cp949", 5, 1, 6, 6), f0
    assert (f0["linked_rows"], f0["unlinked_rows"]) == (5, 1), f0
    assert q["rm_install_day_occasional_rows_excluded"] == 1                          # B6 RM 설치일 당일 수시 제외
    assert q["archive"]["gaps"] == [["2019-01-01", "2025-12-31"]], q["archive"]
    assert q["occasional_before_cycle_rows"] == 1                                     # B5 교체 전 수시 이월 안 함
    T = {(c["age"], c["origin"]): c for c in r["class_table"]}
    # 2026-12-15 개편: 적격 수시는 2019-03-28 이후만, 필요한 관측 범위 = max(2019-03-28, 설치일)~기준일이 파일로 덮여야 함 (합성 표본은 2019~2025 공백)
    assert T[("18~20년", "NI")]["m_kit"] == 0 and T[("18~20년", "NI")]["check"] == 1   # B1: 2018-03 수시는 판정 미사용, 공백 → 확인 필요
    assert T[("21~24년", "NI")]["check"] == 1                                           # B2 (공백)
    assert T[("15~17년", "NI")]["check"] == 1                                           # B3 (공백)
    assert T[("15~17년", "RM")]["m_kit"] == 0 and T[("15~17년", "RM")]["check"] == 1   # B4: 2018-04 수시 판정 미사용
    assert T[("25년 이상", "NI")]["t_kit"] == 1 and T[("25년 이상", "NI")]["observed_25"] == 1, T[("25년 이상", "NI")]  # A4 / A2
    mt = r["mkit_first_observed"]["totals"]
    assert (mt["NI_new"], mt["RM_new"]) == (0, 0), mt                                  # 2019-03-28 이전 관측만 있던 B1·B4는 M kit 아님
    assert sum(v["MOD_M"] for v in mu.values()) == 2 and mu["2018-03"]["MOD_M"] == 0    # 2019-03-28 이전 수시는 월별 M kit에도 없음
    print("synthetic OK")


# 프로젝트 범위(에스컬레이터·무빙워크 제외) 대조값: CONTRACT_PROPOSAL_POST_RM_POTENTIAL_SCOPE_V2.md
EXPECTED_PROJECT = {
    "running_units": 836876, "scope_excluded_install_rows": 42010, "scope_excluded_inspect_rows": 24597,
    # M kit: 2026-12-15 Frank 결정 후 = NI 현 주기 관측창(2018~)의 첫 수시 월 (이전 H1 전용 값 1199/706/860/1139/835/1043)
    # 2026-12-15 개편 후 M kit = NI·RM 첫 적격 수시(2019-03-28~) 월. 12-14 H1 전용 1199/706/860/1139/835/1043, 12-15 오전 2018~NI 765/645/850/1127/829/1022
    # 12-15 V0.5 검수: 유형별 보존(ID·월·유형). 우선순위 귀속 때 값 1600/1268/1464/1540/1378/1351 · M kit 915/1123
    "monthly_units": {"2026-01": (1602, 944, 788), "2026-02": (1271, 808, 669), "2026-03": (1471, 1035, 882), "2026-04": (1551, 1680, 1157), "2026-05": (1379, 1600, 916), "2026-06": (1361, 1673, 1125)},
}

# 과거 검사 이력 (HISTORY_COVERAGE_REVIEW.md, 2026-12-14)
# 파일별: 기준일 → (전체 행, 공란, 실제 행, 결합 행, 결합 코드, 미결합 행, 미결합 코드, 검사일 시작, 끝, 인코딩, 열)
EXPECTED_FILES = {
    "20181231": (948057, 0, 948057, 934565, 638854, 13492, 10064, "2018-01-02", "2018-12-31", "cp949", 10),
    "20191231": (997148, 0, 997148, 985978, 667646, 11170, 7860, "2019-01-02", "2019-12-31", "cp949", 10),
    "20201231": (1001114, 0, 1001114, 991788, 684259, 9326, 6401, "2020-01-01", "2020-12-31", "cp949", 10),
    "20211231": (1024133, 0, 1024133, 1017442, 695216, 6691, 4572, "2021-01-01", "2021-12-31", "cp949", 10),
    "20220630": (541256, 0, 541256, 538638, 408047, 2618, 1981, "2022-01-03", "2022-06-30", "cp949", 10),
    "20221231": (613258, 0, 613258, 611051, 454889, 2207, 1766, "2022-07-01", "2022-12-31", "cp949", 10),
    "20230630": (627317, 0, 627317, 625350, 470595, 1967, 1504, "2023-01-01", "2023-06-30", "cp949", 11),
    "20231231": (641720, 0, 641720, 640248, 475568, 1472, 1136, "2023-07-01", "2023-12-31", "cp949", 11),
    "20240630": (618955, 0, 618955, 617719, 462826, 1236, 903, "2024-01-02", "2024-06-30", "utf-8-sig", 11),
    "20241231": (634630, 0, 634630, 633773, 475892, 857, 659, "2024-07-01", "2024-12-31", "utf-8-sig", 11),
    "20250630": (633642, 0, 633642, 633032, 480844, 610, 462, "2025-01-02", "2025-06-30", "utf-8-sig", 11),
    "20251231": (1048575, 417667, 630908, 630500, 475840, 408, 325, "2025-07-01", "2025-12-31", "utf-8-sig", 11),
    "20260630": (621528, 0, 621528, 620937, 474864, 591, 483, "2026-01-01", "2026-06-30", "utf-8-sig", 11),
}
# (연령, origin) → (대상, M kit, 잠재 추정, 확인 필요, T kit 추정, 24년+ 수시 관측)
# 2026-12-15 MOD 판정 개편 대조값 (GPT 요청서 4절): 적격 수시 2019-03-28~, RM 교체 다음 날부터, 2017년 도달 공백 확인 필요 폐지
# (대상, M kit, 공통 잠재, 확인 필요, T kit 추정, 25년+ M kit)
# 2026-12-22 Frank: 경계 만 15/18/21/25년 → 21~24년 공통, 25년 이상 RM 전용 (15~17·18~20 값은 이전과 같음)
EXPECTED_CLASS = {
    ("15~17년", "NI"): (57854, 550, 57304, 0, 0, 0), ("15~17년", "RM"): (9267, 135, 9132, 0, 0, 0),
    ("18~20년", "NI"): (59011, 844, 58167, 0, 0, 0), ("18~20년", "RM"): (5579, 196, 5383, 0, 0, 0),
    ("21~24년", "NI"): (68860, 5716, 63144, 0, 0, 0), ("21~24년", "RM"): (2018, 392, 1626, 0, 0, 0),
    ("15~17년", "합계"): (67121, 685, 66436, 0, 0, 0), ("18~20년", "합계"): (64590, 1040, 63550, 0, 0, 0),
    ("21~24년", "합계"): (70878, 6108, 64770, 0, 0, 0),
    ("25년 이상", "NI"): (37891, 0, 0, 0, 17947, 19944), ("25년 이상", "RM"): (599, 0, 0, 0, 293, 306),
    ("25년 이상", "합계"): (38490, 0, 0, 0, 18240, 20250),
}
EXPECTED_PRE_CUTOFF_ONLY = {"15~24년": 387, "25년 이상": 521, "all": 908}  # 2026-12-22 경계 25년
# 최초 관측 연도 → (NI 이동, RM 이동, NI 신규, RM 신규)
EXPECTED_MKIT_YEAR = {"2019": (3, 1, 347, 31), "2020": (3, 1, 282, 45), "2021": (5, 0, 314, 41), "2022": (2, 0, 447, 36), "2023": (0, 0, 728, 93), "2024": (2, 0, 1365, 89), "2025": (90, 17, 2094, 161), "2026": (0, 0, 0, 0)}  # 2026-12-22 코호트 15~24년
EXPECTED_CHECKS = {"window_occasional_rows_15_24": {"NI": 10307, "RM": 1078, "all": 11385}, "window_occasional_rows_before_15": {"NI": 1088, "RM": 198, "all": 1286}, "units_only_before_15": 798, "anniv_2017_units": {"NI": 12898, "RM": 366}, "anniv_2017_unobserved": {"NI": 11021, "RM": 298}}  # 2026-12-22 15~24년


def check_all_products(r):
    """전제품 범위 (V0.2 최초 대조표, 과거 재현용)."""
    bad = []
    for ym, (ni, rm, mk) in EXPECTED["monthly_units"].items():
        got = r["monthly_units"][ym]
        for k, e in [("NI", ni), ("RM", rm), ("MOD_M", mk)]:
            if got[k] != e: bad.append(f"{ym} {k} {got[k]} != {e}")
    for k, e in EXPECTED["distinct_units"].items():
        if r["distinct_units"].get(k) != e: bad.append(f"distinct {k} {r['distinct_units'].get(k)} != {e}")
    for d in r["diagnostics"]:
        e = EXPECTED["diagnostics"][d["ym"]]
        if (d["units"], d["unlinked_codes"]) != e: bad.append(f"diag {d['ym']} {(d['units'], d['unlinked_codes'])} != {e}")
    # coverage / coverage_merged (H1 전용 이력 범위표)는 2026-12-14 NI·RM 공통 분류로 대체되어 대조하지 않음 (값은 기록용으로 보존)
    for ym, e in EXPECTED["monthly_rows"].items():
        got = tuple(r["monthly_rows"][ym][k] for k in ("NI", "RM", "MOD_M"))
        if got != e: bad.append(f"rows {ym} {got} != {e}")
    if r.get("running_units", 872554) != 872554: bad.append(f"running {r.get('running_units')} != 872554")
    return bad


def check_project(r):
    E, bad = EXPECTED_PROJECT, []
    for k in ("running_units", "scope_excluded_install_rows", "scope_excluded_inspect_rows"):
        if r.get(k) != E[k]: bad.append(f"{k} {r.get(k)} != {E[k]}")
    for ym, (ni, rm, mk) in E["monthly_units"].items():
        got = r["monthly_units"][ym]
        for k, e in [("NI", ni), ("RM", rm), ("MOD_M", mk)]:
            if got[k] != e: bad.append(f"{ym} {k} {got[k]} != {e}")
        if got["MOD_T"] != 0: bad.append(f"{ym} MOD_T 생성됨")
    # 과거 검사 이력
    if r.get("inspect_rows") != 9533666: bad.append(f"inspect_rows {r.get('inspect_rows')} != 9533666")
    files = {f["base_date"]: f for f in r.get("inspect_files", [])}
    for bd, e in EXPECTED_FILES.items():
        f = files.get(bd)
        if not f: bad.append(f"file {bd} 없음"); continue
        got = (f["rows_total"], f["blank_rows"], f["rows"], f["linked_rows"], f["linked_codes"], f["unlinked_rows"], f["unlinked_codes"],
               f["date_min"], f["date_max"], f["encoding"], f["columns"])
        if got != e: bad.append(f"file {bd} {got} != {e}")
    T = {(c["age"], c["origin"]): c for c in r.get("class_table", [])}
    for k, e in EXPECTED_CLASS.items():
        c = T.get(k, {})
        got = tuple(c.get(x) for x in ("target", "m_kit", "potential", "check", "t_kit", "observed_25"))
        if got != e: bad.append(f"class {k} {got} != {e}")
        if c.get("absence_proven") != 0: bad.append(f"absence_proven {k} != 0")
    by = r.get("mkit_first_observed", {}).get("by_year", {})
    for y, e in EXPECTED_MKIT_YEAR.items():
        v = by.get(y, {})
        got = tuple(v.get(x) for x in ("NI_moved", "RM_moved", "NI_new", "RM_new"))
        if got != e: bad.append(f"mkit {y} {got} != {e}")
    for k, e in EXPECTED_CHECKS.items():
        if r.get("history_checks", {}).get(k) != e: bad.append(f"check {k} {r.get('history_checks', {}).get(k)} != {e}")
    # 2026-12-15 M kit 월별 2018~: 정제 원본(NI · 현 주기 첫 수시월)으로 다시 센 값 = 월별 MOD_M (스냅샷 기간 2018-01~2026-06)
    cp = os.path.join(ROOT, "data", "processed", "installations_clean.csv.gz")
    if os.path.exists(cp):
        c = pd.read_csv(cp, dtype=str, keep_default_na=False, usecols=["origin", "설치일자", "현 주기 첫 적격 수시검사일(2019-03-28~)"])
        f = c["현 주기 첫 적격 수시검사일(2019-03-28~)"]
        sel = c["origin"].isin(["0", "1"]) & (f != "")  # V0.5 검수: 설치월과 같아도 유형별 보존(우선순위 귀속 없음)
        want = f[sel].str[:7].value_counts()
        for ym, v in r["monthly_units"].items():
            if ym <= "2026-06" and v["MOD_M"] != int(want.get(ym, 0)): bad.append(f"M kit 재집계 {ym} {v['MOD_M']} != {int(want.get(ym, 0))}")
        if any(v["MOD_M"] for ym, v in r["monthly_units"].items() if ym < "2019-03"): bad.append("2019-03 이전 M kit 있음")
    qp = os.path.join(ROOT, "data", "processed", "quality.json")
    if os.path.exists(qp):
        pc = json.load(open(qp, encoding="utf-8")).get("mkit_pre_cutoff_only_units")
        if pc != EXPECTED_PRE_CUTOFF_ONLY: bad.append(f"2019-03-27까지만 관측 {pc} != {EXPECTED_PRE_CUTOFF_ONLY}")
    return bad


def real():
    ok = True
    for fname, label, fn in [("reconciliation.json", "프로젝트 범위", check_project),
                             ("reconciliation_all_products.json", "전제품(과거 대조)", check_all_products)]:
        p = os.path.join(ROOT, "data", "processed", fname)
        if not os.path.exists(p):
            print(f"{fname} 없음 → {label} 대조 생략"); continue
        bad = fn(json.load(open(p, encoding="utf-8")))
        print(f"{label}:", "ALL MATCH" if not bad else "\n  ".join(["MISMATCH"] + bad))
        ok = ok and not bad
    return ok


if __name__ == "__main__":
    synthetic()
    sys.exit(0 if real() else 1)
