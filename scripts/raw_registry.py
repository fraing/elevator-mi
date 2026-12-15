#!/usr/bin/env python3
"""원본 파일 보관 대장 (V0.7, 2026-12-15 Frank 결정: 새 기준일 설치현황 파일이 나와도 이전 파일은 삭제하지 않고 보관).

data/raw/ 의 설치현황·검사결과 원본을 파일명·기준일·크기·SHA-256으로 data/raw/registry.json에 기록한다.
- 같은 이름인데 내용(SHA-256)이 바뀌면 덮어쓰지 않고 오류로 멈춘다(이전 파일 보존). 새 파일은 새 이름으로 둔다.
- 대장에 있던 파일이 사라졌으면 'missing'으로 알린다(삭제 금지 원칙 확인용).
- 빌드에 쓸 설치현황은 기준일이 가장 최근인 파일이 기본이고, 이전 기준일 파일은 대조·재현용으로 남는다.

사용: python scripts/raw_registry.py scan   (대장 갱신·점검)
      python scripts/raw_registry.py latest  (가장 최근 설치현황 파일과 기준일 출력)
"""
import argparse, datetime as dt, hashlib, json, os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "data", "raw")
NAME = re.compile(r"승강기_(설치_현황|검사_결과)_(\d{8})\.(zip|csv)$")


def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def load(path):
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return {"rule": "이전 기준일 파일 삭제 금지(2026-12-15 Frank). 같은 이름 내용 변경 금지.", "files": {}}


def scan(raw=RAW):
    reg_path = os.path.join(raw, "registry.json")
    reg = load(reg_path)
    files, problems = reg["files"], []
    for n in sorted(os.listdir(raw)):
        m = NAME.match(n)
        if not m:
            continue
        p = os.path.join(raw, n)
        h, size = sha256(p), os.path.getsize(p)
        kind = "install" if m.group(1) == "설치_현황" else "inspect"
        base = f"{m.group(2)[:4]}-{m.group(2)[4:6]}-{m.group(2)[6:]}"
        if n in files and files[n]["sha256"] != h:
            problems.append(f"내용 변경: {n} (대장 {files[n]['sha256'][:12]} → 현재 {h[:12]}). 새 파일은 새 이름으로 두세요.")
            continue
        files.setdefault(n, {"kind": kind, "base_date": base, "bytes": size, "sha256": h,
                             "added_at": dt.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")})
    for n, v in files.items():
        v["present"] = os.path.exists(os.path.join(raw, n))
        if not v["present"]:
            problems.append(f"missing: {n} (기준일 {v['base_date']}) — 보관 원칙상 삭제하면 안 됩니다")
    if not problems or all(p.startswith("missing") for p in problems):
        with open(reg_path, "w", encoding="utf-8") as f:
            json.dump(reg, f, ensure_ascii=False, indent=1)
    return reg, problems


def latest_install(reg):
    xs = [(v["base_date"], n) for n, v in reg["files"].items() if v["kind"] == "install" and v.get("present", True)]
    return max(xs) if xs else None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["scan", "latest"])
    ap.add_argument("--raw", default=RAW)
    a = ap.parse_args(argv)
    reg, problems = scan(a.raw)
    if a.cmd == "scan":
        for n, v in sorted(reg["files"].items(), key=lambda x: (x[1]["kind"], x[1]["base_date"])):
            print(f"  {v['kind']:7} {v['base_date']} {v['bytes']:>12,} {v['sha256'][:12]} {'' if v['present'] else '(없음)'} {n}")
    else:
        li = latest_install(reg)
        print(f"{li[1]} {li[0]}" if li else "설치현황 파일 없음")
    for p in problems:
        print("경고:", p)
    return 1 if any(not p.startswith("missing") for p in problems) else 0


if __name__ == "__main__":
    sys.exit(main())
