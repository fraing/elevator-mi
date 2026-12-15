"""V0.8 Market Signals 설정 경로 검사: config/market_rules.json insight_rules → 검증 → dist HTML metadata.insight_rules
실행: python tests/test_insight_rules.py   (dist/market_dashboard.html 이 있으면 실린 값도 대조)
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import insight_rules as IR  # noqa: E402

bad = 0


def ok(name, cond, detail=""):
    global bad
    if not cond:
        bad += 1
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f" {detail}"))


cfg = json.load(open(os.path.join(ROOT, "config", "market_rules.json"), encoding="utf-8"))["insight_rules"]
v = IR.load()
ok("config valid", v is not None and v["version"] == cfg["version"])
ok("note not shipped", "note" not in v)
ok("GPT 채택 수치 유지", v["market"] == {"min_base": 100, "growth_pct": 5} and v["segment"]["growth_pct"] == 10 and v["region"]["growth_pct"] == 15
   and v["share"]["pp"] == 1.0 and v["share_segment"]["pp"] == 2.0 and all(v[k]["top"] == 3 for k in ("segment", "region", "share", "share_segment"))
   and v["quality"] == {"share_pct": 1.0, "rise_pp": 0.5, "unclassified_pct": 0.5} and v["exclude_makers"] == ["기타", "미상"])
for case, why in [({"version": "x", "market": {"growth_pct": -1}}, "범위"), ({"version": "x", "region": {"top": 2.5}}, "정수"),
                  ({"version": "x", "bogus": {}}, "알 수 없는 키"), ({"market": {"growth_pct": 5}}, "version 필요"),
                  ({"version": "x", "exclude_makers": "기타"}, "배열"), ({"version": "x", "share": {"pp": True}}, "bool")]:
    try:
        IR.validate(case)
        ok(f"reject {why}", False, case)
    except ValueError:
        ok(f"reject {why}", True)
dist = os.path.join(ROOT, "dist", "market_dashboard.html")
if os.path.exists(dist):
    html = open(dist, encoding="utf-8").read()
    m = re.search(r'"insight_rules":(\{.*?\]\})', html)
    ok("dist metadata.insight_rules = config", m is not None and json.loads(m.group(1)) == v, m.group(1)[:200] if m else "없음")
print("ALL PASS" if not bad else f"FAILED {bad}")
sys.exit(1 if bad else 0)
