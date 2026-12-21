#!/usr/bin/env python3
"""관리자 PC 전용 로컬 대시보드 서버 + [업데이트] 버튼 (V0.7)

  py scripts\\serve.py            → 인증키를 한 번 묻고(화면에 안 보임) 브라우저로 대시보드를 연다
  py scripts\\serve.py --no-key   → 키 없이 열기 (보기만, 업데이트 버튼은 키 없음 안내)

동작
  · 127.0.0.1에서만 열린다(같은 PC 밖에서 접속 불가). Host 머리글이 맞지 않으면 거절.
  · 대시보드 페이지는 dist/market_dashboard.html을 매번 새로 읽어 보낸다(업데이트 후 새로 고침이면 새 자료).
  · 페이지에 실행마다 바뀌는 토큰을 심고, 업데이트 요청은 그 토큰이 있어야 받는다(다른 사이트가 몰래 누르는 것 방지).
  · [업데이트] = weekly_update.update(): 직전 완료 주(일요일)까지 수집 → 검증 → 증분 재계산 → HTML → Drive.
    실패하면 공개 자료는 그대로 두고 화면에 이유를 보여 준다.
  · 인증키는 이 프로그램의 메모리에만 있고 파일·화면·로그에 남지 않는다. 창을 닫으면 사라진다.
  · 예약 실행은 하지 않는다. 버튼을 누를 때만 수집한다.
  · [배포용 ZIP 만들기] = make_deploy_zip.make(): 업데이트·ZIP 버튼을 뺀 HTML을 deploy\승강기대시보드_YYYYMMDD.zip으로 저장
    (Windows는 탐색기로 위치를 연다). 업로드는 하지 않는다 — 사내 배포 프로그램에 직접 올린다.
"""
import argparse
import getpass
import json
import os
import secrets
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import weekly_update as W  # noqa: E402
import make_deploy_zip as Z  # noqa: E402

DIST = os.path.join(W.ROOT, "dist", "market_dashboard.html")


class Job:
    def __init__(self):
        self.lock = threading.Lock()
        self.running = False
        self.lines = []
        self.result = None

    def start(self, env, collect=True, drive=True):
        with self.lock:
            if self.running:
                return False
            self.running, self.lines, self.result = True, [], None
        threading.Thread(target=self._run, args=(env, collect, drive), daemon=True).start()
        return True

    def _run(self, env, collect, drive):
        try:
            rec = W.update(ask_key=False, env=env, log=self._log, collect=collect, skip_drive=not drive)
            self.result = {k: rec.get(k) for k in ("ok", "error", "end", "summary", "drive_error")}
        except Exception as e:  # noqa  update가 잡지 못한 오류
            self.result = {"ok": False, "error": f"{type(e).__name__}: {e}"}
        finally:
            self.running = False

    def _log(self, msg):
        print(msg, flush=True)
        self.lines.append(str(msg))


def make_handler(state):
    class H(BaseHTTPRequestHandler):
        server_version = "elevator-mi"

        def log_message(self, *a):
            pass

        def _host_ok(self):
            return self.headers.get("Host", "") in state["hosts"]

        def _send(self, code, body, ctype="application/json; charset=utf-8"):
            if isinstance(body, (dict, list)):
                body = json.dumps(body, ensure_ascii=False).encode("utf-8")
            elif isinstance(body, str):
                body = body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if not self._host_ok():
                return self._send(403, {"error": "host"})
            path = self.path.split("?", 1)[0]
            if path in ("/", "/index.html", "/market_dashboard.html"):
                if not os.path.exists(DIST):
                    return self._send(404, "dist/market_dashboard.html이 없습니다. py scripts\\build_html.py 먼저 실행하세요.",
                                      "text/plain; charset=utf-8")
                with open(DIST, encoding="utf-8") as f:
                    html = f.read()
                tag = f'<script>window.__EMI_LOCAL__={json.dumps({"token": state["token"]})};</script>'
                html = html.replace("</head>", tag + "</head>", 1)
                return self._send(200, html, "text/html; charset=utf-8")
            if path == "/api/status":
                s = W.status()
                s.update(running=state["job"].running, has_key=state["has_key"], drive_ready=W.drive_ready(),
                         last_zip=Z.last_zip())
                return self._send(200, s)
            if path == "/api/progress":
                q = dict(x.split("=", 1) for x in self.path.split("?", 1)[1].split("&") if "=" in x) if "?" in self.path else {}
                since = int(q.get("since", "0") or 0)
                j = state["job"]
                return self._send(200, {"running": j.running, "next": len(j.lines), "lines": j.lines[since:], "result": j.result})
            return self._send(404, {"error": "not found"})

        def do_POST(self):
            if not self._host_ok():
                return self._send(403, {"error": "host"})
            if self.headers.get("X-EMI-Token") != state["token"]:
                return self._send(403, {"error": "token"})
            path = self.path.split("?", 1)[0]
            if path == "/api/deploy_zip":
                if state["job"].running:
                    return self._send(409, {"error": "업데이트 중에는 ZIP을 만들 수 없습니다. 끝난 뒤 다시 누르세요."})
                try:
                    rec = Z.make(env=state["env"])
                except Z.DeployError as e:
                    return self._send(400, {"error": str(e)})
                if state.get("open_folder", True):
                    Z.open_folder(rec["path"])
                return self._send(200, {"name": rec["name"], "path": rec["path"], "bytes": rec["bytes"]})
            if path != "/api/update":
                return self._send(404, {"error": "not found"})
            if not state["has_key"]:
                return self._send(400, {"error": "인증키 없이 연 서버입니다. 창을 닫고 키를 넣어 다시 여세요."})
            try:
                n = int(self.headers.get("Content-Length") or 0)
                opts = json.loads(self.rfile.read(n) or b"{}") if n else {}
            except ValueError:
                opts = {}
            if not state["job"].start(state["env"], drive=opts.get("drive", True) is not False):
                return self._send(409, {"error": "이미 업데이트 중입니다."})
            return self._send(202, {"started": True})
    return H


def main(argv=None):
    ap = argparse.ArgumentParser(description="관리자 PC 로컬 대시보드 + 업데이트 버튼")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--no-key", action="store_true", help="인증키 없이 열기 (업데이트 불가)")
    a = ap.parse_args(argv)
    env = dict(os.environ)
    has_key = any(env.get(k) for k in W.KEY_ENVS)
    if not has_key and not a.no_key:
        k = getpass.getpass("공공데이터포털 인증키 (입력은 화면에 보이지 않음, 비우면 보기 전용): ").strip()
        if k:
            env["DATA_GO_KR_SERVICE_KEY"] = k
            has_key = True
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), None)
    port = srv.server_address[1]
    state = {"token": secrets.token_urlsafe(24), "job": Job(), "env": env, "has_key": has_key,
             "hosts": {f"127.0.0.1:{port}", f"localhost:{port}"}}
    srv.RequestHandlerClass = make_handler(state)
    url = f"http://127.0.0.1:{port}/"
    s = W.status()
    print(f"대시보드: {url}  (이 창을 닫으면 종료)")
    print(f"API 반영 {s['api_through'] or '없음'} · 목표 {s['target_end']} · {'최신' if s['up_to_date'] else '업데이트 필요'}"
          f" · 인증키 {'있음' if has_key else '없음(보기 전용)'}")
    if not a.no_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
