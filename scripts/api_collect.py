#!/usr/bin/env python3
"""공공데이터포털 승강기 오픈API 수집기 (V0.7 자동수집 1단계)

대상
  install : 한국승강기안전공단_승강기설치정보 조회 서비스 (15151216)
            /B553664/ElevatorInstallationService/getInstallationElvtrListV2
            날짜 파라미터 Installation_sdt / Installation_edt (자료생성일자), elevator_no 선택
  inspect : 한국승강기안전공단_승강기안전검사이력 조회 서비스 (15151161)
            /B553664/ElevatorInspectsafeService/getInspectsafeList
            날짜 파라미터 appr_sdt / appr_edt (자료생성일자, 최대 7일), elevator_no 명세상 필수

명령
  probe      1단계 검증: 2026-07-01~07-07과 실행일 기준 마지막으로 끝난 7일, 두 API, 1·2페이지
  collect    2단계 수집: 기간을 7일 창으로 나눠 페이지를 끝까지 받고 totalCount와 대조 (재실행 시 이어받기)
  normalize  수집 원본 XML → 중복 제거한 레코드 CSV(gz)
  status     창별 수집 상태와 마지막 성공 기준일

인증키
  DATA_GO_KR_INSTALL_KEY / DATA_GO_KR_INSPECT_KEY (API별, 있으면 우선) → 없으면 DATA_GO_KR_SERVICE_KEY
  포털의 Decoding 키와 Encoding 키 모두 받는다(%가 있으면 한 번 풀어서 다시 인코딩).
  키와 키가 들어간 요청 URL은 파일·로그·화면 어디에도 쓰지 않는다. 저장하는 응답도 키 문자열을 가린다.

표준 라이브러리만 사용한다 (Python 3.9+). 응답은 브라우저로 열지 않고 XML 파일로 저장한다.
"""
import argparse
import csv
import datetime as dt
import gzip
import hashlib
import io
import json
import math
import os
import random
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KST = dt.timezone(dt.timedelta(hours=9))
BASE = os.environ.get("ELEVATOR_API_BASE", "https://apis.data.go.kr")  # 테스트용 모의 서버 주소만 바꾼다

APIS = {
    "install": {
        "name": "승강기설치정보",
        "path": "/B553664/ElevatorInstallationService/getInstallationElvtrListV2",
        "sdt": "Installation_sdt",
        "edt": "Installation_edt",
        "key_env": "DATA_GO_KR_INSTALL_KEY",
        "max_days": 7,          # 명세상 제한 없음. 수집 창은 검사 API와 같게 둔다(--days로 변경)
        "gen_date": None,       # 응답에 자료생성일자 필드가 명세에 없다
        "date_fields": ["frstInstallationDe", "installationDe"],
    },
    "inspect": {
        "name": "승강기안전검사이력",
        "path": "/B553664/ElevatorInspectsafeService/getInspectsafeList",
        "sdt": "appr_sdt",
        "edt": "appr_edt",
        "key_env": "DATA_GO_KR_INSPECT_KEY",
        "max_days": 7,
        "gen_date": "lastChiefApprDt",
        "date_fields": ["lastChiefApprDt", "inspctDe", "installationDe", "frstInstallationDe",
                        "applcBeDt", "applcEnDt"],
    },
}
# 같은 기록인데 다른 값으로 다시 내려온 경우(정정·지연 등록)를 찾기 위한 자연키. 2단계에서 실제 응답으로 확정한다.
NATURAL_KEYS = {"install": ["elevatorNo", "installationDe"],
                "inspect": ["elevatorNo", "inspctDe", "inspctKindNm"]}
SPEC_EXAMPLE_ELEVATOR_NO = "2066399"          # 안전검사이력 명세 예시값
SPEC_EXAMPLE_WINDOW = ("2020-09-01", "2020-09-05")
RETRY_CODES = {"01", "04", "05", "23"}        # 일시 오류: 재시도
OK_CODES = {"00", "0", "000", "INFO-000"}
RAW_DIR = os.path.join(ROOT, "data", "api_raw")


def make_ssl_context():
    """인증서 검증은 켠 채로, Python 3.13+의 VERIFY_X509_STRICT만 끈다.
    회사망 SSL 검사 프록시의 루트 인증서는 Windows 인증서 저장소에서 신뢰되지만
    'Missing Authority Key Identifier'처럼 엄격 규칙에 걸리는 경우가 있다.
    추가 CA 파일이 필요하면 ELEVATOR_CA_BUNDLE 환경변수에 PEM 경로를 넣는다."""
    ctx = ssl.create_default_context()
    if hasattr(ssl, "VERIFY_X509_STRICT"):
        ctx.verify_flags &= ~ssl.VERIFY_X509_STRICT
    extra = os.environ.get("ELEVATOR_CA_BUNDLE")
    if extra:
        ctx.load_verify_locations(extra)
    return ctx


SSL_CTX = make_ssl_context()
STAGE_DIR = os.path.join(ROOT, "data", "api_staging")


# ───────────────────────── 인증키·가림 ─────────────────────────
class KeyMissing(Exception):
    pass


_PROMPTED = {}


