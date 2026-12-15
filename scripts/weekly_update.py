#!/usr/bin/env python3
"""V0.7 주간 업데이트 (PC, 표준 라이브러리만). 한 번 실행으로:

  1) 수집 구간 결정: 직전 완료 주의 일요일(KST)까지. 이전 수집이 기준일보다 앞이면 기준일 다음 날부터.
  2) 설치정보·안전검사이력 API 수집 (api_collect.py collect, 직전 주 겹침 재조회 포함)
  3) 완료 확인: 모든 창이 행 합계 = totalCount 이고 마지막 완료일 = 목표 일요일
  4) 정규화·주별 폴더 내보내기 (normalize, export)
  5) 증분 재계산 (api_layer.apply: 기준 색인 data/ref + API 레코드 → 임시 폴더)
  6) 검증: 스냅샷 기간 월·기준일 지표가 직전 공개본과 같고, API 월 값이 정상 범위
  7) 반영: data/public 교체(직전본은 data/public_prev 보관) → dist/market_dashboard.html 다시 만들기
  8) Google Drive 업로드 (drive_sync.py push, 인증이 있을 때만)

하나라도 실패하면 그 단계에서 멈추고 공개 자료는 바꾸지 않는다. 실행 기록은 data/api_runs/ 에 남는다.
인증키는 환경변수 DATA_GO_KR_SERVICE_KEY(또는 API별 키)에서 읽고, 없으면 한 번만 입력받아 이 실행 안에서만 쓴다.

사용:
  py scripts/weekly_update.py            (평소)
  py scripts/weekly_update.py --check    (수집 없이 최신 여부만)
  py scripts/weekly_update.py --end 2027-01-10 --allow-backfill   (구간 직접 지정)
"""
import argparse
import datetime as dt
import getpass
import json
import os
import shutil
import subprocess
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import api_layer  # noqa: E402

KST = dt.timezone(dt.timedelta(hours=9))
PY = sys.executable
REF = os.path.join(ROOT, "data", "ref")
RAW = os.path.join(ROOT, "data", "api_raw")
STAGE = os.path.join(ROOT, "data", "api_staging")
PUB = os.path.join(ROOT, "data", "public")
PREV = os.path.join(ROOT, "data", "public_prev")
RUNS = os.path.join(ROOT, "data", "api_runs")
KEY_ENVS = ("DATA_GO_KR_SERVICE_KEY", "DATA_GO_KR_INSTALL_KEY", "DATA_GO_KR_INSPECT_KEY")
DRIVE_TIMEOUT = int(os.environ.get("ELEVATOR_DRIVE_TIMEOUT", "300"))  # Drive 업로드 최대 대기(초). 넘으면 경고만
MAX_SPAN_DAYS = 21  # 이보다 긴 구간은 소급 수집으로 보고 --allow-backfill 없이는 멈춘다


class Stop(Exception):
    pass


class _Done(Exception):
    """할 일 없음(이미 최신) → 정상 종료"""


def today_kst():
    t = os.environ.get("ELEVATOR_TODAY")  # 검사용 날짜 고정 (평소에는 비워 둔다)
    return dt.date.fromisoformat(t) if t else dt.datetime.now(KST).date()


def last_sunday(today):
    """오늘 이전의 가장 최근 일요일 (오늘이 일요일이면 지난주 일요일: 그 주가 끝난 뒤에만 완료로 본다)."""
    back = (today.weekday() + 1) % 7 or 7
    return today - dt.timedelta(days=back)


def read_json(p, default=None):
    if not os.path.exists(p):
        return default
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def status(today=None):
    """최신 여부: 목표 일요일, 공개본의 API 반영 마지막 날, 기준 색인 기준일."""
    today = today or today_kst()
    target = last_sunday(today)
    meta = read_json(os.path.join(PUB, "metadata.json"), {})
    ref = read_json(os.path.join(REF, "ref.json"), {})
    through = meta.get("api_through")
    as_of = ref.get("as_of") or meta.get("data_as_of")
    fresh = bool(through) and through >= target.isoformat()
    return {"today": today.isoformat(), "target_end": target.isoformat(), "api_through": through, "snapshot_as_of": as_of,
            "up_to_date": fresh, "ref_ready": bool(ref), "last_run": _last_run()}


