"""V0.9 시도 표준 교차표·경계 검증 (scripts/region_geo.py)

- 현행 원본 라벨 16개 → 16개 표준 시도, 시도 확인 필요 0
- 구명칭(강원도·전라북도·제주도)·정식명·광주/전남 구표기 → 현행 시도(전남광주 합산)
- 부분 문자열 금지: '경기 광주', '광주시', 공란, 미상 → 시도 확인 필요
- 경계: 17개 피처 모두 정확히 한 번 사용, 세종 KR-50·제주 KR-49, 전남광주 = KR-29 + KR-46
- 표 오류(경계 키 중복·누락, 별칭 충돌)는 빌드 중단
실행: python tests/test_region_geo.py
"""
import csv
import io
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import region_geo  # noqa: E402

fails = 0


def check(cond, msg):
    global fails
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        fails += 1


CUR = ["경기", "서울", "부산", "전남광주", "인천", "경남", "충남", "대구", "경북", "충북", "대전", "전북", "강원", "울산", "제주", "세종"]
rs, geo = region_geo.build(CUR)
by = {r["key"]: r for r in rs["regions"]}
check(len(rs["regions"]) == 16 and len(geo["features"]) == 16 and not rs["unmapped_idx"], "현행 라벨 16개 → 표준 16개, 확인 필요 0")
check(rs["boundary"]["features"] == 17, "경계 원본 17개 피처")
check(by["세종"]["code"] == "36" and by["세종"]["boundary_keys"] == ["KR-50"], "세종 36 ↔ KR-50")
check(by["제주"]["code"] == "50" and by["제주"]["boundary_keys"] == ["KR-49"], "제주 50 ↔ KR-49")
check(by["강원"]["code"] == "51" and by["강원"]["boundary_keys"] == ["KR-42"], "강원 51 ↔ KR-42")
check(by["전북"]["code"] == "52" and by["전북"]["boundary_keys"] == ["KR-45"], "전북 52 ↔ KR-45")
check(by["전남광주"]["code"] == "12" and by["전남광주"]["boundary_keys"] == ["KR-29", "KR-46"], "전남광주 12 ↔ KR-29 + KR-46")
codes = [r["code"] for r in rs["regions"]]
check(all(codes) and codes == sorted(codes, key=int), f"표 순서 = 시도 코드 순(순위표 동률 기준) {codes}")
jg = [f for f in geo["features"] if f["properties"]["name"] == "전남광주"][0]
check(len(jg["geometry"]["coordinates"]) >= 2, f"전남광주 도형 = 광주 + 전남 폴리곤 {len(jg['geometry']['coordinates'])}개")

OLD = ["강원도", "전라북도", "제주도", "광주", "전남", "광주광역시", "전라남도", "세종특별자치시", "서울특별시", "경기 광주", "광주시", "", "미상", "전남 광주", "Seoul"]
rs2, _ = region_geo.build(OLD)
m = {lab: None for lab in OLD}
for r in rs2["regions"]:
    for lab in r["src_labels"]:
        m[lab] = r["key"]
check(m["강원도"] == "강원" and m["전라북도"] == "전북" and m["제주도"] == "제주", "구명칭 강원도·전라북도·제주도 → 강원·전북·제주")
check(all(m[x] == "전남광주" for x in ["광주", "전남", "광주광역시", "전라남도"]), "광주·전남 구표기 → 전남광주 합산")
check(len(by and [r for r in rs2["regions"] if r["key"] == "전남광주"][0]["src_idx"]) == 4, "여러 원본 인덱스가 한 시도에 연결")
check(set(rs2["unmapped_labels"]) == {"경기 광주", "광주시", "", "미상", "전남 광주", "Seoul"}, f"부분 일치·공란·미상 → 시도 확인 필요 {rs2['unmapped_labels']}")


def bad_table(mutate):
    src = open(region_geo.CSV_PATH, encoding="utf-8").read()
    rows = list(csv.DictReader(io.StringIO(src)))
    mutate(rows)
    fd, p = tempfile.mkstemp(suffix=".csv")
    with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    try:
        region_geo.build(CUR, table_path=p)
        return None
    except ValueError as e:
        return str(e)
    finally:
        os.remove(p)


def dup(rows):
    rows[0]["boundary_keys"] = "KR-11|KR-26"


def miss(rows):
    rows[0]["boundary_keys"] = ""


def alias(rows):
    rows[0]["aliases"] = "부산"


check(bad_table(dup) and "중복" in bad_table(dup), "경계 키 중복 → 빌드 중단")
check(bad_table(miss) and "연결되지 않은" in bad_table(miss), "경계 피처 누락 → 빌드 중단")
check(bad_table(alias) and "충돌" in bad_table(alias), "별칭 충돌 → 빌드 중단")
print("ALL PASS" if not fails else f"{fails} FAIL")
sys.exit(1 if fails else 0)
