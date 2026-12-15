"""V0.3 계약(docs/DATA_CONTRACT.md) ↔ 서빙 JSON(data/public) 일치 검사 + V0.3 연도별 NI 회귀.

실행: python tests/test_contract_v03.py   (원본 없이 data/public, data/processed 만 읽음)
"""
import json, os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P = lambda *a: os.path.join(ROOT, *a)
M = json.load(open(P("data", "public", "metadata.json"), encoding="utf-8"))
E = json.load(open(P("data", "public", "events_cube.json"), encoding="utf-8"))
B = json.load(open(P("data", "public", "base_cube.json"), encoding="utf-8"))
fails = []
def check(name, ok, detail=""):
    print(("OK  " if ok else "FAIL"), name, detail if not ok else "")
    if not ok: fails.append(name)

months = M["months"]
# V0.7 (2026-12-14): 설치정보 API가 연동되면 NI·RM·분류 불가 월이 API 마지막 월까지 늘어난다. 스냅샷 기간은 2026-06 그대로.
API = next((s for s in M["sources"] if s["id"] == "install_api" and str(s["status"]).startswith("연동")), None)
end = months[-1] if API else "2026-06"
# V0.7 (2026-12-14): 안전검사이력 API가 연동되면 MOD_M 월도 API 마지막 월까지
IAPI = next((s for s in M["sources"] if s["id"] == "inspect_api" and str(s["status"]).startswith("연동")), None)
mk_end = months[-1] if IAPI else "2026-06"
check("months 2018-01~2026-06 (102) [+API 월]", months[0] == "2018-01" and months[101] == "2026-06" and months[-1] == end, months[:1] + months[-1:])
check("event_coverage", M.get("event_coverage") == {"NI": ["2018-01", end], "RM": ["2018-01", end],
                                                   "UNCLASSIFIED": ["2018-01", end], "MOD_M": ["2019-03", mk_end]}, M.get("event_coverage"))
check("ni_validation.period = 스냅샷 기간", M["ni_validation"]["period"] == ["2018-01", "2026-06"], M["ni_validation"]["period"])
check("events 열 순서", E["columns"] == ["ym", "kind", "maker", "region", "btype", "etype", "speed", "floors", "load", "bseg", "n"], E["columns"])  # bseg: 건물용도 세그먼트 (V0.6·V0.7 제안)
check("base 열 순서", B["columns"] == ["status", "origin", "mod_hist", "maker", "maint", "region", "btype", "etype", "speed", "floors", "load", "age", "cycle_age", "mclass", "bseg", "n"], B["columns"])
check("dims 키", sorted(M["dims"]) == sorted(["maker", "maint", "region", "btype", "etype", "speed", "floors", "load", "age", "cycle_age", "status", "origin", "mod_hist", "mclass", "kind", "bseg"]), sorted(M["dims"]))
check("availability 상태값", all(v["status"] in ("확정", "최초 관측월", "확인 필요", "추정") for v in M["availability"].values()), M["availability"])
check("availability MOD_T·potential = 추정", M["availability"]["MOD_T"]["status"] == "추정" and M["availability"]["potential"]["status"] == "추정")
for k in ("history", "scope", "ni_validation"):
    check(f"metadata.{k} 존재", k in M)
K = M["dims"]["kind"]
d = E["data"]
cov = {K.index(k): (months.index(a), months.index(b)) for k, (a, b) in M["event_coverage"].items()}
out = [(months[d["ym"][i]], K[d["kind"][i]]) for i in range(E["length"]) if d["kind"][i] not in cov or not (cov[d["kind"][i]][0] <= d["ym"][i] <= cov[d["kind"][i]][1])]
check("모든 이벤트 행이 유형별 기간 안 (MOD_T 행 없음)", not out, out[:5])
NV = M["ni_validation"]
check("ni_validation 키", all(k in NV for k in ["period", "snapshot_by_year", "setup_by_year", "origin_agreement", "subtype_from", "rules", "pass_values"]), list(NV))
check("snapshot_by_year 필드", all(set(r) == {"year", "origin", "units", "pass_on_install_date", "first_pass_is_install_date", "any_setup_row", "no_setup_row"} for r in NV["snapshot_by_year"]))
check("setup_by_year 필드", all(set(r) == {"year", "subtype", "codes", "NI", "RM", "invalid", "excluded", "unlinked", "on_install_date"} for r in NV["setup_by_year"]))
check("합격 허용 목록", NV["pass_values"] == ["합격", "보완후합격"], NV.get("pass_values"))
check("합격 규칙 기존 문자열 방식과 동일", NV["pass_rule_check"]["disagree"] == 0 and NV["pass_rule_check"]["exact"] == NV["pass_rule_check"]["legacy_string"], NV.get("pass_rule_check"))
# V0.3 연도별 NI (docs/V0.3_NI_RECONCILIATION.md 4절)
EXP_NI = {"2018": 41743, "2019": 35686, "2020": 30888, "2021": 31110, "2022": 32016, "2023": 29034, "2024": 26413, "2025": 20117, "2026": 8601}
ni = K.index("NI"); y = {}
api_m = {}
for i in range(E["length"]):
    if d["kind"][i] == ni:
        if d["ym"][i] > 101:   # API 월은 따로 센다
            api_m[months[d["ym"][i]]] = api_m.get(months[d["ym"][i]], 0) + d["n"][i]
        else:
            y[months[d["ym"][i]][:4]] = y.get(months[d["ym"][i]][:4], 0) + d["n"][i]
