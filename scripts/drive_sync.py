#!/usr/bin/env python3
"""Google Drive 업로드 (V0.7, 표준 라이브러리만).

api_collect.py export 결과 폴더(data/api_export/YYYY/MM/W#_MMDD-MMDD/...)를
본인 Google Drive의 '승강기 API 주간 수집 (PC)' 폴더에 같은 구조로 올린다.

인증: Google Cloud의 OAuth 클라이언트(데스크톱 앱) + 브라우저 로그인 1회.
- 권한 범위는 drive.file(이 프로그램이 만든 파일·폴더만 보고 쓸 수 있음).
- client_secret JSON과 토큰은 사용자 폴더(%APPDATA%\\elevator-mi, 또는 ~/.config/elevator-mi)에만 둔다.
  저장소·로그·화면에 토큰을 출력하지 않는다.

사용:
  py scripts/drive_sync.py auth --client-secret "C:\\경로\\client_secret_xxx.json"   (처음 1회)
  py scripts/drive_sync.py push                       (data/api_export 전체, 같은 파일은 건너뜀)
  py scripts/drive_sync.py push --dry-run             (올릴 목록만 확인)
  py scripts/drive_sync.py status
"""
import argparse
import base64
import hashlib
import http.server
import json
import os
import secrets
import shutil
import ssl
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCOPE = "https://www.googleapis.com/auth/drive.file"
AUTH_URL = os.environ.get("ELEVATOR_GOOGLE_AUTH_URL", "https://accounts.google.com/o/oauth2/v2/auth")
TOKEN_URL = os.environ.get("ELEVATOR_GOOGLE_TOKEN_URL", "https://oauth2.googleapis.com/token")
API = os.environ.get("ELEVATOR_GOOGLE_API_BASE", "https://www.googleapis.com")
FOLDER_MIME = "application/vnd.google-apps.folder"
DEFAULT_ROOT_NAME = "승강기 API 주간 수집 (PC)"


def home_dir():
    h = os.environ.get("ELEVATOR_DRIVE_HOME")
    if not h:
        base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".config")
        h = os.path.join(base, "elevator-mi")
    os.makedirs(h, exist_ok=True)
    return h


def p_secret():
    return os.path.join(home_dir(), "client_secret.json")


def p_token():
    return os.path.join(home_dir(), "drive_token.json")


def p_state():
    return os.path.join(home_dir(), "drive_state.json")


def make_ssl_context():
    """api_collect.py와 같다: 검증은 켜고 Python 3.13+의 VERIFY_X509_STRICT만 끈다(회사망 SSL 검사 장비)."""
    ctx = ssl.create_default_context()
    if hasattr(ssl, "VERIFY_X509_STRICT"):
        ctx.verify_flags &= ~ssl.VERIFY_X509_STRICT
    extra = os.environ.get("ELEVATOR_CA_BUNDLE")
    if extra:
        ctx.load_verify_locations(extra)
    return ctx


SSL_CTX = make_ssl_context()


def read_json(path, default=None):
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def write_private(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, path)


class DriveError(Exception):
    pass


def _open(req, timeout=60):
    ctx = SSL_CTX if req.full_url.startswith("https") else None
    return urllib.request.urlopen(req, timeout=timeout, context=ctx)


def post_form(url, fields):
    data = urllib.parse.urlencode(fields).encode()
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with _open(req) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        body = e.read()[:300].decode("utf-8", "replace")
        # 응답에 토큰이 들어 있을 수 있는 필드는 지운다
        try:
            j = json.loads(body)
            body = f"{j.get('error')} {j.get('error_description', '')}"
        except ValueError:
            pass
        raise DriveError(f"토큰 요청 실패 HTTP {e.code}: {body}") from None


# ---------------- OAuth (설치형 앱, 루프백 + PKCE) ----------------

