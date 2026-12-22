#!/usr/bin/env python3
"""V0.7 API 월 계산 (표준 라이브러리만). 전체 빌드(build_live_data.py)와 PC 증분 계산이 같은 코드를 쓴다.

- 기준 색인(ref): 전체 빌드가 설치 스냅샷에서 만든 승강기별 origin·설치일·첫 적격 수시일·화면 차원 인덱스,
  건물 키별 호기수, 차원 라벨, 그리고 API 없이 만든 서빙 JSON(스냅샷 기간)이다.
- API 레코드(api_collect.py normalize 결과 csv.gz) → 스냅샷 기준일 이후 월의 NI·RM·UNCLASSIFIED·MOD_M 이벤트.
  규칙은 DATA_CONTRACT V0.7 절과 같다: 설치일자 월 귀속, (고유번호, 월) 1건(우선 RM → NI → 분류 불가),
  M kit = NI·RM 현 설치주기 첫 적격 수시(NI 설치일 당일부터, RM 교체 다음 날부터), 기준일까지 적격 수시가 있던 승강기는 제외.
- apply(): 스냅샷 기간 JSON + API 월 → 서빙 JSON (months·event_coverage·availability·sources·notice·dims 라벨 갱신).

PC 증분 실행:
  py scripts/api_layer.py apply --ref data/ref --api-install data/api_staging/install_records.csv.gz \
      --api-inspect data/api_staging/inspect_records.csv.gz --api-end 2027-01-10 --out data/public
"""
import argparse
import bisect
import csv
import datetime as dt
import gzip
import io
import json
import os
import re
import sys
import unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = os.path.join(ROOT, "config")

# build_live_data.py와 같은 값 (tests/test_api_layer.py가 일치 확인)
OCC = "수시"
KINDS = ["NI", "RM", "MOD_M", "MOD_T", "UNCLASSIFIED"]
PRECEDENCE = {"RM": 0, "MOD_M": 1, "MOD_T": 2, "NI": 3, "UNCLASSIFIED": 4}
EXCLUDED_PRODUCTS = {"에스컬레이터", "무빙워크"}
STO_MAX_UNITS = 2
STO_MAX_SPEED_MMIN = 105
SPEED_EDGES = [60, 105, 150, 240]
FLOOR_EDGES = [6, 15, 25, 40]
LOAD_EDGES = [750, 1000, 1600]
BUNIT_EDGES = [1, 2, 4, 9]
N_SPEED, N_FLOOR, N_LOAD, N_BUNIT = 6, 6, 5, 6
SEG_LABELS = ["APT", "APT外", "STO", "확인 필요"]
SEG_REASONS = ["STO 조건 충족", "공동주택", "그 밖의 확인된 용도", "STO 판정 불가 · 속도 없음", "STO 판정 불가 · 건물 주소 없음", "용도 결측", "용도 미매핑", "개별 지정 (config/segment_overrides.csv)"]
ATTR_COLS = ["mk", "rg", "bt", "et", "speed", "floors", "load", "bs", "bu"]
ECOLS = ["ym", "kind", "maker", "region", "btype", "etype", "speed", "floors", "load", "bseg", "bunits"]
INSTALL_REN = {"elevatorNo": "승강기고유번호", "frstInstallationDe": "최초설치일자", "installationDe": "설치일자", "companyNm": "제조업체",
               "sido": "시도", "sigungu": "시군구", "buldPrposLclas": "건물용도(대)", "buldPrposSclas": "건물용도(소)",
               "elvtrKindNm": "승강기종류", "elvtrDiv": "승강기구분", "ratedSpeed": "정격속도", "shuttleFloorCnt": "운행층수",
               "liveLoad": "적재하중"}


# ---------------- 공통 변환 ----------------
_D8 = re.compile(r"\d{8}")
_DISO = re.compile(r"\d{4}-\d{2}-\d{2}")


def parse_date(s):
    """YYYY-MM-DD 또는 YYYYMMDD만 유효(build_live_data.parse_date와 같음)."""
    s = (s or "").strip()
    if _D8.fullmatch(s):
        s = f"{s[:4]}-{s[4:6]}-{s[6:8]}"
    if not _DISO.fullmatch(s):
        return None
    try:
        return dt.date.fromisoformat(s)
    except ValueError:
        return None


