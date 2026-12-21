# HANDOFF

## 현재 상태 (2026-12-21, Claude) · 사내 배포용 ZIP 만들기
- Frank 12-21: 회사는 사내 배포 프로그램(회사 메일 인증, ZIP 직접 업로드)을 쓴다. 업로드는 자동화하지 않는다. 배포본에는 [업데이트]·[배포용 ZIP 만들기] 버튼이 둘 다 없어야 한다. 오픈API 키는 Frank 기존 키 그대로
- `scripts/make_deploy_zip.py`: `dist/market_dashboard.html`에서 `app.js`의 `/*__ADMIN_ONLY_BEGIN__*/~/*__ADMIN_ONLY_END__*/`(두 버튼·로컬 서버 호출) 구간을 빈 `initUpdater()`로, `<div id="updater">`를 제거 → 흔적·인증키 값 검사 → `deploy/승강기대시보드_YYYYMMDD.zip`(안 파일 `market_dashboard.html`, 같은 날 재생성은 `_2`). `deploy/`는 저장소 제외
- `serve.py`: [배포용 ZIP 만들기] 버튼 = `POST /api/deploy_zip`(토큰 필요, 업데이트 중 거절, Windows는 탐색기로 위치 열기), status에 `last_zip`
- 관리자 전용 코드를 `app.js`에 추가할 때는 반드시 ADMIN_ONLY 구간 안에 둔다(밖에 두면 배포본에 남거나 검사에서 ZIP이 거절됨)
- 검증: `python tests/test_deploy_zip.py` ALL PASS

## 현재 상태 (2026-12-15 오후 5, Claude) · GPT V0.8 검토 반영
- GPT `docs/V0.8_REVIEW.md` + `docs/DATA_CONTRACT.md` 수정본('V0.8 자동 인사이트 · Market Signals' 절) 채택. 임계값 수치는 그대로
- 엔진(`src/insights.js`): 잠정 = 당기 또는 비교에 API 월, 확정 증가·감소 KPI와 잠정 건수 분리 · 선택 제조사 고정은 별도 카드(표시 집합·순서·건수·상한 불변, 상한 밖이면 "기준 충족 · 상한 밖") · 후보/표시/상한 제외 건수 · 정렬 구분 → 절대 대수(점유율은 절대 %p) → id · 품질 비중형/상승형 구분 · 덮어쓰기 값 검증
- 화면(`app.js`): M kit 2019-03 부분 월이 당기·비교 어느 쪽에 있어도 보류, 자료 없는 지표 유형별 안내, 문안 대수 먼저·점유율 상승/하락, 분자/분모 줄, 근거 보기 = 화면 + 기간·비교·필터, CSV에 분자·분모·절대 변화·잠정·사유
- 설정: `config/market_rules.json` `insight_rules`(단일 원천) → `scripts/insight_rules.py` 검증(틀리면 빌드 중단) → `build_html.py`가 `metadata.insight_rules`로 싣는다
- 검증: test_insights.js(선택 고정 불변·잠정·보류·품질·설정 검증·동률 포함) ALL PASS, ui_signals.js(부분 월 4종·링크·CSV 열·잠정 포함) ALL MATCH, test_insight_rules.py ALL PASS, 기존 UI·serve·weekly 통과

## 현재 상태 (2026-12-15 저녁 2, Claude) · V0.8 자동 인사이트 (Market Signals)
- 가이드북 Part 8/02·로드맵 V0.8: 규칙 기반(유료 AI 미사용) 증감률·M/S 변화·데이터 품질 신호. 큐브·metadata·기존 지표 값 불변
- `src/insights.js` 규칙 엔진(`EMI_INSIGHTS.buildSignals`, Node 공용) + `app.js signalFacts()`(화면과 같은 필터·agg) → 새 메뉴 `Market Signals`(전체 목록·판정 규칙·CSV) + Overview 요약 카드 6건, 각 신호 "근거 보기" = 해당 화면·필터 이동
- `build_html.py`에 `/*__INSIGHTS__*/` 자리(src/index.html) 추가. 임계값은 `metadata.insight_rules`로 덮어쓰기 가능(현재 없음 = 초안 기본값)
- 계약 변경안(GPT 합의 전) `docs/CONTRACT_PROPOSAL_V0.8_INSIGHTS.md`, 프롬프트 `docs/GPT_PROMPT_V0.8_REVIEW.md`, 샘플 `docs/analysis/market_signals_samples.csv`
- 검증: `node tests/test_insights.js`(경계값 등 단위), `node tests/ui_signals.js`(신호 숫자 = 원본 큐브 독립 재계산, 필터 7종) ALL, 기존 ui_consistency·ui_segment·ui_service·ui_v06, test_serve·test_weekly_update 통과

