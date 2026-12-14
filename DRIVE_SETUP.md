# Google Drive 자동 업로드 설정 (PC, 처음 1회)

수집한 주간 자료(`data/api_export/YYYY/MM/W#_.../`)를 내 Google Drive의 **"승강기 API 주간 수집 (PC)"** 폴더에 같은 구조로 올립니다. 추가 설치는 없습니다(파이썬 표준 기능만 사용).

- 권한은 `drive.file`만 씁니다. 이 프로그램이 만든 폴더·파일만 보고 쓸 수 있고, 내 Drive의 다른 파일은 볼 수 없습니다.
- 그래서 지금 있는 "승강기 API 주간 수집" 폴더(Claude가 만든 것)와는 **별도 폴더**가 생깁니다. 7월분은 PC에서 한 번 더 올리면 새 폴더에도 들어갑니다.
- 비용: Google Cloud 프로젝트와 Drive API는 무료입니다. 결제 계정을 연결하지 않아도 됩니다.

## 1. Google Cloud 프로젝트 만들기 (약 10분, 웹 브라우저)

Drive를 쓰는 Google 계정으로 로그인하고 진행하세요.

1. https://console.cloud.google.com 에 접속합니다. 처음이면 약관 동의 창이 나옵니다.
2. 위쪽 프로젝트 선택 → **새 프로젝트**를 누르고, 이름을 `elevator-mi`로 정해 만듭니다.
3. 왼쪽 메뉴 **API 및 서비스 → 라이브러리**에서 "Google Drive API"를 검색해 **사용**을 누릅니다.
4. 왼쪽 메뉴 **Google 인증 플랫폼**(Google Auth Platform 또는 "OAuth 동의 화면")으로 가서 **시작하기**를 누릅니다.
   - 앱 이름: `elevator-mi 업로드`, 사용자 지원 이메일: 본인 메일
   - 대상(Audience): **외부(External)**. 개인 Gmail 계정은 외부만 고를 수 있습니다.
   - 개발자 연락처: 본인 메일 → 동의 → 만들기
5. **대상(Audience)** 화면의 **테스트 사용자**에 본인 Gmail 주소를 추가합니다.
6. **데이터 액세스(Data Access)** → 범위 추가에서 `.../auth/drive.file`을 체크하고 저장합니다. 안 해도 동작하지만 해 두면 동의 화면이 명확해집니다.
7. **클라이언트(Clients)** → 클라이언트 만들기:
   - 애플리케이션 유형은 반드시 **데스크톱 앱**으로 고릅니다. 이름은 `elevator-mi-pc`.
   - 만든 뒤 **JSON 다운로드**를 눌러 `client_secret_....json` 파일을 받습니다.
   - 이 파일은 메일·채팅·저장소에 올리지 마세요.
8. (권장) **대상(Audience)** 화면에서 **앱 게시(Publish app)**를 눌러 "프로덕션"으로 바꿉니다.
   - "테스트" 상태로 두면 로그인이 **7일마다 만료**되어 매주 다시 로그인해야 합니다.
   - `drive.file`만 쓰는 개인용이면 보통 심사 없이 게시됩니다.
   - 버튼이 비활성이면 테스트 상태로 두고 쓰셔도 됩니다. 만료되면 프로그램이 "다시 auth 실행"이라고 알려 줍니다.

## 2. PC에서 처음 로그인 (PowerShell)

```powershell
cd "C:\Users\Administrator\OneDrive - 현대그룹\김승민\Claude\공공데이터 연결 PJT\Claude-GPT\elevator-mi-api"
py scripts\drive_sync.py auth --client-secret "$HOME\Downloads\client_secret_여기파일이름.json"
```

- 브라우저에 Google 로그인 창이 뜨면 본인 계정을 고르고 허용합니다.
- 테스트 상태면 "Google에서 확인하지 않은 앱" 경고가 나옵니다. **고급 → elevator-mi 업로드(으)로 이동**을 누르면 됩니다. 본인이 만든 앱이라 그렇습니다.
- "인증이 끝났습니다" 창이 뜨면 PowerShell로 돌아갑니다. Drive 폴더 주소가 출력됩니다.
- client_secret과 로그인 정보는 `%APPDATA%\elevator-mi` 폴더에만 저장됩니다. 작업 폴더와 OneDrive에는 저장되지 않습니다.

## 3. 업로드

```powershell
py scripts\api_collect.py export          # data\api_export 에 연/월/주 폴더 생성 (이미 했다면 생략)
py scripts\drive_sync.py push --dry-run   # 올릴 목록 확인
py scripts\drive_sync.py push             # 업로드 (같은 내용 파일은 건너뜀, 바뀐 파일만 갱신)
py scripts\drive_sync.py status
```

## 문제가 생기면

| 증상 | 조치 |
|---|---|
| `SSL 인증서 확인 실패` | 회사망 SSL 검사 장비 때문입니다. API_COLLECT.md의 `ELEVATOR_CA_BUNDLE` 안내를 따라 주세요. |
| `access_denied` 또는 테스트 사용자 오류 | 1-5단계 테스트 사용자에 로그인한 계정이 있는지 확인합니다. |
| `로그인이 만료됐습니다` | `py scripts\drive_sync.py auth`를 다시 실행합니다(파일 경로는 다시 안 줘도 됨). |
| 브라우저가 안 열림 | PowerShell에 출력된 주소를 복사해 브라우저에 붙여 넣습니다. |
| 회사망에서 accounts.google.com 차단 | 회사 보안 정책 문제라 IT 부서 확인이 필요합니다. |