def get_key(api):
    k = os.environ.get(APIS[api]["key_env"]) or os.environ.get("DATA_GO_KR_SERVICE_KEY") or _PROMPTED.get("k")
    if (not k or not k.strip()) and sys.stdin and sys.stdin.isatty():
        import getpass  # 수동 실행일 때만: 입력 내용은 화면·기록에 남지 않는다
        k = getpass.getpass("인증키(Decoding 또는 Encoding, 입력 내용은 보이지 않음): ")
        _PROMPTED["k"] = k
    if not k or not k.strip():
        raise KeyMissing(f"{APIS[api]['key_env']} 또는 DATA_GO_KR_SERVICE_KEY 환경변수가 없습니다")
    k = k.strip().strip('"').strip("'")
    if any(ord(ch) < 32 for ch in k):
        raise KeyMissing("인증키에 제어 문자가 섞여 있습니다(붙여넣기 실패). 환경변수로 넣어 주세요: API_COLLECT.md 0절")
    if "%" in k:  # Encoding 키를 넣은 경우 이중 인코딩 방지
        k = urllib.parse.unquote(k)
    if not _PROMPTED.get("shown"):
        import re
        shape = ("16진수 64자" if re.fullmatch(r"[0-9a-fA-F]{64}", k) else
                 "Base64형" if re.fullmatch(r"[A-Za-z0-9+/=]+", k) else "기타 문자 포함")
        src = APIS[api]["key_env"] if os.environ.get(APIS[api]["key_env"]) else (
            "DATA_GO_KR_SERVICE_KEY" if os.environ.get("DATA_GO_KR_SERVICE_KEY") else "화면 입력")
        print(f"인증키 확인: {src}, {len(k)}자, {shape} (키 내용은 표시하지 않음)", flush=True)
        _PROMPTED["shown"] = True
    return k


def secrets_of(key):
    s = {key, urllib.parse.quote(key, safe=""), urllib.parse.quote_plus(key)}
    return sorted((x for x in s if x), key=len, reverse=True)


def redact_bytes(b, key):
    for s in secrets_of(key):
        b = b.replace(s.encode(), b"***")
    return b


def redact(text, key):
    for s in secrets_of(key):
        text = text.replace(s, "***")
    return text


# ───────────────────────── 날짜 ─────────────────────────
def d(s):
    return dt.date.fromisoformat(s)


def ymd(x):
    return x.strftime("%Y%m%d")


def windows(start, end, days):
    cur = start
    while cur <= end:
        stop = min(cur + dt.timedelta(days=days - 1), end)
        yield cur, stop
        cur = stop + dt.timedelta(days=1)


def norm_date(v):
    """응답 날짜 문자열 → YYYY-MM-DD (못 읽으면 None)"""
    if not v:
        return None
    s = v.strip().replace(".", "-").replace("/", "-")
    digits = s.replace("-", "")
    if len(digits) >= 8 and digits[:8].isdigit():
        try:
            return dt.date(int(digits[:4]), int(digits[4:6]), int(digits[6:8])).isoformat()
        except ValueError:
            return None
    return None


# ───────────────────────── 호출·파싱 ─────────────────────────
def build_url(api, key, page, rows, sdt, edt, elevator_no=None):
    a = APIS[api]
    params = [("serviceKey", key), ("pageNo", str(page)), ("numOfRows", str(rows)),
              (a["sdt"], ymd(sdt)), (a["edt"], ymd(edt))]
    if elevator_no is not None:  # "" 이면 빈 값으로 보낸다
        params.append(("elevator_no", elevator_no))
    return BASE + a["path"] + "?" + urllib.parse.urlencode(params)


def parse_response(body):
    """→ dict(code, msg, total, page_no, num_rows, items, parse_error, kind)"""
    out = {"code": None, "msg": None, "total": None, "page_no": None, "num_rows": None,
           "items": [], "parse_error": None, "kind": None}
    txt = body.lstrip()
    if not txt:
        out["parse_error"] = "빈 응답"
        return out
    if txt[:1] in (b"{", b"["):
        try:
            j = json.loads(body.decode("utf-8", "replace"))
            h = (j.get("response") or j).get("header", {}) if isinstance(j, dict) else {}
            out["code"], out["msg"] = h.get("resultCode"), h.get("resultMsg")
            out["kind"] = "json"
        except Exception as e:  # noqa
            out["parse_error"] = f"JSON 해석 실패: {e.__class__.__name__}"
        return out
    try:
        root = ET.fromstring(body)
    except ET.ParseError as e:
        out["parse_error"] = f"XML 해석 실패: {e}"
        out["msg"] = body[:200].decode("utf-8", "replace")
        return out

    def find(tag):
        el = root.find(f".//{tag}")
        return el.text.strip() if el is not None and el.text else None

    if root.tag == "OpenAPI_ServiceResponse" or root.find(".//cmmMsgHeader") is not None:
        out["kind"] = "gateway_error"
        out["code"] = find("returnReasonCode")
        out["msg"] = find("returnAuthMsg") or find("errMsg")
        return out
    out["kind"] = "response"
    out["code"], out["msg"] = find("resultCode"), find("resultMsg")
    for k, tag in (("total", "totalCount"), ("page_no", "pageNo"), ("num_rows", "numOfRows")):
        v = find(tag)
        out[k] = int(v) if v and v.isdigit() else None
    for it in root.iter("item"):
        out["items"].append({c.tag: (c.text or "").strip() for c in it})
    return out


def is_ok(p):
    return p["parse_error"] is None and p["kind"] == "response" and (p["code"] in OK_CODES)


