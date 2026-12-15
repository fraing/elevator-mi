"""V0.5 Service 유지관리업체 매핑 검토표 (2026-12-14).

빌드 결과(data/processed/installations_clean.csv.gz, 운행중)에서
1) Top N 표준 업체에 합쳐진 원본 표기(지사·영업소)
2) 표기만 다른 표준명 후보군(법인 형태·띄어쓰기·'에레/엘레베이터' 차이) — 같은 법인인지 확인 전에는 합치지 않음
을 CSV로 내보낸다. 실행: python scripts/export_maintainer_review.py
"""
import json
import os
import re
import unicodedata

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "analysis")


def core(x):
    x = unicodedata.normalize("NFKC", x)
    x = re.sub(r"\(주\)|\(유\)|㈜|주식회사|유한회사|\(합\)|\s", "", x)
    x = re.sub(r"\(.*?\)", "", x)
    return x.replace("에레베이터", "엘리베이터").replace("엘레베이터", "엘리베이터")


def main():
    d = pd.read_csv(os.path.join(ROOT, "data", "processed", "installations_clean.csv.gz"), dtype=str, keep_default_na=False,
                    usecols=["승강기상태", "유지관리업체", "표준 업체명"])
    r = d[d["승강기상태"] == "운행중"]
    meta = json.load(open(os.path.join(ROOT, "data", "public", "metadata.json"), encoding="utf-8"))
    top = [m for m in meta["dims"]["maint"] if m not in ("기타", "미상")]
    cut = int(r["표준 업체명"].value_counts()[top[-1]])
    os.makedirs(OUT, exist_ok=True)
    g = r[r["표준 업체명"].isin(top)].groupby(["표준 업체명", "유지관리업체"]).size().rename("운행 대수").reset_index()
    g["순위"] = g["표준 업체명"].map({m: i + 1 for i, m in enumerate(top)})
    g.sort_values(["순위", "운행 대수"], ascending=[True, False])[["순위", "표준 업체명", "유지관리업체", "운행 대수"]] \
        .to_csv(os.path.join(OUT, "maintainer_top_raw_names.csv"), index=False, encoding="utf-8-sig")
    vc = r["표준 업체명"].value_counts()
    rows = []
    for name, n in vc.items():
        if name == "미상":
            continue
        rows.append({"후보 키": core(name), "표준 업체명": name, "운행 대수": int(n)})
    c = pd.DataFrame(rows)
    grp = c.groupby("후보 키")
    c["후보군 표준명 수"] = grp["표준 업체명"].transform("count")
    c["후보군 합계"] = grp["운행 대수"].transform("sum")
    c = c[c["후보군 표준명 수"] > 1].copy()
    c["합치면 Top 진입 가능"] = (c["후보군 합계"] > cut) & ~c.groupby("후보 키")["표준 업체명"].transform(lambda s: s.isin(top).any())
    c = c.sort_values(["후보군 합계", "후보 키", "운행 대수"], ascending=[False, True, False])
    c.to_csv(os.path.join(OUT, "maintainer_merge_candidates.csv"), index=False, encoding="utf-8-sig")
    print(f"Top 컷 {cut:,} · 후보군 {c['후보 키'].nunique()}개 · 표준명 {len(c)}개 · Top 진입 가능 후보군 {c.loc[c['합치면 Top 진입 가능'], '후보 키'].nunique()}개")
    print(c[c["합치면 Top 진입 가능"]].to_string(index=False))


if __name__ == "__main__":
    main()
