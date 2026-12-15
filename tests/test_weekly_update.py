#!/usr/bin/env python3
"""weekly_update.py 오프라인 검사 (모의 API 서버 + 임시 작업 폴더, 실제 API 호출 없음)

검사 항목
  A. 이전 수집이 없을 때 21일보다 긴 구간은 --allow-backfill 없이 멈추고 공개 자료를 바꾸지 않음
  B. --allow-backfill: 수집 → 정리 → 증분 재계산 → 검증 → 교체 → HTML 생성, api_through·월 갱신, 직전본 보관
  C. 다음 주 실행은 새 창만 받아 이어 붙임 (21일 이내라 소급 확인 없이 진행)
  D. 반영일이 뒤로 가는 실행(--no-collect --end 과거)은 검증에서 멈추고 공개 자료 유지
  E. 수집 중 한 창이 계속 실패하면 멈추고 공개 자료 유지, 실행 기록에 오류 남김
  F. 인증키(원문·인코딩)가 작업 폴더의 어떤 파일·화면 출력에도 없음
  G. --check 상태 보고
실행: python tests/test_weekly_update.py   (data/ref, data/public 필요: build_live_data.py --export-ref)
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.parse
from http.server import ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import test_api_collect as T  # noqa: E402  (모의 서버 재사용)

fails = []


def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        fails.append(msg)


def digest(d):
    return {f: hashlib.sha256(open(os.path.join(d, f), "rb").read()).hexdigest()
            for f in sorted(os.listdir(d)) if f.endswith(".json")}


def main():
    if not os.path.exists(os.path.join(REPO, "data", "ref", "ref.json")):
        print("SKIP data/ref 없음 (build_live_data.py --export-ref data/ref 먼저)")
        return 0
    T.STATE["inspect_requires_no"] = False
    srv = ThreadingHTTPServer(("127.0.0.1", 0), T.H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    tmp = tempfile.mkdtemp(prefix="weekly_")
    root = os.path.join(tmp, "elevator-mi")
    for sub in ("scripts", "config", "src", "vendor"):
        shutil.copytree(os.path.join(REPO, sub), os.path.join(root, sub), ignore=shutil.ignore_patterns("__pycache__"))
    for sub in ("ref", "public"):
        shutil.copytree(os.path.join(REPO, "data", sub), os.path.join(root, "data", sub))
    pub = os.path.join(root, "data", "public")
    orig = digest(pub)
    env = dict(os.environ, ELEVATOR_API_BASE=f"http://127.0.0.1:{srv.server_port}",
               DATA_GO_KR_SERVICE_KEY=urllib.parse.quote(T.KEY, safe=""),
               ELEVATOR_DRIVE_HOME=os.path.join(tmp, "nodrive"), PYTHONIOENCODING="utf-8")
    for k in ("DATA_GO_KR_INSTALL_KEY", "DATA_GO_KR_INSPECT_KEY"):
        env.pop(k, None)
    outputs = []

    def run(*args):
        p = subprocess.run([sys.executable, os.path.join(root, "scripts", "weekly_update.py"), *args],
                           env=env, capture_output=True, text=True, encoding="utf-8", timeout=900)
        outputs.append(p.stdout + p.stderr)
        return p.returncode, p.stdout + p.stderr

    def meta():
        return json.load(open(os.path.join(pub, "metadata.json"), encoding="utf-8"))

    def last_run():
        d = os.path.join(root, "data", "api_runs")
        return json.load(open(os.path.join(d, sorted(os.listdir(d))[-1]), encoding="utf-8"))

    # A
    rc, out = run("--end", "2026-08-09", "--no-drive")
    check(rc != 0 and "allow-backfill" in out, "A. 첫 수집 40일 구간은 --allow-backfill 없이 중단")
    check(digest(pub) == orig, "A. 공개 자료 그대로")
    check(last_run()["ok"] is False, "A. 실행 기록 ok=false")

    # B
    rc, out = run("--end", "2026-08-09", "--allow-backfill", "--no-drive")
    m = meta()
    check(rc == 0 and last_run()["ok"], "B. 소급 허용 실행 성공")
    check(m.get("api_through") == "2026-08-09", f"B. api_through = 2026-08-09 ({m.get('api_through')})")
    check(m["months"][-1] == "2026-08", "B. 월 축 2026-08까지")
    check("설치일 2026-08-09까지" in json.dumps(m, ensure_ascii=False), "B. 부분 월 문구 표시")
    check(digest(os.path.join(root, "data", "public_prev")) == orig, "B. 직전본 data/public_prev 보관")
    check(os.path.exists(os.path.join(root, "dist", "market_dashboard.html")), "B. 대시보드 HTML 생성")
    after_b = digest(pub)

    # C
    n0 = len(T.STATE["calls"])
    rc, out = run("--end", "2026-08-16", "--no-drive")
    calls = T.STATE["calls"][n0:]
    starts = sorted({c[2] for c in calls})
    check(rc == 0 and meta().get("api_through") == "2026-08-16", "C. 다음 주 증분 실행 성공 (api_through 2026-08-16)")
    check(all(s >= "20260803" for s in starts), f"C. 이미 받은 창은 다시 받지 않음 (조회 시작일 {starts})")
    after_c = digest(pub)

    # D
    rc, out = run("--end", "2026-08-09", "--no-collect", "--no-drive")
    check(rc != 0 and "앞입니다" in out, "D. 반영일 역행은 검증에서 중단")
    check(digest(pub) == after_c, "D. 공개 자료 유지")

    # E
    T.STATE["hard_fail"].add(("inspect", "20260817", 1))
    rc, out = run("--end", "2026-08-23", "--no-drive")
    check(rc != 0 and digest(pub) == after_c, "E. 한 창 계속 실패 → 중단, 공개 자료 유지")
    check("error" in last_run(), "E. 실행 기록에 오류")
    T.STATE["hard_fail"].clear()

    # H. Drive가 막혀도(응답 없음·거절) 수집·반영은 끝까지, 경고만
    os.makedirs(env["ELEVATOR_DRIVE_HOME"], exist_ok=True)
    with open(os.path.join(env["ELEVATOR_DRIVE_HOME"], "drive_token.json"), "w") as f:
        json.dump({"refresh_token": "x", "access_token": "x", "expires_at": 0}, f)
    with open(os.path.join(env["ELEVATOR_DRIVE_HOME"], "client_secret.json"), "w") as f:
        json.dump({"installed": {"client_id": "x", "client_secret": "y"}}, f)
    env["ELEVATOR_GOOGLE_TOKEN_URL"] = "http://127.0.0.1:9/token"
    env["ELEVATOR_GOOGLE_API_BASE"] = "http://127.0.0.1:9"
    rc, out = run("--end", "2026-08-23")
    check(rc == 0 and "경고: Drive 업로드 실패" in out and meta().get("api_through") == "2026-08-23",
          "H. Drive 차단 시 경고만, 반영 완료 (api_through 2026-08-23)")
    check(last_run().get("drive_error"), "H. 실행 기록에 Drive 오류 남김")

    # G
    rc, out = run("--check")
    st = json.loads(out[out.index("{"):])
    check(st["api_through"] == "2026-08-23" and st["ref_ready"], "G. --check 상태 보고")

    # F
    raw, enc = T.KEY.encode(), urllib.parse.quote(T.KEY, safe="").encode()
    leaked = []
    for dp, _, fs in os.walk(root):
        for f in fs:
            b = open(os.path.join(dp, f), "rb").read()
            if raw in b or enc in b:
                leaked.append(os.path.relpath(os.path.join(dp, f), root))
    check(not leaked, f"F. 인증키가 파일에 없음 {leaked[:3]}")
    check(not any(T.KEY in o or enc.decode() in o for o in outputs), "F. 인증키가 화면 출력에 없음")
    _ = after_b
    srv.shutdown()
    shutil.rmtree(tmp, ignore_errors=True)
    print("ALL PASS" if not fails else f"{len(fails)} FAIL")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
