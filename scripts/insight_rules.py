"""V0.8 Market Signals 임계값: config/market_rules.json 의 insight_rules 를 검증해 metadata 용 dict로 돌려준다.

- 단일 원천 = config/market_rules.json insight_rules (GPT V0.8 검토, 2026-12-15)
- 알려진 키만, 숫자는 타입·범위 확인, 배열(exclude_makers)은 통째로 교체. 틀리면 ValueError로 빌드를 멈춘다
- 설정이 없으면 None → 화면은 src/insights.js 기본값 사용
"""
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SCHEMA = {
    "market": {"min_base": (0, 1e7), "growth_pct": (0, 1000)},
    "segment": {"min_base": (0, 1e7), "growth_pct": (0, 1000), "top": (1, 50)},
    "region": {"min_base": (0, 1e7), "growth_pct": (0, 1000), "top": (1, 50)},
    "share": {"min_market": (0, 1e7), "pp": (0, 100), "top": (1, 50)},
    "share_segment": {"min_market": (0, 1e7), "pp": (0, 100), "top": (1, 50)},
    "quality": {"share_pct": (0, 100), "rise_pp": (0, 100), "unclassified_pct": (0, 100)},
}


def validate(rules):
    if not isinstance(rules, dict):
        raise ValueError("insight_rules는 객체여야 합니다")
    out = {}
    errs = []
    for k, v in rules.items():
        if k == "note":
            continue
        if k == "version":
            if not isinstance(v, str) or not v:
                errs.append("version은 문자열")
            else:
                out[k] = v
        elif k == "exclude_makers":
            if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
                errs.append("exclude_makers는 문자열 배열")
            else:
                out[k] = list(v)
        elif k in SCHEMA:
            if not isinstance(v, dict):
                errs.append(f"{k}는 객체")
                continue
            sec = {}
            for kk, vv in v.items():
                rg = SCHEMA[k].get(kk)
                if rg is None:
                    errs.append(f"{k}.{kk} 알 수 없는 키")
                elif isinstance(vv, bool) or not isinstance(vv, (int, float)) or not (rg[0] <= vv <= rg[1]):
                    errs.append(f"{k}.{kk}={vv!r} 범위 {rg}")
                elif kk == "top" and int(vv) != vv:
                    errs.append(f"{k}.top은 정수")
                else:
                    sec[kk] = vv
            out[k] = sec
        else:
            errs.append(f"{k} 알 수 없는 키")
    if "version" not in out:
        errs.append("version 필요")
    if errs:
        raise ValueError("insight_rules 검증 실패: " + "; ".join(errs))
    return out


def load(path=None):
    path = path or os.path.join(ROOT, "config", "market_rules.json")
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        rules = json.load(f).get("insight_rules")
    return None if rules is None else validate(rules)
