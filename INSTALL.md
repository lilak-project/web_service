# LILAK Web Portal — 다른 서버에 설치하기

한 개의 Docker 이미지로 포탈 + 모든 서비스가 돌아갑니다. **코드는 git**, **데이터는
서버의 호스트 폴더**(`/app/data`에 바인드마운트)에만 있습니다. 따라서 재빌드/업데이트는
데이터를 건드리지 않고, 각 서버는 자기 데이터를 독립적으로 보관·백업합니다.

구조: 슈퍼레포 `lilak-project/web_service`
- 직접 추적: `service_manager`(포탈) + docker 파일
- 서브모듈: `lilak_elog`, `lilak_ui`, `asset_manager`, `nptoy` 등 (각자 GitHub repo)
  — 서비스는 설치 후 **서비스 매니저**에서 골라 받을 수도 있습니다

---

## 0. 사전 준비 (서버에 필요한 것)

- **git**, **Docker Engine**, **Docker Compose 플러그인**
  ```sh
  # Ubuntu/Debian 예시
  sudo apt-get update
  sudo apt-get install -y git ca-certificates curl
  # Docker (공식 편의 스크립트)
  curl -fsSL https://get.docker.com | sudo sh
  sudo usermod -aG docker "$USER"        # 로그아웃/로그인 후 sudo 없이 docker 사용
  docker version && docker compose version
  ```
- **GitHub SSH 접근권**: 서브모듈 URL이 모두 `git@github.com:...` (SSH)이고 일부는
  **private**(`web_service`, `g4toy`, `lilak_gui`, `cens-assets-tracker`)입니다.
  서버에서 이 repo들을 clone하려면 SSH 키가 GitHub에 등록돼 있어야 합니다.

  ```sh
  # 서버에서 키 생성 (이미 있으면 건너뜀)
  ssh-keygen -t ed25519 -C "lilak-server" -f ~/.ssh/id_ed25519 -N ""
  cat ~/.ssh/id_ed25519.pub
  ```
  출력된 공개키를 **GitHub 계정 → Settings → SSH keys**에 추가하거나(가장 간단),
  각 repo의 **Deploy key**로 추가하세요. 확인:
  ```sh
  ssh -T git@github.com          # "Hi <user>! You've successfully authenticated" 뜨면 OK
  ```

  > HTTPS만 쓰고 싶으면 clone 후 `.gitmodules`의 `git@github.com:` 를
  > `https://github.com/` 로 바꾸고 `git submodule sync` 하면 됩니다(개인 액세스 토큰 필요).

---

## 1. 최초 설치 (서버에서 1회)

> 서비스를 전부 미리 받지 않고 **포털만 설치한 뒤 나중에 골라서 설치**할 수도 있습니다
> (`--recursive` 생략 → 홈의 **서비스 매니저** 카드에서 설치).
> 자세한 내용: `service_manager/DEPLOYMENT.md` §8

```sh
# 1) 코드 받기 (--recursive 로 서브모듈까지 한 번에)
sudo mkdir -p /opt/web_service && sudo chown "$USER" /opt/web_service
git clone --recursive git@github.com:lilak-project/web_service.git /opt/web_service
cd /opt/web_service

# 2) 환경파일 준비
cp .env.example .env

# 3) 시크릿 생성 (두 개)
python3 -c "import secrets; print('ELOG_SECRET_KEY='+secrets.token_urlsafe(48))"
python3 -c "import secrets; print('PORTAL_REGISTER_TOKEN='+secrets.token_urlsafe(32))"
```

생성된 값으로 **`.env`** 를 편집합니다:

```ini
# 필수 시크릿 (위에서 생성한 값 붙여넣기)
ELOG_SECRET_KEY=<붙여넣기 — 포탈과 elog가 공유 → SSO>
PORTAL_REGISTER_TOKEN=<붙여넣기>

# 이메일 인증: 실제 메일 발송기는 아직 없음.
#  - 내부/폐쇄망이면 인증 끄기 권장:  EMAIL_VERIFY_REQUIRED=0
#  - 켜둘 거면 DEV_ECHO=1 로 두면 인증 링크가 API 응답에 노출됨
EMAIL_VERIFY_REQUIRED=1
EMAIL_VERIFY_DEV_ECHO=1

# 데이터 폴더 (컨테이너 밖, 이 서버 전용). 큰 디스크 경로 권장.
PORTAL_DATA_DIR=/srv/lilak/data

# 네트워킹
PORTAL_PORT=8025
PORTAL_BASE_URL=https://portal.example.org      # 실제 공개 URL (없으면 http://<서버IP>:8025)
```