## 현재 상태 (2026-12-15 저녁, Claude) · V0.7 자동수집 준비 (예약 실행 없음)
- Frank 12-15 결정: 주간 재계산 = PC 증분 계산, 새 기준일 설치현황 파일이 나와도 이전 파일 보관, 자동 실행 시작 시점은 Frank가 지정
- `scripts/api_layer.py`(표준 라이브러리만): API 월 이벤트·metadata 문구 계산. `build_live_data.py`도 이 모듈을 호출(기존 pandas API 함수 삭제). 결과는 이전 빌드와 바이트 단위 같음(+ `metadata.api_through`)
- `build_live_data.py --export-ref data/ref`: PC용 기준 색인. `python scripts/api_layer.py apply --ref data/ref --api-install … --api-inspect … --api-end 2026-07-31 --out data/public` = 전체 빌드와 같은 결과(12초)
- `scripts/weekly_update.py`(수집→검증→재계산→HTML→Drive, 실패 시 유지, 21일 초과 소급은 --allow-backfill), `scripts/serve.py` + `start_dashboard.bat`(127.0.0.1 전용, 실행 토큰, [업데이트] 버튼), `scripts/raw_registry.py`(원천 파일 보관 목록)
- 재빌드: 아래 V0.7 명령 + `--export-ref data/ref`
- 검증: test_api_layer(전체 빌드 = 증분 계산), test_weekly_update, test_serve, 기존 테스트·UI 테스트 전부 통과

## 현재 상태 (2026-12-15 오후 4, Claude) · GPT V0.6 검수 반영
- GPT `docs/V0.6_REVIEW.md` + `docs/DATA_CONTRACT.md` 수정본 채택(bunits 6구간·요약표 강조·과거 이벤트 기준일 호기수 채택, 가정 비교·잠재 표기 수정)
- 화면: Competitor `잠재 M/S` → `공통 잠재 구성비`(화면·CSV), 지표 기준·M kit 제조사 각주, 사용자 조건 비교 설명, 호기수 각주(조건표·연도 추이)를 GPT 문안으로 교체. metadata.notice M kit 문구 V0.5 정의로 수정
- 추가 인수 조건: test_v06_sto.py 경계(2/3대·105/105 초과)·결측·notice, ui_v06.js 층수 상한 시 미상 제외·라벨 일치. ui_v06.js는 DASH_URL로 HTTP 실행 가능
- 검증: 직전 빌드 대비 큐브(bunits 제외) 차이 0, 기존·신규 테스트 전부 통과

