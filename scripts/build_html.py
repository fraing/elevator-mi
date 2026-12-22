"""src/ 의 HTML·CSS·JS, vendor/ 의 ECharts, data/public/ 의 JSON을 하나로 묶어
dist/market_dashboard.html 을 만든다. 결과 파일은 더블클릭으로 오프라인 실행된다.

실행: python scripts/build_html.py
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import insight_rules  # noqa: E402
import region_geo  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(*p):
    with open(os.path.join(ROOT, *p), encoding="utf-8") as f:
        return f.read()


def main():
    meta = json.loads(read("data", "public", "metadata.json"))
    # V0.8: Market Signals 임계값 = config/market_rules.json insight_rules (검증 후 metadata에 싣는다)
    rules = insight_rules.load()
    if rules is not None:
        meta["insight_rules"] = rules
    # V0.9: 시도 표준 교차표(metadata.region_standard) + 지도 경계(EMI_GEO). 큐브의 region 인덱스·라벨은 그대로
    region_std, geo = region_geo.build(meta["dims"]["region"])
    meta["region_standard"] = region_std
    data = {
        "metadata": meta,
        "events": json.loads(read("data", "public", "events_cube.json")),
        "base": json.loads(read("data", "public", "base_cube.json")),
    }
    data_js = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    html = read("src", "index.html")
    for marker, content in [
        ("/*__CSS__*/", read("src", "style.css")),
        ("/*__ECHARTS__*/", read("vendor", "echarts.min.js").replace("</script", "<\\/script")),
        ("/*__DATA__*/", data_js),
        ("/*__GEO__*/", json.dumps(geo, ensure_ascii=False, separators=(",", ":"))),
        ("/*__INSIGHTS__*/", read("src", "insights.js")),
        ("/*__APP__*/", read("src", "app.js")),
    ]:
        assert html.count(marker) == 1, marker
        html = html.replace(marker, content, 1)
    os.makedirs(os.path.join(ROOT, "dist"), exist_ok=True)
    out = os.path.join(ROOT, "dist", "market_dashboard.html")
    with open(out, "w", encoding="utf-8") as f:
        f.write(html)
    print(out, f"{os.path.getsize(out) / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
