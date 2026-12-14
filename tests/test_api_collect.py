#!/usr/bin/env python3
"""api_collect.py 오프라인 검사 (실제 API 호출 없음, 모의 서버 사용)

검사 항목
  1. probe: 설치 API 전국 조회 가능, 검사 API는 번호 생략 시 오류 10 → 빈 값·예시 번호 대조 → '불가 (개별 조회만 가능)'
  2. collect: 7일 창·페이지 끝까지, 합계 = totalCount, 일시 오류(05) 재시도
  3. 중간 실패 후 재실행 시 확인된 페이지는 다시 받지 않고 이어받기
  4. 같은 구간 재실행·겹침 재조회 후 normalize 대수가 늘지 않음
  5. 인증키(원문·URL 인코딩)가 저장 파일·화면 출력 어디에도 없음
실행: python tests/test_api_collect.py
"""
import contextlib
import datetime as dt
import gzip
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))

KEY = "TeSt+Key/abc=="  # '+', '/', '=' 포함: 인코딩 처리 검사
STATE = {"inspect_requires_no": True, "fail_once": set(), "hard_fail": set(), "calls": []}


def items_for(api, sdt, edt):
    s, e = dt.date.fromisoformat(f"{sdt[:4]}-{sdt[4:6]}-{sdt[6:]}"), dt.date.fromisoformat(f"{edt[:4]}-{edt[4:6]}-{edt[6:]}")
    out, cur = [], s
    while cur <= e:
        n = 37 + cur.day  # 날짜마다 다른 건수
        for i in range(n):
            no = f"{(cur.toordinal() * 1000 + i) % 9000000 + 1000000}"
            if api == "install":
                out.append({"elevatorNo": no, "installationDe": cur.strftime("%Y%m%d"),
                            "frstInstallationDe": cur.strftime("%Y%m%d") if i % 5 else "20010101",
                            "companyNm": "테스트", "elvtrDiv": "엘리베이터"})
            else:
                out.append({"elevatorNo": no, "lastChiefApprDt": cur.strftime("%Y%m%d"),
                            "inspctDe": (cur - dt.timedelta(days=2)).strftime("%Y%m%d"),
                            "inspctKindNm": "수시" if i % 7 == 0 else "정기", "dispWords": "합격"})
        cur += dt.timedelta(days=1)
    return out


def xml(code, msg, items=(), total=0, page=1, rows=10):
    its = "".join("<item>" + "".join(f"<{k}>{v}</{k}>" for k, v in it.items()) + "</item>" for it in items)
    return (f"<?xml version='1.0' encoding='UTF-8'?><response><header><resultCode>{code}</resultCode>"
            f"<resultMsg>{msg}</resultMsg></header><body><items>{its}</items><numOfRows>{rows}</numOfRows>"
            f"<pageNo>{page}</pageNo><totalCount>{total}</totalCount></body></response>").encode()


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, status, body):
        self.send_response(status)
        self.send_header("Content-Type", "application/xml")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        q = dict(urllib.parse.parse_qsl(u.query, keep_blank_values=True))
        api = "install" if "Installation" in u.path else "inspect"
        STATE["calls"].append((api, q.get("pageNo"), q.get("Installation_sdt") or q.get("appr_sdt")))
        if q.get("serviceKey") != KEY:
            # 게이트웨이가 키를 그대로 되돌려 주는 최악의 경우도 가린다
            return self.send(401, f"<OpenAPI_ServiceResponse><cmmMsgHeader><errMsg>SERVICE ERROR {q.get('serviceKey')}</errMsg>"
                                  f"<returnAuthMsg>SERVICE_KEY_IS_NOT_REGISTERED_ERROR</returnAuthMsg>"
                                  f"<returnReasonCode>30</returnReasonCode></cmmMsgHeader></OpenAPI_ServiceResponse>".encode())
        sk, ek = ("Installation_sdt", "Installation_edt") if api == "install" else ("appr_sdt", "appr_edt")
        page, rows = int(q["pageNo"]), int(q["numOfRows"])
        tag = (api, q[sk], page)
        if tag in STATE["hard_fail"]:
            return self.send(500, b"")
        if tag in STATE["fail_once"]:
            STATE["fail_once"].discard(tag)
            return self.send(200, xml("05", "SERVICETIMEOUT_ERROR"))
        if api == "inspect":
            no = q.get("elevator_no")
            if STATE["inspect_requires_no"] and not no:
                return self.send(400, xml("10", "INVALID_REQUEST_PARAMETER_ERROR"))
            if no:
                its = [{"elevatorNo": no, "lastChiefApprDt": q[sk], "inspctDe": q[sk], "inspctKindNm": "정기"}] \
                    if q[sk] == "20200901" else []
                return self.send(200, xml("00", "NORMAL SERVICE.", its, len(its), page, rows))
        its = items_for(api, q[sk], q[ek])
        chunk = its[(page - 1) * rows: page * rows]
        return self.send(200, xml("00", "NORMAL SERVICE.", chunk, len(its), page, rows))


