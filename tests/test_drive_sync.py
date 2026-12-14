#!/usr/bin/env python3
"""drive_sync.py 가짜 Google 서버 테스트: 인증(루프백·PKCE·state), 폴더 구조 생성, 같은 파일 건너뜀, 변경 파일 갱신,
access token 만료 시 refresh, 401 후 재시도, 토큰이 화면·상태 파일에 새지 않음."""
import faulthandler; faulthandler.dump_traceback_later(20, exit=True)
import base64, contextlib, hashlib, http.server, io, json, os, re, sys, tempfile, threading, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
TMP = tempfile.mkdtemp()
fails = []


def check(name, ok, detail=""):
    print(("OK  " if ok else "FAIL"), name, "" if ok else detail)
    if not ok:
        fails.append(name)


class G:
    files = {}  # id -> {name, parents, mime, data}
    n = 0
    access = "ACCESS-0"
    refresh = "REFRESH-SECRET-XYZ"
    verifier_ok = None
    force_401 = 0
    calls = []


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, obj, code=200):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b)

    def _auth(self):
        if G.force_401:
            G.force_401 -= 1
            self._json({"error": "unauth"}, 401)
            return False
        if self.headers.get("Authorization") != "Bearer " + G.access:
            self._json({"error": "bad token"}, 401)
            return False
        return True

    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        G.calls.append(("POST", u.path))
        if u.path == "/token":
            f = {k: v[0] for k, v in urllib.parse.parse_qs(body.decode()).items()}
            if f["grant_type"] == "authorization_code":
                ch = base64.urlsafe_b64encode(hashlib.sha256(f["code_verifier"].encode()).digest()).rstrip(b"=").decode()
                G.verifier_ok = ch == G.challenge and f["code"] == "CODE123"
                return self._json({"access_token": G.access, "refresh_token": G.refresh, "expires_in": 3600})
            if f["grant_type"] == "refresh_token" and f["refresh_token"] == G.refresh:
                G.n += 1
                G.access = f"ACCESS-{G.n}"
                return self._json({"access_token": G.access, "expires_in": 3600})
            return self._json({"error": "invalid_grant"}, 400)
        if not self._auth():
            return
        if u.path == "/drive/v3/files":
            m = json.loads(body)
            G.n += 1
            fid = f"F{G.n}"
            G.files[fid] = {"name": m["name"], "parents": m["parents"], "mime": m["mimeType"], "data": b""}
            return self._json({"id": fid})
        if u.path == "/upload/drive/v3/files":
            meta, data = self._multipart(body)
            G.n += 1
            fid = f"F{G.n}"
            G.files[fid] = {"name": meta["name"], "parents": meta["parents"], "mime": "application/octet-stream", "data": data}
            return self._json({"id": fid, "md5Checksum": hashlib.md5(data).hexdigest()})
        self._json({}, 404)

    def do_PATCH(self):
        u = urllib.parse.urlparse(self.path)
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        G.calls.append(("PATCH", u.path))
        if not self._auth():
            return
        fid = u.path.rsplit("/", 1)[1]
        meta, data = self._multipart(body)
        G.files[fid]["data"] = data
        self._json({"id": fid, "md5Checksum": hashlib.md5(data).hexdigest()})

    def _multipart(self, body):
        b = re.search(r"boundary=(\S+)", self.headers["Content-Type"]).group(1).encode()
        parts = body.split(b"--" + b)
        meta = json.loads(parts[1].split(b"\r\n\r\n", 1)[1].rstrip(b"\r\n"))
        data = parts[2].split(b"\r\n\r\n", 1)[1][:-2]
        return meta, data

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        G.calls.append(("GET", u.path))
        if not self._auth():
            return
        q = urllib.parse.parse_qs(u.query)["q"][0]
        name = re.search(r"name = '((?:[^'\\]|\\.)*)'", q).group(1).replace("\\'", "'").replace("\\\\", "\\")
        parent = re.search(r"'([^']+)' in parents", q).group(1)
        out = []
        for fid, f in G.files.items():
            if f["name"] != name or parent not in f["parents"]:
                continue
            isf = f["mime"] == "application/vnd.google-apps.folder"
            if "mimeType = " in q and not isf or "mimeType != " in q and isf:
                continue
            out.append({"id": fid, "name": f["name"], "md5Checksum": None if isf else hashlib.md5(f["data"]).hexdigest()})
        self._json({"files": out})


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_address[1]}"
os.environ.update({"ELEVATOR_GOOGLE_AUTH_URL": base + "/auth", "ELEVATOR_GOOGLE_TOKEN_URL": base + "/token",
                   "ELEVATOR_GOOGLE_API_BASE": base, "ELEVATOR_DRIVE_HOME": os.path.join(TMP, "home")})
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import drive_sync as D  # noqa: E402