def http_get(url, key, timeout=60, tries=5, pause=0.4):
    """→ (http_status, body_bytes(가림 처리), elapsed_s, transport_error, attempts). URL은 절대 출력하지 않는다."""
    last_err = None
    for attempt in range(1, tries + 1):
        t0 = time.time()
        status, body, err = None, b"", None
        try:
            req = urllib.request.Request(url, headers={"Accept": "application/xml",
                                                       "User-Agent": "elevator-mi-collector/0.7"})
            with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as r:
                status, body = r.status, r.read()
        except urllib.error.HTTPError as e:
            status = e.code
            try:
                body = e.read()
            except Exception:  # noqa
                body = b""
        except Exception as e:  # noqa  (URLError, timeout, 연결 끊김)
            err = e.__class__.__name__ + (f": {getattr(e, 'reason', '')}" if getattr(e, "reason", None) else "")
            if isinstance(getattr(e, "reason", None), ssl.SSLCertVerificationError) or isinstance(e, ssl.SSLCertVerificationError):
                # 인증서 문제는 재시도해도 같다: 바로 기록하고 넘어간다
                return None, b"", round(time.time() - t0, 2), redact(err, key), attempt
        elapsed = round(time.time() - t0, 2)
        body = redact_bytes(body, key)
        if err is None:
            p = parse_response(body)
            transient = (status is not None and status >= 500) or (p["code"] in RETRY_CODES)
            if not transient or attempt == tries:
                time.sleep(pause)
                return status, body, elapsed, None, attempt
            last_err = f"HTTP {status} / 코드 {p['code']}"
        else:
            last_err = redact(err, key)
            if attempt == tries:
                return status, body, elapsed, last_err, attempt
        wait = min(60, 2 ** attempt) + random.random()
        print(f"    재시도 {attempt}/{tries - 1}: {last_err} → {wait:.0f}초 후", flush=True)
        time.sleep(wait)
    return None, b"", 0, last_err, tries


def write_atomic(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".part"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)


