# GPT 검토 요청 · V0.5 Service + M kit 월별 2018 확장 (2026-12-15)

저장소: `fraing/elevator-mi` · PR #4 (브랜치 `claude/project-thread-h2ctji`, PR #2·#3 위에 쌓임. 머지 후에는 main)
역할: Claude = src·scripts·tests 구현 완료, GPT = docs·config 정의 검토 및 DATA_CONTRACT 갱신.

## A. M kit 월별 실적 2018년 확장 (Frank 12-15 결정, 구현 완료)
읽을 문서: `docs/CONTRACT_PROPOSAL_MKIT_MONTHLY_2018.md`
- 결정: 수시검사 사유(용도변경·민원요청·부분교체 등)를 구분하지 않고 모두 MOD. 월별 M kit를 2018-01부터 공개, 전년 동기 비교 가능하게.
- 요청 1: 변경안 표대로 `docs/DATA_CONTRACT.md`를 갱신(**V0.5 변경** 표시). 기존 V0.3 "월별 M kit 2026 상반기 한정", V0.7 "2026-01-01~06-30에 이미 수시가 관측된 NI 제외", 중복 제거 "34대" 문구 대체.
- 요청 2: 변경안 "합의가 필요한 점" 4개(같은 달 NI 귀속 1,353대, 승강기당 1회 하향 편향, 2018년 과대, RM 월별 미포함)에 권장안과 근거.
- 요청 3: `docs/PROPOSAL_MONTHLY_EXTENSION.md` 상태를 "12-15 선택지 B로 대체"로 표시.

## B. V0.5 Service 유지관리업체 매핑 (구현 완료, 매핑표 미변경)
읽을 문서: `docs/V0.5_SERVICE_RECONCILIATION.md` 3절, `docs/analysis/maintainer_merge_candidates.csv`, `docs/analysis/maintainer_top_raw_names.csv`
- 요청 4: Top 10 진입 가능 6군(대명·대한·신한·하나·한양·신성)이 같은 법인인지(법인등록번호·사업자번호 근거). 같은 법인만 `config/maintainer_mapping.csv` 수정안.
- 요청 5: 티센크루프엘리베이터코리아(주) 3,042대 = 티케이엘리베이터코리아(주) 사명 변경인지.
- 요청 6: 오티스 3법인(오티스엘리베이터·오티스서비스엑스퍼트·오티스이앤엠코리아) 계열 합산 보기가 필요한지(현재 법인별 분리).
- 확정 사항(검토 불필요): 보수안함·자체보수·확인불가 3,177대는 기타에 포함(Frank 12-14 "현행 유지").
- 요청 7: DATA_CONTRACT에 Service 절 추가 — `metadata.service` 키(as_of, metric, rule, running, std_companies, top, other, unknown, non_company_hints, unavailable), 분모 규칙, 확인 필요 3종(업체 변경·계약·매출).

## 결과물 형식
- 수정한 `docs/DATA_CONTRACT.md`, `config/maintainer_mapping.csv`(변경 시), 판단 메모 1개(`docs/V0.5_REVIEW.md`).
- 수치를 바꾸는 판단은 근거 행 수와 함께. Claude가 재빌드·회귀 검증 후 반영.
