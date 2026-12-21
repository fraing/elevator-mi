# Elevator Market Intelligence

국내 승강기 시장(NI·MOD·Service) 분석 대시보드. 현재 **V0.3 실데이터 · NI 시장 상세** (공공데이터포털 설치 현황 20260630 + 검사 결과 2018~2026 상반기 13개 파일). NI·RM 월별 실적은 2018-01부터, M kit 월별은 2026 상반기. 잠재 RM·MOD와 T kit는 공개 이력 기준 추정.

## 보기
`dist/market_dashboard.html`을 더블클릭한다. 설치나 인터넷이 필요 없다.

## 사내 배포용 ZIP
관리자 PC 화면(`start_dashboard.bat`)의 **[배포용 ZIP 만들기]** 또는 `py scripts\make_deploy_zip.py` → `deploy\승강기대시보드_YYYYMMDD.zip`.
업데이트·ZIP 버튼을 뺀 HTML 하나가 들어 있다. 사내 배포 프로그램에 직접 올린다.

## 다시 만들기
```
pip install -r requirements.txt
python scripts/build_live_data.py --install data/raw/<설치 ZIP> --inspect data/raw/승강기_검사_결과_2*.csv   # LIVE (검사 CSV 여러 개)
# 또는 python scripts/make_demo_data.py   # DEMO
python tests/test_v02_reconcile.py   # 규칙·대조 검사
python scripts/build_html.py       # dist/market_dashboard.html
```

## 구조
- `src/` 화면 (index.html, style.css, app.js)
- `vendor/` Apache ECharts 6.1 (Apache-2.0)
- `data/public/` 화면이 읽는 집계 JSON (형식: `docs/DATA_CONTRACT.md`)
- `scripts/` 데이터 생성·빌드
- `tests/` 화면 일관성 검사
- `HANDOFF.md` 현재 상태와 다음 작업

원천 데이터(`data/raw/`), 정제 데이터(`data/processed/`), API 키, 폰트 파일은 저장소에 넣지 않는다.
