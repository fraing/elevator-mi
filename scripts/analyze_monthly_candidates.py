"""월별 실적 확장 후보 분석 (2026-12-14). 실행: python -I scripts/analyze_monthly_candidates.py  (원본 /tmp/raw 경로는 필요 시 수정)"""
import sys, glob, os, zipfile, io, json
sys.path.insert(0, "/mnt/project-files/elevator-mi/scripts")
import pandas as pd, numpy as np
import build_live_data as b
EXC = {"에스컬레이터", "무빙워크"}
# install
fr = b.read_sources(["/tmp/raw/승강기_설치_현황_20260630.zip"])
inst = pd.concat(fr, ignore_index=True)
inst["_id"] = inst["승강기고유번호"].str.strip(); inst["_code"] = inst["검사결과이력조회코드"].str.strip()
inst["_first"] = b.parse_date(inst["최초설치일자"]); inst["_inst"] = b.parse_date(inst["설치일자"])
ex = inst["승강기구분"].str.strip().isin(EXC) | inst["승강기종류"].str.strip().isin(EXC)
inst["_scope"] = ~ex
asof = pd.Timestamp("2026-06-30")
valid = (inst["_id"] != "") & inst["_first"].notna() & inst["_inst"].notna() & (inst["_first"] <= inst["_inst"]) & (inst["_inst"] <= asof)
inst["_origin"] = np.where(~valid, 2, np.where(inst["_first"] == inst["_inst"], 0, 1))
inst["_status"] = inst["승강기상태"].str.strip()
code_ok = inst[inst["_code"].ne("") & ~inst["_code"].duplicated(keep=False)].set_index("_code")
S = inst[inst["_scope"] & (inst["_id"] != "")]
months = pd.period_range("2018-01", "2026-06", freq="M").astype(str)
A = pd.DataFrame(index=months)
for o, k in [(0, "snap_NI"), (1, "snap_RM")]:
    s = S[S["_origin"] == o]; A[k] = s["_inst"].dt.strftime("%Y-%m").value_counts().reindex(months, fill_value=0)
# inspections
parts = []
for f in sorted(glob.glob("/tmp/raw/승강기_검사_결과_2*.csv")):
    for d in b.read_sources([f]):
        d = d[d["검사종류"].str.strip().isin(["설치", "수시"])]
        parts.append(pd.DataFrame({"code": d["검사결과이력조회코드"].str.strip(), "date": b.parse_date(d["검사일자"]),
            "type": d["검사종류"].str.strip(), "sub": d["설치수시구분"].str.strip() if "설치수시구분" in d else "",
            "kind": d["검사당시승강기구분"].str.strip(), "etype": d["검사당시승강기종류"].str.strip()}))
I = pd.concat(parts, ignore_index=True)
I["ym"] = I["date"].dt.strftime("%Y-%m")
I = I.join(code_ok[["_id", "_origin", "_inst", "_scope", "_status"]], on="code")
I["linked"] = I["_id"].notna()
I["exc"] = I["kind"].isin(EXC) | I["etype"].isin(EXC) | (I["linked"] & ~I["_scope"].fillna(True).astype(bool))
I = I[~I["exc"]]
# B: 설치 검사 (distinct code-month)
ins = I[I["type"] == "설치"].drop_duplicates(["code", "ym"])
A["insp_install_all"] = ins["ym"].value_counts().reindex(months, fill_value=0)
A["insp_install_unlinked"] = ins[~ins["linked"]]["ym"].value_counts().reindex(months, fill_value=0)
for sub, k in [("신규설치", "insp_new"), ("교체설치", "insp_repl")]:
    A[k] = ins[ins["sub"] == sub]["ym"].value_counts().reindex(months, fill_value=0)
# linked 설치 rows whose month == current snapshot 설치일자 month (still current cycle)
li = ins[ins["linked"]]
same = li[li["_inst"].dt.strftime("%Y-%m") == li["ym"]]
A["insp_install_current_cycle"] = same["ym"].value_counts().reindex(months, fill_value=0)
# M candidates (scope NI/RM linked, current cycle)
oc = I[(I["type"] == "수시") & I["linked"] & I["_origin"].isin([0, 1]) & (I["date"] >= I["_inst"])]
um = oc.drop_duplicates(["_id", "ym"])
A["occ_unit_month_all"] = um["ym"].value_counts().reindex(months, fill_value=0)
for sub in ["부분교체", "용도변경", "민원요청"]:
    A["occ_" + sub] = oc[oc["sub"] == sub].drop_duplicates(["_id", "ym"])["ym"].value_counts().reindex(months, fill_value=0)
fo = oc.sort_values("date").drop_duplicates("_id")
A["occ_first_observed"] = fo["ym"].value_counts().reindex(months, fill_value=0)
A.index.name = "ym"
A.to_csv("/tmp/an/monthly.csv")
Y = A.groupby(A.index.str[:4]).sum()
Y.to_csv("/tmp/an/yearly.csv")
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 30)
print(Y)
# subtype share of 수시 in 2023+
s23 = oc[oc["date"] >= "2023-01-01"]
print(s23["sub"].value_counts())
# repeat 수시 units: how many units have >1 distinct 수시 months
print("units with occ:", um["_id"].nunique(), "unit-months:", len(um))
# M kit (기준일 15~23년, 관측) 승강기의 수시 하위구분 구성 (2023~ 관측분만 구분 가능)
cage = b.completed_years(S["_inst"], pd.Series(asof, index=S.index))
mid = S[(S["_status"] == "운행중") & S["_origin"].isin([0, 1]) & (cage >= 15) & (cage <= 23)]["_id"]
om = oc[oc["_id"].isin(set(mid))]
g = om.groupby("_id").agg(pre23=("date", lambda x: (x < "2023-01-01").any()), subs=("sub", lambda x: set(v for v in x if v)))
def cat(r):
    if "부분교체" in r.subs: return "부분교체 관측"
    if r.pre23 and not r.subs: return "2022 이전만(구분 없음)"
    if r.pre23: return "2022 이전 + 2023~ 부분교체 없음"
    return "2023~ 부분교체 없음(용도변경·민원 등만)"
print(g.apply(cat, axis=1).value_counts(), len(g))
n23 = I[(I["type"]=="설치") & (I["date"]>="2023-01-01")].copy()
n23["y"]=n23["ym"].str[:4]
for sub in ["신규설치","교체설치"]:
    s=n23[n23["sub"]==sub]
    print(sub, "code-month", len(s.drop_duplicates(["code","ym"])), "code", s["code"].nunique())
    fs=s.sort_values("date").drop_duplicates("code")
    print(" first-by-year", fs["y"].value_counts().sort_index().to_dict())
    l=fs[fs["linked"]]
    print(" linked", len(l), "origin", l["_origin"].value_counts().to_dict(), "inst month==first insp month", int((l["_inst"].dt.strftime("%Y-%m")==l["ym"]).sum()))