cs = os.path.join(TMP, "client_secret_test.json")
json.dump({"installed": {"client_id": "cid.apps.googleusercontent.com", "client_secret": "CS-SECRET-ABC"}}, open(cs, "w"))
web = os.path.join(TMP, "web.json")
json.dump({"web": {"client_id": "x", "client_secret": "y"}}, open(web, "w"))
try:
    D.load_client(web)
    check("웹 유형 client_secret 거부", False)
except D.DriveError:
    check("웹 유형 client_secret 거부", True)


def fake_browser(url):
    q = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlparse(url).query).items()}
    G.challenge = q["code_challenge"]
    check("인증 URL: drive.file·S256·offline", q["scope"].endswith("/drive.file") and q["code_challenge_method"] == "S256" and q["access_type"] == "offline", q)
    urllib.request.urlopen(q["redirect_uri"] + "/?" + urllib.parse.urlencode({"code": "CODE123", "state": q["state"]})).read()


D.webbrowser.open = fake_browser
out = io.StringIO()
with contextlib.redirect_stdout(out):
    rc = D.main(["auth", "--client-secret", cs])
check("auth 성공", rc == 0, out.getvalue())
check("PKCE verifier 검증", G.verifier_ok is True)
root_folders = [f for f in G.files.values() if f["name"] == D.DEFAULT_ROOT_NAME and f["parents"] == ["root"]]
check("루트 폴더 생성 1개", len(root_folders) == 1)

# 잘못된 state는 거부
def bad_browser(url):
    q = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlparse(url).query).items()}
    urllib.request.urlopen(q["redirect_uri"] + "/?" + urllib.parse.urlencode({"code": "CODE123", "state": "WRONG"})).read()
try:
    with contextlib.redirect_stdout(io.StringIO()):
        D.run_auth(D.load_client(cs), open_browser=bad_browser, timeout=5)
    check("state 불일치 거부", False)
except D.DriveError:
    check("state 불일치 거부", True)

# export 구조 만들기
src = os.path.join(TMP, "export")
for w in ("W1_0701-0707", "W2_0708-0714"):
    os.makedirs(os.path.join(src, "2026", "07", w))
    for n in ("install_records.csv.gz", "inspect_records.csv.gz", "summary.json"):
        open(os.path.join(src, "2026", "07", w, n), "wb").write((w + n).encode())
open(os.path.join(src, "index.json"), "w").write("[]")

with contextlib.redirect_stdout(out):
    rc = D.main(["push", "--src", src])
check("push 1회차 성공", rc == 0, out.getvalue()[-500:])
files = [f for f in G.files.values() if f["mime"] != "application/vnd.google-apps.folder"]
folders = [f for f in G.files.values() if f["mime"] == "application/vnd.google-apps.folder"]
check("파일 7개 업로드", len(files) == 7, len(files))
check("폴더: 루트+2026+07+W1+W2 = 5", len(folders) == 5, [f["name"] for f in folders])

nfiles = len(G.files)
G.calls.clear()
with contextlib.redirect_stdout(out):
    D.main(["push", "--src", src])
check("2회차: 변경 없으면 업로드 0", not any(p.startswith("/upload") for _, p in G.calls) and len(G.files) == nfiles)

open(os.path.join(src, "2026", "07", "W1_0701-0707", "summary.json"), "wb").write(b"changed")
G.force_401 = 1  # access token 무효 → refresh 후 재시도
G.calls.clear()
with contextlib.redirect_stdout(out):
    rc = D.main(["push", "--src", src])
check("401 뒤 refresh·재시도로 성공", rc == 0 and ("POST", "/token") in G.calls)
check("변경 파일은 PATCH 갱신 1건", sum(1 for m, p in G.calls if m == "PATCH") == 1 and len(G.files) == nfiles)
check("갱신 내용 반영", any(f["data"] == b"changed" for f in G.files.values()))

st = json.load(open(D.p_state()))
check("상태 파일 기록", st["last_push"]["updated"] == 1 and st["last_push"]["unchanged"] == 6, st)
allout = out.getvalue()
check("화면에 토큰·client_secret 없음", not any(s in allout for s in ("REFRESH-SECRET", "ACCESS-", "CS-SECRET")))
check("상태 파일에 토큰 없음", "REFRESH" not in open(D.p_state()).read())
check("토큰은 설정 폴더에만", os.path.dirname(D.p_token()) == os.path.join(TMP, "home"))

with contextlib.redirect_stdout(io.StringIO()):
    rc = D.main(["push", "--src", os.path.join(TMP, "none")])
check("없는 폴더는 오류 코드", rc == 1)

print("\nALL PASS" if not fails else f"\n{len(fails)} FAIL")
sys.exit(1 if fails else 0)