## 현재 상태 (2026-12-15 오후 3, Claude) · V0.6 경쟁사·STO
- 정의: GPT 초안 `docs/V0.5_V0.6_DEFINITION_DRAFT.md` V0.6 절 + Frank 12-14 세그먼트 규칙. 세그먼트 판정 결과는 변경 없음
- 파이프라인: 큐브 차원 `bunits`(건물당 호기수 구간 1/2/3~4/5~9/10+/주소 없음, `bseg` 뒤) 추가, `metadata.building_segment.running_bunits_speed`. bunits를 빼면 직전 빌드와 차이 0
- 화면: Segment Analysis 연결(KPI·세그먼트 요약표·STO 조건표 호기수×속도·사용자 조건 비교(가정)·세그먼트×제조사·연도 추이·지역 비중), 필터 `건물당 호기수`. Competitor: 합계 행·Top 8+기타+미상 검산, 공통 잠재·잠재 M/S 열, 지표 기준 각주(M kit 제조사 = 설치 제조사), 히트맵 지표 전환
- 계약 변경안(GPT 합의 전): `docs/CONTRACT_PROPOSAL_V0.6_COMPETITOR_STO.md`, 프롬프트 `docs/GPT_PROMPT_V0.6_REVIEW.md`
- 검증: tests/test_v06_sto.py, tests/ui_v06.js ALL MATCH(STO 규칙 칸 350,274 = STO 운행). 기존 test_v02_reconcile·test_contract_v03(bunits 열 반영)·test_building_segment·test_service·test_mod_boundaries·ui_consistency·ui_segment·ui_service 통과, 콘솔 오류 0
- 결과물 `dist/market_dashboard.html` 13.3MB (base 7.1MB·events 4.9MB JSON). 재빌드 명령은 아래 V0.7 명령 그대로

## 현재 상태 (2026-12-15 오후 2, Claude) · GPT V0.5 검토 반영
- GPT ZIP(DATA_CONTRACT.md, V0.5_REVIEW.md) 채택. MOD 대조 합계 오기 정정(241,079 · 28,083)
- 월별 이벤트 유형별 보존: 중복 제거 키 (고유번호, 월, 유형), 유형 간 귀속 없음. NI +1,072(+7월 6), M kit +313 복원, RM 불변. 월별 연도 NI = 스냅샷 NI
- Service 매핑 현행 유지(6군·티센크루프 보류, 오티스 법인별)
- 상세 `docs/V0.5_MOD_POTENTIAL_RECONCILIATION.md` 4-1절

## 현재 상태 (2026-12-15 오후, Claude) · MOD 판정 및 잠재시장 개편 (V0.5, PR #4)
- Frank 12-15 "MOD 판정 및 잠재시장 개편 요청" 구현. 아래 오전 "2018년 확장" 절을 대체
- M kit 적격 수시 = 2019-03-28 이후(`MKIT_FROM`). 그 전 수시는 원본 보존·판정 미사용(908대 = 15~23년 356 + 24년+ 552). NI는 설치일 당일부터, RM은 교체 다음 날부터. 현 주기 첫 적격일 = M kit 적용 추정일, 월별 M kit = 그 월(최초 관측월)
- 24년+ 관측도 M kit(22,184) + RM 잠재, 24년+ 미관측 = T kit 추정(25,976) + RM 잠재. 15~23 미관측 = RM·MOD 공통 잠재, 확인 필요는 파일 공백일 때만(현재 0). 저장: mclass 6값 + `metadata.mclass_meta`(apply·rm_potential·mod_potential), `metadata.mkit_from`
- 결과: RM 잠재 235,180(NI 218,376/RM 16,804), MOD 잠재 187,020(171,130/15,890). 요청서 표와 전부 일치. 월별 MOD_M 2019-03~, 7월 API M kit 831(6월까지 적격 수시 있던 570 제외, 이전 785). 같은 달 NI 귀속 1,072 · RM 우선 313
- 화면: RM·MOD 탭 KPI RM 잠재·MOD 잠재, NI 기준/RM 기준 잠재 차트 분리(15~17/18~20/21~23 공통, 24년+ 회색 RM 전용), 분류표 origin 전환
- 문서: `docs/V0.5_MOD_POTENTIAL_RECONCILIATION.md`, `docs/analysis/mod_potential_reconciliation_claude.csv`, DATA_CONTRACT 상단 V0.5 블록, `docs/V0.4_MOD_SCREEN_SPEC.md` 0절. GPT 원본 계약안·대조 CSV(/workspace/output/mod-2019/)는 이 환경에서 못 열어 요청서 표와 대조
- 검증: tests/test_mod_boundaries.py(2019-03-27/28, 만 23/24, RM 당일/다음 날) 외 전체 테스트·UI 테스트 ALL MATCH