```sh
# 4) 데이터 폴더 만들기 (PORTAL_DATA_DIR 로 지정한 경로)
sudo mkdir -p /srv/lilak/data && sudo chown "$USER" /srv/lilak/data

# 5) 빌드 + 기동 (DB 자동 생성/마이그레이션. 서비스는 자동 등록되지 않음)
docker compose up -d --build

# 6) 확인
docker compose ps
curl -s -o /dev/null -w "%{http_code}\n" http://localhost:8025/     # 200 이면 정상
docker compose logs -f portal                                       # 로그 보기 (Ctrl-C 로 나감)
```

브라우저로 `http://<서버IP>:8025` (또는 `PORTAL_BASE_URL`) 접속 →
계정이 하나도 없으므로 **관리자 계정 `admin` 의 비밀번호를 정하는 화면**이 뜹니다
(기본 비밀번호는 없습니다). 설정하면 바로 관리자로 로그인됩니다. 이후 계정은
Settings → Accounts 에서 관리합니다.

처음에는 **서비스가 하나도 없습니다.** 홈의 **서비스 매니저** 카드에서 필요한 것만
골라 설치하세요(git clone → 빌드 → 등록). 자세한 내용: `service_manager/DEPLOYMENT.md` §8~9.

> 위 `docker compose up` 은 **가벼운 포탈 이미지만** 빌드합니다. ROOT+Geant4+nptool 이
> 필요한 무거운 `sci-runner` 는 아래처럼 **따로(opt-in)** 빌드합니다.

## sci-runner (nptoy 시뮬 백엔드 — ROOT + Geant4 + nptool)

nptoy 웹은 포탈 안 managed 서비스로 돌고, 실제 시뮬 계산은 별도 `sci-runner` 컨테이너가
합니다. 무겁고(이미지 ~수 GB) **Geant4 + nptool 컴파일에 ~1시간** 걸리므로 opt-in 입니다.

```sh
# x86_64 리눅스 서버에서 (네이티브 → 정상 컴파일). 여유 디스크 ~20GB 권장.
# nptool_cens(dev)는 public 이라 빌드 중 자동 clone (SSH 키 불필요, 인터넷만 필요).
docker compose --profile sci up -d --build     # 처음 한 번은 ~1시간

# 확인
docker compose ps                              # portal + sci-runner 둘 다 Up
docker compose exec sci-runner curl -s localhost:8100/health   # {"ok":true,...}
```

- 포탈과 sci-runner 는 내부 네트워크로 연결(`http://sci-runner:8100`), 결과는 공유
  볼륨(`sci-data`)에 저장돼 nptoy 가 읽습니다. sci-runner 포트는 **외부에 공개되지 않음**.
- ROOT 6.38 / Geant4 11.4 로 고정(`sci-runner/Dockerfile` 의 build arg 에서 변경 가능).
- **arm 맥에서는 빌드 불가**(ROOT 베이스가 amd64 전용 → 에뮬레이션 시 컴파일러 segfault).
  반드시 x86_64 호스트에서 빌드하세요.

---

## 2. 업데이트 (코드 새 버전 반영)

데이터(`PORTAL_DATA_DIR`)는 절대 안 건드립니다. 새 DB 컬럼은 부팅 시 자동 마이그레이션.

**방법 A — 개발 맥에서 원격 배포 (추천):**
```sh
# 맥의 ~/web_service 에서
./deploy.sh user@server                    # 원격 경로 기본값 /opt/web_service
./deploy.sh user@server /opt/web_service   # 경로 지정
```
`deploy.sh` 가 서브모듈을 최신으로 올리고 → 슈퍼레포 커밋·push → 서버에서
`git pull --recurse-submodules` + `docker compose up -d --build` + 이미지 정리까지 합니다.

**방법 B — 서버에서 직접:**
```sh
cd /opt/web_service
git pull --recurse-submodules
git submodule update --init --recursive
docker compose up -d --build
docker image prune -f
```

---

## 3. 백업 / 이전

상태는 **`PORTAL_DATA_DIR` 폴더 하나**가 전부입니다(계정 DB + 모든 서비스 데이터).
```sh
# 백업 (컨테이너 멈추고 뜨는 게 가장 안전)
docker compose stop
tar czf lilak-data-$(date +%F).tgz -C /srv/lilak data
docker compose start
```
다른 서버로 옮기려면: 그 서버에서 1번대로 설치하되, 이 tgz를 새 `PORTAL_DATA_DIR`
자리에 풀고 `docker compose up -d --build` 하면 계정·데이터가 그대로 살아납니다.

---

## 4. (선택) HTTPS / 리버스 프록시

