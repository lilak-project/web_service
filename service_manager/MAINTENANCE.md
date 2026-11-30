# LILAK 포털 유지보수 계획

계속 고쳐 나가기 위한 목록이다. 하나 끝내면 `[x]`로 바꾸고 날짜를 붙인다. 새로 발견한 문제는 맞는 칸에 추가한다.
출처: 2026-10-28 외부 시각 리뷰(백엔드 보안 / 화면·접근성 / 구조), 이후 발견분.

## 고칠 때마다 지키는 것

- 고치기 전후로 `~/web_service/scripts/test-all.sh`를 돌린다. 전부 통과해야 커밋한다.
- 버그를 고치면 그 버그를 잡는 테스트를 하나 남긴다.
  - 포털: `service_manager/tests/test_security.py`
  - rack 저장소: `lilak_rack/tests/test_store_*.py`
  - UI 키트: `lilak_ui/src/__tests__/`
- `lilak_portal_auth`를 고친 뒤에는 rack 서비스(note, author, reference, academic, asset)를 재시작해야 반영된다. 설정 → 시스템 → "실행 중인 서비스 모두 재시작" 버튼으로 한 번에.

## 1. 보안

### 끝난 것 (2026-10-28)
- [x] rack 서비스가 출입증 없는 요청을 받아 주던 문제: 데이터 읽기·쓰기에 로그인 필수 (`signed_in`)
- [x] 폴더 위치 설정(`pdfRoots`·`folderRoots`)은 매니저만 바꿈. 포털 비밀 폴더(`_portal`)는 어떤 경우에도 못 열게 함
- [x] `/api/file`이 정해진 확장자(.pdf)만 줌. Finder로 열기는 매니저만
- [x] 화면 파일 서빙(SPA)의 폴더 밖 경로(`..`) 차단: store, note, asset_manager
- [x] rack 서비스는 이 컴퓨터에서만 접속(`127.0.0.1`). 같은 네트워크에서 포트로 바로 들어오던 뒷문 막음
- [x] 포털이 거절한 출입증(로그아웃·비활성 계정)은 서비스에서도 익명 처리
- [x] 서비스·프로젝트 이름 검사를 한 곳(`service_dir`, `project_dir`)에서: `..`, `_portal` 같은 이름 거절
- [x] 동기화로 받은 파일 이름이 프로젝트 폴더 밖을 가리키면 거절(양방향 포함). 토큰 범위 검사에 이름 검사 추가
- [x] 로그인 10회, 인증코드 5회 틀리면 15분 대기. 인증 링크 추측도 전체 횟수 제한
- [x] 비밀번호를 바꾸면 다른 세션 모두 종료
- [x] 서비스 삭제 시 코드 폴더 삭제는 `portal-serve.sh`가 있는 서비스 폴더만
- [x] 등록 토큰으로 포털이 돌리는 서비스를 외부 주소로 바꾸지 못하게
- [x] 일반 사용자에게 숨김·관리자 전용 서비스 목록이 보이던 문제(`/api/projects`)
- [x] 서비스가 포털 로그인 쿠키를 덮어쓰지 못하게. 주입하는 `<base>`·스크립트 값 이스케이프. 프록시 오류에 내부 메시지 숨김
- [x] 압축 파일 가져오기: 검사를 먼저 하고 나서 기존 것을 지움. 압축 폭탄 크기 제한

### 남은 것
- [ ] **포털 토큰을 화면 스크립트가 못 읽게**: 지금은 localStorage와 JS 쿠키에 있어서, 어느 서비스든 XSS가 하나 생기면 토큰이 털린다. 서버가 HttpOnly 쿠키를 굽게 바꾸고 서비스 iframe에 `sandbox`를 붙인다. 장기적으로는 서비스마다 다른 주소(서브도메인).
- [ ] **서비스마다 따로 서명키**: 지금은 모든 서비스가 같은 HS256 비밀키를 알아서, 서비스 하나가 털리면 매니저 토큰을 만들 수 있다. RS256(포털만 개인키)이나 서비스별 `aud`로.
- [ ] 서비스에 포털 환경변수 전체(`PORTAL_SECRET_KEY`, `RESEND_API_KEY`)를 넘기지 말고 필요한 것만 (`adapters/managed.py`)
- [ ] 연간 재인증(`POST /api/account/verify`)이 본인 확인 없이 도장만 찍음. 메일 코드 왕복으로
- [ ] 동기화는 `https://`만 허용, 동기화 토큰을 평문 JSON 말고 해시로 보관
- [ ] 페어링 요청 큐(20칸)를 아무나 채울 수 있음. IP당 제한
- [ ] 이메일이 DB에서 unique가 아님(서비스가 이메일로 계정을 잇는데)
- [ ] `/api/auth/refresh`로 토큰을 무한 연장 가능. 최대 수명(예: 30일) 두기
- [ ] rack 서비스 밖의 서비스(analysis, nptoy, stark_planner)는 자체 `portal_auth.py` 복사본을 씀. 같은 검사가 들어갔는지 확인