## (대체됨 → 위 12-15 오후 절) 2026-12-15 오전 · M kit 월별 2018년 확장
- Frank 12-15 결정: 수시 사유 구분 없이 모두 MOD, M kit 월별 2018-01부터(전년 동기 비교). 12-14 "현행 유지" 대체
- 구현: 월별 MOD_M = NI 현 주기 관측창 첫 수시(_hocc) 월, event_coverage MOD_M 2018-01~, API 7월은 2018~ 관측분 제외(785→767), recon monthly_units 전체 월. 화면: RM·MOD 탭 "연도별 RM · M kit 실적"(연간/동기간, 전년 대비)
- 영향: 같은 달 NI 귀속으로 연도별 NI 78~279대 감소(총 1,353), 2026 H1 M kit 5,782→5,238
- 계약 변경안 `docs/CONTRACT_PROPOSAL_MKIT_MONTHLY_2018.md`, GPT 프롬프트 `docs/GPT_PROMPT_V0.5_REVIEW.md` (GPT 합의 전)

## 현재 상태 (2026-12-14 밤, Claude) · V0.5 Service 시장
- 정의: GPT 초안 `docs/V0.5_V0.6_DEFINITION_DRAFT.md` V0.5 절. 기준일 유지관리 대수 = 기준일 운행중 고유번호 1회, 표준 업체명 Top 10 + 기타 + 미상, 분모 = 같은 필터 전체(기타·미상 포함), 제조사 선택은 분모 불변
- 구현: `build_live_data.service_summary()` → `metadata.service`(규칙·Top·기타·미상·업체명 아닌 표기·확인 필요 3종), recon `service`(by_segment, Top 원본 표기). 화면 pageService: KPI 5개, 업체 막대 검산, 자사 관리, 세그먼트별 100% 막대, 지역 히트맵, 표에 세그먼트 열
- 매핑 검토(합의 전, 코드 미반영): `docs/V0.5_SERVICE_RECONCILIATION.md` 3절, `scripts/export_maintainer_review.py` → docs/analysis 두 CSV
- 검증: tests/test_service.py, tests/ui_service.js ALL MATCH. 재빌드 명령은 아래 V0.7 명령 그대로

## 현재 상태 (2026-12-14 저녁, Claude) · 건물용도별 물량 세그먼트 (V0.6·V0.7)
- 세그먼트 `APT / APT外 / STO / 확인 필요` (Frank 12-14 정정 기준): STO = 건물당 호기수 ≤2 그리고 정격속도 ≤105 m/min, 나머지 중 공동주택 = APT, 그 밖 = APT外. 건물 키 = 주소(괄호 제외), 호기수 = 스냅샷 폐지 제외 대수(+API 신규 ID)
- 구현: 매핑 `config/building_segment_mapping.csv`, `build_live_data.building_key()/building_segment()`, 큐브 차원 `bseg`(events·base 끝 열), `metadata.building_segment`, recon `building_segment`
- API 별칭 `기타(육교, 지하도 등)`은 GPT V0.7 검수대로 매핑 안 함(btype 미상 유지, STO 아니면 세그먼트 확인 필요). 큐브는 bseg 빼면 직전 빌드와 차이 0
- 경계값 검산 recon building_segment.boundary_check, 필터 불변은 ui_segment.js(지역 분할 합 = 전체)
- 화면: NI `건물용도별 NI`, RM·MOD `건물용도별 잠재`(세그먼트/상세 용도 전환)·`세그먼트별 RM 실적`, Competitor 히트맵(전환)·`세그먼트별 잠재 × 설치 제조사`, 필터 `건물용도 세그먼트`. 선택 상세는 btype 유지
- 검증: `tests/test_building_segment.py` ALL MATCH(운행중 836,876 = APT 349,774 + APT外 136,824 + STO 350,274 + 확인 필요 4 · 7월 NI 1,397/RM 1,219/M kit 785), `tests/ui_segment.js` ALL MATCH(필터 8종, 콘솔 오류 0), test_v02_reconcile·test_contract_v03(bseg 열 반영)·ui_consistency 일치. 대조표 `docs/BUILDING_SEGMENT_RECONCILIATION.md`
- 재빌드 명령은 아래 V0.7 명령 그대로

