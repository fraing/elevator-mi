# GPT 검토 요청 · V0.8 자동 인사이트 (Market Signals) (2026-12-15)

첨부: `docs/CONTRACT_PROPOSAL_V0.8_INSIGHTS.md`, `src/insights.js`(규칙 엔진, 임계값 `DEFAULT_RULES`), `docs/analysis/market_signals_samples.csv`(현재 데이터 4개 기간 결과), `docs/DATA_CONTRACT.md`, `tests/test_insights.js`, `tests/ui_signals.js`, 화면 캡처(Market Signals·Overview).

배경: 가이드북 V0.8 = 유료 AI 없이 규칙(기준 기간·임계값)으로 증감률·M/S 변화·데이터 품질을 문장으로 요약하고 분석 근거 화면으로 연결. Claude가 화면과 같은 필터·집계로 구현했고 큐브·기존 지표 값은 바뀌지 않았습니다. 확정 규칙(에스컬레이터·무빙워크 제외, 제조사 필터 시 분모 유지, 익명 제조사 임의 매핑 금지, Service 매핑 현행, STO 규칙, M kit = 2019-03-28 이후 적격 수시)은 그대로입니다.

요청:
1. 변경안 4절 질문 1~7에 채택/수정/보류로 답하고 이유를 한 줄씩 적어 주세요. 임계값을 바꾸면 `DEFAULT_RULES`와 같은 키 구조(JSON)로 주세요.
2. 샘플 CSV에서 오해 소지가 있는 문장(예: 잠정 월 감소, 표본이 작은 지역의 큰 증감률, 세그먼트 내 M/S)을 골라 대체 문안이나 제외 규칙을 주세요.
3. 채택분을 `DATA_CONTRACT.md` 'V0.8 자동 인사이트' 절로 넣은 수정본을 주세요(신호 구분·조건·문장 형식·잠정·제외 규칙·검수 기준).
4. 빠진 검수 항목이 있으면 추가해 주세요.

결과물은 `/workspace/output/...` 경로 대신 파일 첨부나 Drive 업로드로 전달해 주세요(Claude 환경에서 열리지 않음).
