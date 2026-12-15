#!/usr/bin/env python3
"""V0.7 api_layer 검사.
1) 표준 라이브러리 구현이 build_live_data(pandas)의 같은 규칙과 같은 값을 내는지 (날짜·숫자·구간·건물 키·세그먼트).
2) 상수 일치.
3) PC 증분 계산(data/ref + data/api_staging) 결과가 전체 빌드 결과(data/public)와 같은지 (generated_at 제외)."""
import json, os, random, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import api_layer as L  # noqa: E402
fails = []
def check(name, ok, detail=""):
    print(("OK  " if ok else "FAIL"), name, "" if ok else detail)
    if not ok: fails.append(name)

try:
    import pandas as pd, numpy as np
    import build_live_data as B
except ImportError:
    B = None
    print("pandas 없음 → 1·2 생략")

if B:
    for k in ("OCC", "KINDS", "PRECEDENCE", "EXCLUDED_PRODUCTS", "STO_MAX_UNITS", "STO_MAX_SPEED_MMIN", "SEG_LABELS", "SEG_REASONS"):
        check(f"상수 {k}", getattr(B, k) == getattr(L, k), (getattr(B, k), getattr(L, k)))
    check("구간 라벨 수", (len(B.SPEED_LABELS), len(B.FLOOR_LABELS), len(B.LOAD_LABELS), len(B.BUNIT_LABELS)) == (L.N_SPEED, L.N_FLOOR, L.N_LOAD, L.N_BUNIT))
    rnd = random.Random(7)
    ds = ["20260701", "2026-07-01", " 2026-07-31 ", "2026-02-30", "2026/07/01", "", "202607011", "abc", "00000000"]
    bp = B.parse_date(pd.Series(ds))
    check("parse_date", [None if pd.isna(x) else x.date() for x in bp] == [L.parse_date(x) for x in ds])
    nums = ["1.75", " 1,000 ", "", "abc", "60", "105", "1e3", "-1", "nan", "0", "6.5", "2.5"]
    v, raw = B.band(pd.Series(nums), [6, 15, 25, 40], B.FLOOR_LABELS)
    check("band 층수", list(v) == [L.band(L.to_num(x), L.FLOOR_EDGES, L.N_FLOOR) for x in nums], (list(v), [L.band(L.to_num(x), L.FLOOR_EDGES, L.N_FLOOR) for x in nums]))
    ns = [None, 0, 1, 2, 3, 4, 5, 9, 10, 2.0]
    check("bunit_band", list(B.bunit_band(pd.Series(ns, dtype=float))) == [L.bunit_band(x) for x in ns])
    adr = ["서울 중구 세종대로 110 (태평로1가)", "  부산  해운대구 (우동) 센텀 1 ", "", None, "a(b)c(d)e"]
    check("building_key", list(B.building_key(pd.Series(adr))) == [L.building_key(x) for x in adr])
    maps = L.Mappings()
    segs = list(maps.seg.keys())
    cases = []
    for _ in range(3000):
        l, s = rnd.choice(segs + [("", ""), ("기타", "없는값"), (" 공동주택 ", " 아파트 ")])
        n = rnd.choice([None, 0, 1, 2, 3, 10])
        sp = rnd.choice([None, 60.0, 105.0, 105.0000001, 150.0, 30.0])
        cases.append((l, s, n, sp))
    seg, why = B.building_segment([c[0] for c in cases], [c[1] for c in cases], pd.Series([c[2] for c in cases], dtype=float), pd.Series([c[3] for c in cases], dtype=float))
    mine = [L.building_segment(maps, *c) for c in cases]
    check("building_segment 3,000건", [(int(a), int(b)) for a, b in zip(seg, why)] == mine)

pub, ref = os.path.join(ROOT, "data", "public"), os.path.join(ROOT, "data", "ref")
stg = os.path.join(ROOT, "data", "api_staging")
if os.path.exists(os.path.join(ref, "ref.json")) and os.path.exists(os.path.join(stg, "install_records.csv.gz")):
    meta = json.load(open(os.path.join(pub, "metadata.json"), encoding="utf-8"))
    end = meta.get("api_through")
    if end:
        out = tempfile.mkdtemp()
        insp = os.path.join(stg, "inspect_records.csv.gz")
        L.apply(ref, [os.path.join(stg, "install_records.csv.gz")], [insp] if os.path.exists(insp) else [], end, out)
        for f in ("events_cube.json", "base_cube.json"):
            check(f"증분 = 전체 빌드 {f}", open(os.path.join(out, f), encoding="utf-8").read() == open(os.path.join(pub, f), encoding="utf-8").read())
        m2 = json.load(open(os.path.join(out, "metadata.json"), encoding="utf-8"))
        diff = [k for k in set(meta) | set(m2) if k != "generated_at" and meta.get(k) != m2.get(k)]
        check("증분 = 전체 빌드 metadata (generated_at 제외)", not diff, diff)
    else:
        print("data/public에 API 월이 없음 → 3 생략")
else:
    print("data/ref 또는 data/api_staging 없음 → 3 생략")
print("\nALL MATCH" if not fails else f"\n{len(fails)} FAIL")
sys.exit(1 if fails else 0)