# 2026-12-15: M kit 월별이 2018년부터 생기면서, 설치월에 첫 수시가 있는 NI는 월별 중복 제거(MOD_M 우선)로 M kit에 귀속된다.
# 월별 NI + 같은 달 M kit 귀속 = 스냅샷 NI(EXP_NI, 2026은 귀속 34 포함 전 8,635)
import pandas as _pd
_c = _pd.read_csv(P("data", "processed", "installations_clean.csv.gz"), dtype=str, keep_default_na=False,
                  usecols=["origin", "설치일자", "현 주기 첫 적격 수시검사일(2019-03-28~)"])
_c = _c[(_c["origin"] == "0") & (_c["설치일자"].str[:7] == _c["현 주기 첫 적격 수시검사일(2019-03-28~)"].str[:7])]
SAME = _c["설치일자"].str[:4].value_counts().to_dict()
check("V0.3 연도별 NI + 같은 달 M kit 귀속 = 스냅샷 NI", all(y.get(k, 0) + SAME.get(k, 0) == (v if k != "2026" else v + 34) for k, v in EXP_NI.items()),
      {k: (y.get(k), SAME.get(k, 0), v) for k, v in EXP_NI.items()})
if API:
    R = json.load(open(P("data", "processed", "reconciliation.json"), encoding="utf-8"))["api_install"]
    RM_ = R.get("monthly_after_mkit_dedup") or R["monthly"]
    check("API 월 NI = api_install.monthly (M kit 귀속 후)", api_m == {m: v["NI"] for m, v in RM_.items()}, (api_m, RM_))
    if IAPI:
        mk = K.index("MOD_M"); api_mk = {}
        for i in range(E["length"]):
            if d["kind"][i] == mk and d["ym"][i] > 101:
                api_mk[months[d["ym"][i]]] = api_mk.get(months[d["ym"][i]], 0) + d["n"][i]
        X = R["inspect_mkit"]
        check("API 월 M kit = inspect_mkit.monthly_final", api_mk == X["monthly_final"], (api_mk, X["monthly_final"]))
        check("API 월 NI + M kit 겹침 = 설치 API NI", sum(v["NI"] for v in RM_.values()) + X["dedup_removed"] == R["NI"], (RM_, X["dedup_removed"], R["NI"]))
snap = {str(r["year"]): r["units"] for r in NV["snapshot_by_year"] if r["origin"] == "NI"}
check("검증표 NI = 스냅샷 NI (2026은 +M kit 귀속 34)", all(snap[k] == v for k, v in EXP_NI.items() if k != "2026") and snap["2026"] - EXP_NI["2026"] == 34, snap)
# V0.4 RM 당일 수시 제외 (2026-12-14 Frank 확정): 제외 10,153행, RM mod_hist 관측 10,125 / 확인 필요 148,587 (전 상태 합계, 규칙 전 12,683 / 146,029)
Qp = P("data", "processed", "quality.json")
if os.path.exists(Qp):
    Qy = json.load(open(Qp, encoding="utf-8"))
    check("RM 설치일 당일 수시 제외 행", Qy.get("rm_install_day_occasional_rows_excluded") == 10153, Qy.get("rm_install_day_occasional_rows_excluded"))
bd = B["data"]; MH = M["dims"]["mod_hist"]; OR = M["dims"]["origin"]
rm_mh = {}
for i in range(B["length"]):
    if OR[bd["origin"][i]].startswith("최초설치일≠"):
        rm_mh[MH[bd["mod_hist"][i]]] = rm_mh.get(MH[bd["mod_hist"][i]], 0) + bd["n"][i]
# 2026-12-15 MOD 개편: 적격 수시 2019-03-28~ → RM 관측 3,419 / 확인 필요 155,293 (합계 158,712 불변)
check("RM mod_hist (당일 수시 제외·2019-03-28~)", rm_mh.get("수시검사 이력 관측") == 3419 and rm_mh.get("확인 필요") == 155293, rm_mh)
print("\nALL MATCH" if not fails else f"\n{len(fails)} FAIL")
sys.exit(1 if fails else 0)