포탈은 `:8025` 한 포트만 외부에 열립니다(서비스 포트는 내부). 공개 도메인 + TLS는
앞단에 nginx/Caddy를 두는 걸 권장합니다. Caddy 예시(`Caddyfile`):
```
portal.example.org {
    reverse_proxy localhost:8025
}
```
그리고 `.env` 의 `PORTAL_BASE_URL=https://portal.example.org` 로 맞추세요.

---

## 5. 트러블슈팅

| 증상 | 원인 / 해결 |
|---|---|
| `git clone --recursive` 가 Permission denied | 서버 SSH 키가 GitHub에 미등록. `ssh -T git@github.com` 로 확인 후 0번 참고 |
| 특정 서브모듈만 clone 실패 | 그 repo(private)에 키 접근권 없음. 계정/Deploy key 추가 |
| `docker compose` 없음 | Compose 플러그인 미설치. `docker compose version` 확인, 0번 재설치 |
| 포트 충돌(8025 사용 중) | `.env` 의 `PORTAL_PORT` 변경 후 `docker compose up -d` |
| 빌드는 됐는데 `/` 가 안 열림 | `docker compose logs portal` 확인. 대개 `.env` 시크릿 누락 |
| 데이터 폴더 권한 오류 | `PORTAL_DATA_DIR` 을 `chown "$USER"` 했는지 확인 |
| 가입이 막힘("초대코드 필요") | admin 계정이 이미 설정된 상태. 관리자로 로그인해 Settings → Invite codes 에서 초대코드 발급/도메인 허용 |

> 참고: `g4toy`, `lilak_gui` 는 현재 스켈레톤이라 Docker 이미지에 빌드되지 않습니다(서브모듈로
> 받아만 둠). 실제 구현되면 `service_manager/deploy/Dockerfile` 에 빌드 단계를 추가하세요.

---

## 6. Windows 컴퓨터에 설치하기

> **아직 Windows에서 시험하지 않았습니다.** 아래는 atomx(native)·stellarpiece(Docker) 설치를
> Windows에 옮긴 계획입니다. 각 단계 끝의 **[확인 안 됨]** 은 맥에서 확인할 수 없었던 것입니다.
> 처음 설치할 때 이 절을 실제 결과로 고쳐 주세요.

두 길이 있습니다.

| | A. WSL2 안 native (기본) | B. Docker Desktop |
|---|---|---|
| 모양 | atomx와 같음: `.venv-portal`, `portal-data`, `run-native.sh` | stellarpiece와 같음: `docker-compose.yml` |
| ROOT·LILAK·lilak flow | WSL 안에 설치해 그대로 씀 | 이미지에 없음 |
| 장비 서비스(시리얼·CAEN·네트워크 장비) | 된다(USB는 usbipd로 넘겨야 함) | 쓰지 않는다 |
| 알맞은 경우 | 이 컴퓨터에서 분석·장비를 다룰 때 | 노트·문헌 등 보기·기록 서비스만 쓸 때 |

### 6.0 공통: WSL2 설치 (관리자 PowerShell)

```powershell
wsl --install -d Ubuntu-24.04      # 재부팅 뒤 Ubuntu 창에서 사용자 이름·비밀번호를 만든다
wsl --update
wsl -l -v                          # Ubuntu-24.04 가 VERSION 2 인지 확인
```

- **파일은 WSL 홈(`~/`, 즉 `\\wsl$\Ubuntu-24.04\home\<user>`)에 둡니다.** `/mnt/c/...`(Windows 드라이브)에
  두면 파일 읽기가 몇 배 느리고, 권한·실행 비트·파일 감시(Vite, 포털의 서비스 감시)가 제대로 안 됩니다.
- WSL 안에서 systemd를 켭니다(자동 시작에 필요). Ubuntu 안에서:
  ```sh
  printf '[boot]\nsystemd=true\n' | sudo tee /etc/wsl.conf
  ```
  PowerShell에서 `wsl --shutdown` 뒤 Ubuntu를 다시 열고 `systemctl is-system-running` 으로 확인. **[확인 안 됨]**

### 6.A WSL2 안 native 설치 (atomx 방식)

Ubuntu 셸에서, 0번 절의 **git·GitHub SSH 키** 준비를 먼저 합니다(Docker는 필요 없음).

```sh
sudo apt-get update
sudo apt-get install -y git python3 python3-venv python3-pip build-essential curl
# node: 화면 빌드용 (atomx·stark와 같은 v24, nvm 사용)
curl -o- https://raw.githubusercontent.com/nvm-sh/nvm/v0.40.1/install.sh | bash
. ~/.nvm/nvm.sh && nvm install 24

cd ~ && git clone --recursive git@github.com:lilak-project/web_service.git
cd ~/web_service
cp .env.example .env               # 1번 절처럼 시크릿을 채운다
```