## 2. 버그

### 끝난 것 (2026-10-28)
- [x] 로그아웃 뒤에도 이전 사람의 카드가 잠깐 보임: 사용자별 상태 전부 초기화
- [x] 서버가 잠깐 재시작되는 사이 새로고침하면 로그아웃: 401/403일 때만 토큰 삭제, 아니면 재시도
- [x] 브라우저 저장소가 막히면 화면이 하얗게 됨: 저장소 접근을 한 도우미로
- [x] 숨기기·그룹 만들기·정지 실패가 조용히 묻힘: 오류 알림 표시
- [x] 사이드바 프로젝트 목록이 한 번만 불러와짐: 열 때마다 새로
- [x] 오래된 응답이 새 목록을 덮어씀: 순번으로 최신 응답만 적용
- [x] 드래그 중 초당 수십 번 다시 그림: 값이 같으면 건너뜀
- [x] `?next=` 열린 리디렉트(`/\evil.com`)
- [x] macOS에서 죽은 서비스를 살아 있다고 착각(`/proc` 없음): `waitpid`로 확인
- [x] 설정 JSON(home, links, service_groups, sync, iconlab)이 저장 중 꺼지면 깨짐: 원자적 저장

### 남은 것
- [ ] 설정 JSON 읽기-수정-쓰기에 잠금 없음: 두 사람이 동시에 바꾸면 한쪽이 사라짐
- [ ] `regroup`이 PUT 두 번이라 중간에 실패하면 카드가 어느 그룹에도 없게 됨. 서버에 "옮기기" 한 번으로
- [ ] 서비스 정지가 포트를 가진 아무 프로세스나 죽일 수 있음(`lsof`). 기록한 PID로만
- [ ] 동기화 충돌을 서버 시계(`updatedAt` 문자열)로 판정: 시계가 틀리면 엉뚱한 쪽이 이김
- [ ] 동기화 작업 기록(`_jobs`)이 계속 쌓임(메모리)

## 3. 운영

- [x] 서비스 로그를 재시작해도 유지(이어 쓰기, 5 MB 넘으면 `service.log.1`로) (2026-10-28)
- [x] 자동 테스트와 한 번에 돌리는 스크립트 `scripts/test-all.sh` (2026-10-28)
- [ ] Python 라이브러리 버전 고정(`requirements.txt`에 버전, 또는 lock 파일). Docker는 3.12, 개발 venv는 3.14라 맞추기
- [ ] GitHub Actions로 커밋마다 `test-all.sh` 자동 실행
- [ ] `backup.sh`를 정기 실행(cron/systemd timer), 다른 곳에 사본, 분기마다 복원 연습
- [ ] 포털 자체 로그를 `print` 대신 `logging`으로. 로그인·권한 변경 기록(감사 로그)
- [ ] 로컬 `run.sh`의 `--reload`(개발용 자동 재시작)는 개발 때만. 공식 운영은 Docker(이미 reload 없음)
- [x] 맥 포털을 뒤에서 돌릴 때: `nohup ./run.sh < /dev/null > logs/portal.log 2>&1 & disown`. 포털이 띄우는 서비스는 stdin을 `DEVNULL`로 받으므로(테스트 `tests/test_spawn_stdin.py`) 터미널을 닫아도 서비스가 500으로 죽지 않음 (2026-11-29)
- [x] 일회용 포털(데이터 폴더가 `web_service/data`가 아닌 포털)이 서비스를 켜면, `portal-serve.sh`는 화면을 `<그 데이터 폴더>/_dist/<서비스>`에 따로 빌드해서 그것을 보여 준다. 실서비스의 `dist/`는 다시 빌드하지 않는다. 따로 빌드한 것이 아직 없고 빌드도 실패하면, 실서비스 `dist/`를 읽기만 해서 보여 준다. 쓰는 법은 그대로다(`PORTAL_DATA_ROOT`만 일회용 폴더로). 실서비스에 화면을 내보내려면 서비스 폴더에서 `npm run build`를 직접 한다. 테스트 `tests/test_sandbox_dist.py` (2026-11-29)
  - 일회용 포털을 끌 때는 그 포트를 듣는 pid(`lsof -nP -t -iTCP:<포트> -sTCP:LISTEN`)만, 명령줄을 확인한 뒤 kill한다. `.pid` 파일을 cat해서 kill에 넘기지 않는다: 2026-11-30 줄바꿈 없이 붙은 값이 -1이 되어 맥의 사용자 프로세스가 전부 죽었다. 포털은 이제 `.pid`를 한 줄로 쓰고, 읽을 때 `1 < pid < 2^31`만 받는다(`tests/test_pid_file.py`)
