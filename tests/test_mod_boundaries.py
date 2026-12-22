"""MOD 판정·잠재시장 개편 (2026-12-15) 경계 테스트 — 원본 없이 합성 표본으로 실행.

경계:
- 수시검사일 2019-03-27(판정 미사용) / 2019-03-28(적격, 포함)
- 기준일 2026-06-30에 만 24년 / 만 25년 (설치일 2001-07-01 / 2001-06-30) — 2026-12-22 Frank: 경계 만 15/18/21/25년
- RM 교체 설치일 당일 수시(제외) / 다음 날 수시(적격)
분류: 15~24 관측 = M kit(1), 15~24 미관측 = 공통 잠재(2), 25+ 미관측 = T kit 추정(4, RM 전용 잠재), 25+ 관측 = 25년 이상 M kit(5, RM 전용 잠재)

실행: python tests/test_mod_boundaries.py
"""
import io, json, os, sys, tempfile, zipfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import pandas as pd  # noqa: E402
import build_live_data as b  # noqa: E402

INST_HDR = ["시도", "시군구", "승강기고유번호", "승강기종류", "운행층수", "정격속도", "적재하중", "제조업체", "유지관리업체",
            "건물용도(대)", "건물용도(소)", "최초설치일자", "설치일자", "승강기상태", "검사결과이력조회코드"]
INSP_HDR = ["검사결과이력조회코드", "검사일자", "검사종류", "검사차수", "검사결과", "설치수시구분"]

# (ID, 최초설치일, 설치일, [수시검사일...], 기대 mclass, 기대 mod_hist 관측 여부, 설명)
CASES = [
    ("C0327", "2008-01-01", "2008-01-01", ["2019-03-27"], 2, False, "만 18년 NI · 수시 2019-03-27 → 판정 미사용 → 공통 잠재"),
    ("C0328", "2008-01-01", "2008-01-01", ["2019-03-28"], 1, True, "만 18년 NI · 수시 2019-03-28 → M kit (경계 포함)"),
    ("C0327B", "2008-01-01", "2008-01-01", ["2019-03-27", "2019-03-28"], 1, True, "전후 모두 수시 → 2019-03-28 첫 적격 사용"),
    ("A24U", "2001-07-01", "2001-07-01", [], 2, False, "기준일 만 24년 · 미관측 → 공통 잠재 (2026-12-22 경계 25년)"),
    ("A25U", "2001-06-30", "2001-06-30", [], 4, False, "기준일 만 25년 · 미관측 → T kit 추정 (RM 전용 잠재)"),
    ("A24O", "2001-07-01", "2001-07-01", ["2020-01-15"], 1, True, "만 24년 · 관측 → M kit"),
    ("A25O", "2001-06-30", "2001-06-30", ["2020-01-15"], 5, True, "만 25년 · 관측 → 25년 이상 M kit (RM 전용 잠재)"),
    ("A25P", "2001-06-30", "2001-06-30", ["2019-03-27"], 4, False, "만 25년 · 2019-03-27까지만 관측 → T kit 추정"),
    ("R_SAME", "1990-01-01", "2009-05-01", [], 2, False, "RM 만 17년 · 수시 없음 → 공통 잠재 (아래 당일 사례의 대조군)"),
    ("R_DAY0", "1990-01-01", "2020-05-04", ["2020-05-04"], 0, False, "RM 교체 당일 수시 → 제외 (mod_hist 미관측)"),
    ("R_DAY1", "1990-01-01", "2020-05-04", ["2020-05-05"], 0, True, "RM 교체 다음 날 수시 → 적격 (mod_hist 관측)"),
    ("R_PRE", "1990-01-01", "2020-05-04", ["2020-05-03"], 0, False, "RM 교체 전날 수시 → 이월 안 함"),
    ("N_DAY0", "2020-05-04", "2020-05-04", ["2020-05-04"], 0, True, "NI 설치 당일 수시 → 적격 (NI는 당일부터)"),
]