def load_client(path):
    j = read_json(path)
    if not j:
        raise DriveError(f"client_secret 파일이 없습니다: {path}")
    c = j.get("installed") or j.get("web")
    if not c or "client_id" not in c:
        raise DriveError("client_secret 형식이 다릅니다. Google Cloud에서 '데스크톱 앱' 유형으로 만든 JSON이어야 합니다.")
    if "installed" not in j:
        raise DriveError("'웹 애플리케이션' 유형입니다. OAuth 클라이언트를 '데스크톱 앱'으로 다시 만들어 주세요.")
    return c


def run_auth(client, open_browser=None, timeout=300):
    open_browser = open_browser or webbrowser.open
    verifier = base64.urlsafe_b64encode(secrets.token_bytes(48)).rstrip(b"=").decode()
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(24)
    got = {}

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if "code" in q or "error" in q:
                got.update({k: v[0] for k, v in q.items()})
            ok = got.get("state") == state and "code" in got
            msg = "인증이 끝났습니다. 이 창을 닫고 PowerShell로 돌아가세요." if ok else "인증에 실패했습니다. PowerShell 메시지를 확인하세요."
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(f"<html><body style='font-family:sans-serif'><h3>{msg}</h3></body></html>".encode())

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    redirect = f"http://127.0.0.1:{srv.server_address[1]}"
    url = AUTH_URL + "?" + urllib.parse.urlencode({
        "client_id": client["client_id"], "redirect_uri": redirect, "response_type": "code", "scope": SCOPE,
        "state": state, "code_challenge": challenge, "code_challenge_method": "S256",
        "access_type": "offline", "prompt": "consent"})
    print("브라우저에서 Google 로그인 창을 엽니다. 열리지 않으면 아래 주소를 복사해 브라우저에 붙여 넣으세요.")
    print(url)
    t = threading.Thread(target=lambda: open_browser(url), daemon=True)
    t.start()
    srv.timeout = 1
    end = time.time() + timeout
    while "code" not in got and "error" not in got and time.time() < end:
        srv.handle_request()
    srv.server_close()
    if "error" in got:
        raise DriveError(f"Google이 인증을 거부했습니다: {got['error']}")
    if "code" not in got:
        raise DriveError("시간 안에 로그인이 끝나지 않았습니다. 다시 실행해 주세요.")
    if got.get("state") != state:
        raise DriveError("state 값이 다릅니다(다른 요청). 다시 실행해 주세요.")
    tok = post_form(TOKEN_URL, {"code": got["code"], "client_id": client["client_id"],
                                "client_secret": client.get("client_secret", ""), "redirect_uri": redirect,
                                "grant_type": "authorization_code", "code_verifier": verifier})
    if "refresh_token" not in tok:
        raise DriveError("refresh_token을 받지 못했습니다. 다시 실행해 주세요.")
    tok["expires_at"] = time.time() + int(tok.get("expires_in", 3600)) - 60
    return tok


