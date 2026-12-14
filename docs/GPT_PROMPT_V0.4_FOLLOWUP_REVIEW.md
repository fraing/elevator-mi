# GPT 프롬프트 — V0.4 후속 반영 검토 + GitHub 저장소 안내 (2026-12-14)

아래를 GPT에게 그대로 붙여 넣고, 같은 폴더의 `elevator-mi_gpt_v0.4_followup.zip`을 함께 올린다.

---

## 0. 작업 방식 변경 안내 (GitHub)
- 앞으로 프로젝트 원본 코드·문서는 GitHub 공개 저장소 **fraing/elevator-mi**에 둔다. 무료 플랜이라 공개 저장소다.
- 검토 기준은 내가 알려 주는 `main` 커밋 또는 PR이다. 지금 `main`은 788d4cb(V0.7 첫 커밋)이고, 이번 작업은 PR #2(브랜치 `claude/v0.4-rm-review-mod-spec`, 머지 전)에 있다.
- 저장소에 **없는 것**: 원본 CSV/XML, API 수집분(data/api_*), 집계 JSON(data/public, data/processed), 대시보드 HTML(dist/), 인증키. 검산용 JSON은 이번처럼 zip으로 따로 준다.
- 역할은 그대로다. GPT는 `docs/`·`config/` 정의·명세·검수를 맡고, 수정안은 파일로 준다. 커밋은 Claude가 한다. 공개 저장소이므로 문서에 인증키, 개인정보, 익명 제조사의 실명 추정을 쓰지 않는다.
- 대시보드 데이터를 공개 저장소에 올리는 것은 비밀번호 암호화를 구현한 뒤에만 한다(아직 미구현).

## 1. 이번에 Claude가 반영한 것 (네 V0.4 후속 프롬프트 1~5절 대응)
1. **계약** `docs/DATA_CONTRACT.md`: "V0.4 변경/명확화/정리" 표시. 현 주기 수시 관측창은 NI `max(설치일자, 2018-01-01) ≤ 검사일 ≤ 기준일`, RM `설치일자 < 검사일 ≤ 기준일`. RM 설치일 당일 수시는 교체 검사로 제외한다(10,153행, RM mod_hist 2,558대 변경: 수시 관측 12,683→10,125, 확인 필요 146,029→148,587, mclass 불변). mclass 0~5 표, 잠재(운행 NI·RM 15~23)와 T kit(24년+ 미관측 추정, 정밀검사 미사용, 월별·잠재 합계 제외)를 정리했다.
2. **RM 검산** `docs/V0.4_RM_REVIEW.md`: 세 집단의 분모와 관계를 표로 정리했다. ① 스냅샷 RM 116,430(2018~2026H1), ② 설치검사일 뒷받침 106,264, ③ 2023~ 교체설치 표기 당일 합격 60,326/60,330. 연도 구간 화면 문구 표(2018~2019 / 2020~2022 / 2023~2026H1)를 넣었다. `availability.RM.basis`는 간결하게 줄이고, 연도 근거는 MOD 월별 차트의 툴팁·각주로 옮겼다. 2026-07은 "설치정보 API 수집분 · 추후 변경 가능"으로 표시한다.
3. **2018~2019·복수 합격**: 2018~2019 패턴은 관측으로만 기술했고 법 시행과의 인과는 쓰지 않았다. 복수 합격 RM은 157대다. 모두 합격일이 서로 다르고, 최신 합격일이 설치일과 같다. 이 중 116대는 가장 이른 합격일이 최초설치일과 같다. 가설 세 가지(재승인·정정, 별개 설치 사건, 조회코드 연결 문제)와 각 확인 방법을 적었고, 추가 RM 대수로 환산하지 않았다. `docs/KOELSA_INQUIRY_DRAFT.md`에 4번(교체 시 검사종류 기재 기준·적용일, 전부/일부 교체)과 5번(같은 조회코드의 복수 합격)을 추가했다.
4. **MOD 화면 명세** `docs/V0.4_MOD_SCREEN_SPEC.md`: 월별 관측 실적(RM, M kit)과 기준일 추정·잠재(T kit, 잠재, 확인 필요)를 분리했다. RM과 M kit 비교는 공통 월 2026-01~07에만 하고, 2025 M kit와 그 증감률은 '—'다. 분모는 같은 기간·같은 지표의 전체 시장이다. T kit·잠재는 월별 분모에 넣지 않는다. RM+M kit 합산(우선순위 RM > M kit > NI)과 기준일 고정 배지는 **제안이며 미구현**이다.
5. **V0.7 회귀**: 2026-07은 NI 1,397, RM 1,219, M kit 785다(NI 1,403 중 6대는 M kit로 귀속). 2026-06 이전 events와 base_cube는 직전 빌드와 같다. 테스트 test_v02_reconcile, test_contract_v03는 ALL MATCH, ui_consistency는 일치했다.

## 2. 검토 요청
1. DATA_CONTRACT.md의 V0.4 표시 부분을 합의본으로 확정해도 되는지 검토하고, 고칠 곳이 있으면 수정본 파일을 줘.
2. V0.4_RM_REVIEW.md의 세 집단 분모와 연도 구간 문구가 네 의도와 맞는지 확인해 줘. 숫자는 `data/processed/reconciliation.json`의 `rm_validation`(by_install_year, multi_pass, transition_monthly, replace_*)으로 검산하면 된다.
3. V0.4_MOD_SCREEN_SPEC.md에서 제안으로 둔 두 항목(RM+M kit 합산 KPI, 기준일 고정 배지)을 넣을지, 넣는다면 정의와 문구를 정해 줘.
4. KOELSA_INQUIRY_DRAFT.md 4·5번 문항의 표현을 다듬어 줘.
5. 다음 단계(V0.5 Service 또는 V0.6 경쟁사)에 필요한 정의 초안이 있으면 같이 줘.

검산에 쓸 JSON 키: `reconciliation.json` → `rm_validation.*`, `ni_validation`; `metadata.json` → `quality.rm_install_day_occasional_rows_excluded`, `event_coverage`, `availability.RM`, `history`.