def row_hash(item):
    return hashlib.sha256(json.dumps(item, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


# ───────────────────────── 마스터 연결률 ─────────────────────────
def load_master_ids(path):
    if not os.path.exists(path):
        return None
    ids = set()
    with gzip.open(path, "rt", encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            v = (r.get("승강기고유번호") or "").strip()
            if v:
                ids.add(v)
    return ids


def link_stats(items, master):
    if master is None:
        return None
    nos = [(it.get("elevatorNo") or "").strip() for it in items]
    nos = [n for n in nos if n]
    if not nos:
        return {"rows": 0}
    stripped = {m.lstrip("0") for m in master}
    exact = sum(n in master for n in nos)
    loose = sum((n in master) or (n.lstrip("0") in stripped) for n in nos)
    return {"rows": len(nos), "exact": exact, "exact_pct": round(100 * exact / len(nos), 2),
            "zero_insensitive": loose, "zero_insensitive_pct": round(100 * loose / len(nos), 2),
            "unlinked_examples": [n for n in nos if n not in master][:5]}


# ───────────────────────── probe (1단계) ─────────────────────────
def probe_request(api, key, sdt, edt, page, rows, elevator_no, outdir, label, master):
    variant = {None: "omit", "": "blank"}.get(elevator_no, f"no{elevator_no}")
    fname = f"{api}_{ymd(sdt)}_{ymd(edt)}_{variant}_p{page}_n{rows}.xml"
    shown = {None: "elevator_no 생략", "": "elevator_no= 빈 값"}.get(elevator_no, f"elevator_no={elevator_no}")
    print(f"  [{api}] {sdt}~{edt} p{page} n{rows} ({shown}) …", end=" ", flush=True)
    url = build_url(api, key, page, rows, sdt, edt, elevator_no)
    status, body, elapsed, terr, attempts = http_get(url, key)
    del url
    if body:
        write_atomic(os.path.join(outdir, "xml", fname), body)
    p = parse_response(body) if body else {"code": None, "msg": None, "total": None, "page_no": None,
                                            "num_rows": None, "items": [], "parse_error": "응답 없음", "kind": None}
    ok = terr is None and is_ok(p)
    items = p["items"]
    rec = {
        "api": api, "label": label, "window": [sdt.isoformat(), edt.isoformat()], "page": page,
        "numOfRows_req": rows, "elevator_no": shown, "http_status": status, "transport_error": terr,
        "attempts": attempts, "elapsed_s": elapsed, "result_code": p["code"], "result_msg": p["msg"],
        "response_kind": p["kind"], "parse_error": p["parse_error"], "totalCount": p["total"],
        "pageNo_resp": p["page_no"], "numOfRows_resp": p["num_rows"], "rows_returned": len(items),
        "ok": ok, "file": f"xml/{fname}" if body else None,
        "fields": sorted({k for it in items for k in it}),
        "date_ranges": {}, "row_hashes": [row_hash(it) for it in items],
        "elevator_nos": [it.get("elevatorNo", "") for it in items],
        "link": link_stats(items, master) if ok else None,
    }
    for f in APIS[api]["date_fields"]:
        vals = sorted(x for x in (norm_date(it.get(f)) for it in items) if x)
        if vals:
            inwin = sum(sdt.isoformat() <= v <= edt.isoformat() for v in vals)
            rec["date_ranges"][f] = {"min": vals[0], "max": vals[-1], "filled": len(vals), "in_window": inwin}
    if api == "inspect" and items:
        kinds = {}
        for it in items:
            kinds[it.get("inspctKindNm", "")] = kinds.get(it.get("inspctKindNm", ""), 0) + 1
        rec["inspctKindNm_counts"] = kinds
    print(f"HTTP {status} 코드 {p['code']} total {p['total']} 행 {len(items)}"
          + (f" ({terr})" if terr else "") + (f" [{p['parse_error']}]" if p['parse_error'] else ""), flush=True)
    return rec


def verdict(ok_any, zero_only, err_only):
    if ok_any:
        return "가능"
    if zero_only:
        return "미확인(정상 응답 0건)"
    if err_only:
        return "불가"
    return "미확인"


def judge_window(recs):
    ok = [r for r in recs if r["ok"]]
    if any(r["rows_returned"] > 0 for r in ok):
        return "가능"
    if ok:
        return "미확인(정상 응답 0건)"
    if recs and all(not r["ok"] for r in recs):
        return "불가"
    return "미확인"


def judge_paging(p1, p2):
    if not (p1 and p2):
        return "미확인", "1·2페이지 중 하나가 없음"
    if not (p1["ok"] and p2["ok"]):
        return "불가" if p1["ok"] and not p2["ok"] else "미확인", "오류 응답"
    t = p1["totalCount"] or 0
    if t <= p1["numOfRows_req"]:
        return "미확인", f"totalCount {t} ≤ {p1['numOfRows_req']} (2페이지가 필요 없는 구간)"
    overlap = len(set(p1["row_hashes"]) & set(p2["row_hashes"]))
    if p2["rows_returned"] == 0:
        return "불가", "2페이지 0행"
    if overlap == p2["rows_returned"]:
        return "불가", "2페이지가 1페이지와 같은 행"
    return "가능", f"2페이지 {p2['rows_returned']}행, 1페이지와 중복 {overlap}행"


def cmd_probe(args):
    today = d(args.today) if args.today else dt.datetime.now(KST).date()
    recent = (today - dt.timedelta(days=7), today - dt.timedelta(days=1))
    fixed = (d("2026-07-01"), d("2026-07-07"))
    ts = dt.datetime.now(KST).strftime("%Y%m%d_%H%M%S")
    outdir = os.path.join(args.raw_dir, "probe", ts)
    os.makedirs(outdir, exist_ok=True)
    master = load_master_ids(args.master)
    print(f"실행일(KST) {today} · 최근 7일 {recent[0]}~{recent[1]} · 과거 {fixed[0]}~{fixed[1]}")
    print(f"마스터 ID {'%d개' % len(master) if master else '없음(연결률 생략)'} · 저장 {outdir}")
    apis = [args.api] if args.api else ["install", "inspect"]
    all_recs, keyless = [], []
    for api in apis:
        try:
            key = get_key(api)
        except KeyMissing as e:
            print(f"[{api}] 건너뜀: {e}")
            keyless.append(api)
            continue
        print(f"\n■ {APIS[api]['name']} ({api})")
        for label, (s, e) in (("2026-07 첫 주", fixed), ("최근 7일", recent)):
            for page in (1, 2):
                all_recs.append(probe_request(api, key, s, e, page, 100, None, outdir, label, master))
        omitted = [r for r in all_recs if r["api"] == api]
        if api == "inspect" and not any(r["ok"] for r in omitted):
            print("  번호 생략 요청이 모두 실패 → 빈 값·예시 번호 대조")
            for label, (s, e) in (("2026-07 첫 주", fixed), ("최근 7일", recent)):
                all_recs.append(probe_request(api, key, s, e, 1, 100, "", outdir, label + " · 빈 값", master))
                all_recs.append(probe_request(api, key, s, e, 1, 100, SPEC_EXAMPLE_ELEVATOR_NO, outdir,
                                              label + " · 예시 번호", master))
            s, e = d(SPEC_EXAMPLE_WINDOW[0]), d(SPEC_EXAMPLE_WINDOW[1])
            all_recs.append(probe_request(api, key, s, e, 1, 100, SPEC_EXAMPLE_ELEVATOR_NO, outdir,
                                          "명세 예시 구간 · 예시 번호", master))

    summary = {}
    for api in apis:
        if api in keyless:
            summary[api] = {"skipped": "인증키 환경변수 없음"}
            continue
        rs = [r for r in all_recs if r["api"] == api]
        om = [r for r in rs if r["elevator_no"] == "elevator_no 생략"]
        by = lambda lab, pg: next((r for r in om if r["label"] == lab and r["page"] == pg), None)  # noqa
        pg_fixed = judge_paging(by("2026-07 첫 주", 1), by("2026-07 첫 주", 2))
        pg_recent = judge_paging(by("최근 7일", 1), by("최근 7일", 2))
        if "가능" in (pg_fixed[0], pg_recent[0]):
            paging = "가능"
        elif "불가" in (pg_fixed[0], pg_recent[0]):
            paging = "불가"
        else:
            paging = "미확인"
        nation = judge_window(om)
        indiv = [r for r in rs if r["elevator_no"].startswith("elevator_no=2")]
        indiv_v = judge_window(indiv) if indiv else "시험 안 함"
        if nation == "불가" and indiv_v == "가능":
            nation = "불가 (개별 조회만 가능)"
        s = {
            "전국 조회(번호 없이)": nation,
            "2026-07 첫 주": judge_window([r for r in om if r["label"] == "2026-07 첫 주"]),
            "최근 7일": judge_window([r for r in om if r["label"] == "최근 7일"]),
            "pageNo 다음 페이지": paging,
            "pageNo 근거": {"2026-07 첫 주": pg_fixed[1], "최근 7일": pg_recent[1]},
            "개별 번호 조회": indiv_v,
            "fields": sorted({f for r in rs for f in r["fields"]}),
            "errors": sorted({f"HTTP {r['http_status']} / 코드 {r['result_code']} / {r['result_msg']}"
                              for r in rs if not r["ok"]}),
        }
        s["갱신 가능 지표"] = metrics_for(api, s)
        summary[api] = s

    env_info = {"python": sys.version.split()[0], "platform": sys.platform,
                "run_at_kst": dt.datetime.now(KST).isoformat(timespec="seconds"),
                "today_kst": today.isoformat(), "recent_window": [recent[0].isoformat(), recent[1].isoformat()],
                "base_host": urllib.parse.urlparse(BASE).netloc,
                "tls": "시스템 인증서 저장소 + 검증 켬, X509_STRICT 끔" + (" + ELEVATOR_CA_BUNDLE" if os.environ.get("ELEVATOR_CA_BUNDLE") else ""),
                "openssl": ssl.OPENSSL_VERSION}
    report = {"env": env_info, "summary": summary,
              "requests": [{k: v for k, v in r.items() if k not in ("row_hashes", "elevator_nos")} for r in all_recs]}
    with open(os.path.join(outdir, "probe_report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    md = probe_markdown(report)
    with open(os.path.join(outdir, "probe_report.md"), "w", encoding="utf-8") as f:
        f.write(md)
    print("\n" + md)
    import zipfile
    zpath = outdir.rstrip("/\\") + ".zip"
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for dp, _, fs in os.walk(outdir):
            for fn in fs:
                full = os.path.join(dp, fn)
                z.write(full, os.path.relpath(full, os.path.dirname(outdir)))
    print(f"보고서: {os.path.join(outdir, 'probe_report.md')}")
    print(f"공유용 압축(인증키 없음): {zpath}")
    return 0


def metrics_for(api, s):
    ok = s["전국 조회(번호 없이)"] == "가능"
    if api == "install":
        base = ("NI·RM 월별 설치 실적(설치일자 기준, 최초설치일자=설치일자→NI, 불일치→RM), "
                "제조사·사양(형식·속도·하중·층수)·지역·건물용도 분해. "
                "운행상태·관리업체·검사결과이력조회코드 필드가 명세에 없음 → 운행 중 보유 대수·Service·관리업체 지표는 스냅샷 기준일 유지")
    else:
        base = ("검사종류=수시 관측 → M kit 최초 관측월(검사실시일자 기준), 잠재 RM·MOD·T kit의 '수시 미관측' 판정 갱신, "
                "설치검사 행으로 NI·RM 교차검증. 설치수시구분·검사차수 필드가 명세에 없음 → 신규/교체 설치 구분은 설치정보 API·스냅샷으로 판정")
    return base if ok else "전국 조회가 확인되지 않아 자동 갱신 연결 보류 (" + base + ")"


def probe_markdown(rep):
    e = rep["env"]
    L = ["# 승강기 오픈API 1단계 검증 결과", "",
         f"- 실행: {e['run_at_kst']} (KST), Python {e['python']}, {e['platform']}, 호출 호스트 {e['base_host']}",
         f"- 조회 구간: 2026-07-01~2026-07-07, 최근 7일 {e['recent_window'][0]}~{e['recent_window'][1]} · numOfRows=100, pageNo 1·2", ""]
    L += ["## 판정", "", "| 항목 | 설치정보 API | 안전검사이력 API |", "|---|---|---|"]
    S = rep["summary"]
    for k in ("전국 조회(번호 없이)", "2026-07 첫 주", "최근 7일", "pageNo 다음 페이지", "개별 번호 조회", "갱신 가능 지표"):
        row = [k]
        for api in ("install", "inspect"):
            s = S.get(api, {})
            row.append(s.get("skipped") or str(s.get(k, "—")))
        L.append("| " + " | ".join(x.replace("|", "/") for x in row) + " |")
    L += ["", "## 요청별 기록", "",
          "| API | 구간 | 번호 | page | HTTP | 코드 | 메시지 | totalCount | 응답 numOfRows | 반환 행 | 정상 | 파일 |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rep["requests"]:
        L.append("| " + " | ".join(str(x).replace("|", "/") for x in (
            r["api"], f"{r['window'][0]}~{r['window'][1]}", r["elevator_no"], r["page"], r["http_status"],
            r["result_code"], (r["result_msg"] or r["transport_error"] or r["parse_error"] or ""),
            r["totalCount"], r["numOfRows_resp"], r["rows_returned"], "O" if r["ok"] else "X", r["file"])) + " |")
    L += ["", "## 날짜 필드 (반환 행 기준: 최소~최대 · 조회 구간 안에 든 행/값 있는 행)", ""]
    for r in rep["requests"]:
        if r["date_ranges"]:
            parts = [f"{f} {v['min']}~{v['max']} ({v['in_window']}/{v['filled']})" for f, v in r["date_ranges"].items()]
            L.append(f"- {r['api']} {r['window'][0]} p{r['page']} {r['elevator_no']}: " + " · ".join(parts))
        if r.get("inspctKindNm_counts"):
            L.append(f"  - 검사종류: {r['inspctKindNm_counts']}")
        if r.get("link") and r["link"].get("rows"):
            lk = r["link"]
            L.append(f"  - 설치 스냅샷(2026-06-30) 연결: {lk['exact']}/{lk['rows']} ({lk['exact_pct']}%), "
                     f"앞자리 0 무시 {lk['zero_insensitive_pct']}%, 미연결 예 {lk['unlinked_examples']}")
    L += ["", "## 응답 필드", ""]
    for api in ("install", "inspect"):
        s = S.get(api, {})
        if s.get("fields"):
            L.append(f"- {api}: {', '.join(s['fields'])}")
    L += ["", "## 오류", ""]
    for api in ("install", "inspect"):
        for x in S.get(api, {}).get("errors", []):
            L.append(f"- {api}: {x}")
    L += ["", "판정 기준: 정상 응답이면서 행이 있으면 '가능', 정상 응답 0건은 '미확인', 모든 요청이 오류면 '불가'. "
          "예시 번호만 성공하면 '개별 조회 가능'으로만 기록하고 전국 조회로 판정하지 않는다. "
          "한 구간의 성공은 그 구간의 조회 가능성만 입증한다(하반기 전체 확보를 뜻하지 않음).", ""]
    return "\n".join(L)


# ───────────────────────── collect (2단계) ─────────────────────────
def manifest_path(raw_dir, api, s, e):
    return os.path.join(raw_dir, api, f"{ymd(s)}_{ymd(e)}", "manifest.json")


def load_json(p, default):
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    return default


def save_json(p, obj):
    write_atomic(p, json.dumps(obj, ensure_ascii=False, indent=2).encode("utf-8"))


def collect_window(api, key, s, e, rows, raw_dir, refresh=False):
    mp = manifest_path(raw_dir, api, s, e)
    wdir = os.path.dirname(mp)
    m = load_json(mp, None)
    if m and m.get("complete") and not refresh:
        print(f"  {s}~{e} 완료됨 (행 {m['rows_total']}) → 건너뜀")
        return m
    if refresh or not m or m.get("numOfRows") != rows:
        if m and m.get("complete") and refresh:  # 지연 등록 확인용 재수집: 이전 완료본을 보존
            os.replace(mp, mp.replace("manifest.json", f"manifest_prev_{m.get('completed_at', 'x').replace(':', '')}.json"))
        m = {"api": api, "window": [s.isoformat(), e.isoformat()], "numOfRows": rows, "pages": {},
             "totalCount": None, "complete": False, "started_at": now_iso()}
    page = 1
    while True:
        pk = str(page)
        pg = m["pages"].get(pk)
        if pg and pg.get("ok") and os.path.exists(os.path.join(wdir, pg["file"])) and m["totalCount"] is not None:
            pass  # 이미 확인된 페이지
        else:
            url = build_url(api, key, page, rows, s, e)
            status, body, elapsed, terr, attempts = http_get(url, key)
            del url
            p = parse_response(body) if body else None
            ok = terr is None and p is not None and is_ok(p)
            fname = f"p{page:05d}.xml"
            if body:
                write_atomic(os.path.join(wdir, fname), body)
            pg = {"file": fname, "http": status, "code": p and p["code"], "msg": p and p["msg"],
                  "total": p and p["total"], "rows": len(p["items"]) if p else 0, "ok": ok,
                  "sha256": hashlib.sha256(body).hexdigest() if body else None, "fetched_at": now_iso(),
                  "error": terr or (p and p["parse_error"])}
            m["pages"][pk] = pg
            if ok:
                if m["totalCount"] is not None and p["total"] != m["totalCount"]:
                    m.setdefault("warnings", []).append(f"p{page} totalCount {m['totalCount']}→{p['total']}")
                m["totalCount"] = p["total"]
            save_json(mp, m)
            if not ok:
                print(f"  {s}~{e} p{page} 실패: HTTP {status} 코드 {pg['code']} {pg['msg'] or pg['error']}")
                m["complete"] = False
                save_json(mp, m)
                return m
        total = m["totalCount"] or 0
        npages = max(1, math.ceil(total / rows))
        if page < npages and pg["rows"] < rows:
            m.setdefault("warnings", []).append(f"p{page} 행 {pg['rows']} < numOfRows {rows} (페이지 크기 제한 의심)")
            save_json(mp, m)
            print(f"  {s}~{e} p{page} 행 수 부족 → 중단 (numOfRows를 낮춰 재실행)")
            return m
        if page >= npages:
            break
        page += 1
    got = sum(m["pages"][str(i)]["rows"] for i in range(1, npages + 1))
    m["pages"] = {k: v for k, v in m["pages"].items() if int(k) <= npages}
    m["rows_total"] = got
    m["complete"] = got == (m["totalCount"] or 0)
    if m["complete"]:
        m["completed_at"] = now_iso()
    else:
        m.setdefault("warnings", []).append(f"행 합계 {got} ≠ totalCount {m['totalCount']}")
    save_json(mp, m)
    print(f"  {s}~{e} 페이지 {npages} · 행 {got} / totalCount {m['totalCount']} → {'완료' if m['complete'] else '불일치'}")
    return m


def now_iso():
    return dt.datetime.now(KST).isoformat(timespec="seconds")


def cmd_collect(args):
    api = args.api
    key = get_key(api)
    days = args.days or APIS[api]["max_days"]
    if api == "inspect" and days > 7:
        sys.exit("안전검사이력 API는 한 요청 최대 7일입니다")
    today = dt.datetime.now(KST).date()
    end = d(args.end) if args.end else today - dt.timedelta(days=1)
    start = d(args.start) if args.start else None
    prev_last = None
    if start is None:  # 이어받기: 마지막 연속 완료일 다음 날에서 overlap일 앞당겨 다시 조회(지연 등록 확인)
        st = update_state(args.raw_dir, api)
        prev_last = st.get("last_complete_end")
        if not prev_last:
            sys.exit("--start가 없고 이전 수집 기록도 없습니다")
        prev_last = d(prev_last)
        start = prev_last + dt.timedelta(days=1) - dt.timedelta(days=args.overlap)
    print(f"■ {APIS[api]['name']} {start}~{end}, {days}일 창, numOfRows {args.rows}, 재조회 겹침 {args.overlap}일")
    results = []
    for s, e in windows(start, end, days):
        refresh = args.refresh or (prev_last is not None and s <= prev_last)
        results.append(collect_window(api, key, s, e, args.rows, args.raw_dir, refresh=bool(refresh)))
    update_state(args.raw_dir, api)
    bad = [r for r in results if not r.get("complete")]
    print(f"완료 창 {len(results) - len(bad)}/{len(results)}" + (f" · 미완료 {[r['window'] for r in bad]}" if bad else ""))
    return 1 if bad else 0


def scan_manifests(raw_dir, api):
    base = os.path.join(raw_dir, api)
    out = []
    if not os.path.isdir(base):
        return out
    for name in sorted(os.listdir(base)):
        m = load_json(os.path.join(base, name, "manifest.json"), None)
        if m:
            out.append(m)
    return out


def update_state(raw_dir, api):
    ms = scan_manifests(raw_dir, api)
    done = sorted((m for m in ms if m.get("complete")), key=lambda m: m["window"][0])
    # 처음 완료 창부터 끊김 없이 이어진 마지막 날
    contiguous_end = None
    for m in done:
        if contiguous_end is None or d(m["window"][0]) <= d(contiguous_end) + dt.timedelta(days=1):
            contiguous_end = max(contiguous_end or m["window"][1], m["window"][1])
        else:
            break
    st_path = os.path.join(raw_dir, "state.json")
    st = load_json(st_path, {})
    st[api] = {"first_window_start": done[0]["window"][0] if done else None,
               "last_complete_end": contiguous_end,
               "incomplete_windows": [m["window"] for m in ms if not m.get("complete")],
               "last_success_at": max((m.get("completed_at", "") for m in done), default=None),
               "updated_at": now_iso()}
    save_json(st_path, st)
    return st[api]


def cmd_status(args):
    for api in ("install", "inspect"):
        st = update_state(args.raw_dir, api)
        ms = scan_manifests(args.raw_dir, api)
        print(f"■ {api}: 창 {len(ms)}개, 완료 {sum(1 for m in ms if m.get('complete'))}, "
              f"연속 수집 {st['first_window_start']}~{st['last_complete_end']}, 마지막 성공 {st['last_success_at']}")
        for w in st["incomplete_windows"]:
            print(f"   미완료 {w[0]}~{w[1]}")
    return 0


# ───────────────────────── normalize ─────────────────────────
def cmd_normalize(args):
    api = args.api
    seen, rows, dup = {}, [], 0
    fields = set()
    ms = scan_manifests(args.raw_dir, api)
    for m in sorted(ms, key=lambda m: m["window"][0]):
        if not m.get("complete"):
            print(f"  미완료 창 제외: {m['window']}")
            continue
        wdir = os.path.dirname(manifest_path(args.raw_dir, api, d(m["window"][0]), d(m["window"][1])))
        for pk in sorted(m["pages"], key=int):
            with open(os.path.join(wdir, m["pages"][pk]["file"]), "rb") as f:
                p = parse_response(f.read())
            for it in p["items"]:
                h = row_hash(it)
                if h in seen:
                    dup += 1
                    continue
                seen[h] = True
                fields.update(it)
                rows.append(dict(it, _row_hash=h, _query_sdt=m["window"][0], _query_edt=m["window"][1]))
    os.makedirs(args.out_dir, exist_ok=True)
    out = os.path.join(args.out_dir, f"{api}_records.csv.gz")
    cols = sorted(fields) + ["_row_hash", "_query_sdt", "_query_edt"]
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
    w.writeheader()
    w.writerows(rows)
    write_atomic(out, gzip.compress(buf.getvalue().encode("utf-8-sig")))
    nk = NATURAL_KEYS[api]
    keys = {}
    for r in rows:
        k = tuple(r.get(c, "") for c in nk)
        keys[k] = keys.get(k, 0) + 1
    q = {"api": api, "records": len(rows), "duplicates_removed": dup,
         "natural_key": nk, "natural_key_conflicts": sum(v - 1 for v in keys.values() if v > 1),
         "windows_used": sum(1 for m in ms if m.get("complete")),
         "windows_incomplete": [m["window"] for m in ms if not m.get("complete")], "built_at": now_iso()}
    master = load_master_ids(args.master)
    if master is not None:
        q["link_to_snapshot"] = link_stats(rows, master)
    save_json(os.path.join(args.out_dir, f"{api}_quality.json"), q)
    print(json.dumps(q, ensure_ascii=False, indent=2))
    return 0


# ───────────────────────── export (연/월/주 폴더) ─────────────────────────
def week_label(s, e):
    """조회 창 → 'W1_0701-0707' (월 안의 주차 = 시작일 기준 (일-1)//7+1)"""
    return f"W{(s.day - 1) // 7 + 1}_{s:%m%d}-{e:%m%d}"


def cmd_export(args):
    """중복 제거 레코드(normalize 결과)를 조회 창별로 나눠 <out>/YYYY/MM/W#_MMDD-MMDD/ 에 저장하고 창별 요약을 남긴다.
    완료 창(행 합계 = totalCount)만 normalize에 들어가므로 여기 나오는 주는 모두 검증된 주다."""
    index = []
    for api in ("install", "inspect"):
        src = os.path.join(args.stage_dir, f"{api}_records.csv.gz")
        if not os.path.exists(src):
            print(f"  {api}: {src} 없음 → 건너뜀")
            continue
        with gzip.open(src, "rt", encoding="utf-8-sig", newline="") as f:
            rd = csv.DictReader(f)
            cols = rd.fieldnames
            groups = {}
            for r in rd:
                groups.setdefault((r["_query_sdt"], r["_query_edt"]), []).append(r)
        for (s, e), rows in sorted(groups.items()):
            sd, ed = d(s), d(e)
            if args.start and sd < d(args.start) or args.end and ed > d(args.end):
                continue
            rel = os.path.join(f"{sd:%Y}", f"{sd:%m}", week_label(sd, ed))
            out = os.path.join(args.out_dir, rel)
            buf = io.StringIO()
            w = csv.DictWriter(buf, fieldnames=cols)
            w.writeheader()
            w.writerows(rows)
            write_atomic(os.path.join(out, f"{api}_records.csv.gz"), gzip.compress(buf.getvalue().encode("utf-8-sig")))
            info = {"api": api, "folder": rel.replace(os.sep, "/"), "query_window": [s, e], "rows": len(rows),
                    "verified": "행 합계 = totalCount (완료 창만 수록)"}
            if api == "install":
                ni = sum(1 for r in rows if r.get("frstInstallationDe") == r.get("installationDe"))
                excl = sum(1 for r in rows if r.get("elvtrDiv") in ("에스컬레이터", "무빙워크"))
                info.update({"NI(최초설치일=설치일)": ni, "RM(불일치)": len(rows) - ni, "에스컬레이터·무빙워크": excl})
            else:
                kinds = {}
                for r in rows:
                    kinds[r.get("inspctKindNm", "")] = kinds.get(r.get("inspctKindNm", ""), 0) + 1
                ds = sorted(x for x in (norm_date(r.get("inspctDe")) for r in rows) if x)
                info.update({"검사종류": kinds, "검사실시일자 범위": [ds[0], ds[-1]] if ds else None,
                             "검사일이 조회 월보다 이전(이전 공개 CSV와 중복 가능)": sum(1 for x in ds if x < f"{sd:%Y}-{sd:%m}-01")})
            index.append(info)
            sp = os.path.join(out, "summary.json")
            cur = load_json(sp, {})
            cur[api] = info
            save_json(sp, cur)
            print(f"  {rel} {api}: {len(rows)}행")
    save_json(os.path.join(args.out_dir, "index.json"), {"built_at": now_iso(), "windows": index})
    return 0


# ───────────────────────── main ─────────────────────────
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--raw-dir", default=RAW_DIR)
    ap.add_argument("--master", default=os.path.join(ROOT, "data", "processed", "installations_clean.csv.gz"))
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("probe", help="1단계 검증")
    p.add_argument("--api", choices=list(APIS))
    p.add_argument("--today", help="실행일 대신 쓸 날짜 YYYY-MM-DD (재현용)")
    c = sub.add_parser("collect", help="기간 수집")
    c.add_argument("--api", choices=list(APIS), required=True)
    c.add_argument("--start", help="YYYY-MM-DD (생략 시 마지막 완료일 다음 날부터 이어받기)")
    c.add_argument("--end", help="YYYY-MM-DD (생략 시 어제, KST)")
    c.add_argument("--days", type=int, help="창 길이(일). 검사 API 최대 7")
    c.add_argument("--rows", type=int, default=100, help="numOfRows (기본 100, 1단계에서 확인한 값)")
    c.add_argument("--overlap", type=int, default=7, help="이어받을 때 지연 등록 확인용으로 다시 조회할 일수")
    c.add_argument("--refresh", action="store_true", help="완료된 창도 다시 수집")
    n = sub.add_parser("normalize", help="원본 XML → 중복 제거 CSV")
    n.add_argument("--api", choices=list(APIS), required=True)
    n.add_argument("--out-dir", default=STAGE_DIR)
    sub.add_parser("status", help="수집 상태")
    x = sub.add_parser("export", help="연/월/주 폴더로 내보내기")
    x.add_argument("--stage-dir", default=STAGE_DIR)
    x.add_argument("--out-dir", default=os.path.join(ROOT, "data", "api_export"))
    x.add_argument("--start")
    x.add_argument("--end")
    args = ap.parse_args(argv)
    try:
        return {"probe": cmd_probe, "collect": cmd_collect, "normalize": cmd_normalize, "status": cmd_status,
                "export": cmd_export}[args.cmd](args)
    except KeyMissing as e:
        print(f"오류: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