def drive_ready():
    """Drive 로그인 정보가 있는지 (drive_sync.py auth를 한 적이 있는지)."""
    home = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.exists(os.path.join(os.environ.get("ELEVATOR_DRIVE_HOME") or os.path.join(home, "elevator-mi"), "drive_token.json"))


def _last_run():
    if not os.path.isdir(RUNS):
        return None
    xs = sorted(f for f in os.listdir(RUNS) if f.endswith(".json"))
    if not xs:
        return None
    r = read_json(os.path.join(RUNS, xs[-1]), {})
    return {k: r.get(k) for k in ("started_at", "finished_at", "ok", "end", "error", "summary", "drive_error")}


def run(cmd, log, env=None, timeout=None):
    """하위 스크립트를 실행하며 출력 줄을 바로 전달한다 (화면 진행 표시용). 실패하면 Stop."""
    log(f"$ {' '.join(os.path.relpath(c, ROOT) if os.path.isabs(c) and c.startswith(ROOT) else c for c in cmd[1:])}")
    env = dict(env if env is not None else os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
    p = subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True, encoding="utf-8", errors="replace")
    out = []
    killer = None
    if timeout:  # 응답 없는 외부 서비스(Drive 등)에 묶이지 않게 시간 제한
        import threading
        killer = threading.Timer(timeout, p.kill)
        killer.start()
    for line in p.stdout:
        line = line.rstrip("\r\n")
        out.append(line)
        log("  " + line)
    p.wait()
    if killer:
        killer.cancel()
    if p.returncode != 0:
        raise Stop(f"{os.path.basename(cmd[1])} {cmd[2] if len(cmd) > 2 else ''} 실패 (종료 코드 {p.returncode})")
    return "\n".join(out)


def ensure_key(env, ask):
    if any(env.get(k) for k in KEY_ENVS):
        return env
    if not ask:
        raise Stop("인증키가 없습니다. DATA_GO_KR_SERVICE_KEY 환경변수를 넣거나 대화형으로 실행하세요.")
    k = getpass.getpass("공공데이터포털 인증키(입력은 화면에 보이지 않음): ").strip()
    if not k:
        raise Stop("인증키를 입력하지 않았습니다.")
    env = dict(env)
    env["DATA_GO_KR_SERVICE_KEY"] = k
    return env


def check_collected(api, end):
    st = (read_json(os.path.join(RAW, "state.json"), {}) or {}).get(api) or {}
    if st.get("incomplete_windows"):
        raise Stop(f"{api}: 미완료 창 {st['incomplete_windows']} (행 합계 ≠ totalCount). 다음 실행에서 다시 수집합니다.")
    if (st.get("last_complete_end") or "") < end.isoformat():
        raise Stop(f"{api}: 마지막 완료일 {st.get('last_complete_end')} < 목표 {end}")
    return st


def validate(new_dir, ref_dir, prev_dir, info, log):
    """스냅샷 기간과 기준일 지표가 바뀌지 않았는지, API 월 값이 상식 범위인지."""
    ref = read_json(os.path.join(ref_dir, "ref.json"))
    nsm = len(ref["snapshot_months"])
    new_ev = read_json(os.path.join(new_dir, "events_cube.json"))
    base_ev = read_json(os.path.join(ref_dir, "base_events_cube.json"))
    d = new_ev["data"]
    snap_rows = sorted(tuple(d[c][i] for c in new_ev["columns"]) for i in range(new_ev["length"]) if d["ym"][i] < nsm)
    b = base_ev["data"]
    base_rows = sorted(tuple(b[c][i] for c in base_ev["columns"]) for i in range(base_ev["length"]))
    if snap_rows != base_rows:
        raise Stop("검증 실패: 스냅샷 기간 월 값이 기준 색인과 다릅니다")
    with open(os.path.join(new_dir, "base_cube.json"), "rb") as f1, open(os.path.join(ref_dir, "base_cube.json"), "rb") as f2:
        if f1.read() != f2.read():
            raise Stop("검증 실패: 기준일 지표(base_cube)가 바뀌었습니다")
    mon = info.get("monthly_after_mkit_dedup") or info["monthly"]
    for ym, v in mon.items():
        if any(x < 0 for x in v.values()):
            raise Stop(f"검증 실패: {ym} 음수")
    full = [ym for ym in info["months"][:-1]]
    for ym in full:  # 끝난 달은 NI가 0일 수 없다(설치 API가 비어 있으면 수집 문제)
        if mon.get(ym, {}).get("NI", 0) == 0:
            raise Stop(f"검증 실패: 끝난 달 {ym}의 NI가 0입니다")
    if prev_dir and os.path.exists(os.path.join(prev_dir, "metadata.json")):
        pm = read_json(os.path.join(prev_dir, "metadata.json"))
        if pm.get("api_through") and pm["api_through"] > info["api_end"]:
            raise Stop(f"검증 실패: 새 반영일 {info['api_end']}이 직전 공개본 {pm['api_through']}보다 앞입니다")
    log("검증 통과: 스냅샷 기간·기준일 지표 불변, API 월 값 정상")


