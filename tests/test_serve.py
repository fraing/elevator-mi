#!/usr/bin/env python3
"""serve.py 오프라인 검사 (모의 API 서버 + 임시 작업 폴더)

  1. 페이지에 실행 토큰이 심겨 나가고, 다른 Host 머리글은 거절 (DNS 재바인딩 방지)
  2. 토큰 없는 업데이트 요청 거절, 토큰 있으면 시작 → 진행 줄 → 완료 → status 최신
  3. 업데이트 뒤 같은 주소로 다시 받으면 새 자료(api_through)가 들어 있음
  4. 인증키가 페이지·응답·파일에 없음
실행: python tests/test_serve.py
"""
import http.client
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
from http.server import ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import test_api_collect as T  # noqa: E402

fails = []


def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        fails.append(msg)


def req(port, method, path, headers=None, host=None, body=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    h = {"Host": host or f"127.0.0.1:{port}"}
    h.update(headers or {})
    c.request(method, path, body=body, headers=h)
    r = c.getresponse()
    return r.status, r.read()


def main():
    if not os.path.exists(os.path.join(REPO, "data", "ref", "ref.json")):
        print("SKIP data/ref 없음")
        return 0
    T.STATE["inspect_requires_no"] = False
    api = ThreadingHTTPServer(("127.0.0.1", 0), T.H)
    threading.Thread(target=api.serve_forever, daemon=True).start()
    tmp = tempfile.mkdtemp(prefix="serve_")
    root = os.path.join(tmp, "elevator-mi")
    for sub in ("scripts", "config", "src", "vendor"):
        shutil.copytree(os.path.join(REPO, sub), os.path.join(root, sub), ignore=shutil.ignore_patterns("__pycache__"))
    for sub in ("ref", "public"):
        shutil.copytree(os.path.join(REPO, "data", sub), os.path.join(root, "data", sub))
    # 7/1~8/2까지 이미 수집된 상태를 만든다 (다음 실행 = 8/3~8/9 한 주)
    env = dict(os.environ, ELEVATOR_API_BASE=f"http://127.0.0.1:{api.server_port}",
               DATA_GO_KR_SERVICE_KEY=urllib.parse.quote(T.KEY, safe=""),
               ELEVATOR_DRIVE_HOME=os.path.join(tmp, "nodrive"), PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1",
               ELEVATOR_TODAY="2026-08-12")  # 목표 = 직전 일요일 2026-08-09
    subprocess.run([sys.executable, os.path.join(root, "scripts", "weekly_update.py"), "--end", "2026-08-02",
                    "--allow-backfill", "--no-drive"], env=env, capture_output=True, check=True, timeout=900)
    subprocess.run([sys.executable, os.path.join(root, "scripts", "build_html.py")], env=env, capture_output=True, check=True)
    p = subprocess.Popen([sys.executable, os.path.join(root, "scripts", "serve.py"), "--port", "0", "--no-browser"],
                         env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8")
    first = p.stdout.readline()
    port = int(re.search(r":(\d+)/", first).group(1))
    out_lines = [first]
    threading.Thread(target=lambda: out_lines.extend(p.stdout), daemon=True).start()
    try:
        st, body = req(port, "GET", "/")
        html = body.decode("utf-8")
        m = re.search(r'window.__EMI_LOCAL__=(\{.*?\});', html)
        check(st == 200 and m, "1. 페이지 응답 + 토큰 심김")
        token = json.loads(m.group(1))["token"] if m else ""
        check(req(port, "GET", "/", host="evil.example:80")[0] == 403, "1. 다른 Host 머리글 거절")
        s = json.loads(req(port, "GET", "/api/status")[1])
        check(s["has_key"] and s["api_through"] == "2026-08-02", f"1. status 키 있음·반영 {s['api_through']}")
        check(req(port, "POST", "/api/update")[0] == 403, "2. 토큰 없는 업데이트 거절")
        check(req(port, "POST", "/api/update", {"X-EMI-Token": "wrong"})[0] == 403, "2. 틀린 토큰 거절")
        st, _ = req(port, "POST", "/api/update", {"X-EMI-Token": token, "Content-Type": "application/json",
                                                     "Content-Length": "15"}, body=b'{"drive":false}')
        check(st == 202, "2. 토큰 있으면 시작(202)")
        lines, res, since = [], None, 0
        for _ in range(600):
            pr = json.loads(req(port, "GET", f"/api/progress?since={since}")[1])
            lines += pr["lines"]
            since = pr["next"]
            if not pr["running"] and pr["result"]:
                res = pr["result"]
                break
            time.sleep(0.3)
        check(res is not None and lines, f"2. 진행 줄 {len(lines)}개 수신 후 결과")
        check(any("Drive 업로드 끔" in x for x in lines), "2. 화면에서 Drive 업로드를 끄면 건너뜀")
        check(res and res["ok"], f"2. 결과: {'완료' if res and res['ok'] else (res or {}).get('error')}")
        s2 = json.loads(req(port, "GET", "/api/status")[1])
        check(s2["up_to_date"] and s2["api_through"] == "2026-08-09", f"2. 완료 후 status 최신 ({s2['api_through']})")
        check(req(port, "POST", "/api/update", {"X-EMI-Token": token})[0] in (202, 409), "2. 다시 누르기 가능(실행 중이면 409)")
        time.sleep(1.5)
        pr = json.loads(req(port, "GET", "/api/progress?since=0")[1])
        check(any("이미 최신" in x for x in pr["lines"]), "2. 이미 최신이면 수집하지 않음")
        for _ in range(600):
            pr = json.loads(req(port, "GET", "/api/progress?since=0")[1])
            if not pr["running"]:
                break
            time.sleep(0.3)
        page = req(port, "GET", "/")[1]
        check(b'"api_through":"2026-08-09"' in page, "3. 다시 받은 페이지에 반영일 포함")
        enc = urllib.parse.quote(T.KEY, safe="")
        leaked = [f for dp, _, fs in os.walk(root) for f in fs
                  if T.KEY.encode() in open(os.path.join(dp, f), "rb").read() or enc.encode() in open(os.path.join(dp, f), "rb").read()]
        check(not leaked and T.KEY not in html and not any(T.KEY in x or enc in x for x in out_lines + lines),
              f"4. 인증키가 페이지·출력·파일에 없음 {leaked[:3]}")
    finally:
        p.terminate()
        p.wait(timeout=10)
        api.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)
    print("ALL PASS" if not fails else f"{len(fails)} FAIL")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
