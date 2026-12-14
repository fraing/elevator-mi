"""reconciliation.json 의 rm_validation → docs/analysis/rm_reconciliation_2018_2026h1.csv (V0.4 RM 검증표).
제공되지 않는 값은 0이 아니라 '미제공'으로 쓴다.

실행: python scripts/export_rm_reconciliation.py
"""
import csv, json, os
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
R = json.load(open(os.path.join(ROOT, "data", "processed", "reconciliation.json"), encoding="utf-8"))["rm_validation"]
NA = "미제공"
cols = ["연도·기간", "스냅샷 RM", "검사 연결(현재 조회코드에 검사 행 있음)", "설치검사 연결", "설치일 당일 설치검사 합격",
        "최초 관측 합격일 = 설치일", "설치검사 미관측", "참고: 설치검사 없이 설치일 당일 수시검사", "교체설치 대조(설치일 당일 교체설치 합격)",
        "참고: 설치일 당일 신규설치 합격", "비고"]
out = os.path.join(ROOT, "docs", "analysis", "rm_reconciliation_2018_2026h1.csv")
with open(out, "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f); w.writerow(cols)
    for r in R["by_install_year"]:
        y = r["year"]; c = r["categories"]
        sub = r["subtype_available"]
        note = []
        if not sub: note.append("설치수시구분 열 없는 기간 → 교체설치 대조 미제공")
        if r["no_setup_row"]: note.append(f"설치검사 미관측 {r['no_setup_row']:,}대 중 {r['no_setup_but_occasional_on_install_date']:,}대는 설치일 당일 수시검사만 있음")
        if c["pass_on_install_but_earlier_pass"]: note.append(f"당일 합격이나 더 이른 합격 관측 {c['pass_on_install_but_earlier_pass']}대")
        if c["setup_pass_other_date"] or c["setup_no_pass_other_date"]: note.append(f"설치검사는 있으나 설치일과 다른 날 {c['setup_pass_other_date'] + c['setup_no_pass_other_date']}대")
        if y == 2026: note.append("2026-01~06")
        w.writerow([f"{y}" + ("H1" if y == 2026 else ""), r["snapshot_rm"], r["code_has_rows"], r["setup_linked"], r["pass_on_install_date"],
                    r["first_pass_is_install_date"], r["no_setup_row"], r["no_setup_but_occasional_on_install_date"],
                    r["replace_pass_on_install_date"] if sub else NA, r["new_pass_on_install_date"] if sub else NA, " / ".join(note)])
print(out)