def to_num(s):
    """pandas.to_numeric(errors='coerce')에 해당: 앞뒤 공백·쉼표 제거 후 실수, 실패·NaN이면 None."""
    s = (s or "").strip().replace(",", "")
    if not s:
        return None
    try:
        v = float(s)
    except ValueError:
        return None
    return None if v != v or v in (float("inf"), float("-inf")) else v


def nfkc_clean(s):
    return " ".join(unicodedata.normalize("NFKC", s or "").split())


def building_key(addr):
    s = re.sub(r"\(.*?\)", "", addr or "")
    return re.sub(r"\s+", " ", s).strip()


def band(v, edges, n_labels):
    return n_labels - 1 if v is None else bisect.bisect_left(edges, v)


def bunit_band(n):
    return N_BUNIT - 1 if n is None else bisect.bisect_left(BUNIT_EDGES, n)


def read_cfg_csv(name):
    with open(os.path.join(CFG, name), encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


class Mappings:
    def __init__(self):
        mm = {r["제조업체"]: r["표준 제조사명"] for r in read_cfg_csv("manufacturer_mapping.csv")}
        self.maker = mm
        self.maker_norm = {nfkc_clean(k): v for k, v in mm.items()}
        self.btype = {(r["건물용도(대)"], r["건물용도(소)"]): r["화면 건물용도"] for r in read_cfg_csv("building_type_mapping.csv")}
        self.seg = {(r["건물용도(대)"].strip(), r["건물용도(소)"].strip()): r["비STO 세그먼트"].strip()
                    for r in read_cfg_csv("building_segment_mapping.csv")}
        # 승강기별 개별 지정 (build_live_data.segment_overrides와 같은 파일)
        self.seg_ov = ({r["승강기고유번호"].strip(): r["세그먼트"].strip() for r in read_cfg_csv("segment_overrides.csv")}
                       if os.path.exists(os.path.join(CFG, "segment_overrides.csv")) else {})

    def maker_std(self, raw):
        """build_live_data.map_names와 같다: 원본 표기 → NFKC 정리 표기 → 정리된 원본(빈 값이면 미상)."""
        if raw in self.maker:
            return self.maker[raw], True
        c = nfkc_clean(raw)
        if c in self.maker_norm:
            return self.maker_norm[c], True
        return (c or "미상"), False


def building_segment(maps, bt_l, bt_s, n, sp):
    """build_live_data.building_segment의 한 행 판. (세그먼트, 사유) 인덱스."""
    L, S = (bt_l or "").strip(), (bt_s or "").strip()
    raw = maps.seg.get((L, S), "")
    small = n is not None and n <= STO_MAX_UNITS
    slow = sp is not None and sp <= STO_MAX_SPEED_MMIN
    big = n is not None and n > STO_MAX_UNITS
    fast = sp is not None and sp > STO_MAX_SPEED_MMIN
    sto, not_sto = small and slow, big or fast
    seg, why = 3, 0
    if sto:
        seg = 2
    if not_sto and raw == "APT":
        seg, why = 0, 1
    elif not_sto and raw == "APT外":
        seg, why = 1, 2
    if not sto and not not_sto:
        if sp is None:
            why = 3
        elif n is None:
            why = 4
    if not_sto and raw == "":
        why = 5 if (L == "" and S == "") else 6
    return seg, why


def read_records(paths):
    rows = []
    for p in paths:
        op = gzip.open if p.endswith(".gz") else open
        with op(p, "rt", encoding="utf-8-sig", newline="") as f:
            rows.extend(csv.DictReader(f))
    return rows


def dedup_exact(rows):
    """'_'로 시작하지 않는 열 전체가 같은 행은 첫 행만."""
    seen, out = set(), []
    for r in rows:
        k = tuple(sorted((c, v) for c, v in r.items() if not c.startswith("_")))
        if k not in seen:
            seen.add(k)
            out.append(r)
    return out


def month_range(a, b):
    out, y, m = [], a.year, a.month
    while (y, m) <= (b.year, b.month):
        out.append(f"{y}-{m:02d}")
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return out


def read_state(paths, api):
    for p in [os.path.join(os.path.dirname(paths[0]), "state.json"), os.path.join(ROOT, "data", "api_raw", "state.json")]:
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                return (json.load(f).get(api) or {}).get("last_success_at")
    return None


# ---------------- 기준 색인 ----------------
class Ref:
    """units: id → dict(origin, inst, hocc, cnt, mk..bu). bcnt: 건물 키 → 호기수. labels: 차원 라벨(복사본을 고쳐 씀)."""

    def __init__(self, units, bcnt, meta):
        self.units, self.bcnt, self.meta = units, bcnt, meta
        self.count_ids = {i for i, u in units.items() if u["cnt"]}

    @classmethod
    def load(cls, d):
        with open(os.path.join(d, "ref.json"), encoding="utf-8") as f:
            meta = json.load(f)
        units = {}
        with gzip.open(os.path.join(d, "units.csv.gz"), "rt", encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                units[r["id"]] = {"origin": int(r["origin"]), "inst": parse_date(r["inst"]), "hocc": parse_date(r["hocc"]),
                                  "cnt": r["cnt"] == "1", **{c: int(r[c]) for c in ATTR_COLS}}
        bcnt = {}
        with gzip.open(os.path.join(d, "buildings.csv.gz"), "rt", encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                bcnt[r["bkey"]] = int(r["n"])
        return cls(units, bcnt, meta)


def write_ref(d, units_rows, bcnt_items, meta):
    """build_live_data가 호출: units_rows = (id, origin, inst, hocc, cnt, mk..bu) 튜플들."""
    os.makedirs(d, exist_ok=True)
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["id", "origin", "inst", "hocc", "cnt"] + ATTR_COLS)
    w.writerows(units_rows)
    with gzip.GzipFile(os.path.join(d, "units.csv.gz"), "wb", mtime=0) as f:
        f.write(buf.getvalue().encode("utf-8"))
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["bkey", "n"])
    w.writerows(bcnt_items)
    with gzip.GzipFile(os.path.join(d, "buildings.csv.gz"), "wb", mtime=0) as f:
        f.write(buf.getvalue().encode("utf-8"))
    with open(os.path.join(d, "ref.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)


# ---------------- 설치정보 API → NI·RM ----------------
def install_events(paths, ref, as_of, api_end, scope, labels, maps):
    """labels = {'maker': [...], 'region': [...], 'btype': [...], 'etype': [...]} (region·btype·etype는 새 값이 끝에 붙는다)."""
    rows = [{INSTALL_REN.get(k, k): v for k, v in r.items()} for r in read_records(paths)]
    info = {"files": [os.path.basename(p) for p in paths], "rows_in_files": len(rows)}
    rows = dedup_exact(rows)
    qs = [r.get("_query_sdt") for r in rows if r.get("_query_sdt")]
    qe = [r.get("_query_edt") for r in rows if r.get("_query_edt")]
    info["query_range"] = [min(qs), max(qe)] if qs else [None, None]
    sel, ex_n, before, after, idm, inv = [], 0, 0, 0, 0, 0
    for r in rows:
        r["_id"] = (r.get("승강기고유번호") or "").strip()
        r["_first"] = parse_date(r.get("최초설치일자"))
        r["_inst"] = parse_date(r.get("설치일자"))
        ex = scope != "all" and ((r.get("승강기구분") or "").strip() in EXCLUDED_PRODUCTS or (r.get("승강기종류") or "").strip() in EXCLUDED_PRODUCTS)
        ex_n += ex
        before += r["_inst"] is not None and r["_inst"] <= as_of
        after += r["_inst"] is not None and r["_inst"] > api_end
        idm += r["_id"] == ""
        inv += r["_inst"] is None
        if not ex and r["_id"] and r["_inst"] is not None and as_of < r["_inst"] <= api_end:
            sel.append(r)
    info.update({"scope_excluded_rows": ex_n, "install_before_or_on_snapshot_rows": before, "install_after_api_end_rows": after,
                 "id_missing_rows": idm, "install_date_invalid_rows": inv})
    for r in sel:
        valid = r["_first"] is not None and r["_first"] <= r["_inst"]
        r["kind"] = "UNCLASSIFIED" if not valid else ("NI" if r["_first"] == r["_inst"] else "RM")
        r["ym"] = r["_inst"].strftime("%Y-%m")
    sel.sort(key=lambda r: PRECEDENCE[r["kind"]])  # 안정 정렬
    seen, A = set(), []
    for r in sel:
        k = (r["_id"], r["ym"])
        if k not in seen:
            seen.add(k)
            A.append(r)
    info["dedup_removed"] = len(sel) - len(A)
    makers = labels["maker"]
    unmapped = set()
    added = {}
    for r in A:
        std, ok = maps.maker_std(r.get("제조업체") or "")
        if not ok:
            unmapped.add(std)
        r["mk"] = makers.index("미상") if std == "미상" else (makers.index(std) if std in makers else makers.index("기타"))
        bt = maps.btype.get((r.get("건물용도(대)") or "", r.get("건물용도(소)") or ""))
        r["_btmiss"] = bt is None
        vals = {"rg": (r.get("시도") or "").strip() or "미상", "bt": bt if bt is not None else "미상",
                "et": (r.get("승강기종류") or "").strip() or "미상"}
        for col, dim in (("rg", "region"), ("bt", "btype"), ("et", "etype")):
            lab = labels[dim]
            v = vals[col]
            if v not in lab:
                lab.append(v)
                added.setdefault("_" + col, []).append(v)
            r[col] = lab.index(v)
        sp = to_num(r.get("정격속도"))
        sp = None if sp is None else sp * 60
        r["_sp"] = sp
        r["speed"] = N_SPEED - 1 if sp is None else bisect.bisect_left(SPEED_EDGES, sp)
        r["floors"] = band(to_num(r.get("운행층수")), FLOOR_EDGES, N_FLOOR)
        r["load"] = band(to_num(r.get("적재하중")), LOAD_EDGES, N_LOAD)
        r["_bkey"] = building_key(r.get("address1")) if "address1" in r else ""
    info["maker_unmapped_names"] = len(unmapped)
    info["btype_unmapped_rows"] = sum(r["_btmiss"] for r in A)
    info["labels_added"] = added
    # 건물 호기수 = 스냅샷 같은 키 대수 + 이 API 기간 행 중 스냅샷 집계 대상이 아닌 ID 수(신규)
    new_ids, new_cnt = set(), {}
    for r in A:
        if r["_id"] not in ref.count_ids and r["_bkey"] and r["_id"] not in new_ids:
            new_ids.add(r["_id"])
            new_cnt[r["_bkey"]] = new_cnt.get(r["_bkey"], 0) + 1
    linked = 0
    for r in A:
        k = r["_bkey"]
        n = (ref.bcnt.get(k, 0) + new_cnt.get(k, 0)) if k else None
        linked += k in ref.bcnt
        r["bs"], r["_bs_why"] = building_segment(maps, r.get("건물용도(대)"), r.get("건물용도(소)"), n, r["_sp"])
        if r["_id"] in maps.seg_ov:
            r["bs"], r["_bs_why"] = SEG_LABELS.index(maps.seg_ov[r["_id"]]), len(SEG_REASONS) - 1
        r["bu"] = bunit_band(n)
    info["segment_building_key_linked_rows"] = linked
    info["months"] = month_range(as_of + dt.timedelta(days=1), api_end)
    for k in ("NI", "RM", "UNCLASSIFIED"):
        info[k] = sum(r["kind"] == k for r in A)
    info["monthly"] = {ym: {k: sum(r["ym"] == ym and r["kind"] == k for r in A) for k in ("NI", "RM", "UNCLASSIFIED")} for ym in info["months"]}
    info["linked_to_snapshot_rows"] = None
    info["last_success_at"] = read_state(paths, "install")
    info["rows"] = len(A)
    ev = [{"_id": r["_id"], "ym": r["ym"], "kind": r["kind"], "_inst": r["_inst"], "_bs_why": r["_bs_why"], **{c: r[c] for c in ATTR_COLS}} for r in A]
    return ev, info


# ---------------- 안전검사이력 API → M kit ----------------
def mkit_events(paths, ref, api_ev, as_of, api_end, scope):
    rows = read_records(paths)
    info = {"files": [os.path.basename(p) for p in paths], "rows_in_files": len(rows)}
    qs = [r.get("_query_sdt") for r in rows if r.get("_query_sdt")]
    qe = [r.get("_query_edt") for r in rows if r.get("_query_edt")]
    info["query_range"] = [min(qs), max(qe)] if qs else [None, None]
    rows = dedup_exact(rows)
    info["exact_dup_removed"] = info["rows_in_files"] - len(rows)
    for r in rows:
        r["_id"] = (r.get("elevatorNo") or "").strip()
        r["_date"] = parse_date(r.get("inspctDe"))
        r["_kind"] = (r.get("inspctKindNm") or "").strip()
        r["_appr"] = (r.get("lastChiefApprDt") or "").strip()
    rows.sort(key=lambda r: r["_appr"])  # 안정 정렬, 같은 검사는 마지막(최신 승인) 유지
    last = {}
    for r in rows:
        last[(r["_id"], r["_date"], r["_kind"])] = r
    A = list(last.values())
    info["natural_key_dup_removed"] = len(rows) - len(A)
    ds = [r["_date"] for r in A if r["_date"] is not None]
    info["inspect_date_range"] = [str(min(ds)), str(max(ds))] if ds else [None, None]
    info["before_period_rows"] = sum(r["_date"] is not None and r["_date"] <= as_of for r in A)
    info["after_period_rows"] = sum(r["_date"] is not None and r["_date"] > api_end for r in A)
    A = [r for r in A if r["_date"] is not None and as_of < r["_date"] <= api_end]
    info["rows_in_period"] = len(A)
    ex = [scope != "all" and ((r.get("elvtrDiv") or "").strip() in EXCLUDED_PRODUCTS or (r.get("elvtrKindNm") or "").strip() in EXCLUDED_PRODUCTS) for r in A]
    info["scope_excluded_rows"] = sum(ex)
    A = [r for r, e in zip(A, ex) if not e and r["_id"]]
    O = [r for r in A if r["_kind"] == OCC]
    info["occ_rows_in_period"] = len(O)
    apiv = {}
    for e in api_ev:
        if e["kind"] in ("NI", "RM", "UNCLASSIFIED") and e["_id"] not in apiv:
            apiv[e["_id"]] = e
    org_code = {"NI": 0, "RM": 1, "UNCLASSIFIED": 2}
    unl, keep = 0, []
    for r in O:
        a, s = apiv.get(r["_id"]), ref.units.get(r["_id"])
        if a is None and s is None:
            unl += 1
            continue
        r["_org"] = org_code[a["kind"]] if a else s["origin"]
        r["_firstd"] = a["_inst"] if a else s["inst"]
        r["_from_snap"] = a is None
        r["_h1"] = s["hocc"] if s else None
        keep.append(r)
    info["occ_unlinked_rows"] = unl
    info["occ_origin_rows"] = {k: sum(r["_org"] == v for r in keep) for k, v in org_code.items()}
    N = [r for r in keep if r["_org"] in (0, 1)]
    bad = [r["_firstd"] is not None and (r["_date"] < r["_firstd"] or (r["_org"] == 1 and r["_date"] == r["_firstd"])) for r in N]
    had = [r["_from_snap"] and r["_h1"] is not None for r in N]
    info["occ_before_first_install_rows"] = sum(bad)
    info["occ_ni_already_mkit_units"] = len({r["_id"] for r, h in zip(N, had) if h})
    ok = [r for r, b, h in zip(N, bad, had) if not b and not h]
    info["origin_units"] = {k: len({r["_id"] for r in ok if r["_org"] == v}) for k, v in (("NI", 0), ("RM", 1))}
    first = {}
    for r in ok:
        if r["_id"] not in first or r["_date"] < first[r["_id"]]:
            first[r["_id"]] = r["_date"]
    E, src_snap, src_api = [], 0, 0
    for i in sorted(first):
        u = ref.units.get(i)
        if u is not None:
            attrs = {c: u[c] for c in ATTR_COLS}
            src_snap += 1
        else:
            attrs = {c: apiv[i][c] for c in ATTR_COLS}
            src_api += 1
        E.append({"_id": i, "ym": first[i].strftime("%Y-%m"), "kind": "MOD_M", "_new_install_api": i in apiv, **attrs})
    info["final"] = len(E)
    info["from_install_api_units"] = sum(e["_new_install_api"] for e in E)
    mon = {}
    for e in E:
        mon[e["ym"]] = mon.get(e["ym"], 0) + 1
    info["monthly"] = dict(sorted(mon.items()))
    info["attr_source"] = {"snapshot": src_snap, "install_api": src_api}
    info["last_success_at"] = read_state(paths, "inspect")
    return E, info


def combine(ref, install_paths, inspect_paths, as_of, api_end, scope, labels, maps):
    """설치·검사 API → 최종 API 월 이벤트와 정보(api_info). build_live_data와 PC 증분이 같이 쓴다."""
    ev, info = install_events(install_paths, ref, as_of, api_end, scope, labels, maps)
    if inspect_paths:
        mk_ev, mk = mkit_events(inspect_paths, ref, ev, as_of, api_end, scope)
        allv = ev + mk_ev
        grp = {}
        for e in allv:
            grp.setdefault((e["_id"], e["ym"]), []).append(e["kind"])
        ov = {}
        for ks in grp.values():
            if len(ks) > 1:
                k = "+".join(sorted(ks))
                ov[k] = ov.get(k, 0) + 1
        mk["same_month_overlaps"] = ov
        allv.sort(key=lambda e: PRECEDENCE[e["kind"]])
        seen, out = set(), []
        for e in allv:
            k = (e["_id"], e["ym"], e["kind"])
            if k not in seen:
                seen.add(k)
                out.append(e)
        mk["dedup_removed"] = len(allv) - len(out)
        ev = out
        mk["monthly_final"] = {ym: sum(e["ym"] == ym and e["kind"] == "MOD_M" for e in ev) for ym in info["months"]}
        for k in ("NI", "RM", "UNCLASSIFIED"):
            info[k + "_after_mkit_dedup"] = sum(e["kind"] == k for e in ev)
        info["monthly_after_mkit_dedup"] = {ym: {k: sum(e["ym"] == ym and e["kind"] == k for e in ev) for k in ("NI", "RM", "UNCLASSIFIED", "MOD_M")}
                                            for ym in info["months"]}
        info["inspect_mkit"] = mk
    info["linked_to_snapshot_rows"] = sum(e["_id"] in ref.units for e in ev)
    by = {}
    for e in ev:
        if e["kind"] in ("NI", "RM", "UNCLASSIFIED"):
            k = f"{e['kind']}|{SEG_LABELS[e['bs']]}|{SEG_REASONS[e['_bs_why']]}"
            by[k] = by.get(k, 0) + 1
    info["segment_by_reason"] = by
    return ev, info


# ---------------- 메타데이터 문구 (전체 빌드와 공용) ----------------
def api_range_text(info):
    m = info["months"]
    return m[0] if m[0] == m[-1] else f"{m[0]}~{m[-1]}"


def meta_texts(ctx, months, api_info):
    """API 여부에 따라 달라지는 metadata 필드. ctx = as_of, ev_last, mkit_from, event_period, inspect_coverage."""
    as_of, ev_last, mkit_from = ctx["as_of"], ctx["ev_last"], ctx["mkit_from"]
    mk = api_info.get("inspect_mkit") if api_info else None
    rng = api_range_text(api_info) if api_info else ""
    thru = f" · 설치일 {api_info['api_end']}까지" if api_info and api_info.get("api_end") and not api_info["api_end"].endswith(_month_last_day(api_info["api_end"])) else ""
    api_note = (f" · {rng}은 설치정보 API 수집분(자료생성일자 {api_info['query_range'][0]}~{api_info['query_range'][1]}, "
                f"창별 행 합계 = totalCount, 설치일자 월{thru}). API 월의 '확정'은 현재 빌드에서 수집·검증을 마쳤다는 뜻이며 늦은 등록·하반기 스냅샷 대조로 바뀔 수 있음. 스냅샷 기준일 이후분이라 운행 상태·관리업체·기준일 분류에는 반영하지 않음") if api_info else ""
    mk_note = (f" · {rng}은 안전검사이력 API 수집분(승인일 {mk['query_range'][0]}~{mk['query_range'][1]}, 창별 행 합계 = totalCount)의 검사일 {rng} 수시 중 "
               f"{ctx['event_period'][0]} 이후 첫 수시인 NI. 다음 달 이후 승인될 {rng} 검사는 아직 없어 늘어날 수 있음") if mk else ""
    out = {
        "notice": "공공데이터 원본 집계. NI·RM 월별 실적은 2018-01부터(설치 스냅샷 설치일자" + (f", {rng}은 설치정보 API" if api_info else "") + "). M kit 월별은 2019-03-28 이후 현 설치 주기 최초 적격 수시검사 관측 기준" + (f"({rng} 검사 API 포함)" if mk else "") + ". 기준일 분류는 해당 적격 수시 기록을 사용한 추정.",
        "reference_month": months[-1],
        "months": months,
        "event_coverage": {"NI": [months[0], months[-1]], "RM": [months[0], months[-1]], "UNCLASSIFIED": [months[0], months[-1]],
                           "MOD_M": [mkit_from[:7], (months[-1] if mk else ev_last)]},
        "availability": {
            "NI": {"status": "확정", "basis": f"설치일자 월 ({months[0]}~{months[-1]}), 설치 스냅샷 {as_of} 현존분 · 설치일자 = 설치검사 합격일 확인 · 철거·삭제된 승강기는 빠짐" + api_note},
            "RM": {"status": "확정", "basis": f"최초설치일자 ≠ 설치일자, 설치일자 월의 승강기 대수 · 설치 스냅샷 {as_of} 현존분 {months[0]}~{ev_last}"
                   + (f" · {rng} 설치정보 API 수집분 · 추후 변경 가능" if api_info else "") + " · 연도 구간별 검사 근거는 RM 차트 각주"},
            "MOD_M": {"status": "최초 관측월", "basis": f"월별 실적 = NI·RM 현 설치주기의 첫 적격 수시검사일 월, 승강기당 1회. 적격 = 검사종류 수시 · 검사일 {mkit_from} 이후(그 전 수시는 원본 보존, 판정 미사용) · NI는 최초설치일 당일부터, RM은 교체 설치일 다음 날부터. "
                      f"설치수시구분(용도변경·민원요청·부분교체 등)은 구분하지 않음. 실제 8대 안전부품 교체 여부와 법령·부칙 개별 적용 범위는 확인 필요. {mkit_from[:7]}은 {mkit_from[8:]}일부터의 부분 월이라 전년 동월 비교 시 주의. NI·RM 설치와 같은 달이어도 유형별로 각자 셈(유형 간 귀속 없음, 2026-12-15 V0.5 검수)" + mk_note},
        },
        "sources": {
            "install_api": ({"id": "install_api", "name": "설치정보 API", "source_date": "~".join(api_info["query_range"]), "status": "연동 (NI·RM 월별)",
                             "rows": api_info["rows"], "note": f"{rng} 설치분 · 프로젝트 범위 NI {api_info['NI']:,} · RM {api_info['RM']:,} · 판정 불가 {api_info['UNCLASSIFIED']:,} · 수집 성공 {api_info.get('last_success_at') or '—'}"}
                            if api_info else {"id": "install_api", "name": "설치정보 API", "source_date": None, "status": "미연동", "rows": None, "note": "인증 호출 미확인"}),
            "inspect_api": ({"id": "inspect_api", "name": "안전검사이력 API", "source_date": "~".join(mk["query_range"]), "status": "연동 (M kit 월별)",
                             "rows": mk["final"], "note": f"승인일 {mk['query_range'][0]}~{mk['query_range'][1]} {mk['rows_in_files']:,}행 · 검사일 {rng} 수시 {mk['occ_rows_in_period']:,}행 · M kit {mk['final']:,}대 · 수집 성공 {mk.get('last_success_at') or '—'}"}
                            if mk else {"id": "inspect_api", "name": "안전검사이력 API", "source_date": None, "status": "미연동", "rows": None, "note": "명세상 최대 7일 조회, 과거 범위 미확인"}),
        },
        "last_success_at": api_info.get("last_success_at") if api_info else None,
    }
    if api_info:
        out["api_through"] = api_info.get("api_end")
    return out


def _month_last_day(iso):
    d = dt.date.fromisoformat(iso)
    nxt = (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
    return f"{(nxt - dt.timedelta(days=1)).day:02d}"


def apply_meta(meta, texts):
    """meta_texts 결과를 metadata에 넣는다(availability·sources는 해당 키만 교체, 순서 유지)."""
    for k in ("notice", "reference_month", "months", "event_coverage"):
        meta[k] = texts[k]
    for k, v in texts["availability"].items():
        meta["availability"][k] = v
    meta["sources"] = [texts["sources"].get(s["id"], s) for s in meta["sources"]]
    if texts["last_success_at"]:
        meta["last_success_at"] = texts["last_success_at"]
    if "api_through" in texts:
        meta["api_through"] = texts["api_through"]
    else:
        meta.pop("api_through", None)
    return meta


# ---------------- 큐브 ----------------
def api_cube_rows(ev, months):
    mi = {m: i for i, m in enumerate(months)}
    ki = {k: i for i, k in enumerate(KINDS)}
    agg = {}
    for e in ev:
        key = (mi[e["ym"]], ki[e["kind"]], e["mk"], e["rg"], e["bt"], e["et"], e["speed"], e["floors"], e["load"], e["bs"], e["bu"])
        agg[key] = agg.get(key, 0) + 1
    return agg


def merge_cube(base_cube, agg):
    """스냅샷 기간 events 큐브 + API 월 행 → 정렬된 큐브 (pandas groupby sort=True와 같은 순서)."""
    d = base_cube["data"]
    rows = {}
    for i in range(base_cube["length"]):
        key = tuple(d[c][i] for c in ECOLS)
        rows[key] = rows.get(key, 0) + d["n"][i]
    for k, v in agg.items():
        rows[k] = rows.get(k, 0) + v
    keys = sorted(rows)
    data = {c: [k[j] for k in keys] for j, c in enumerate(ECOLS)}
    data["n"] = [rows[k] for k in keys]
    return {"format": "columnar", "length": len(keys), "columns": ECOLS + ["n"], "data": data}


# ---------------- PC 증분 실행 ----------------
def load_json(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def write_json(p, obj, compact=True):
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        if compact:
            json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
        else:
            json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def apply(ref_dir, install_paths, inspect_paths, api_end, out_dir, now=None):
    """기준 색인 + API 레코드 → out_dir에 metadata.json·events_cube.json·base_cube.json. 보고 dict 반환."""
    ref = Ref.load(ref_dir)
    rm = ref.meta
    as_of = dt.date.fromisoformat(rm["as_of"])
    end = dt.date.fromisoformat(api_end)
    if end <= as_of:
        raise ValueError(f"--api-end {api_end}가 스냅샷 기준일 {rm['as_of']} 이후가 아닙니다")
    meta = load_json(os.path.join(ref_dir, "base_metadata.json"))
    base_ev = load_json(os.path.join(ref_dir, "base_events_cube.json"))
    labels = {k: list(meta["dims"][k]) for k in ("maker", "region", "btype", "etype")}
    maps = Mappings()
    ev, info = combine(ref, install_paths, inspect_paths, as_of, end, rm["scope"], labels, maps)
    info["api_end"] = api_end
    months = rm["snapshot_months"] + [m for m in info["months"] if m not in rm["snapshot_months"]]
    events = merge_cube(base_ev, api_cube_rows(ev, months))
    for k in ("region", "btype", "etype"):
        meta["dims"][k] = labels[k]
    apply_meta(meta, meta_texts(rm["ctx"], months, info))
    meta["generated_at"] = now or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    os.makedirs(out_dir, exist_ok=True)
    write_json(os.path.join(out_dir, "events_cube.json"), events)
    write_json(os.path.join(out_dir, "metadata.json"), meta)
    src_base = os.path.join(ref_dir, "base_cube.json")
    dst_base = os.path.join(out_dir, "base_cube.json")
    if os.path.abspath(src_base) != os.path.abspath(dst_base):
        with open(src_base, "rb") as fi, open(dst_base + ".tmp", "wb") as fo:
            fo.write(fi.read())
        os.replace(dst_base + ".tmp", dst_base)
    return info


def main(argv=None):
    ap = argparse.ArgumentParser(description="기준 색인 + API 레코드로 서빙 JSON을 다시 계산한다 (원본 CSV 불필요).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("apply")
    a.add_argument("--ref", default=os.path.join(ROOT, "data", "ref"))
    a.add_argument("--api-install", nargs="+", required=True)
    a.add_argument("--api-inspect", nargs="*")
    a.add_argument("--api-end", required=True)
    a.add_argument("--out", default=os.path.join(ROOT, "data", "public"))
    a.add_argument("--report")
    x = ap.parse_args(argv)
    info = apply(x.ref, x.api_install, x.api_inspect or [], x.api_end, x.out)
    if x.report:
        write_json(x.report, info, compact=False)
    mk = info.get("inspect_mkit") or {}
    print(f"API 월 {api_range_text(info)}: NI {info.get('NI_after_mkit_dedup', info['NI']):,} · RM {info['RM']:,} · 판정 불가 {info['UNCLASSIFIED']:,}"
          + (f" · M kit {mk.get('final', 0):,}" if mk else "") + f" → {x.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
