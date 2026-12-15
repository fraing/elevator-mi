# 승강기 오픈API 수집기 (V0.7 자동수집) · 실행 안내

`scripts/api_collect.py` 하나로 동작합니다. Python 3.9 이상, 추가 설치 없음(표준 라이브러리만).
응답은 브라우저로 열지 않고 XML 파일로 저장합니다.

## 0. 준비 (한 번)
1. 이 폴더(`elevator-mi-api`)를 API 정상 응답을 받았던 PC에 풉니다.
2. Python 확인: `python --version` (Windows는 `py --version`)
3. 인증키: 재발급한 키를 씁니다. 실행할 때 화면에서 물어보고, 입력한 글자는 보이지 않으며 어디에도 저장되지 않습니다.
   - 예약 실행용으로는 환경변수를 씁니다: `DATA_GO_KR_SERVICE_KEY` (두 API 공통). API별로 다르면 `DATA_GO_KR_INSTALL_KEY`, `DATA_GO_KR_INSPECT_KEY`가 우선합니다.
   - 포털의 Decoding 키, Encoding 키 둘 다 받습니다.
   - 화면 입력 붙여넣기가 안 될 때(Windows PowerShell 5.1, 이번 창에만 적용·기록 안 남음):
     ```
     $s = Read-Host "인증키" -AsSecureString
     $env:DATA_GO_KR_SERVICE_KEY = [System.Net.NetworkCredential]::new("", $s).Password
     ```
   - 실행 첫 줄의 `인증키 확인: …자, 형식`으로 키가 제대로 들어갔는지 봅니다(키 내용은 표시하지 않음).
   - 회사망 SSL 검사 장비 때문에 Python 3.13+에서 `CERTIFICATE_VERIFY_FAILED … Authority Key Identifier`가 나던 문제는 수집기에서 처리했습니다(검증은 유지, 엄격 규칙만 해제).

## 1. 1단계 검증 (지금 할 일)
```
cd elevator-mi-api
python scripts/api_collect.py probe
```
- 두 API × (2026-07-01~07-07, 실행일 기준 마지막으로 끝난 7일) × pageNo 1·2, numOfRows=100, `elevator_no` 생략
- 안전검사이력에서 번호 생략이 모두 실패하면 자동으로 `elevator_no=` 빈 값, 명세 예시 번호(2066399), 명세 예시 구간(2020-09-01~05)을 대조합니다.
- 결과: `data/api_raw/probe/<실행시각>/probe_report.md` (판정표·요청별 기록), XML 원본, 그리고 같은 이름의 `.zip`
- **`.zip` 파일을 프로젝트 스레드에 올려 주세요.** 인증키는 응답에서도 가려 저장되므로 들어 있지 않습니다.

판정: 정상 응답이면서 행이 있으면 `가능`, 정상 응답 0건은 `미확인`, 모든 요청이 오류면 `불가`. 예시 번호만 성공하면 `불가 (개별 조회만 가능)`.

## 2. 2단계 수집 (1단계에서 '가능'으로 나온 API만)
```
python scripts/api_collect.py collect --api inspect --start 2026-07-01            # 어제까지, 7일 창
python scripts/api_collect.py collect --api install --start 2026-07-01
python scripts/api_collect.py status                                               # 창별 완료·미완료, 마지막 성공
python scripts/api_collect.py normalize --api inspect                              # 중복 제거 CSV + 연결률
```
- 창마다 페이지를 끝까지 받고 행 합계 = `totalCount`일 때만 완료로 표시(`data/api_raw/<api>/<시작>_<끝>/manifest.json`).
- 중간에 끊겨도 같은 명령을 다시 실행하면 확인된 페이지는 건너뛰고 실패한 페이지부터 이어받습니다.
- `--start`를 빼면 마지막으로 끊김 없이 완료된 날 다음부터 이어받고, 지연 등록 확인을 위해 직전 7일(`--overlap`)을 다시 조회합니다.
- 다시 받은 같은 기록은 `normalize`에서 내용 해시로 한 번만 셉니다.
- 일시 오류(HTTP 5xx, 코드 01·04·05·23, 연결 끊김)는 최대 4번 재시도합니다. 일일 호출 한도는 개발계정 10,000건입니다.

## 3. 주간 업데이트 (V0.7 · 관리자 PC 버튼 방식)
예약 실행은 하지 않습니다. 시작 시점은 Frank가 정합니다(2027-01 이후). 그 전까지는 아래가 준비만 되어 있습니다.