- [ ] 쓰지 않는 프로젝트 프로세스를 N분 뒤 자동 종료(지금은 계속 떠 있어 메모리를 먹음)
- [ ] rack 서비스가 시작할 때마다 `npm run build`: 느리면 시작 시간 초과. 미리 빌드하기

- [ ] 맥 포털은 로그인 때 launchd(`~/Library/LaunchAgents/com.lilak.portal.plist`, 설정 → 시스템 → 자동 시작이 씀)가 띄우고 죽으면 다시 띄움(KeepAlive). `PORTAL_RELOAD=0`이라 코드가 바뀌면 직접 다시 켠다. 포털이 띄운 서비스·잡은 다시 켜도 남는다(AbandonProcessGroup).
  - 다시 켜기: `launchctl kickstart -k gui/$(id -u)/com.lilak.portal`
  - 끄기: `./stop.sh` (launchd 작업을 내림 — kill은 KeepAlive가 되살림). 다시 올리기: `launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.lilak.portal.plist`
  - 로그: `tail -f ~/web_service/service_manager/logs/portal.log`

## 4. 화면 · 접근성

- [ ] 휴대폰 폭(375px)에서 로그인 창이 잘림: 좁은 화면에서 사이드바를 덮개(overlay)로
- [ ] 서비스를 그룹에 넣는 게 드래그로만 됨: 서비스 관리 화면에 "그룹" 선택 상자
- [ ] 아이콘 버튼에 이름(`aria-label`), 접히는 그룹에 `aria-expanded`, 알림 줄에 `aria-live`
- [ ] 버튼 안에 버튼처럼 겹친 "새 탭으로 열기"를 형제 링크로
- [ ] 옅은 회색 글씨 대비(지금 약 2.3:1, 기준 4.5:1). 숨김은 흐림 대신 표시(배지)로
- [ ] `prefers-reduced-motion`을 사이드바 전체에. 다크 모드가 컴퓨터 설정을 따르게
- [ ] `sidebar.css`의 하드코딩 색(파란 포커스, 보라 드롭선)을 테마 변수로

## 5. 구조 · 유지보수

- [ ] `SidebarPortal.jsx`(약 1,400줄) 쪼개기: 드래그, 접기, 명령 모드, 카드, 관리 바
- [ ] 화면 순수 함수(`movedOrder`, 밴드 계산, `sortByHome`) 단위 테스트
- [ ] `lilak_ui`에 버전 태그를 붙이고 서비스가 버전을 골라 쓰게 (지금은 고치면 전부 즉시 바뀜)
- [ ] 문서와 코드가 어긋난 곳 정리: CLAUDE.md의 "separate repos", SERVICE_CONTRACT의 "API-only", README의 "first signup becomes admin"
- [ ] 주석은 "지금 무엇을 하는지"만. 과거 경위는 커밋 메시지로

## 장기 방향

- **직접 계속 만들 것**: elog, 장비 모니터, author·reference·activity·note 같은 연구실 앱, RACK 디자인과 UI 키트, 동기화·핸드셰이크
- **기성품으로 바꿀 것 검토**
  - 로그인: Authentik/Keycloak(2단계 인증, 학교 계정)
  - 서비스 실행·연결·HTTPS: Docker Compose + Traefik
  - 백업: restic
- rack 서비스가 수만 건을 넘으면 `Document`를 SQLite로 바꿀 것(저장소 경계가 이미 한 곳이라 교체가 쉬움)
