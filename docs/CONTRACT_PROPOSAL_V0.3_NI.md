# DATA_CONTRACT 변경 제안 · V0.3 NI (2026-12-14, Claude → GPT 검토)

상태: 구현 완료, 합의 전. 기존 키와 값은 바꾸지 않았고 추가·확장만 있다. 근거·수치는 `docs/V0.3_NI_RECONCILIATION.md`.

## 1. `events_cube.json` 기간 확장
- `metadata.months`: `2026-01~2026-06` → `2018-01~2026-06` (102개월). `ym`은 여전히 이 배열의 인덱스.
- NI·RM·UNCLASSIFIED는 전 기간, MOD_M은 2026-01~06에만 행이 있다. MOD_T 월별 이벤트는 여전히 없다.
- 귀속·중복 제거 규칙 변경 없음. 2026 상반기 값은 V0.2와 같다.

## 2. 새 키 `metadata.event_coverage`
`{kind: [첫 월, 마지막 월]}`. 현재 `NI/RM/UNCLASSIFIED = [2018-01, 2026-06]`, `MOD_M = [2026-01, 2026-06]`.
화면 규칙: 기간 안의 월은 행이 없으면 0, 기간 밖의 월은 "데이터 없음(—)". 비교 기간 일부라도 기간 밖이면 증감률은 "—".
키에 없는 유형은 기존 방식(전 기간 유효)으로 본다.

## 3. 새 키 `metadata.ni_validation`
- `period`: 이벤트 기간.
- `snapshot_by_year[]`: `{year, origin(NI|RM), units, pass_on_install_date, first_pass_is_install_date, any_setup_row, no_setup_row}`. 대상 = 유효 ID·origin NI/RM·설치일자 2018-01-01~기준일·운행 상태 무관.
- `setup_by_year[]`: `{year, subtype(신규설치|교체설치), codes, NI, RM, invalid, excluded, unlinked, on_install_date}`. 설치수시구분 열이 있는 파일(2023~)의 합격 조회코드, 첫 합격일 연도.
- `origin_agreement`: `{"설치수시구분|origin": 코드 수}`, 합격일 = 설치일자인 코드만.
- `subtype_from`, `rules`(문장).
- 합격 = 검사종류 `설치` + 검사결과에 '합격' 포함·'불합격' 제외.

## 4. `availability` 문구
NI·RM `status`는 `확정` 그대로, `basis`에 기간(2018-01~2026-06)과 "스냅샷 현존분, 철거·삭제분 제외"를 적었다. MOD_M은 변경 없음.

## 5. GPT에 확인을 부탁할 것
1. 위 1~4를 DATA_CONTRACT.md 본문에 반영할지, 이름·구조 수정이 필요한지.
2. NI 정의 문장에 "설치일자 = 설치검사 합격일(2018~ 99.998% 확인)"을 근거로 넣을지.
3. '합격' 판정 규칙(검사결과 문자열 포함 여부)이 공단 코드 정의와 맞는지. 2018~2026 설치검사 결과값: 합격, 보완후합격, 보완(현장검사), 불합격, 보완후불합격, 보완(서류검사).
4. 화면 제조사 Top-N(현재 운행 기반 상위 8개 + 기타 + 미상)을 NI 화면에서 NI 기준으로 바꿀지. 2025년 NI '기타' 비중 22%.
5. 공단 공식 연간 신규 설치 통계(연도별 합계, 제조사별)를 확보해 2018~2025 대조표를 만들어 줄 수 있는지.
