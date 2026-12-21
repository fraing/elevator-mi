#!/usr/bin/env python3
"""make_deploy_zip.py · serve.py [배포용 ZIP 만들기] 오프라인 검사

  1. 배포본 HTML에 업데이트·ZIP 버튼, 로컬 서버 주소, 토큰 이름, 관리자 구간 표시가 없다
  2. 배포본 JS가 문법상 그대로 실행 가능(node --check), initUpdater는 빈 함수로 남는다
  3. ZIP 안에는 HTML 하나, 이름 날짜 = 만든 날, 같은 날 다시 만들면 _2 (덮어쓰기 없음)
  4. 인증키 값이 HTML에 있으면 ZIP을 만들지 않는다
  5. 관리자 구간 표시가 없는(옛 src로 만든) HTML은 거절
  6. serve.py: 토큰 없는 ZIP 요청 거절, 토큰 있으면 ZIP 저장 → status.last_zip, 원본 dist는 그대로
실행: python tests/test_deploy_zip.py
"""
import datetime as dt
import http.client
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(REPO, "scripts"))
import make_deploy_zip as Z  # noqa: E402

fails = []


def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        fails.append(msg)


def read(*p):
    with open(os.path.join(REPO, *p), encoding="utf-8") as f:
        return f.read()


def fake_dist():
    """build_html.py와 같은 방식으로 묶되 자료·ECharts는 비운 HTML."""
    html = read("src", "index.html")
    for marker, content in [("/*__CSS__*/", read("src", "style.css")), ("/*__ECHARTS__*/", ""),
                            ("/*__DATA__*/", '{"metadata":{"api_through":"2027-01-03"}}'),
                            ("/*__INSIGHTS__*/", read("src", "insights.js")), ("/*__APP__*/", read("src", "app.js"))]:
        html = html.replace(marker, content, 1)
    return html


def req(port, method, path, headers=None, body=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    h = {"Host": f"127.0.0.1:{port}"}
    h.update(headers or {})
    c.request(method, path, body=body, headers=h)
    r = c.getresponse()
    return r.status, r.read()


def main():
    tmp = tempfile.mkdtemp(prefix="deployzip_")
    try:
        html = fake_dist()
        check("updBtn" in html and "zipBtn" in html and "/api/deploy_zip" in html, "0. 관리자 HTML에는 두 버튼 코드가 있음")
        clean = Z.strip_admin(html)
        left = [f for f in Z.FORBIDDEN if f in clean]
        check(not left, f"1. 배포본에 관리자 흔적 없음 {left}")
        check("배포용 ZIP 만들기" not in clean and ">업데이트<" not in clean, "1. 버튼 문구 없음")
        check("initUpdater();" in clean and "function initUpdater() {" in clean, "2. initUpdater 빈 함수 유지")
        js = clean.split("<script>")[-1].split("</script>")[0]
        jsf = os.path.join(tmp, "app.js")
        with open(jsf, "w", encoding="utf-8") as f:
            f.write(js)
        if shutil.which("node"):
            r = subprocess.run(["node", "--check", jsf], capture_output=True, text=True)
            check(r.returncode == 0, "2. 배포본 JS 문법 정상 " + r.stderr[:200])
        else:
            print("SKIP node 없음")

        src = os.path.join(tmp, "dist.html")
        with open(src, "w", encoding="utf-8") as f:
            f.write(html)
        out = os.path.join(tmp, "deploy")
        day = dt.date(2027, 1, 4)
        r1 = Z.make(src, out, env={}, log=lambda *_: None, today=day)
        r2 = Z.make(src, out, env={}, log=lambda *_: None, today=day)
        check(r1["name"] == "승강기대시보드_20270104.zip" and r2["name"] == "승강기대시보드_20270104_2.zip",
              f"3. 이름 날짜·재생성 _2 ({r1['name']}, {r2['name']})")
        with zipfile.ZipFile(r1["path"]) as z:
            check(z.namelist() == [Z.INNER_NAME] and z.read(Z.INNER_NAME).decode("utf-8") == clean, "3. ZIP 안 HTML 하나 = 배포본")
        check(r1["api_through"] == "2027-01-03" and Z.last_zip(out)["name"] == r2["name"], "3. 기록(last_zip.json)")
        check(not [f for f in os.listdir(out) if f.endswith(".part")], "3. 임시 파일 없음")

        key = "TeSt+Key/abc==1234"
        bad = html.replace("</body>", f"<!-- {key} --></body>")
        with open(src, "w", encoding="utf-8") as f:
            f.write(bad)
        n0 = len(os.listdir(out))
        try:
            Z.make(src, out, env={"DATA_GO_KR_SERVICE_KEY": key}, log=lambda *_: None, today=day)
            check(False, "4. 인증키 포함 시 거절")
        except Z.DeployError:
            check(len(os.listdir(out)) == n0, "4. 인증키 포함 시 거절, ZIP 안 만듦")
        try:
            Z.strip_admin(html.replace("/*__ADMIN_ONLY_BEGIN__*/", ""))
            check(False, "5. 표시 없는 HTML 거절")
        except Z.DeployError:
            check(True, "5. 표시 없는 HTML 거절")

        # 6. serve.py
        root = os.path.join(tmp, "elevator-mi")
        shutil.copytree(os.path.join(REPO, "scripts"), os.path.join(root, "scripts"), ignore=shutil.ignore_patterns("__pycache__"))
        os.makedirs(os.path.join(root, "dist"))
        dist = os.path.join(root, "dist", "market_dashboard.html")
        with open(dist, "w", encoding="utf-8") as f:
            f.write(html)
        env = {k: v for k, v in os.environ.items() if k not in Z.KEY_ENVS}
        env.update(PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1", ELEVATOR_DRIVE_HOME=os.path.join(tmp, "nodrive"))
        p = subprocess.Popen([sys.executable, os.path.join(root, "scripts", "serve.py"), "--port", "0", "--no-browser", "--no-key"],
                             env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8")
        try:
            first = p.stdout.readline()
            port = int(re.search(r":(\d+)/", first).group(1))
            threading.Thread(target=lambda: [None for _ in p.stdout], daemon=True).start()
            page = req(port, "GET", "/")[1].decode("utf-8")
            token = json.loads(re.search(r"window.__EMI_LOCAL__=(\{.*?\});", page).group(1))["token"]
            check(req(port, "POST", "/api/deploy_zip", body=b"{}")[0] == 403, "6. 토큰 없는 ZIP 요청 거절")
            st, body = req(port, "POST", "/api/deploy_zip", {"X-EMI-Token": token, "Content-Type": "application/json"}, b"{}")
            j = json.loads(body)
            ok = st == 200 and os.path.exists(os.path.join(root, "deploy", j.get("name", "?")))
            check(ok, f"6. 토큰 있으면 deploy/에 ZIP 저장 ({st} {j})")
            s = json.loads(req(port, "GET", "/api/status")[1])
            check((s.get("last_zip") or {}).get("name") == j.get("name"), "6. status.last_zip")
            with open(dist, encoding="utf-8") as f:
                check(f.read() == html, "6. 원본 dist(관리자용)는 그대로")
        finally:
            p.terminate()
            p.wait(timeout=10)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("ALL PASS" if not fails else f"{len(fails)} FAIL")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