## 현재 상태 (2026-12-14 밤, Claude) · V0.4 RM 검수 후속 + MOD 화면 명세
- 계약: `docs/DATA_CONTRACT.md`에 V0.4 변경 표시(NI/RM 정의 명확화, 현 주기 관측창 NI `max(설치일자,2018-01-01)≤검사일≤기준일` · RM `설치일자<검사일≤기준일`, RM 당일 수시 제외 10,153행·2,558대, mclass 0~5, 잠재·T kit 정리). GPT 검토 전
- RM 검수: `docs/V0.4_RM_REVIEW.md` (세 집단 분모 ①스냅샷 RM ②설치검사일 뒷받침 ③교체설치 표기, 연도 구간 문구, 복수 합격 157대 진단·가설·확인 방법). 키 `recon.rm_validation.multi_pass` 추가
- 화면: availability.RM.basis 간결화, RM 연도 근거는 MOD 월별 차트 툴팁·각주(#modRmNote), 2026-07 "설치정보 API 수집분 · 추후 변경 가능"
- MOD 화면 명세: `docs/V0.4_MOD_SCREEN_SPEC.md` (월별 관측 실적 vs 기준일 추정·잠재, 공통 월 2026-01~07, 분모, RM+M kit 합산 우선순위는 제안)
- 공단 문의: `docs/KOELSA_INQUIRY_DRAFT.md` 4·5번 추가
- 검증: test_v02_reconcile ALL MATCH(합성 RM 당일 수시 포함), test_contract_v03 ALL MATCH(RM 제외 10,153·mod_hist 10,125/148,587), ui_consistency 일치·콘솔 오류 0. events/base_cube는 직전 빌드와 동일

## 현재 상태 (2026-12-14 오후, Claude) · V0.7 설치정보 API 7월분 반영
- Frank 지시로 설치정보 API 2026-07 NI·RM을 대시보드에 반영(NI 1,403 · RM 1,219, 프로젝트 범위). 검사 API·M kit·base_cube는 미반영
- 재현: `python scripts/build_live_data.py --install data/raw/승강기_설치_현황_20260630.zip --inspect data/raw/승강기_검사_결과_2*.csv --api-install data/api_staging/install_records.csv.gz --api-end 2026-07-31 --api-inspect data/api_staging/inspect_records.csv.gz && python scripts/build_html.py` (12-14 오후 M kit 7월 추가: 785대, NI 7월 1,403→1,397은 같은 달 M kit 귀속 6대)
- 검증: test_v02_reconcile ALL MATCH, test_contract_v03 ALL MATCH(API 월 인식), ui_consistency 일치, base_cube 반영 전과 동일
- 계약 변경안(GPT 합의 전): `docs/CONTRACT_PROPOSAL_V0.7_API_JULY.md`
- 12-14 저녁 검수 반영: `docs/DATA_CONTRACT.md` V0.7 표시 갱신(GPT 검토 전), 대조·교체 절차·주간 계획 `docs/V0.7_API_JULY_RECONCILIATION.md`. 화면: 상단 기준일(설치 스냅샷 기준일·설치 API 반영 월·검사 이력·API 수집 성공), NI 월별/연도별·RM 월별 카드와 툴팁·Data Management에 7월 원천 표시. availability basis에 API 월 '확정' 의미 추가
- API 수집 원본: Google Drive "승강기 API 주간 수집"(2026/07/W1~W5), 로컬 data/api_staging·api_export (저장소 제외)
- 주간 업데이트는 2027-01 이후 Frank가 시기 지정. 구상: 로컬 서버 + [업데이트] 버튼, GitHub 무료(공개)+암호화 페이지

## 현재 상태 (2026-12-14 오전, Claude) · V0.7 자동수집 1단계 (API 검증 수집기)
- `scripts/api_collect.py` (표준 라이브러리만): probe(1단계 검증) / collect(7일 창·페이지 끝까지·totalCount 대조·이어받기·겹침 재조회) / normalize(내용 해시 중복 제거, 자연키 충돌·스냅샷 연결률) / status. 안내 `API_COLLECT.md`, PC 배포본 `/mnt/project-files/elevator-mi-api.zip`
- 명세 확인(포털 swagger, 12-14): 설치정보 응답에 자료생성일자·운행상태·관리업체·검사결과이력조회코드 없음(국가건물관리번호·건물용도 있음). 안전검사이력 응답에 lastChiefApprDt(자료생성일자)·inspctDe·inspctKindNm·dispWords 있고 설치수시구분·검사차수 없음. 날짜 YYYYMMDD, 예시 번호 2066399/구간 20200901~05
- 이 클라우드 환경은 apis.data.go.kr 접속 차단(프록시 403) → 실제 호출은 Frank PC에서. 오프라인 검사 `tests/test_api_collect.py` ALL PASS
- 다음: Frank PC probe 결과(zip) 받아 판정 → 성공 API만 7월~ 수집, build_live_data 결합(승강기고유번호 기준), 예약 실행


## 현재 상태 (2026-12-14 저녁, Claude) · V0.3 마무리 + V0.4 RM 검증
- 계약: GPT V0.3 `docs/DATA_CONTRACT.md` 반영. 설치검사 합격 = `검사종류 == 설치` & `검사결과 ∈ {합격, 보완후합격}` (기존 문자열 규칙과 534,801행 중 차이 0). LIVE에서 event_coverage에 없는 유형(MOD_T)은 '—'
- 회귀: test_v02_reconcile ALL MATCH(프로젝트·전제품), test_contract_v03 18/18, ui_consistency(기간 밖 '—'·분모 유지 포함), 콘솔 오류 0. events·base 큐브 V0.3과 동일
- V0.4 RM: `docs/V0.4_RM_RECONCILIATION.md`, `docs/analysis/rm_reconciliation_2018_2026h1.csv` (recon `rm_validation`, 내보내기 `scripts/export_rm_reconciliation.py`)
  - 2018 6,633 / 2019 3,063 설치검사 미연결 재현. 거의 전부 설치일 당일 '수시'검사로 기록(2019-04부터 설치검사로 전환, 법 개정 연관은 추정). 조회코드 변경으로 설명 가능한 상한 151/109
  - 2023~2026H1 RM 60,330대 중 60,326대 설치일 당일 '교체설치' 합격 확인
  - 기존 RM 실적 변경 없음
  - 규칙 확정·적용(Frank 12-14): RM 설치일 당일 수시는 MOD 아님(교체 검사), RM 이후 다른 날 수시만 RM 후 MOD. 제외 10,153행, RM mod_hist 2,558대 '수시 관측'→'확인 필요'. mclass·reconciliation 불변
- GPT 인계: `elevator-mi_gpt_v0.4_review.zip` + `docs/GPT_PROMPT_V0.4_REVIEW.md`
- 보류: NI Top 10 전환(제안만), 화면 RM 연도별 근거 문구(V0.4 문서 7절 제안), 주간 API 수집

## 이전 상태 (2026-12-14 오후, Claude) · V0.3 NI 시장 상세
- NI·RM 월별 실적 2018-01~2026-06(102개월, 설치 스냅샷 설치일자). M kit 월별은 2026-01~06 유지, 그 밖의 달은 "—". 유형별 기간 = `metadata.event_coverage`
- 검증: 2018년 이후 NI 255,642대 중 99.998%가 설치일자 = 설치검사 합격일. 2023~ 설치수시구분 × origin 일치 99.99%, 스냅샷 미연결 '신규설치' 코드 연 1~14건 → `metadata.ni_validation`, `docs/V0.3_NI_RECONCILIATION.md`
- NI 화면: 연도별(연간/동기간) 제조사 누적 + 선택 제조사 M/S 선, 월별(전년 동월 선), 제조사 표 YoY·M/S 증감, 제조사 M/S 추이, 사양·지역·건물용도(상위 20) 당기 vs 비교, 선택 상세(Level 1~4, 7개 차원 분해, 별도 CSV), 검증표
- 회귀: 기존 reconciliation 키 전부 V0.2와 동일, base_cube 동일, `tests/test_v02_reconcile.py` ALL MATCH(프로젝트·전제품), `tests/ui_consistency.js` 4개 조합 일치·콘솔 오류 0
- 결과물 `dist/market_dashboard.html` 9.3MB (events_cube 3.1MB)
- 합의 대기(GPT): `docs/CONTRACT_PROPOSAL_V0.3_NI.md` — event_coverage·ni_validation 계약 반영, 합격 판정 규칙, NI 화면 Top-N 기준, 공단 공식 연간 통계 대조
- 다음: V0.4 MOD 시장 (RM 2018~2019 설치검사 미연결분 해석 포함)

## 이전 상태 (2026-12-14 오전, Claude) · V0.2 과거 이력
- 버전: **V0.2 실데이터 + 과거 검사 이력 (LIVE)** — 설치 스냅샷 2026-06-30, 검사 결과 13개 파일(2018-01~2026-06, 9,533,666행)
- 기준일 분류(NI·RM 공통): M kit 6,255 / 잠재 추정 179,803 / 확인 필요 6,861 / T kit 추정 25,424 (24년+ 수시 관측 22,736). Codex 기준표 전 항목 일치 (`docs/V0.2_RECONCILIATION.md` 10절)
- 월별 실적은 최신 파일 기간(2026-01~06) 유지. 과거로 앞당겨진·새로 관측된 M kit는 `metadata.history.mkit_first_observed` 검증 계열로만 보존
- T kit은 정밀 4차 조건 없이 '24년+ 수시 미관측' 추정으로 변경(Codex 문서의 K kit = T kit). 결과물: `dist/market_dashboard.html` (약 6.4MB)
- 재현: `python scripts/build_live_data.py --install data/raw/승강기_설치_현황_20260630.zip --inspect data/raw/승강기_검사_결과_2*.csv && python scripts/build_html.py && python tests/test_v02_reconcile.py` (전제품 대조는 `--scope all --out /tmp/all --processed /tmp/all --recon data/processed/reconciliation_all_products.json` 추가 실행). 약 2분, 메모리 여유 8GB 이상 권장
- 재현 후 `python tests/test_v02_reconcile.py`, `node tests/ui_consistency.js`
- 원본은 `data/raw/`(저장소 제외). 다운로드 목록 `config/inspection_sources.csv`, sha256은 RECONCILIATION 10.6
- 남은 합의: DATA_CONTRACT.md 본문 반영(GPT 몫, `docs/CONTRACT_PROPOSAL_HISTORY_COVERAGE.md`), 과거 실적 월 공개 범위 재정의

## 이전 상태 (2026-12-11 저녁)
- V0.2 실데이터: 설치 스냅샷 2026-06-30, NI·RM, 관측 M kit, 검사 이력 범위·품질 건수 (2026 상반기 검사 파일만)
- 12-11 오후(3): 제품 범위에서 에스컬레이터·무빙워크 제외(기본 `--scope project`, 운행중 836,876대), SCOPE_V2 대조 전 항목 일치. 전제품 재현은 `--scope all`. DATA_CONTRACT.md 본문 반영은 GPT 몫(docs/CONTRACT_PROPOSAL_POST_RM_POTENTIAL_SCOPE_V2.md).
- 12-11 오후(2): 잠재 RM·MOD = NI(최초설치일) + RM(교체 설치일) 15~23년으로 확대 (Frank 확정). base_cube `cycle_age` 추가. 계약 변경안 docs/CONTRACT_CHANGE_PROPOSAL_POTENTIAL_RM.md (GPT 합의 전).
- 12-11 오후: GPT 갱신 DATA_CONTRACT.md(V0.2)·관리업체 매핑(40행) 반영, 회귀검수 통과 (RECONCILIATION 7절). 공단 문의 초안 docs/KOELSA_INQUIRY_DRAFT.md.

## 이전 상태 (V0.1)
- V0.1 UI 프로토타입 (DEMO 데이터), 약 13MB
- 저장소: 아직 없음. 기준 커밋 없음.

## 검수 결과 (헤드리스 Chrome, 1440px)
| 검수 기준 | 결과 |
|---|---|
| 1. 더블클릭 실행, 6개 화면 탐색 | 통과. 로드 약 0.9초, 콘솔 오류 0건. Segment·Regional은 "준비 중" 화면 |
| 2. 필터 → KPI·차트·표·CSV 같은 조건 / 제조사 변경 시 분모 유지 | 통과. 필터 4가지 조합에서 월별 차트 합 = 사양 차트 합 = 표 합계 = KPI, 점유율 합 100%. 오티스 선택 전후 NI 전체 동일 |
| 3. DEMO 표시, Data Explorer 미연동 | 통과. 상단 배너 + 카드별 DEMO 배지 + CSV 머리말. Explorer는 가짜 레코드 없이 미연동 안내 |
| 4. 자료 기준일·마지막 수집 성공일 분리, 값 없음과 0 구분 | 통과. 2026년 12월 선택 시 "—", 분모 0은 "계산 불가" |

재현: `npm i playwright-core && node tests/ui_consistency.js` (CHROME_PATH 환경변수로 크롬 경로 지정)

## 변경 (2026-12-11)
- 시장 세그먼트를 NI / RM / MOD(M kit·T kit)로 변경. 정의는 `docs/DATA_CONTRACT.md` 상단.
- MOD 메뉴를 "RM·MOD Market"으로 변경: RM·M kit·T kit KPI, 월별 RM·MOD 막대, 잠재 RM·MOD 3단계(주홍색), 건물용도별 잠재 3단계 누적, 제조사 표 RM/MOD 전환.
- Overview에 RM KPI·추이 추가, Competitor 표에 RM 열 추가. 경과연수 필터 구간 변경.
- 검수: 잠재 KPI = 경과연수 그래프 합 = 건물용도 그래프 합, MOD 월별 합 = 제조사 표 합계, 콘솔 오류 0건.

## 변경 (2026-12-11 오후)
- T kit 조건에서 "부분교체" 삭제(사용자 정정). 24년+ NI = M kit / T kit / 4차 정밀검사 미통과로 빠짐없이 나뉨.
- 잠재 시장: 만 경과연수, 15~17·18~20·21~23년차 3단계(주홍), 24년+ 4차 미통과는 회색·합계 제외, MOD 이력 승강기는 잠재 화면에서 집계·표시 안 함.
- base 큐브에 `origin`, `mod_hist` 열 추가.
- GPT 전달 프롬프트: `docs/GPT_PROMPT_V0.2_PREP.md`

## 파일 담당
- Claude: `src/`, `scripts/`, `tests/`, `dist/`
- GPT: `docs/`(DATA_CONTRACT 제외 신규 문서), `config/`(매핑표·산식, 아직 없음)
- `docs/DATA_CONTRACT.md`: 변경 시 양쪽 합의

## 다음 작업 후보 (V0.2 이후)
1. (보류) 검토서 추가 제안, 제조사 지사·공장 매핑 후보 3건 — 별도 합의 후
2. (Claude) 과거 검사 결과 파일(2018~2025) 결합 → M kit 최초 관측월 재귀속, 이력 없음 확인 범위 확대
3. T kit: 공단에 정밀검사 누적 회차·최종 통과 코드 확인

## 이전 다음 작업 후보
1. (GPT) `docs/GPT_PROMPT_V0.2_PREP.md` 작업: 열린 질문 답, 매핑표, 세그먼트 판정 표본 검증
2. (Claude) V0.2: GPT 결과를 받아 설치·검사 CSV → `base_cube.json`, `events_cube.json` 생성 (`normalize_data.py`, `classify_market.py`, `aggregate_data.py`)
3. 저장소 생성 후 첫 커밋