def run():
    d = tempfile.mkdtemp()
    inst, insp = [], []
    for i, (cid, first, ins, occ, *_rest) in enumerate(CASES):
        inst.append(["서울", "중구", cid, "승객용", "7", "1", "900", "", "", "공동주택", "기타", first, ins, "운행중", f"K{i}"])
        insp += [[f"K{i}", dt, "수시", "1", "합격", "부분교체"] for dt in occ]
    # 검사 파일 1개가 2019-01-02~2026-06-30을 빈틈없이 덮도록 경계 행 추가 (명목 기간 = 2019-01-01~2026-06-30)
    insp += [["ZZ1", "2019-01-02", "정기", "1", "합격", ""], ["ZZ2", "2026-06-30", "정기", "1", "합격", ""]]
    ki = [c[0] for c in CASES].index("N_DAY0")
    insp.append([f"K{ki}", "2020-05-04", "설치", "1", "합격", "신규설치"])  # 설치검사 행이 하나도 없으면 NI 검증표가 비어 빌드가 멈춤
    zp, cp = os.path.join(d, "i.zip"), os.path.join(d, "s_20260630.csv")
    buf = io.StringIO(); pd.DataFrame(inst, columns=INST_HDR).to_csv(buf, index=False)
    with zipfile.ZipFile(zp, "w") as z:
        z.writestr("a.csv", buf.getvalue().encode("utf-8-sig"))
    pd.DataFrame(insp, columns=INSP_HDR).to_csv(cp, index=False, encoding="utf-8-sig")
    res = b.build([zp], [cp], "2026-06-30", os.path.join(d, "out"), processed_dir=os.path.join(d, "proc"))
    c = pd.read_csv(os.path.join(d, "proc", "installations_clean.csv.gz"), dtype=str, keep_default_na=False).set_index("승강기고유번호")
    md = json.load(open(os.path.join(d, "out", "metadata.json"), encoding="utf-8"))
    mh = md["dims"]["mod_hist"]
    fails = 0
    for cid, first, ins, occ, want_mc, want_obs, why in CASES:
        r = c.loc[cid]
        mc, obs = int(r["mclass"]), mh[int(r["mod_hist"])] == "수시검사 이력 관측"
        ok = mc == want_mc and obs == want_obs
        fails += not ok
        print(("PASS " if ok else "FAIL ") + f"{cid}: {why} · mclass {mc} ({b.MCLS_LABELS[mc]}) · 적격 첫 수시 {r['현 주기 첫 적격 수시검사일(2019-03-28~)'] or '—'}")
    # 적용 추정·잠재 독립 표현: mclass_meta
    meta = md["mclass_meta"]
    ok = meta[5] == {"apply": "M kit", "rm_potential": True, "mod_potential": False} and meta[4]["rm_potential"] and not meta[4]["mod_potential"] \
        and meta[2] == {"apply": "공개 이력 미관측", "rm_potential": True, "mod_potential": True} and not meta[1]["rm_potential"]
    fails += not ok
    print(("PASS " if ok else "FAIL ") + "mclass_meta: 25년+ = 적용 추정(M kit/T kit) + RM 잠재, 15~24 미관측 = RM·MOD 공통 잠재")
    # 월별 M kit: 2019-03-28 첫 적격 수시만 2019-03에 (03-27은 없음). V0.5 검수: 같은 달 RM·NI 설치와 겹쳐도 유형별로 각자 셈
    mu = res["recon"]["monthly_units"]
    m3 = mu["2019-03"]["MOD_M"]
    ok = m3 == 2 and md["event_coverage"]["MOD_M"][0] == "2019-03" and mu["2020-05"]["RM"] == 3 and mu["2020-05"]["MOD_M"] == 2
    fails += not ok
    print(("PASS " if ok else "FAIL ") + f"월별 M kit 2019-03 = {m3} (C0328·C0327B), 2020-05 RM {mu['2020-05']['RM']} · M kit {mu['2020-05']['MOD_M']}(N_DAY0·R_DAY1, 유형별 보존) · coverage {md['event_coverage']['MOD_M']}")
    q = res["quality"]["mkit_pre_cutoff_only_units"]
    ok = q == {"15~24년": 1, "25년 이상": 1, "all": 2}
    fails += not ok
    print(("PASS " if ok else "FAIL ") + f"2019-03-27까지만 관측 {q} (C0327, A25P)")
    print("ALL MATCH" if not fails else f"{fails} FAIL")
    return fails


if __name__ == "__main__":
    sys.exit(1 if run() else 0)