def run(argv):
    import api_collect
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = api_collect.main(argv)
    return rc, buf.getvalue()


def main():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    os.environ["ELEVATOR_API_BASE"] = f"http://127.0.0.1:{srv.server_port}"
    os.environ["DATA_GO_KR_SERVICE_KEY"] = urllib.parse.quote(KEY, safe="")  # Encoding 키 형태로 넣어 본다
    import api_collect
    api_collect.time.sleep = lambda s: None  # 대기 생략

    def latest_probe():
        base = os.path.join(raw, "probe")
        return os.path.join(base, sorted(x for x in os.listdir(base) if not x.endswith(".zip"))[-1])
    tmp = tempfile.mkdtemp(prefix="apitest_")
    raw = os.path.join(tmp, "raw")
    stage = os.path.join(tmp, "stage")
    master = os.path.join(tmp, "master.csv.gz")
    with gzip.open(master, "wt", encoding="utf-8-sig") as f:
        f.write("승강기고유번호,설치일자\n")
        for it in items_for("install", "20260701", "20260703"):
            f.write(f"{it['elevatorNo']},x\n")
    common = ["--raw-dir", raw, "--master", master]
    outputs, fails = [], []

    def check(cond, msg):
        print(("PASS " if cond else "FAIL ") + msg)
        if not cond:
            fails.append(msg)

    # 1. probe
    rc, out = run(common + ["probe", "--today", "2026-12-14"])
    outputs.append(out)
    rep_dir = latest_probe()
    rep = json.load(open(os.path.join(rep_dir, "probe_report.json"), encoding="utf-8"))
    S = rep["summary"]
    check(S["install"]["전국 조회(번호 없이)"] == "가능", "설치 API 전국 조회 가능")
    check(S["install"]["pageNo 다음 페이지"] == "가능", "설치 API pageNo 2 = 다음 페이지")
    check(S["install"]["최근 7일"] == "가능" and S["install"]["2026-07 첫 주"] == "가능", "설치 API 두 구간 조회")
    check(S["inspect"]["전국 조회(번호 없이)"] == "불가 (개별 조회만 가능)", "검사 API 번호 생략 실패 → 개별 조회만 가능")
    check(rep["env"]["recent_window"] == ["2026-12-07", "2026-12-13"], "최근 7일 = 실행일 전날까지 7일")
    r0 = [r for r in rep["requests"] if r["api"] == "inspect" and r["elevator_no"] == "elevator_no 생략"][0]
    check(r0["http_status"] == 400 and r0["result_code"] == "10", "오류 응답의 HTTP 상태·코드 기록")
    zero = [r for r in rep["requests"] if r["api"] == "inspect" and r["label"] == "최근 7일 · 예시 번호"][0]
    check(zero["ok"] and zero["rows_returned"] == 0, "성공 0건과 오류를 구분")
    lk = [r for r in rep["requests"] if r["api"] == "install" and r["page"] == 1][0]["link"]
    check(lk and lk["exact"] == 100, "스냅샷 연결률 계산")

    # 2. collect (검사 API는 전국 조회가 되는 서버로 전환)
    STATE["inspect_requires_no"] = False
    STATE["fail_once"].add(("inspect", "20260708", 2))
    STATE["hard_fail"].add(("inspect", "20260715", 3))
    rc, out = run(common + ["collect", "--api", "inspect", "--start", "2026-07-01", "--end", "2026-07-21"])
    outputs.append(out)
    st = json.load(open(os.path.join(raw, "state.json"), encoding="utf-8"))["inspect"]
    check(rc == 1 and st["last_complete_end"] == "2026-07-14" and st["incomplete_windows"] == [["2026-07-15", "2026-07-21"]],
          "중간 실패 창은 미완료로 남고 연속 완료일은 그 전까지")
    m = json.load(open(os.path.join(raw, "inspect", "20260708_20260714", "manifest.json"), encoding="utf-8"))
    exp = len(items_for("inspect", "20260708", "20260714"))
    check(m["complete"] and m["rows_total"] == exp == m["totalCount"], f"7일 창 합계 = totalCount ({exp})")

    # 3. 이어받기: 실패 창의 1·2페이지는 다시 받지 않음
    STATE["hard_fail"].clear()
    STATE["calls"].clear()
    rc, out = run(common + ["collect", "--api", "inspect", "--start", "2026-07-01", "--end", "2026-07-21"])
    outputs.append(out)
    refetched = [c for c in STATE["calls"] if c[2] == "20260715"]
    check(rc == 0 and [c[1] for c in refetched] == [str(p) for p in range(3, len(refetched) + 3)],
          "재실행 시 확인된 페이지는 건너뛰고 실패 페이지부터")
    check(not [c for c in STATE["calls"] if c[2] == "20260701"], "완료 창은 재호출 없음")

    # 4. 중복: normalize → 같은 구간 강제 재수집·겹침 이어받기 → normalize 대수 동일
    rc, out = run(common + ["normalize", "--api", "inspect", "--out-dir", stage])
    outputs.append(out)
    q1 = json.load(open(os.path.join(stage, "inspect_quality.json"), encoding="utf-8"))
    total_exp = len(items_for("inspect", "20260701", "20260721"))
    check(q1["records"] == total_exp, f"normalize 대수 = 원천 합계 ({total_exp})")
    run(common + ["collect", "--api", "inspect", "--start", "2026-07-08", "--end", "2026-07-14", "--refresh"])
    rc, out = run(common + ["collect", "--api", "inspect", "--end", "2026-07-28"])  # 이어받기 + 7일 겹침
    outputs.append(out)
    run(common + ["collect", "--api", "inspect", "--start", "2026-07-10", "--end", "2026-07-16"])  # 엇갈린 창
    rc, out = run(common + ["normalize", "--api", "inspect", "--out-dir", stage])
    outputs.append(out)
    q2 = json.load(open(os.path.join(stage, "inspect_quality.json"), encoding="utf-8"))
    total_exp2 = len(items_for("inspect", "20260701", "20260728"))
    check(q2["records"] == total_exp2 and q2["duplicates_removed"] > 0 and q2["natural_key_conflicts"] == 0,
          f"재실행·겹침 후에도 대수 중복 증가 없음 ({q2['records']}, 제거 {q2['duplicates_removed']})")

    # 5. 키 노출
    secrets = {KEY, urllib.parse.quote(KEY, safe=""), urllib.parse.quote_plus(KEY)}
    leaked = []
    for dp, _, fs in os.walk(tmp):
        for fn in fs:
            b = open(os.path.join(dp, fn), "rb").read()
            if fn.endswith(".gz"):
                b = gzip.decompress(b)
            if any(s.encode() in b for s in secrets):
                leaked.append(fn)
    check(not leaked, f"저장 파일에 키 없음 {leaked[:3]}")
    check(not any(s in o for s in secrets for o in outputs), "화면 출력에 키 없음")
    os.environ["DATA_GO_KR_SERVICE_KEY"] = "WRONG"
    rc, out = run(common + ["probe", "--api", "install", "--today", "2026-12-14"])
    xd = os.path.join(latest_probe(), "xml")
    check("WRONG" not in open(os.path.join(xd, sorted(os.listdir(xd))[0]), encoding="utf-8").read() and "코드 30" in out,
          "잘못된 키 오류 응답(코드 30)도 키를 가려 저장")
    srv.shutdown()
    shutil.rmtree(tmp)
    print("\n" + ("ALL PASS" if not fails else f"{len(fails)} FAIL"))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