**대시보드에서 버튼으로** — `start_dashboard.bat` 더블클릭
1. 검은 창에서 인증키를 한 번 붙여 넣고 Enter (화면에 안 보임, 비우면 보기 전용). 키는 그 창이 열려 있는 동안 메모리에만 있습니다.
2. 브라우저가 `http://127.0.0.1:8765/` 로 대시보드를 엽니다. 오른쪽 위에 **업데이트** 버튼과 상태(최신 / 업데이트 필요 · 목표 일요일)가 보입니다.
3. 버튼을 누르면 직전 완료 주의 일요일(KST)까지 수집 → 검증 → 증분 재계산 → 대시보드 HTML → Drive 업로드 순으로 돌고, 끝나면 새 자료로 다시 열립니다. 중간에 하나라도 실패하면 공개 자료는 그대로 두고 이유를 보여 줍니다.
- 버튼 옆 **Drive 업로드** 체크를 끄면 PC 작업 폴더(회사 OneDrive)에만 저장합니다. Drive가 막히거나 5분 넘게 응답이 없어도 수집·반영은 끝까지 하고 경고만 남깁니다(다음 실행 때 다시 올림).
- 이 버튼은 PC 로컬 서버로 열었을 때만 보입니다. `dist/market_dashboard.html`을 더블클릭하거나 배포 페이지로 열면 숨겨집니다.

**명령으로** (같은 동작)
```
py scripts\weekly_update.py --check          # 최신 여부만
py scripts\weekly_update.py                  # 직전 일요일까지 업데이트 (키를 묻습니다)
py scripts\weekly_update.py --no-drive       # Drive 업로드 생략
```
- 직전 수집 끝 다음 날부터 받고, 늦게 등록된 기록을 위해 직전 7일을 다시 조회합니다. 이미 최신이면 수집하지 않습니다.
- 한 번에 21일보다 긴 구간(소급)은 멈춥니다. 의도한 소급이면 `--allow-backfill`을 붙입니다. 새 설치 스냅샷(예: 하반기 CSV)으로 기준 색인을 바꾸면 그 기준일 다음 날부터 다시 받습니다.
- 실행 기록은 `data/api_runs/YYYYMMDD-HHMMSS.json`, 직전 공개본은 `data/public_prev/`에 남습니다.

**PC 증분 계산 (원본 CSV·8GB 불필요)**
- 전체 빌드(Claude 쪽)가 `--export-ref data/ref`로 기준 색인(승강기별 분류·속성 약 6MB, 건물 호기수 약 2MB, 스냅샷 기간 큐브)을 만듭니다.
- PC는 `scripts/api_layer.py`로 기준 색인 + API 레코드만 읽어 API 월을 다시 계산합니다(약 12초). 전체 빌드도 같은 코드를 쓰므로 결과가 같습니다(`tests/test_api_layer.py`가 바이트 단위로 확인).
- 검증: 스냅샷 기간 월 값과 base_cube가 기준 색인과 같을 것, 음수 없음, 끝난 달 NI > 0, API 반영일이 뒤로 가지 않을 것.

**설치 스냅샷 보관** — 새 기준일 설치현황 파일이 나와도 이전 파일은 지우지 않습니다.
`py scripts\raw_registry.py scan` 이 `data/raw/registry.json`에 파일명·기준일·크기·SHA-256을 남기고, 같은 이름인데 내용이 바뀌면 거부합니다. `latest` 는 가장 최근 기준일 설치현황 파일을 알려 줍니다.

## 파일
- `data/api_raw/` 원본 XML·manifest·state.json (저장소 제외)
- `data/api_staging/` 중복 제거 레코드 CSV·품질 JSON (저장소 제외)
- `data/processed/installations_clean.csv.gz` 2026-06-30 설치 스냅샷 (승강기고유번호 연결률 계산용, 없으면 연결률만 생략)
- `tests/test_api_collect.py` 모의 서버로 하는 오프라인 검사 (`python tests/test_api_collect.py`)
- `data/ref/` 기준 색인 (PC 증분 계산용, 저장소 제외, 배포본에 포함) · `data/api_runs/` 실행 기록 · `data/public_prev/` 직전 공개본
- `scripts/weekly_update.py` 주간 실행기 · `scripts/serve.py` 로컬 서버 · `start_dashboard.bat` 실행 파일
- `tests/test_weekly_update.py`, `tests/test_serve.py` 모의 서버 검사 (소급 중단·실패 시 유지·역행 거부·토큰·키 미노출)
