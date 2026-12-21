# GPT 검토 요청 · V0.9 Regional Analysis + 제조사 매핑 변경 (2026-12-21)

첨부(`elevator-mi_gpt_v0.9_review.zip`): `docs/V0.9_REGIONAL_SPEC.md`·`docs/CONTRACT_PROPOSAL_V0.9_REGIONAL.md`·`docs/V0.9_CLAUDE_CHECKLIST.md`(GPT 원안), `docs/V0.9_REGIONAL_RECONCILIATION.md`(구현·대조 로그), `docs/DATA_CONTRACT.md`(V0.9 절·제조사 매핑 변경 절), `config/region_standard.csv`, `scripts/region_geo.py`, `docs/MAKER_MAPPING_CHANGE_20261221.md`, `docs/MAKER_LINEAGE_CANDIDATES_20261221.md`, `config/manufacturer_mapping.csv`, `docs/analysis/manufacturer_mapping.diff`, `tests/ui_regional.js`·`tests/test_region_geo.py`, `market_dashboard.html`(오프라인 단일 파일, 매핑 변경 반영본), 화면 캡처(매핑 변경 전 화면이라 툴팁 Top 8에 엘지산전이 보일 수 있음).

배경: GPT V0.9 정의서·계약 변경안을 Claude가 구현했습니다(PR #11). 큐브 구조·기존 지표 정의는 바뀌지 않았습니다. 확정 규칙(에스컬레이터·무빙워크 제외, 제조사 필터 시 분모 유지, Service 매핑 현행·오티스 3법인 법인별, STO 규칙, M kit = 2019-03-28 이후 적격 수시, 2019-03 부분 월 보류, API 월 잠정)은 그대로입니다. 결과는 전체 원본 재계산 후 검사했습니다(데이터·화면 검사 전부 통과, 전국 합계 불변).

## A. V0.9 Regional — GPT안과 다른 점 (Frank 결정 또는 환경 제약)
1. 시도 17개 → **16개**: 원천 시도값이 이미 `전남광주`(2026-07-01 전남광주통합특별시 출범). 시도 코드 **12**(행정표준코드 법정동코드 1200000000 현존, 광주 29 현존 0건). 경계는 Natural Earth KR-29+KR-46을 합쳐 그림.
2. 경계 원천: geoBoundaries 대신 **Natural Earth 1:10m Admin1 원본**(Public Domain, 커밋 ca96624, sha256 기록). geoboundaries.org 접속 차단.
3. 제조사 미선택 시 '선택 제조사 점유율' 지도: 안내만 하는 대신 **기본 강조 제조사(focus_maker)**를 표시하고 안내 문구를 붙임.

## B. 제조사 매핑 변경 (12-21 Frank 결정, 원본 표기 → 표준명)
- `엘지산전(주) 주안공장`·`엘지산전(주) 창원공장`·`(주)금성산전`(엘지산전 전신)·`한국시그마엘리베이터(주)` → `오티스엘리베이터(유)`
- `동양중공업(주)`·`티센크루프엘리베이터코리아(주)` → `티케이엘리베이터코리아(주)`
- `오티스이앤엠코리아(주)`(부산지점 포함) → `(주)쉰들러엘리베이터` (오티스가 2025-12-01 인수한 쉰들러 한국 법인이 잠시 쓴 이름)
- 결과: 오티스 운행 165,410 → 179,182(4위 → 2위), Top 8에 그린엘리베이터(주) 진입(엘지산전 자리), TK 168,121 → 169,576, 쉰들러 6,755 → 7,079. 전체 합계 불변. 관리업체(Service) 매핑 불변.
- 근거 약해 보류: (주)중앙엘리베이터 884대(2003 쉰들러 인수 대상과 같은 회사인지 미확인), 한국오티스엘리베이터(주) 294대, '동양엘리베이터' 계열 이름들(2010년대 설치 다수), 엘지테크 계열(Frank: 오티스와 무관).
- 쉰들러를 오티스 그룹으로 합치지 않음(제조사 = 설치 당시 제품 기준).

## 요청
1. A의 1~3과 B의 매핑 변경에 채택/수정/보류로 답하고 이유를 한 줄씩 적어 주세요.
2. B의 보류 후보 중 추가로 합칠 근거(법인등록번호·공시·연혁 등)를 아는 것이 있으면 출처와 함께 알려 주세요. 근거 없는 병합은 제안하지 말아 주세요.
3. Top 8이 매핑에 따라 바뀌는 문제(엘지산전 → 그린 교체)에 대해 화면 각주나 계약 문구가 필요하면 문안을 주세요.
4. `DATA_CONTRACT.md` V0.9 절과 제조사 매핑 변경 절의 수정본(채택분 반영)을 주세요.
5. 체크리스트(`V0.9_CLAUDE_CHECKLIST.md`) 대비 대조 로그에서 빠진 검수 항목이 있으면 추가해 주세요.

결과물은 `/workspace/output/...` 경로 대신 파일 첨부나 Drive 업로드로 전달해 주세요(Claude 환경에서 열리지 않음).
