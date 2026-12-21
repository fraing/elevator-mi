#!/usr/bin/env python3
"""사내 배포용 ZIP 만들기 (관리자 PC, 표준 라이브러리만)

  py scripts\\make_deploy_zip.py          → deploy\\승강기대시보드_YYYYMMDD.zip
  (serve.py 화면의 [배포용 ZIP 만들기] 버튼도 같은 함수를 부른다)

동작
  · dist/market_dashboard.html(업데이트로 갱신된 최신본)을 읽어, 관리자 전용 코드를 잘라 낸다.
      - app.js의 /*__ADMIN_ONLY_BEGIN__*/ ~ /*__ADMIN_ONLY_END__*/ 구간([업데이트]·[배포용 ZIP 만들기] 버튼과
        로컬 서버 호출) → 빈 함수로 교체
      - 버튼 자리(<div id="updater">) 제거
    결과 HTML은 더블클릭으로 오프라인 실행되고, 버튼도 로컬 서버 주소도 들어 있지 않다.
  · 남은 흔적(버튼 id, /api/ 주소, 실행 토큰 이름)과 인증키(환경변수에 있으면 그 값)가 없는지 확인한 뒤에만 저장한다.
  · 파일 이름의 날짜 = 만든 날(KST). 같은 날 다시 만들면 _2, _3 … 을 붙여 이전 ZIP을 덮어쓰지 않는다.
  · 업로드는 하지 않는다. 사내 배포 프로그램에 회사 메일로 로그인해 이 ZIP을 직접 올린다.
"""
import argparse
import datetime as dt
import json
import os
import re
import sys
import urllib.parse
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DIST = os.path.join(ROOT, "dist", "market_dashboard.html")
DEPLOY = os.path.join(ROOT, "deploy")
LAST = os.path.join(DEPLOY, "last_zip.json")
KST = dt.timezone(dt.timedelta(hours=9))
KEY_ENVS = ("DATA_GO_KR_SERVICE_KEY", "DATA_GO_KR_INSTALL_KEY", "DATA_GO_KR_INSPECT_KEY")
ZIP_PREFIX = "승강기대시보드"
INNER_NAME = "market_dashboard.html"  # ZIP 안 파일 이름(영문: 샘플 배포와 같은 방식)

ADMIN_RE = re.compile(r"/\*__ADMIN_ONLY_BEGIN__\*/.*?/\*__ADMIN_ONLY_END__\*/", re.S)
UPDATER_DIV = '<div class="updater" id="updater" hidden></div>'
FORBIDDEN = ("__EMI_LOCAL__", "/api/update", "/api/deploy_zip", "/api/status", "/api/progress",
             'id="updBtn"', 'id="zipBtn"', 'id="updater"', "X-EMI-Token", "__ADMIN_ONLY_")


class DeployError(Exception):
    pass


def today_kst():
    t = os.environ.get("ELEVATOR_TODAY")  # 검사용 날짜 고정 (평소에는 비워 둔다)
    return dt.date.fromisoformat(t) if t else dt.datetime.now(KST).date()


def strip_admin(html):
    """관리자 전용 코드·버튼 자리를 뺀 배포용 HTML."""
    if len(ADMIN_RE.findall(html)) != 1:
        raise DeployError("관리자 전용 구간 표시를 찾지 못했습니다. py scripts\\build_html.py로 다시 만든 뒤 시도하세요.")
    if html.count(UPDATER_DIV) != 1:
        raise DeployError("업데이트 버튼 자리를 찾지 못했습니다. dist HTML이 최신 src로 만들어졌는지 확인하세요.")
    out = ADMIN_RE.sub("function initUpdater() { /* 배포본: 관리자 기능 없음 */ }", html, count=1)
    return out.replace(UPDATER_DIV, "", 1)


def secrets_from_env(env):
    vals = set()
    for k in KEY_ENVS:
        v = (env.get(k) or "").strip()
        if len(v) >= 8:
            for x in (v, urllib.parse.unquote(v), urllib.parse.quote(urllib.parse.unquote(v), safe="")):
                vals.add(x)
    return vals


def check_clean(html, env):
    left = [f for f in FORBIDDEN if f in html]
    if left:
        raise DeployError("배포본에 관리자 기능 흔적이 남았습니다: " + ", ".join(left))
    if any(s in html for s in secrets_from_env(env)):
        raise DeployError("배포본에 인증키로 보이는 값이 있습니다. ZIP을 만들지 않았습니다.")


def next_path(day, out_dir):
    base = f"{ZIP_PREFIX}_{day.strftime('%Y%m%d')}"
    p, n = os.path.join(out_dir, base + ".zip"), 2
    while os.path.exists(p):
        p, n = os.path.join(out_dir, f"{base}_{n}.zip"), n + 1
    return p


def make(src=DIST, out_dir=DEPLOY, env=None, log=print, today=None):
    env = os.environ if env is None else env
    if not os.path.exists(src):
        raise DeployError("dist/market_dashboard.html이 없습니다. 먼저 [업데이트] 또는 py scripts\\build_html.py를 실행하세요.")
    with open(src, encoding="utf-8") as f:
        html = f.read()
    clean = strip_admin(html)
    check_clean(clean, env)
    os.makedirs(out_dir, exist_ok=True)
    out = next_path(today or today_kst(), out_dir)
    tmp = out + ".part"
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        z.writestr(zipfile.ZipInfo(INNER_NAME, date_time=dt.datetime.now().timetuple()[:6]), clean.encode("utf-8"),
                   compress_type=zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(tmp) as z:  # 다시 열어 내용 확인
        if z.namelist() != [INNER_NAME] or z.read(INNER_NAME).decode("utf-8") != clean or z.testzip() is not None:
            raise DeployError("ZIP 확인 실패")
    os.replace(tmp, out)
    m = re.search(r'"api_through":"([0-9-]+)"', clean)
    rec = {"name": os.path.basename(out), "path": out, "created": dt.datetime.now(KST).isoformat(timespec="seconds"),
           "bytes": os.path.getsize(out), "html_bytes": len(clean.encode("utf-8")), "api_through": m.group(1) if m else None}
    with open(os.path.join(out_dir, "last_zip.json"), "w", encoding="utf-8") as f:
        json.dump(rec, f, ensure_ascii=False, indent=1)
    log(f"배포용 ZIP: {out} ({rec['bytes'] / 1e6:.1f} MB, 안 파일 {INNER_NAME}, API 반영 {rec['api_through'] or '없음'})")
    return rec


def last_zip(out_dir=DEPLOY):
    try:
        with open(os.path.join(out_dir, "last_zip.json"), encoding="utf-8") as f:
            r = json.load(f)
        return r if os.path.exists(r.get("path", "")) else None
    except (OSError, ValueError):
        return None


def open_folder(path):
    """Windows에서 탐색기로 ZIP 위치를 연다 (다른 OS는 아무것도 안 함)."""
    if os.name == "nt":
        try:
            import subprocess
            subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
        except OSError:
            pass


def main(argv=None):
    ap = argparse.ArgumentParser(description="사내 배포용 ZIP 만들기 (업데이트·ZIP 버튼 제거)")
    ap.add_argument("--src", default=DIST)
    ap.add_argument("--out-dir", default=DEPLOY)
    ap.add_argument("--open", action="store_true", help="만든 뒤 탐색기로 위치 열기 (Windows)")
    a = ap.parse_args(argv)
    try:
        rec = make(a.src, a.out_dir)
    except DeployError as e:
        print("중단:", e)
        return 1
    if a.open:
        open_folder(rec["path"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