`.env` 에서 native에 맞출 값:

```sh
PORTAL_DATA_DIR=./portal-data                       # 데이터: WSL 홈 안
PORTAL_PYTHON=/home/<user>/web_service/.venv-portal/bin/python   # 반드시 절대 경로
PORTAL_BIND=0.0.0.0                                 # 아래 6.2의 Windows 전달을 위해
LILAK_PATH=/home/<user>/lilak                       # LILAK을 쓸 때
# PORTAL_AUTO_ADMIN 은 넣지 않는다(맥 전용 설정)
```

python 환경과 화면을 만들고 띄웁니다:

```sh
mkdir -p portal-data
PORTAL_VENV=$PWD/.venv-portal ./service_manager/build-all.sh   # venv + lilak_portal_auth·lilak_daq + 화면 빌드
./run-native.sh                                                # 앞에서 띄워 보기 → http://localhost:8025
```

- 첫 접속에서 `admin` 비밀번호를 정합니다(1번 절과 같음).
- **ROOT·LILAK:** WSL Ubuntu 안에 리눅스 방식 그대로 설치합니다. ROOT는 바이너리 tar 또는 소스 빌드, LILAK은
  `~/lilak` 에 clone 후 `lilak build_new`. 설치한 ROOT의 `thisroot.sh` 를 `~/.bashrc` 와 **포털을 띄우는 유닛 환경**
  양쪽에 넣어야 lilak flow·nptool runner가 같은 ROOT를 씁니다. **[확인 안 됨]**