class Drive:
    def __init__(self, client, token):
        self.client, self.token = client, token

    def _access(self, force=False):
        if force or time.time() >= self.token.get("expires_at", 0):
            try:
                r = post_form(TOKEN_URL, {"client_id": self.client["client_id"], "client_secret": self.client.get("client_secret", ""),
                                          "refresh_token": self.token["refresh_token"], "grant_type": "refresh_token"})
            except DriveError as e:
                if "invalid_grant" in str(e):
                    raise DriveError("로그인이 만료됐습니다(앱이 '테스트' 상태면 7일마다 만료). "
                                     "'py scripts/drive_sync.py auth'를 다시 실행해 주세요.") from None
                raise
            self.token["access_token"] = r["access_token"]
            self.token["expires_at"] = time.time() + int(r.get("expires_in", 3600)) - 60
            write_private(p_token(), self.token)
        return self.token["access_token"]

    def call(self, method, path, params=None, body=None, ctype=None):
        url = API + path + ("?" + urllib.parse.urlencode(params) if params else "")
        force = False
        for attempt in range(6):
            h = {"Authorization": "Bearer " + self._access(force=force)}
            force = False
            if ctype:
                h["Content-Type"] = ctype
            req = urllib.request.Request(url, data=body, method=method, headers=h)
            try:
                with _open(req, timeout=300) as r:
                    raw = r.read()
                    return json.loads(raw) if raw else {}
            except urllib.error.HTTPError as e:
                txt = e.read()[:400].decode("utf-8", "replace")
                if e.code == 401 and attempt == 0:
                    force = True
                    continue
                if e.code in (429, 500, 502, 503, 504) or (e.code == 403 and "rateLimit" in txt):
                    time.sleep(min(2 ** attempt, 30))
                    continue
                raise DriveError(f"Drive API {method} {path} HTTP {e.code}: {txt}") from None
            except (urllib.error.URLError, TimeoutError) as e:
                if isinstance(getattr(e, "reason", None), ssl.SSLCertVerificationError):
                    raise DriveError(f"SSL 인증서 확인 실패: {e.reason}. 회사망이면 ELEVATOR_CA_BUNDLE 안내(API_COLLECT.md)를 보세요.") from None
                if attempt == 5:
                    raise DriveError(f"연결 실패: {e}") from None
                time.sleep(min(2 ** attempt, 30))
        raise DriveError(f"Drive API {method} {path} 재시도 초과")

    def find(self, name, parent, folder=None):
        q = [f"name = '{name.replace(chr(92), chr(92) * 2).replace(chr(39), chr(92) + chr(39))}'", f"'{parent}' in parents", "trashed = false"]
        if folder is True:
            q.append(f"mimeType = '{FOLDER_MIME}'")
        elif folder is False:
            q.append(f"mimeType != '{FOLDER_MIME}'")
        r = self.call("GET", "/drive/v3/files", {"q": " and ".join(q), "fields": "files(id,name,md5Checksum,size)", "pageSize": 10, "spaces": "drive"})
        return r.get("files", [])

    def mkdir(self, name, parent):
        body = json.dumps({"name": name, "mimeType": FOLDER_MIME, "parents": [parent]}).encode()
        return self.call("POST", "/drive/v3/files", {"fields": "id"}, body, "application/json; charset=UTF-8")["id"]

    def ensure_folder(self, name, parent):
        f = self.find(name, parent, folder=True)
        return f[0]["id"] if f else self.mkdir(name, parent)

    def upload(self, local, name, parent, file_id=None):
        with open(local, "rb") as f:
            data = f.read()
        boundary = "elevmi" + secrets.token_hex(12)
        meta = {"name": name} if file_id else {"name": name, "parents": [parent]}
        body = (f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{json.dumps(meta, ensure_ascii=False)}\r\n"
                f"--{boundary}\r\nContent-Type: application/octet-stream\r\n\r\n").encode() + data + f"\r\n--{boundary}--\r\n".encode()
        ct = f"multipart/related; boundary={boundary}"
        params = {"uploadType": "multipart", "fields": "id,md5Checksum"}
        if file_id:
            return self.call("PATCH", f"/upload/drive/v3/files/{file_id}", params, body, ct)
        return self.call("POST", "/upload/drive/v3/files", params, body, ct)


