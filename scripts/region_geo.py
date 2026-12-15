"""V0.9 Regional Analysis: 시도 표준 교차표 + 지도 경계를 만들어 검증한다.

- 입력: config/region_standard.csv (표준 시도·코드·경계 키·별칭), vendor/geo/kor_adm1_ne10m.geojson (Natural Earth),
  metadata.dims.region (큐브의 원본 시도 라벨, 인덱스 순서 불변)
- 출력: (region_standard, geo)
  region_standard = metadata.region_standard 로 실린다 (계약 변경안 V0.9)
  geo = ECharts registerMap 용 FeatureCollection. properties.name = 표준 약칭(short)
- 원본 라벨은 short·std_name·aliases 와 '정확 일치'로만 매핑한다(부분 문자열 검색 금지: 경기 광주시 ≠ 광주).
  매핑되지 않은 라벨은 '시도 확인 필요'로 지도 밖에서 집계한다.
- 검증 실패(경계 키 누락·중복, 표준 시도에 도형 없음, 별칭 충돌)는 빌드를 멈춘다.

실행(검증만): python scripts/region_geo.py
"""
import csv
import hashlib
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CSV_PATH = os.path.join(ROOT, "config", "region_standard.csv")
GEO_PATH = os.path.join(ROOT, "vendor", "geo", "kor_adm1_ne10m.geojson")
UNMAPPED = "시도 확인 필요"


def load_table(path=CSV_PATH):
    with open(path, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    out, seen = [], {}
    for r in rows:
        keys = [k for k in r["boundary_keys"].split("|") if k]
        names = [r["short"], r["std_name"]] + [a for a in r["aliases"].split("|") if a]
        for n in set(names):
            if n in seen and seen[n] != r["short"]:
                raise ValueError(f"별칭 충돌: {n} → {seen[n]} / {r['short']}")
            seen[n] = r["short"]
        out.append({"key": r["short"], "code": r["code"] or None, "name": r["std_name"], "boundary_keys": keys,
                    "aliases": sorted(set(names) - {r["short"]}), "note": r["note"] or ""})
    return out, seen


def build(region_labels, table_path=CSV_PATH, geo_path=GEO_PATH):
    table, alias = load_table(table_path)
    with open(geo_path, "rb") as f:
        raw = f.read()
    src = json.loads(raw.decode("utf-8"))
    feats = {f["properties"]["iso_3166_2"]: f for f in src["features"]}
    used = [k for t in table for k in t["boundary_keys"]]
    dup = sorted({k for k in used if used.count(k) > 1})
    if dup:
        raise ValueError(f"경계 키 중복 사용: {dup}")
    missing = sorted(set(used) - set(feats))
    if missing:
        raise ValueError(f"경계 원본에 없는 키: {missing}")
    unused = sorted(set(feats) - set(used))
    if unused:
        raise ValueError(f"표준 시도에 연결되지 않은 경계 피처: {unused}")
    geo_feats = []
    for t in table:
        polys = []
        for k in t["boundary_keys"]:
            polys.extend(feats[k]["geometry"]["coordinates"])
        if not polys:
            raise ValueError(f"도형 없음: {t['key']}")
        geo_feats.append({"type": "Feature", "properties": {"name": t["key"], "boundary_keys": t["boundary_keys"]},
                          "geometry": {"type": "MultiPolygon", "coordinates": polys}})
    idx_of = {t["key"]: [] for t in table}
    unmapped = []
    for i, lab in enumerate(region_labels):
        k = alias.get(str(lab).strip())
        (idx_of[k] if k else unmapped).append(i)
    regions = [dict(t, src_idx=idx_of[t["key"]], src_labels=[region_labels[i] for i in idx_of[t["key"]]]) for t in table]
    rs = {
        "version": "V0.9",
        "key": "표준 약칭(short). code = 공표 행정구역 시도 코드(문자열), 없으면 확인 필요",
        "regions": regions,
        "unmapped_label": UNMAPPED,
        "unmapped_idx": unmapped,
        "unmapped_labels": [region_labels[i] for i in unmapped],
        "boundary": dict(src.get("source", {}), sha256_vendor_file=hashlib.sha256(raw).hexdigest(), features=len(feats)),
        "note": "원본 region 인덱스·라벨은 그대로 두고 표준 시도로 연결만 한다. 여러 인덱스가 한 시도에 해당하면 대수를 합친 뒤 비율을 계산한다.",
    }
    geo = {"type": "FeatureCollection", "features": geo_feats}
    return rs, geo


def main():
    meta_path = os.path.join(ROOT, "data", "public", "metadata.json")
    labels = json.load(open(meta_path, encoding="utf-8"))["dims"]["region"] if os.path.exists(meta_path) else []
    rs, geo = build(labels)
    print(f"표준 시도 {len(rs['regions'])}개 · 경계 피처 {rs['boundary']['features']}개 · 지도 도형 {len(geo['features'])}개")
    for r in rs["regions"]:
        print(f"  {r['code'] or '확인 필요':>9} {r['key']:<6} {r['name']:<12} 경계 {'+'.join(r['boundary_keys']):<12} 원본 {r['src_labels']}")
    print(f"  {UNMAPPED}: {rs['unmapped_labels']}")


if __name__ == "__main__":
    main()