- **장비(USB 시리얼):** WSL에는 Windows의 USB 장치가 저절로 보이지 않습니다. Windows에
  [usbipd-win](https://github.com/dorssel/usbipd-win)을 깔고 관리자 PowerShell에서
  `usbipd list` → `usbipd bind --busid <id>` → `usbipd attach --wsl --busid <id>` 하면 WSL에 `/dev/ttyUSB*` 로
  나타납니다. 재부팅 뒤에는 attach를 다시 해야 합니다(`--auto-attach` 옵션). **[확인 안 됨]**
- 업데이트는 atomx와 같습니다: `git pull --ff-only && git submodule update --init` →
  `PORTAL_VENV=$PWD/.venv-portal ./service_manager/build-all.sh` → `systemctl --user restart lilak-portal`(6.1).

### 6.B Docker Desktop (stellarpiece 방식, 보기 전용 서비스만)

1. [Docker Desktop](https://www.docker.com/products/docker-desktop/)을 설치하고 Settings → General에서
   **Use the WSL 2 based engine** 을 켭니다. Settings → Resources → WSL integration에서 Ubuntu를 켭니다.
2. Ubuntu 셸의 WSL 홈에서 1번 절을 그대로 따릅니다(`git clone --recursive`, `.env`, `docker compose up -d --build`).
3. 장비 서비스와 lilak flow·nptool runner는 이 길에서 쓰지 않습니다(이미지에 ROOT·장비 드라이버가 없음).

컴퓨터를 켤 때 띄우려면 Docker Desktop의 **Start Docker Desktop when you sign in** 을 켭니다.
compose의 `restart: unless-stopped` 가 컨테이너를 다시 띄웁니다. **[확인 안 됨]**

### 6.1 컴퓨터를 켤 때 포털 자동 시작 (6.A)

포털 설정 화면의 "자동 시작"은 Windows를 지원하지 않습니다(`service_manager/app/routers/system.py` — 맥은
LaunchAgent, 리눅스는 systemd 유닛). WSL 안에서는 리눅스와 같이 **systemd 사용자 유닛**(grgroup 방식)을 씁니다.

```sh
# WSL 안 (6.0에서 systemd=true 를 켠 뒤)
mkdir -p ~/.config/systemd/user
cat > ~/.config/systemd/user/lilak-portal.service <<'UNIT'
[Unit]
Description=LILAK Web Portal (WSL, user unit)
After=network-online.target

[Service]
Type=exec
WorkingDirectory=%h/web_service
ExecStart=/bin/bash %h/web_service/run-native.sh
Restart=on-failure
RestartSec=5
MemoryMax=3G

[Install]
WantedBy=default.target
UNIT
systemctl --user daemon-reload
systemctl --user enable --now lilak-portal
sudo loginctl enable-linger "$USER"      # 로그인 창 없이도 유닛이 돌게
```

이 상태로 포털 설정 → 시스템의 자동 시작 칸에는 리눅스 "user" 모드로 보일 것입니다. **[확인 안 됨]**

WSL은 Windows가 켜져도 저절로 뜨지 않고, 열린 창이 없으면 잠시 뒤 멈출 수 있습니다. Windows **작업 스케줄러**에
"로그온할 때" 작업을 하나 만들어 WSL을 깨워 둡니다:

```powershell
# 관리자 PowerShell — 로그온 때 Ubuntu를 띄워 systemd(포털 유닛)를 시작시키고 계속 살아 있게
$a = New-ScheduledTaskAction -Execute "wsl.exe" -Argument "-d Ubuntu-24.04 --exec /bin/sh -c 'sleep infinity'"
$t = New-ScheduledTaskTrigger -AtLogOn
Register-ScheduledTask -TaskName "LILAK portal (WSL)" -Action $a -Trigger $t -RunLevel Highest
```

로그온 없이 부팅만으로 띄워야 하면 트리거를 `-AtStartup` 으로 바꾸고, 그 사용자로 실행되게 `-User` 를
지정합니다. 창이 남지 않게 하려면 작업 속성에서 "사용자의 로그온 여부에 관계없이 실행"을 고릅니다. **[확인 안 됨]**

### 6.2 Windows에서 브라우저로 접속

- **같은 컴퓨터:** WSL2는 기본으로 `localhost` 를 Windows에 넘겨 줍니다. Windows 브라우저에서
  `http://localhost:8025` 를 엽니다. 안 열리면 `%UserProfile%\.wslconfig` 에 `[wsl2]` → `localhostForwarding=true`
  를 넣고 `wsl --shutdown`. **[확인 안 됨]**
- **다른 컴퓨터에서(LAN·ZeroTier):** WSL2는 기본으로 따로 된 NAT 주소를 씁니다. 두 방법 중 하나:
  - Windows 11 22H2 이상: `.wslconfig` 에 `[wsl2]` → `networkingMode=mirrored` (WSL이 Windows와 같은 주소를 씀).
    Windows 방화벽에서 8025 TCP 인바운드를 허용합니다.
  - 그 밖: 관리자 PowerShell에서 `netsh interface portproxy add v4tov4 listenport=8025 listenaddress=0.0.0.0 connectport=8025 connectaddress=<WSL의 IP>`
    (`wsl hostname -I` 로 IP 확인). WSL IP는 재부팅 때 바뀔 수 있어 mirrored가 낫습니다.
  **[확인 안 됨]**
- 원격 서버처럼 쓰지 않으면 `.env` 의 `PORTAL_BIND=127.0.0.1` 로 두는 편이 안전합니다(같은 컴퓨터에서만 열림).

### 6.3 ZeroTier를 쓸 때

- ZeroTier는 **Windows 쪽**에 설치합니다(WSL 안이 아니라). mirrored 네트워크면 WSL 포털도 그 주소로 보입니다.
- **MTU를 1280으로 낮춥니다.** atomx에서 큰 응답(`/api/services`)이 ZeroTier 경로의 MTU에 걸려 사라지면서
  사이드바가 비는 일이 있었고, 인터페이스 MTU 1280 + `tcp_mtu_probing=2` 로 풀렸습니다(2026-12-03). Windows에서는:
  ```powershell
  netsh interface ipv4 show subinterfaces                 # ZeroTier 어댑터 이름 확인
  netsh interface ipv4 set subinterface "<ZeroTier 어댑터 이름>" mtu=1280 store=persistent
  ```
  WSL 안(mirrored 아닐 때)에서도 `sudo sysctl -w net.ipv4.tcp_mtu_probing=2` 를 줍니다. **[확인 안 됨]**

### 6.4 Windows에서 주의할 것

| 증상 | 원인 / 해결 |
|---|---|
| 화면 빌드·서비스가 아주 느림 | 코드나 데이터가 `/mnt/c` 에 있음. WSL 홈으로 옮긴다 |
| `run-native.sh: $'\r': command not found` | Windows에서 git으로 받아 줄끝이 CRLF가 됨. **WSL 안에서** clone하거나 `git config --global core.autocrlf input` |
| 재부팅 뒤 포털이 안 뜸 | 6.1의 작업 스케줄러 작업이 없거나 systemd가 꺼짐(`/etc/wsl.conf`) |
| 장비 서비스가 `/dev/ttyUSB*` 없음 | usbipd로 다시 attach (6.A) |
| 다른 컴퓨터에서 안 열림 | 6.2 (mirrored 또는 portproxy) + Windows 방화벽 8025 |