def md5(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def connect():
    client = load_client(p_secret())
    token = read_json(p_token())
    if not token or "refresh_token" not in token:
        raise DriveError("아직 인증하지 않았습니다. 먼저 'py scripts/drive_sync.py auth --client-secret <파일>'을 실행하세요.")
    return Drive(client, token)


def cmd_auth(a):
    if a.client_secret:
        load_client(a.client_secret)  # 형식 확인
        shutil.copyfile(a.client_secret, p_secret())
        try:
            os.chmod(p_secret(), 0o600)
        except OSError:
            pass
    client = load_client(p_secret())
    tok = run_auth(client)
    write_private(p_token(), tok)
    d = Drive(client, tok)
    st = read_json(p_state(), {})
    root = d.ensure_folder(a.root_name, "root")
    st.update({"root_id": root, "root_name": a.root_name})
    write_private(p_state(), st)
    print(f"인증 완료. 토큰은 {home_dir()} 에 저장했습니다(저장소 밖).")
    print(f"Drive 폴더: {a.root_name}  https://drive.google.com/drive/folders/{root}")


def cmd_push(a):
    src = os.path.abspath(a.src)
    if not os.path.isdir(src):
        raise DriveError(f"올릴 폴더가 없습니다: {src} (먼저 api_collect.py export 실행)")
    files = []
    for dp, dn, fn in os.walk(src):
        dn.sort()
        for n in sorted(fn):
            files.append(os.path.relpath(os.path.join(dp, n), src))
    if a.dry_run:
        print(f"올릴 대상 {len(files)}개 (같은 내용이면 실제로는 건너뜀):")
        for r in files:
            print("  ", r.replace(os.sep, "/"))
        return
    d = connect()
    st = read_json(p_state(), {})
    root = st.get("root_id") if st.get("root_name") == a.root_name else None
    root = root or d.ensure_folder(a.root_name, "root")
    cache = {"": root}
    up = same = upd = 0
    for rel in files:
        parts = rel.split(os.sep)
        key = ""
        for p in parts[:-1]:
            nk = key + "/" + p
            if nk not in cache:
                cache[nk] = d.ensure_folder(p, cache[key])
            key = nk
        parent, name, local = cache[key], parts[-1], os.path.join(src, rel)
        ex = d.find(name, parent, folder=False)
        if ex and ex[0].get("md5Checksum") == md5(local):
            same += 1
            continue
        r = d.upload(local, name, parent, ex[0]["id"] if ex else None)
        if r.get("md5Checksum") and r["md5Checksum"] != md5(local):
            raise DriveError(f"업로드 후 체크섬이 다릅니다: {rel}")
        upd += bool(ex)
        up += not ex
        print(("  갱신 " if ex else "  추가 ") + rel.replace(os.sep, "/"))
    st.update({"root_id": root, "root_name": a.root_name, "last_push_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
               "last_push": {"added": up, "updated": upd, "unchanged": same, "src": src}})
    write_private(p_state(), st)
    print(f"완료: 추가 {up} · 갱신 {upd} · 변경 없음 {same}  https://drive.google.com/drive/folders/{root}")


def cmd_status(a):
    st = read_json(p_state(), {})
    tok = read_json(p_token())
    print(f"설정 폴더: {home_dir()}")
    print(f"client_secret: {'있음' if os.path.exists(p_secret()) else '없음'} · 토큰: {'있음' if tok and tok.get('refresh_token') else '없음'}")
    if st.get("root_id"):
        print(f"Drive 폴더: {st.get('root_name')}  https://drive.google.com/drive/folders/{st['root_id']}")
    if st.get("last_push"):
        print(f"마지막 업로드: {st.get('last_push_at')} {st['last_push']}")


def main(argv=None):
    ap = argparse.ArgumentParser(description="api_export 결과를 Google Drive에 올린다 (OAuth 데스크톱 앱, drive.file 권한).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("auth", help="처음 1회 브라우저 로그인")
    s.add_argument("--client-secret", help="Google Cloud에서 내려받은 client_secret_*.json (한 번 지정하면 설정 폴더에 복사)")
    s.add_argument("--root-name", default=DEFAULT_ROOT_NAME)
    s.set_defaults(fn=cmd_auth)
    s = sub.add_parser("push", help="export 폴더를 Drive에 같은 구조로 올림")
    s.add_argument("--src", default=os.path.join(ROOT, "data", "api_export"))
    s.add_argument("--root-name", default=DEFAULT_ROOT_NAME)
    s.add_argument("--dry-run", action="store_true")
    s.set_defaults(fn=cmd_push)
    s = sub.add_parser("status")
    s.set_defaults(fn=cmd_status)
    a = ap.parse_args(argv)
    try:
        a.fn(a)
    except DriveError as e:
        print("오류:", e)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