def swap_public(new_dir, log):
    if os.path.isdir(PUB):
        if os.path.isdir(PREV):
            shutil.rmtree(PREV)
        shutil.copytree(PUB, PREV)
    os.makedirs(PUB, exist_ok=True)
    for f in ("base_cube.json", "events_cube.json", "metadata.json"):
        shutil.copyfile(os.path.join(new_dir, f), os.path.join(PUB, f + ".tmp"))
    for f in ("base_cube.json", "events_cube.json", "metadata.json"):
        os.replace(os.path.join(PUB, f + ".tmp"), os.path.join(PUB, f))
    log(f"공개 자료 교체 완료 (직전본 → {os.path.relpath(PREV, ROOT)})")


def update(end=None, allow_backfill=False, ask_key=True, skip_drive=False, log=print, env=None, collect=True):
    started = dt.datetime.now(KST)
    rec = {"started_at": started.isoformat(timespec="seconds"), "ok": False, "steps": []}
    os.makedirs(RUNS, exist_ok=True)
    rec_path = os.path.join(RUNS, started.strftime("%Y%m%d-%H%M%S") + ".json")
    lines = []

    def L(msg):
        lines.append(msg)
        log(msg)
    try:
        ref = read_json(os.path.join(REF, "ref.json"))
        if not ref:
            raise Stop("기준 색인(data/ref)이 없습니다. Claude가 만든 배포본의 data/ref 폴더를 넣어 주세요.")
        as_of = dt.date.fromisoformat(ref["as_of"])
        end = dt.date.fromisoformat(end) if isinstance(end, str) else (end or last_sunday(today_kst()))
        rec["end"] = end.isoformat()
        if end <= as_of:
            raise Stop(f"목표일 {end}이 스냅샷 기준일 {as_of} 이전입니다. 새 API 구간이 없습니다.")
        st = read_json(os.path.join(RAW, "state.json"), {}) or {}
        L(f"■ 주간 업데이트: 스냅샷 기준일 {as_of} · 목표 {end} ({'월화수목금토일'[end.weekday()]}요일)")
        env = dict(env if env is not None else os.environ)
        through = (read_json(os.path.join(PUB, "metadata.json"), {}) or {}).get("api_through")
        if collect and through and through >= end.isoformat():
            rec["ok"], rec["skipped"] = True, "up_to_date"
            L(f"이미 최신입니다: API 반영 {through}까지 (목표 {end}). 수집하지 않았습니다.")
            raise _Done()
        if collect:
            env = ensure_key(env, ask_key)
            for api in ("install", "inspect"):
                prev = (st.get(api) or {}).get("last_complete_end")
                if prev and prev >= end.isoformat():
                    L(f"{api}: {prev}까지 이미 수집됨 → 수집 건너뜀")
                    continue
                start = None
                if not prev or prev < as_of.isoformat():
                    start = as_of + dt.timedelta(days=1)
                span_from = start or (dt.date.fromisoformat(prev) + dt.timedelta(days=1))
                if (end - span_from).days + 1 > MAX_SPAN_DAYS and not allow_backfill:
                    raise Stop(f"{api}: 수집 구간 {span_from}~{end}가 {MAX_SPAN_DAYS}일보다 깁니다(소급). 의도한 것이면 --allow-backfill을 붙이세요.")
                cmd = [PY, os.path.join(HERE, "api_collect.py"), "collect", "--api", api, "--end", end.isoformat(), "--rows", "1000"]
                if start:
                    cmd += ["--start", start.isoformat()]
                run(cmd, L, env)
                rec["steps"].append({"collect": api, "state": check_collected(api, end)})
            env.pop("DATA_GO_KR_SERVICE_KEY", None)
            for api in ("install", "inspect"):
                run([PY, os.path.join(HERE, "api_collect.py"), "normalize", "--api", api], L, env)
            run([PY, os.path.join(HERE, "api_collect.py"), "export"], L, env)
        tmp = os.path.join(ROOT, "data", "public_new")
        if os.path.isdir(tmp):
            shutil.rmtree(tmp)
        ins = os.path.join(STAGE, "install_records.csv.gz")
        isp = os.path.join(STAGE, "inspect_records.csv.gz")
        L("증분 재계산 (기준 색인 + API 레코드)")
        info = api_layer.apply(REF, [ins], [isp] if os.path.exists(isp) else [], end.isoformat(), tmp)
        validate(tmp, REF, PUB, info, L)
        swap_public(tmp, L)
        shutil.rmtree(tmp, ignore_errors=True)
        run([PY, os.path.join(HERE, "build_html.py")], L)
        mk = info.get("inspect_mkit") or {}
        rec["summary"] = {"months": info["months"], "monthly": info.get("monthly_after_mkit_dedup") or info["monthly"],
                          "install_rows": info["rows"], "mkit": mk.get("final"), "api_through": info["api_end"]}
        L("반영 요약: " + ", ".join(f"{ym} NI {v.get('NI', 0):,}·RM {v.get('RM', 0):,}·M kit {v.get('MOD_M', 0):,}"
                                   for ym, v in rec["summary"]["monthly"].items()))
        if skip_drive:
            L("Drive 업로드 끔 → 건너뜁니다 (자료는 PC 작업 폴더에 있음).")
        else:
            if drive_ready():
                try:
                    run([PY, os.path.join(HERE, "drive_sync.py"), "push"], L, timeout=DRIVE_TIMEOUT)
                except Exception as e:  # Drive가 막히거나 응답이 없어도 반영은 끝난 상태로 둔다
                    L(f"경고: Drive 업로드 실패({e}). 대시보드 반영은 끝났고, 다음 실행 때 다시 올립니다.")
                    rec["drive_error"] = str(e)
            else:
                L("Drive 인증이 없어 업로드를 건너뜁니다 (drive_sync.py auth 후 자동).")
        rec["ok"] = True
        L(f"완료: API 반영 {info['api_end']}까지. 대시보드 dist/market_dashboard.html")
    except _Done:
        pass
    except Stop as e:
        rec["error"] = str(e)
        L(f"중단: {e}  → 공개 자료는 바꾸지 않았습니다.")
    except Exception as e:  # 예기치 못한 오류도 기록 후 공개 자료 유지
        rec["error"] = f"{type(e).__name__}: {e}"
        L("오류: " + rec["error"] + " → 공개 자료는 바꾸지 않았습니다.")
        L(traceback.format_exc(limit=3))
    rec["finished_at"] = dt.datetime.now(KST).isoformat(timespec="seconds")
    rec["log"] = lines
    with open(rec_path, "w", encoding="utf-8") as f:
        json.dump(rec, f, ensure_ascii=False, indent=1)
    return rec


def main(argv=None):
    ap = argparse.ArgumentParser(description="주간 API 수집 → 검증 → 대시보드 반영 → Drive 업로드")
    ap.add_argument("--end", help="목표 마지막 날 YYYY-MM-DD (기본: 직전 일요일)")
    ap.add_argument("--check", action="store_true", help="수집하지 않고 최신 여부만 출력")
    ap.add_argument("--allow-backfill", action="store_true", help=f"{MAX_SPAN_DAYS}일보다 긴 구간도 수집")
    ap.add_argument("--no-drive", action="store_true")
    ap.add_argument("--no-collect", action="store_true", help="수집 없이 이미 받은 레코드로 재계산만")
    a = ap.parse_args(argv)
    if a.check:
        s = status()
        print(json.dumps(s, ensure_ascii=False, indent=1))
        return 0
    rec = update(a.end, a.allow_backfill, ask_key=True, skip_drive=a.no_drive, collect=not a.no_collect)
    return 0 if rec["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
