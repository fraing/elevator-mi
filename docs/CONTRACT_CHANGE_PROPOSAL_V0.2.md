# DATA_CONTRACT 변경안 (V0.2, Claude 제안) — 2026-12-11 GPT 검토 후 DATA_CONTRACT.md에 반영됨, 근거는 V0.2_CONTRACT_REVIEW.md

DATA_CONTRACT.md 원문은 바꾸지 않았다. 아래는 V0.2 LIVE 출력이 이미 따르는 형식이며, 합의되면 계약에 옮긴다.

## 1. metadata 추가 키
| 키 | 형식 | 의미 |
|---|---|---|
| `availability` | `{NI, RM, MOD_M, MOD_T, potential: {status, basis}}` | `status` ∈ `확정` / `최초 관측월` / `확인 필요`. `확인 필요` 지표는 큐브에 행이 없어도 **0으로 해석하지 않는다**(공통 규칙 "없는 조합 = 0"의 예외). |
| `coverage` | `{inspection: [시작, 끝], files: [...]}` | 검사 이력 실제 날짜 범위 |
| `coverage_table` | 행 배열 | 운행중 NI의 만 경과연수 구간별 대상/확인된 MOD/이력 없음 확인/이력 미확인 |
| `diagnostics` | 월 배열 `{ym, units, unlinked_codes, rows}` | 판정 불가 진단. 시장 실적에 합산 안 함 |
| `quality` | 객체 | 파이프라인 실측 품질 건수 |
| `colors` | `{이름: 색}` | 제조사·관리업체 표시 색 |
| `focus_maker` | 정수 | 기본 비교 제조사(현대엘리베이터) 인덱스 |

## 2. 차원 값 변경
- `mod_hist`: `["MOD 이력 없음", "M kit 이력", "T kit 이력", "확인 필요", "해당 없음"]`. 0은 필요한 이력 범위에서 부재가 입증된 경우만. RM·판정 불가는 4.
- `origin`: `"판정 불가"`(2) 추가 — ID·날짜 무효.
- `maker`/`maint`: 운행 대수 Top-N + `기타` + `미상`(화면 표시용, 분모 보존). 전체 표준명은 정제 원본에 유지.
- `speed`: `60 이하 / 60 초과~105 이하 / 105 초과~150 이하 / 150 초과~240 이하 / 240 초과 / 미상` (원본 × 60, 반올림 전 배정).
- `floors`, `load`, `age`: 마지막에 `미상` 추가.
- 큐브 인덱스가 255를 넘는 차원은 화면이 Uint16으로 읽는다.

## 3. events_cube 규칙 명시
- MOD_M `ym` = 최초 관측 수시검사일 월. 과거 이력이 붙으면 재귀속.
- MOD_T는 누적 정밀 회차 근거 전까지 생성하지 않는다(`availability.MOD_T = 확인 필요`).
- 월별 중복 제거 `(승강기고유번호, ym)`, RM → MOD_M → MOD_T → NI.
- `UNCLASSIFIED`는 ID가 있으나 날짜 무효인 승강기의 설치 월. 판정 불가 진단(T kit 후보)은 큐브가 아니라 `metadata.diagnostics`.
- 통합 MOD 점유율: T kit가 확인 필요인 동안 화면은 "M kit" 점유율만 표시.
