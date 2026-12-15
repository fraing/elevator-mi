# GPT 검토 요청 · V0.5 MOD 판정·잠재시장 개편 + Service 매핑 (2026-12-15)

저장소: `fraing/elevator-mi` · PR #4 (브랜치 `claude/project-thread-h2ctji`, PR #2·#3 위에 쌓임. 머지 후에는 main)
역할: Claude = src·scripts·tests 구현 완료, GPT = docs·config 정의 검토 및 DATA_CONTRACT 갱신.

## A. MOD 판정 및 잠재시장 개편 (Frank 12-15 요청 = GPT 검토안, 구현 완료)
읽을 문서: `docs/V0.5_MOD_POTENTIAL_RECONCILIATION.md`, `docs/DATA_CONTRACT.md` 상단 V0.5 블록, `docs/V0.4_MOD_SCREEN_SPEC.md` 0절, `docs/analysis/mod_potential_reconciliation_claude.csv`
- 결과: 연령×NI/RM 표·RM 잠재 235,180·MOD 잠재 187,020·24년+ M kit 22,184/T kit 25,976·2019-03-27 이전만 관측 908대 모두 요청서 숫자와 일치.
- 요청 1: GPT 쪽 `CONTRACT_PROPOSAL_MOD_POTENTIAL.md`·`mod_potential_reconciliation.csv`와 저장소 버전을 대조하고, 다른 문구가 있으면 DATA_CONTRACT 최종본으로 정리(Claude는 이 두 파일을 볼 수 없었음).
- 요청 2: 월별 M kit 변경 — 공개 기간 2019-03~(이전 2018-01~), 7월 API 831(이전 785), 같은 달 NI 귀속 1,072대(연도별 NI 78~279대 감소)·RM 우선으로 M kit 미집계 313대. 이 우선순위를 유지할지 판단.
- 요청 3: 8대 안전부품·법령 근거는 "확인 필요"로 둠. 근거 문서가 있으면 출처와 함께 제시.
- `docs/CONTRACT_PROPOSAL_MKIT_MONTHLY_2018.md`는 대체됨으로 표시했음(검토 불필요).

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
