# Deployment & Security / 배포 및 보안

This document explains how the LILAK Web Portal handles **accounts, passwords, and
personal data**, and the checklist to harden it **before running it officially**
(e.g. on a company server with a public web address, where a security team may
review it). Korean and English are kept side by side.

이 문서는 LILAK 웹 포털이 **계정·비밀번호·개인정보**를 어떻게 다루는지, 그리고
**정식 운영 전**(예: 회사 서버·공개 웹주소, 보안팀 심사 대상) 반드시 잠가야 할
항목을 정리합니다. 한국어와 영어를 나란히 둡니다.

---

## 1. What personal data is collected / 수집하는 개인정보

**한국어** — 포털이 저장하는 개인정보는 최소한입니다:

| 항목 | 용도 | 위치 |
|---|---|---|
| 아이디(username) | 로그인 식별자 | `data/_portal/portal.db` |
| 이메일(email) | 가입 인증·비번 재설정·중복 방지 | 동일 |
| 표시 이름(display_name) | 화면 표시 | 동일 |
| 프로필 색/아이콘 | 아바타 | 동일 |
| 비밀번호 **해시** | 로그인 검증 (원문 아님) | 동일 |

DB(`portal.db`)는 코드 저장소 밖(`~/web_service/data/`)에 있고 gitignore됩니다. 처리방침에는
위 목록·보관기간·삭제 방법(계정 삭제 API `DELETE /api/account` 존재)을 명시하면 됩니다.

**English** — the portal stores a minimal set: `username`, `email`,
`display_name`, an avatar colour/icon, and a **password hash** (never the plaintext).
All of it lives in `data/_portal/portal.db`, which sits **outside** the code repos and
is gitignored. Your privacy policy only needs to cover this short list, its retention,
and deletion (a self-service `DELETE /api/account` exists).

---

## 2. Passwords: can an admin see them? / 비밀번호를 관리자가 볼 수 있나?

**No — by construction. / 아니오 — 구조적으로 불가능.**

- Passwords are stored as **bcrypt** hashes (salted, slow, one-way) —
  `app/security.py`. The plaintext is never written anywhere.
  비밀번호는 **bcrypt 해시**(salt+단방향)로만 저장됩니다. 원문은 어디에도 기록되지 않습니다.
- **No endpoint returns the password or its hash.** The admin user list serialises
  only `username / email / role`.
  **비밀번호나 해시를 반환하는 엔드포인트가 없습니다.** 관리자 목록도 `아이디/이메일/역할`만 내보냅니다.
- Opening the DB file directly still shows only the bcrypt hash — the original
  password cannot be recovered.
  DB를 직접 열어도 bcrypt 해시만 보이며 원문 복원은 불가능합니다.

Legacy `sha256:salt:digest` hashes still verify and are transparently upgraded to
bcrypt on the next login.
기존 `sha256` 해시도 검증되며 다음 로그인 시 bcrypt로 자동 업그레이드됩니다.

---

## 3. Password reset — without the admin knowing? / 비밀번호 초기화 — 관리자 모르게?

There are three paths. Only the **self-service** one is fully admin-blind.
경로는 3가지이며, **본인 변경**만 관리자에게 완전히 보이지 않습니다.

| Path / 경로 | Endpoint | Does the admin learn it? / 관리자가 아나? |
|---|---|---|
| Self change (old + new) / 본인 변경 | `POST /api/account/password` | ❌ No — admin is not involved / 개입 없음 |
| Admin sets a value / 관리자 지정 | `POST /api/admin/users/{id}/password` | ⚠️ Admin knows that temporary value / 임시값을 앎 |
| Admin email reset / 관리자 이메일 재설정 | `POST /api/admin/users/{id}/reset-password-email` | ❌ In production, emailed straight to the user / 사용자에게 직접 발송 |

**한국어** — "관리자 모르게"가 필요하면 사용자가 **본인 변경**을 쓰면 됩니다. 관리자가 개시하는
이메일 재설정은 랜덤 비번을 만들어 **사용자 메일로 바로 발송**하도록 되어 있어(§5 설정 시) 관리자가
값을 보지 않습니다. 단, 아래 **dev echo가 켜져 있으면**(로컬 개발 기본값) 그 값이 응답에 함께
돌아오므로, 운영에서는 반드시 꺼야 합니다(§4).

**English** — for a truly admin-blind reset, the user uses **self change**. The
admin-initiated email reset generates a random password and **emails it directly to
the user** (once §5 is configured), so the admin never sees it — **except** while
dev echo is on (the local-dev default), which also returns the value in the API
response. Turn it off in production (§4).

---

## 4. Production hardening checklist / 운영 배포 하드닝 체크리스트

Set these environment variables before exposing the portal publicly. The portal
**prints a `[SECURITY]` banner at startup** listing whichever of these are still in
their insecure dev state (see `app/main.py` → `_security_preflight`).

공개 배포 전 아래 환경변수를 설정하세요. 포털은 **기동 시 `[SECURITY]` 배너**로 아직 개발 상태로
남아있는 항목을 로그에 출력합니다.

| Env var / 환경변수 | Dev default / 개발 기본 | Production / 운영 | Why / 이유 |
|---|---|---|---|
| `PORTAL_SECRET_KEY` | *(public dev secret)* | **strong random** (`openssl rand -hex 32`) | JWT signing; a known key ⇒ forgeable tokens / 토큰 위조 방지 |
| `EMAIL_VERIFY_DEV_ECHO` | on (local only) | **`0`** / auto-off | Stops codes & reset passwords leaking in API responses / 코드·비번 응답 노출 차단 |
| `PORTAL_ALLOWED_ORIGINS` | `*` | `https://portal.example.org` | Lock CORS to your domain / CORS 도메인 제한 |
| `PORTAL_BASE_URL` | `http://localhost:8025` | `https://…` | Serve over TLS; enables `Secure` cookie / TLS 및 Secure 쿠키 |
| `PORTAL_AUTO_ADMIN` | off | **off** | `1` = a browser on the portal's own machine (loopback, no proxy) opens as `admin` with no password — a personal laptop only / 이 컴퓨터에서 열면 비밀번호 없이 admin, 개인 노트북 전용 |
| `PORTAL_PASSWORD_MIN_LENGTH` | `8` | `8`+ | Minimum length on set / 설정 시 최소 길이 |
| `PORTAL_REGISTER_TOKEN` | disabled | set only if using self-registration / 자가등록 쓸 때만 | Service self-registration bearer |
| `RESEND_API_KEY` + `RESEND_FROM_EMAIL` | unset | **set** | Real email delivery (§5) / 실제 메일 발송 |

**Safety net / 안전장치**: `EMAIL_VERIFY_DEV_ECHO` auto-disables whenever
`PORTAL_SECRET_KEY` is set and `PORTAL_BASE_URL` is not localhost — so a real
deployment cannot leak codes even if the operator forgets the flag. An explicit env
value always wins.
`PORTAL_SECRET_KEY`가 설정되고 `PORTAL_BASE_URL`이 localhost가 아니면 dev echo는 **자동으로 꺼집니다**.
운영자가 깜빡해도 코드가 새지 않습니다. 명시적 환경변수 값이 있으면 그 값이 우선합니다.

Also handled / 추가 반영:
- Responses are **gzip-compressed** (`GZipMiddleware`) — the ~1.7 MB cover-UI bundle
  transfers at ~460 KB. / 응답 gzip 압축으로 번들 전송량 대폭 감소.
- The token cookie gains `Secure` automatically when served over HTTPS. / HTTPS에서 토큰 쿠키에 `Secure` 자동 부여.

---

## 5. Email delivery (Resend) / 이메일 발송 (Resend)

The portal sends verification codes and password-reset emails via
[Resend](https://resend.com) (`app/emailer.py`). Configure:
포털은 인증 코드·비번 재설정 메일을 Resend로 보냅니다. 설정:

```bash
export RESEND_API_KEY="re_xxx"
export RESEND_FROM_EMAIL="portal@your-verified-domain.org"
export RESEND_REPLY_TO="admin@your-org.org"   # optional / 선택
```

Without these, email flows fall back to dev echo (local only) or error out in
production. Verify your sending domain in Resend first.
설정이 없으면 로컬에선 dev echo로, 운영에선 오류로 처리됩니다. Resend에서 발신 도메인 인증을 먼저 하세요.

---

## 6. Third-party services (Indico, wiki engines) / 서드파티 서비스 (Indico, 위키 등)

**한국어** — Indico(CERN), MediaWiki 같은 엔진은 **완전히 별개의 애플리케이션**입니다. 각자
자기 계정 시스템·자기 DB·자기 개인정보 처리방침을 가집니다. 포털에 붙이더라도:

- 포털은 `managed`(서브프로세스) 또는 `external`(원격 URL) 어댑터로 **프록시**만 합니다
  (`SERVICE_CONTRACT.md` 참고). SSO로 넘어가는 것은 **신원(이메일/이름)**뿐입니다.
- 그 앱 안에 쌓이는 데이터(글·첨부·접속 로그·자체 회원정보)는 **그 앱이 자기 정책대로** 저장합니다.
- 따라서 회사 심사는 **포털 + 각 서드파티 앱을 별도로** 봐야 하며, 엔진마다 자체 약관·개인정보
  검토가 필요합니다. (Indico는 GDPR/개인정보 기능이 내장되어 있으니 켜서 설정하세요.)
- SSO로 **어떤 개인정보를 그 앱에 넘기는지**(`identity.accepts_portal_token`, `link_by`)도 검토 대상입니다.

**English** — engines like Indico or MediaWiki are **separate applications** with
their own accounts, storage, and privacy policies. The portal only **proxies** them
(`managed` = subprocess, `external` = remote URL) and can pass **identity (email/name)**
via SSO — but everything stored inside that app is governed by **its own** policy.
A company review must therefore treat the **portal and each third-party app
separately**, and each engine needs its own terms/privacy assessment. Check what
identity fields SSO forwards (`identity.accepts_portal_token`, `link_by`).

---

## 7. Quick production start / 운영 기동 예시

```bash
export PORTAL_SECRET_KEY="$(openssl rand -hex 32)"
export PORTAL_BASE_URL="https://portal.your-org.org"
export PORTAL_ALLOWED_ORIGINS="https://portal.your-org.org"
export RESEND_API_KEY="re_xxx"
export RESEND_FROM_EMAIL="portal@your-org.org"
# EMAIL_VERIFY_DEV_ECHO auto-off here (secret set + non-localhost base url)

cd service_manager && ./run.sh   # check the startup logs show NO [SECURITY] warnings
```

Serve behind a TLS-terminating reverse proxy (nginx/Caddy). Confirm the startup log
prints **no** `[SECURITY]` warnings.
TLS 종단 리버스 프록시(nginx/Caddy) 뒤에 두고, 기동 로그에 `[SECURITY]` 경고가 **없는지** 확인하세요.

---

## 8. Portal-only install / 포털만 설치하기

**한국어** — 서비스를 전부 미리 받을 필요는 없습니다. **포털만 설치**하고, 나중에 홈의
**서비스 매니저** 카드에서 필요한 것만 골라 설치할 수 있습니다.

```sh
git clone https://github.com/lilak-project/web_service.git   # --recursive 없이
```

그다음 관리자로 로그인 → 홈의 **서비스 매니저** 카드를 열면:

- **설치** — 카탈로그의 서비스를 `git clone` → 빌드 → 등록합니다. 진행 로그가 실시간으로
  보이고, 끝나면 홈에 그 서비스 카드가 나타납니다. 공용 UI 킷(`lilak_ui`)이 없으면 먼저
  자동으로 받습니다.
- **업데이트** — 이미 설치된 서비스를 `git pull --ff-only` 후 다시 빌드합니다. ff-only라
  로컬 변경이나 분기가 있으면 덮어쓰지 않고 실패합니다(직접 정리 후 재시도). 실행 중인
  서비스는 반영을 위해 재시작하세요.
- **포털 빌드** — 포털 프론트엔드를 다시 빌드합니다(`git pull --ff-only` 옵션). 빌드 후
  새로고침하면 반영됩니다.

설치가 도중에 실패하면 **이번에 받은** 코드 디렉터리는 지워지므로 그대로 다시 시도할 수
있습니다. 원래 있던 체크아웃은 건드리지 않습니다.

카탈로그는 `service_manager/app/store_catalog.json` 입니다. 항목마다 `repo`, 선택적으로
`branch`(기본 브랜치가 아닌 경우), `private`(비공개 레포 — 서버에 SSH 키 필요)를 둡니다.
매니페스트는 `deploy/seed/<name>/service.json` 을 그대로 쓰되 컨테이너 경로(`/app/...`)를
이 서버 경로로 바꿔 기록하므로, `start.cwd` 를 손으로 고칠 필요가 없습니다.

**필요한 것**: 서버에 `git` + Node(`npm`). 현재 카탈로그는 전부 공개 레포라 GitHub 자격증명
없이 설치됩니다.

**English** — you do not need to fetch every service up front. Install the **portal
alone** (clone without `--recursive`), then pick services later from the **Service
Manager** card on Home:

- **Install** — `git clone` → build → register a catalog service, with a live log;
  its card appears on Home when the job finishes. The shared UI kit (`lilak_ui`) is
  fetched automatically if absent.
- **Update** — `git pull --ff-only` an installed service, then rebuild. ff-only, so
  local edits or a diverged branch fail the job rather than being overwritten;
  restart the service to pick the update up.
- **Build portal** — rebuild the portal frontend (optionally `git pull --ff-only`
  first); refresh the page afterwards.

A failed install deletes the checkout **it** created, so you can just retry; a
checkout that was already there is left alone.

The catalog is `service_manager/app/store_catalog.json`: each entry has a `repo`,
optionally `branch` (when the portal-ready code is not on the default branch) and
`private` (needs an SSH key on the server). Manifests come from
`deploy/seed/<name>/service.json` with container paths (`/app/...`) re-rooted at this
server's stack directory, so there is no `start.cwd` to fix up by hand.

**Requires** `git` + Node (`npm`) on the server. Every current catalog entry is a
public repo, so no GitHub credentials are needed.

> **Create service** (the other admin card) also works on a portal-only checkout —
> it fetches the kit the same way.
> **Create service**(서비스 만들기) 카드도 포털만 받은 상태에서 동작합니다 — 킷을 같은
> 방식으로 받아옵니다.

---

## 9. Mirroring a service across servers / 서버 간 서비스 동기화

**한국어** — 서로 다른 서버의 포털끼리 **서비스 단위로** 데이터를 미러링할 수 있습니다.
예: `s2`의 elog를 원본으로 두고 `s1`이 사본을 유지, 동시에 `s3`의 asset_manager를
`s1`이 미러링. 설정은 **관리 모드 → 서비스 카드 → 동기화** 에 있습니다.

**가장 쉬운 방법 — 주소로 요청**: sub 서버에서 같은 서비스 → 동기화 → `main 연결`에 main 주소를 넣고
(프로젝트 하나만이면 그 이름도) `연결 요청`. main 화면에 요청이 확인 번호와 함께 뜨고, 관리자가 번호를 확인해
`승인`하면 sub가 알아서 토큰을 받아 프로젝트를 만들고 동기화를 시작합니다. 토큰은 아무도 볼 필요가 없습니다.
자세한 규약은 `HANDSHAKE.md`.

**또는 연결 코드**: main에서 역할을 `main (원본)`으로 두면 **연결 코드**(`lilak-sync:…`) 한
줄이 나옵니다. 주소 칸이 `localhost`면 다른 서버가 닿는 이름(`kiki.local`)이나 IP로 고친 뒤 코드를
복사하세요. sub 서버에서 같은 서비스 → 동기화 → `연결 코드`에 붙여넣고 `받기`를 누르면, 프로젝트가 없으면
만들고 연결(양방향 여부는 main 설정을 따름)한 뒤 바로 첫 동기화를 합니다. 프로젝트 줄의 `Sync`에서 만든
코드는 그 프로젝트만, 서비스의 코드는 서비스 전체를 연결합니다. 코드에는 토큰이 들어 있으니 비밀번호처럼 다루세요.

**설정 순서 (직접 입력)**

1. **원본 서버(main)** — 해당 서비스에서 역할을 `main (원본)`으로 바꾸면 **주소 + 토큰**이
   나옵니다. (토큰이 새면 데이터가 통째로 읽히므로 채팅 등으로 흘리지 마세요. 유출 시
   `재발급` — 연결된 sub는 다시 연결해야 합니다.)
2. **사본 서버(sub)** — 같은 이름의 서비스에서 역할을 `sub (미러)`로 바꾸고 주소·토큰을
   붙여넣습니다. `읽기 전용으로 잠그기`는 켜 두는 것을 권합니다.
3. `자동`에서 주기를 고르고(수동만 / 1 / 5 / 15 / 60분) **연결 저장**. `지금 동기화`로
   즉시 한 번 받을 수도 있습니다.

**동작 방식**

- **sub가 가져갑니다(pull).** main은 sub 주소를 몰라도 되고, sub만 main에 닿으면 됩니다.
- **바뀐 파일만** 전송합니다(파일별 SHA-256 비교). 변경이 없으면 0바이트입니다.
- SQLite는 **일관 스냅샷**(backup API)으로 뜹니다 — 서비스가 쓰는 중이어도 안전합니다.
- main에서 지워진 파일은 sub에서도 지워집니다. 다만 **main에 없는 프로젝트는 그대로 둡니다** —
  미러는 추가·갱신만 하고 프로젝트를 통째로 삭제하지 않습니다.
- **sub의 수정은 다음 동기화 때 사라집니다.** 그래서 읽기 전용 잠금이 기본이며, 켜져 있으면
  프록시가 쓰기 요청(GET/HEAD 외)을 403으로 막습니다.

**계정과 권한**

계정은 **서버마다 독립**입니다. 동기화되는 것은 프로젝트 데이터뿐이고, 매니저 권한도 각
서버에서 따로 관리합니다. 미러를 처음 받으면 sub에는 그 서비스를 쓸 수 있는 사람이
없으므로, **동기화 → 권한** 에서:

- `main 권한 확인` — main의 권한을 이 서버 계정과 대조해 **미리보기**만 합니다
  (아이디 우선, 없으면 이메일로 매칭. 이메일로만 맞거나 이메일이 다르면 표시됩니다).
- `이 서버 계정에 적용` — 확인 후 실제로 부여합니다. 이 서버에 계정이 없는 사람은
  **건너뜁니다(계정을 만들지 않습니다)**. 여러 번 눌러도 중복되지 않습니다.

권한 이전은 **관리자가 직접 누를 때만** 일어납니다 — 데이터 동기화가 권한을 옮기는 일은
없습니다.

**양방향** — 레코드마다 파일 하나로 저장하는 서비스(note, author/reference/activity/asset
manager)는 양쪽에서 고쳐도 됩니다.

- main: `양방향 — sub 에서 고친 것도 받기`를 켭니다. 꺼져 있으면 토큰이 있어도 쓰기는 거부합니다.
- sub: `방향`을 `양방향`으로 두고 저장합니다(읽기 전용 잠금은 쓰이지 않습니다). `실시간`이면 몇 초 안에 양쪽이 맞춰집니다.
- 여전히 **sub가 주도**합니다: main의 변경을 가져오고, 자기 변경을 main에 보냅니다. sub는 양쪽이
  마지막으로 같았던 상태를 `data/<svc>/.sync-base/` 에 기억해, 한쪽만 바뀐 파일은 그쪽을 따르고
  양쪽이 다 바꾼 파일만 합칩니다 — 레코드(JSON)는 필드별로(같은 필드면 나중에 저장한 쪽),
  노트·첨부는 main 것을 그 이름에 두고 sub 것을 `이름 (충돌 날짜)` 사본으로 남깁니다.
- 각 서버의 장부(`data/_local.json`, `.history/`, `backups/`, 옛 `data.json*`)는 오가지 않습니다.
- sub의 `프로젝트` 체크로 **일부 프로젝트만** 동기화할 수 있습니다(아무것도 고르지 않으면 전부). 미러·양방향 모두 같습니다.

**프로젝트별 연결** — 관리 모드의 프로젝트 줄마다 `Sync` 버튼이 있습니다. 거기서 켜면 그 프로젝트는
서비스 설정 대신 **자기 연결**(역할·상대 서버·토큰·방향)을 씁니다(`data/<svc>/sync/<프로젝트>.json`).

- main에서 프로젝트 하나에 내준 토큰은 **그 프로젝트만** 엽니다 — 목록에도 다른 프로젝트가 안 보입니다.
  서비스 토큰도 따로 연결된 프로젝트는 열지 못합니다.
- 그래서 프로젝트마다 원본이 다른 서버여도 되고(`notes`는 여기가 main, `lab`은 저쪽이 main), 상대 서버가 달라도 됩니다.
- sub에서 받으려면 그 서버에 **같은 이름의 빈 프로젝트를 먼저 만든 뒤** 그 줄의 `Sync`에서 연결합니다.
- 읽기 전용 잠금도 프로젝트별입니다. 끄면(`off`) 그 프로젝트는 다시 서비스 연결을 따릅니다.
- **데이터베이스를 쓰는 서비스(elog)는 양방향이 안 됩니다** — 그 프로젝트는 건너뜁니다.

**English** — portals on different servers can mirror a service's project data:
`s2`'s elog as the source with `s1` keeping a copy, while `s1` also mirrors
`s3`'s asset_manager. Configure it under **manage mode → service card → Sync**.

**Quickest — ask by address**: on the sub, same service → Sync → `Link to`, type
main's address (and a project name for one project) and press `Ask`. The request shows
on main with a six-digit pin; once main's admin checks the pin and approves, the sub
collects the token itself, makes the project and starts syncing — nobody sees a token.
See `HANDSHAKE.md`.

**Or the connection code**: with the role at `main`, the panel shows one
`lilak-sync:…` code (fix the address first if it says localhost — use a name or IP the
other server can reach). On the other server, paste it under the same service → Sync →
`Code` and press `Join`: it makes the project if missing, links it (two-way if main
accepts edits) and runs the first sync. A project row's code links that project; the
service's links the whole service. The code holds the token — treat it as a secret.

Or by hand:

1. On the **source**, set the role to `main` — it shows a **URL + token** (treat the
   token as a secret: it grants a full read of that service's data; `Rotate` if it
   leaks, then re-pair every sub).
2. On the **mirror**, set the role to `sub`, paste both, and keep `lock read-only` on.
3. Choose an `Auto` interval (manual / 1 / 5 / 15 / 60 min) and **Save link**;
   `Sync now` pulls immediately.

How it behaves: the **sub pulls** (main never needs to reach it); only files whose
SHA-256 differs are transferred (an unchanged project costs zero bytes); SQLite is
copied as a consistent snapshot, safe while the service is running; files deleted on
main are deleted on the sub, but **projects absent on main are left alone**; and
edits made on a sub are discarded by the next pull — hence the read-only lock, which
makes the proxy refuse anything other than GET/HEAD.

Accounts are **per-server** and never synced, so a fresh mirror has nobody able to
use it. Under **Sync → Grants**, `Check main` previews main's grants matched against
local accounts (by username, else email — email-only and mismatched-email matches are
flagged), and `Apply here` grants them. People without a local account are skipped —
this never creates accounts — and re-applying is a no-op. It runs only when an admin
asks; a data sync never moves permissions.

**Two-way** — services that keep one file per record (note; author, reference,
activity and asset manager) can be edited on both servers. On main tick `Two-way —
accept edits made on the sub` (without it a token cannot write); on the sub set
`Direction` to `two-way` (the read-only lock no longer applies), `live` to converge
within seconds. The sub still drives: it pulls main's changes and pushes its own,
remembering what the two last agreed on (`data/<svc>/.sync-base/`), so a file changed
on one side follows that side and only a file changed on both is merged — records
(JSON) field by field (the later save wins a field changed on both), notes and
attachments by keeping main's at the name and the sub's as a `name (충돌 date)` copy.
Each server's bookkeeping (`data/_local.json`, `.history/`, `backups/`, old
`data.json*`) never moves. Ticking `Projects` on the sub syncs only those (none ticked = every
project), one-way or two-way.

**Per-project links** — each project row in manage mode has a `Sync` button: turned
on, that project uses its own link (role, partner, token, direction) instead of the
service's (`data/<svc>/sync/<project>.json`). A project's token opens that project
alone — the others are not even listed — and the service's token no longer opens
it, so projects can have different sources and different partners. To receive one
on a sub, create an empty project of the same name there first, then link it from
its row. The read-only lock is per project too; `off` hands it back to the
service's link. **Services on a database (elog) cannot go two-way** — their
projects are skipped.

## 10. MCP tokens / MCP 토큰

**한국어** — `/mcp`는 Claude와 Codex 같은 에이전트가 노트와 랙 서비스를 도구로 쓰는 입구입니다. 토큰은 **설정 → 시스템 → MCP 토큰**에서 발급하고 끊습니다. 관리자만 볼 수 있습니다. 쉘에서는 `python -m app.mcp_tokens new|list|revoke`로 같은 일을 합니다.

- **저장:** 해시만 저장합니다. 토큰 원문은 발급할 때 한 번만 보이고, 관리자도 다시 볼 수 없습니다. 잃어버리면 끊고 새로 발급합니다.
- **권한:** 주인 계정이 들어갈 수 있는 곳 안에서만 동작합니다. 범위(`note`, `authors/authors`처럼 쉼표로 구분)를 주면 그 안으로 더 좁혀집니다. 비우면 주인 계정의 권한 전체입니다.
- **쓰기:** 읽기 토큰은 조회와 받은편지함 제안만 합니다. 쓰기 토큰은 노트에 바로 씁니다. 랙 기록을 바로 고치는 도구는 없고, 일정은 제안만 할 수 있습니다.
- **이슈:** `list_issues`는 관리자 토큰이면 모든 이슈를, 다른 토큰이면 주인의 이슈만 읽습니다. `reply_issue`(답과 완료)는 관리자의 쓰기 토큰만 합니다. 첨부 파일은 이름, 크기, 받을 경로만 넘깁니다.
- **통하는 곳:** `/mcp`에서만 통합니다. `/api`와 `/pp`에서는 인증되지 않습니다.
- **멈추는 경우:** 끊거나, 만료되거나(기본 180일), 주인 계정이 비활성화되면 멈춥니다. **"모든 기기에서 로그아웃"과 비밀번호 변경은 토큰을 끊지 않으니**, 계정이 샜다고 의심되면 토큰도 따로 끊으세요.
- **서버마다 따로:** 토큰은 동기화되지 않습니다.
- **공개 서버:** `/mcp`도 포털과 같은 주소로 열립니다. 토큰은 비밀번호처럼 다루고 HTTPS로만 쓰세요. 도구의 쓰기 호출은 토큰 이름과 대상 id로 포털 로그에 남고, 토큰 원문은 남지 않습니다.

**English** — `/mcp` is where agents such as Claude and Codex use the notes and rack services as tools. Issue and revoke tokens under **Settings → System → MCP tokens** (managers only), or from a shell with `python -m app.mcp_tokens new|list|revoke`.

- **Storage:** only a hash is kept. The token is shown once when issued and nobody can read it back; if it is lost, revoke it and issue another.
- **Reach:** a token reaches only what its owner's account can. A scope (comma-separated, such as `note,authors/authors`) narrows that further; empty means all of the owner's access.
- **Writing:** a read token can look things up and leave proposals in the inbox. A write token also writes notes directly. No tool changes rack records directly, and activities can only be proposed.
- **Issues:** `list_issues` shows a manager's token every issue and any other token its owner's own; `reply_issue` (answer, resolve) is a manager's write token only. Attachments come as name, size and fetch path, never the file.
- **Where it works:** at `/mcp` only. `/api` and `/pp` do not accept it.
- **What stops it:** revoking, expiry (180 days by default), or the owner being deactivated. **"Sign out everywhere" and a password change do not revoke tokens**, so revoke them too if an account may be compromised.
- **Per server:** tokens do not sync.
- **Public servers:** `/mcp` is served at the portal's address. Treat tokens like passwords and use HTTPS only. Write calls are logged with the token's name and the target id, never the token itself.

## 11. Note's slide PDF needs Chrome / 노트 슬라이드 PDF에는 Chrome이 필요함

**한국어** — 노트의 "슬라이드 크기 PDF"는 note 서비스가 headless Chrome으로 자기 인쇄 페이지를 찍어서 만듭니다. 도커 이미지에는 Chrome을 **넣지 않습니다**. 넣으면 400MB쯤 커지고, 이 기능 하나 때문입니다. Chrome이 없으면 그 버튼만 "Chrome이 없다"(503)고 답하고, 나머지는 그대로 동작합니다. 쓰려면 아래 가운데 하나를 고르세요.

- **네이티브 설치(맥, `run-native.sh`):** Google Chrome이나 Chromium을 설치합니다. note가 `/Applications/Google Chrome.app`, `/Applications/Chromium.app`, PATH의 `chromium`·`chromium-browser`·`google-chrome`을 차례로 찾습니다.
- **다른 위치:** 환경변수 `NOTE_CHROME`에 실행 파일 경로를 줍니다.
- **도커:** 호스트에 깔린 Chrome은 컨테이너가 쓸 수 없습니다(라이브러리가 다름). 꼭 필요하면 이미지를 직접 확장합니다. 한글 글꼴(`fonts-noto-cjk`)과 멈춘 Chrome을 끌 `procps`도 함께 넣습니다.
  ```dockerfile
  FROM lilak-web-portal:latest
  RUN apt-get update && apt-get install -y --no-install-recommends chromium fonts-noto-cjk procps \
      && rm -rf /var/lib/apt/lists/*
  ```
- **주의:** 서버의 Chrome은 노트 본문에 있는 바깥 그림 주소도 가져옵니다. 공개 서버에서는 이 점을 알고 켜세요.

**English** — Note's "slide-size PDF" is printed by a headless Chrome from the service's own print page. The Docker image does **not** ship Chrome (about +400 MB for this one button); without it that button answers 503 and everything else works. To enable it, pick one:

- **Native install (Mac, `run-native.sh`):** install Google Chrome or Chromium. Note looks in `/Applications/Google Chrome.app`, `/Applications/Chromium.app`, then `chromium`, `chromium-browser`, `google-chrome` on PATH.
- **Elsewhere:** set `NOTE_CHROME` to the executable.
- **Docker:** a Chrome on the host cannot be used from the container (different libraries). If needed, extend the image yourself as above, with `fonts-noto-cjk` for Korean and `procps` to stop a Chrome that hangs.
- **Note:** the server's Chrome also fetches outside image URLs written in the note; keep that in mind on a public server.

## 12. Portal issues ↔ GitHub / 포털 이슈와 GitHub 이슈 동기화

**한국어** — 포털 이슈(버그·제안·문의)를 공개 저장소 `lilak-project/web_service` 의 issue 와 양쪽으로 맞춥니다 (`app/routers/issues.py`). 본 포털(portal.stellarpiece.com)만 GitHub 와 직접 주고받고, 다른 서버의 포털은 본 포털에 짝지어 올립니다. 설정이 없으면 조용히 꺼져 있습니다.

- **무엇이 오가나 (1:1):** 포털 이슈는 GitHub issue 와 같은 모양입니다. 제목·본문(Markdown)·라벨(종류가 라벨 하나, `server:<서버>` 라벨)·상태(열림 / 닫힘 + 이유 completed·not planned)·댓글, 그리고 제목·본문·댓글 수정과 댓글 삭제가 양쪽으로 오갑니다. GitHub 에서 직접 연 issue 도 포털로 들어옵니다(GitHub 아이디로 표시). 포털은 GitHub 번호(#n)를 보여 주고, 글 속 `#n` 은 그 이슈로 이어집니다. 닫기·다시 열기·라벨·제목 바꿈은 양쪽에 타임라인 줄로 남습니다. 담당자(assignee)는 포털 계정과 GitHub 아이디를 잇는 곳이 없어 옮기지 않고, 반응·마일스톤도 옮기지 않습니다. 양쪽이 같은 때 고쳤으면 아직 안 보낸 포털 쪽 변경이 이깁니다.
- **공개 저장소:** 글 맨 앞은 `**포털 이름** (서버):` 뿐이고 이메일·계정 정보는 넣지 않습니다. 첨부는 올리지 않고 포털 링크만(로그인해야 열림). 연결을 처음 켠 **뒤에** 들어온 이슈만 올라가고, 그 전 이슈는 포털에 남습니다.
- **종류:** 버그·제안·문의는 기본으로 올라가고 새 종류 `이 서버만`(local)은 올라가지 않습니다. 관리자가 이슈 화면의 "이슈 동기화"에서 종류마다 바꿉니다.
- **본 포털 환경변수** (값은 직접 만들어 `.env` 에 넣고, 코드·노트·커밋에 쓰지 않습니다):
  - `GITHUB_ISSUES_REPO=lilak-project/web_service`
  - `GITHUB_ISSUES_TOKEN` — fine-grained personal access token. Repository access: **Only select repositories → lilak-project/web_service**, Permissions: **Issues: Read and write** 하나만(Metadata: Read 는 자동). 조직 저장소라 조직이 fine-grained 토큰을 승인해야 할 수 있습니다. 만료일을 두고 만료 전에 바꿉니다.
  - `GITHUB_WEBHOOK_SECRET` — 긴 임의 문자열(예: `openssl rand -hex 32`).
- **webhook 등록:** GitHub 저장소 → Settings → Webhooks → Add webhook. Payload URL `https://portal.stellarpiece.com/api/github/webhook` (이슈 화면에 그대로 나옴), Content type `application/json`, Secret 은 위 값, "Let me select individual events" → **Issues**, **Issue comments** 만. 서명이 맞지 않는 요청은 401 로 거절합니다. 공개 저장소라 누구나 issue 를 열 수 있고, 연 것은 포털 이슈로 들어옵니다.
- **다른 서버의 포털:** GitHub 토큰 없이 이슈 화면 "이슈 동기화"에 본 포털 주소를 넣고 **main 에 연결 요청** → 본 포털 관리자가 같은 화면에서 확인 번호가 같은지 보고 **승인**(HANDSHAKE.md §4.1 과 같은 방식). 하위 포털은 1분마다 자기 이슈를 올리고 본 포털 쪽 댓글·상태를 받아 옵니다. 본 포털이 하위 포털에 닿을 필요는 없습니다. 끊기는 양쪽 화면에서 합니다.
- 바꾼 뒤에는 1분 안에 반영되고, "지금 동기화" 로 바로 돌릴 수 있습니다. 실패한 것은 다음 차례에 다시 보냅니다.

**English** — Portal issues stay in step with issues of the public repository `lilak-project/web_service`, both ways (`app/routers/issues.py`). Only the main portal talks to GitHub; other portals pair with it. Unconfigured, it is silently off.

- 1:1 with GitHub: title, Markdown body, labels (the kind is one, plus `server:<host>`), open / closed with its reason (completed, not planned), comments, edits of title, body and comments, and comment deletions travel both ways; issues opened on GitHub come in under the GitHub login. The portal shows the GitHub number, `#n` links to that issue, and close / reopen / label / rename are timeline events on both sides. Assignees (no portal↔GitHub account link), reactions and milestones are not carried. When both sides changed, the portal's unsent change wins.
- Public repository: a post starts with `**portal name** (server):` only — no e-mail or account detail; attachments stay on the portal as links. Only issues filed **after** the link is first made are sent.
- Kinds: bug, recommendation, inquiry go by default; the new `local` kind never does unless an admin turns it on (Issues → Issue sync).
- Main portal env (create the values yourself; never in code, notes or commits): `GITHUB_ISSUES_REPO=lilak-project/web_service`; `GITHUB_ISSUES_TOKEN`, a fine-grained token limited to that one repository with **Issues: Read and write** only (the organisation may have to approve it; give it an expiry); `GITHUB_WEBHOOK_SECRET`, a long random string.
- Webhook: repository Settings → Webhooks → Add: payload URL `https://portal.stellarpiece.com/api/github/webhook`, content type `application/json`, the secret above, events **Issues** and **Issue comments** only. Unsigned or wrongly signed calls get 401. Anyone can open an issue on a public repository, and what they open lands in the portal.
- Other portals: Issues → Issue sync → main's address → ask; main's admin approves after matching the pin (as HANDSHAKE.md §4.1). The sub sends and fetches every minute; main never has to reach it.

## 13. Chat rooms with an owner / 주인이 있는 대화방

A chat room set to "Only me" (`chat`, room settings) is open to its owner only, other managers included; connecting an agent does not change who sees a room. The rule is one file,
`data/chat/projects/<room>/.owner`: the owner's username. An account made **after** that file's time is taken for a
later one of the same name and refused. Archiving, restoring and moving the data folder in the portal keep file times.
If the owner is shut out — the room was moved to a portal where the account is newer, or unpacked with old file times —
no screen can undo it; on the server run `touch data/chat/projects/<room>/.owner`. Copy with times kept (`cp -p`, `rsync -a`).
The owner may ask people in (room settings): `.access.json` in the same folder keeps them with the time each was asked, and
the groups (share sets) the room is in. Someone asked in reads and writes the room and changes none of its settings; an account
made after that time is not let in. The portal alone writes this file.
A project with an owner, the write-up note `note/chat` too, is never synced, and only its owner can export it.

**One room on two servers** (the room's Sync button in the chat service's projects, or Settings → Sync): a room of the same project name on both is linked on its own,
always two-way; the service as a whole cannot be. What is said, the files sent and what is taken back travel, as files in the room's `talk/` folder (`app/room_sync.py`); the agent, the groups,
who was asked in and the owner do not. The link opens the room to whoever may enter it on the other server. A word from there shows the writer's name and server, belongs to no account here, and
asks nothing of the agent here. Who may delete a message on one server deletes it on both. An export of the project leaves `talk/` out; after the link is cut the folder stays until the room is deleted. Message numbers (#12) differ between the servers. Leave "once a day into notes" on at one of them only if their notes are synced too. Connect the two servers' clocks to the network: the order is by time.

**A room's agent** (room settings → Claude or Codex) runs the `claude` or `codex` command on the portal's computer, as the account
the portal runs under. Install the command and sign it in there (`claude auth login`, `codex login`), or register an API key under
Agents. There is no service to add: the portal starts `python -m app.agent_worker --room chat/<room>` when something is handed to
the agent, and it ends when nothing is left. Portal managers and the managers of the room's groups (admins of every
project in them) may use it, and those given it in the room settings; what others write reaches it only when one of these hands the
discussion over. For those given it, the agent changes only the projects they may enter themselves, and never gets this computer. It acts with the rights of the manager who connected it and reaches the room and the
projects of its groups only. This computer's files and commands are shut unless a manager opens them in that room, for every group it is in
(`data/_portal/agent_commands.json`). The room has one conversation with its agent; when the rights of who asks change, a new one begins and the agent reads the room again. While they are shut, a portal manager may name folders in the room settings that the agent can read (`data/_portal/agent_folders.json`, read only, by the portal's own tool; PDFs need `pdftotext`, from poppler); everyone who may use the agent can ask for what is in them. Hidden files are not read, but a key or password in an ordinary file there is: look before adding a folder. Changing the room's groups shuts both again. **On a server, think before opening them: not only portal managers but the managers of the room's groups (in a room with no group, the admins of that room's project) then run commands on that server. Open, they can, through the agent, do what the portal's account can on this computer: its home folder, API keys and the portal's data are readable.** Logs, the
conversation's id and the files sent in the room are in `data/_portal/agent_rooms/<room>/`.

**A session of your own in a room** (room settings → My open session): instead of starting the agent for each message, the portal writes into one
session kept open on its computer, seen in the terminal and in the room alike. The portal manager who connected the agent turns it on, runs the
command shown there (`scripts/room_session.py chat/<room>`), and alone may use it: the session has all the rights they gave it. Codex: the
thread lives in Codex's daemon (`codex app-server daemon`), so the terminal may be closed; the older relay for the System room is not needed for this.
Claude: a [channel](https://code.claude.com/docs/en/channels), a research preview: the terminal stays open, and Claude asks at each start whether to load a development channel.
What a session asks leave for is answered in the terminal only. The portal must run on the same computer and account as the session (not in a container). Other programs of that account can write to the session too, an agent in a room with files and commands open among them.

**Putting a room into notes** (the Tidy button; once a day where room settings → Notes is on, after 6:00 server time, when something was said): the
room's agent writes what was decided into the notes of the room's group, and reaches nothing but the room, those notes and the group's inbox. A private room goes to
`note/chat`, and only when that belongs to who connected the agent. Each round is a run of its own and costs one. Auto tasks can pause all of them.

대화방(`chat`) 설정에서 "나만"을 고른 방은 주인만 들어가고 다른 매니저도 막힙니다. agent를 연결해도 볼 수 있는 사람은 바뀌지 않습니다. 규칙은 `data/chat/projects/<방>/.owner` 파일 하나이고, 안에 주인의
계정 이름이 있습니다. 이 파일의 시간보다 **나중에** 만든 계정은 이름만 같은 다른 계정으로 보고 거절합니다. 포털의 보관,
되살리기, 데이터 폴더 옮기기는 파일 시간을 지킵니다. 방을 계정이 더 새것인 포털로 옮겼거나 파일 시간이 옛 값으로 풀려
주인이 막히면 화면에서는 풀 수 없습니다. 서버에서 `touch data/chat/projects/<방>/.owner`를 하세요. 복사할 때는 시간을
지키세요(`cp -p`, `rsync -a`).
주인은 방 설정에서 사람을 부를 수 있습니다. 같은 폴더의 `.access.json`에 부른 사람과 그 시간, 방이 속한 그룹(공유 세트)이
적힙니다. 부른 사람은 방을 읽고 쓸 수만 있고 설정은 바꾸지 못합니다. 그 시간보다 나중에 만든 계정은 들어오지 못합니다.
이 파일은 포털만 씁니다.
주인이 있는 프로젝트(정리 노트 `note/chat`도)는 다른 서버와 동기화되지 않고, 주인만 내보낼 수 있습니다.

**방 하나를 두 서버에서**(대화방 서비스의 프로젝트 목록에서 그 방의 Sync 단추, 또는 설정 → 동기화): 두 서버에 같은 이름의 프로젝트로 있는 방을 방마다 따로, 늘 양방향으로 연결합니다.
대화방 서비스 전체를 한 번에 연결할 수는 없습니다. 나눈 글, 보낸 파일, 지운 표시가 방의 `talk/` 폴더에 파일로 놓여 오가고(`app/room_sync.py`), agent·그룹·부른 사람·주인 설정은 가지 않습니다.
연결하면 저쪽 서버에서 그 방에 들어갈 수 있는 사람도 글을 봅니다. 저쪽에서 온 글에는 쓴 사람의 이름과 서버 이름이 나오고, 이쪽의 어느 계정의 글도 아니어서 이쪽 agent에게 일을 시키지 못합니다.
한쪽 서버에서 글을 지울 수 있는 사람(쓴 사람, 방 관리자)이 지우면 양쪽에서 지워집니다.
프로젝트를 내보낼 때 `talk/`는 빠지고, 연결을 끊은 뒤에는 방을 지울 때까지 남습니다.
글 번호(#12)는 서버마다 다릅니다. 노트도 함께 동기화되는 그룹이면 하루 한 번 정리는 한쪽에서만 켜세요. 글 순서는 시간으로 정하므로 두 서버의 시계가 맞아야 합니다.

**대화방을 노트로 정리**(정리 단추, 또는 방 설정의 노트 정리를 켠 방에서 하루 한 번, 서버 시간 아침 6시 이후 새 글이 있을 때): 방의 agent가 정한 것을
방이 든 그룹의 노트에 씁니다. 이때 보고 쓸 수 있는 것은 그 방과 그 노트, 그룹의 받은 편지함뿐입니다. 비공개 방은 `note/chat`에 쓰고, 그 노트의 주인이 agent를
연결한 사람일 때만 됩니다. 한 번마다 agent 실행 한 번만큼 사용량이 듭니다. 자동 작업 목록에서 전체를 멈출 수 있습니다.

**방의 agent**(방 설정 → Claude 또는 Codex)는 포털이 도는 컴퓨터에서, 포털을 켠 계정으로 `claude`나 `codex` 명령을 실행합니다.
그 컴퓨터에 명령을 설치하고 로그인하거나(`claude auth login`, `codex login`) Agents 화면에 API 키를 등록하세요. 따로 켜 둘
프로그램은 없습니다. agent에게 글이 전달되면 포털이 `python -m app.agent_worker --room chat/<방>`을 켜고, 할 일이 없으면 끝납니다.
agent는 포털 매니저, 그룹 매니저(방의 그룹에 든 프로젝트 모두의 관리자), 방 설정에서 권한을 받은 사람만 씁니다. 다른 사람의 글은
이들이 토론을 전달할 때만 agent에게 갑니다. 권한을 받은 사람이 전달하면 agent는 그 사람이 들어갈 수 있는 프로젝트만 바꾸고, 이 컴퓨터의
파일과 명령은 쓰지 못합니다. agent는 연결한 매니저의 권한으로 일하고, 그 방과 방이 속한 그룹의 프로젝트만 봅니다. 이 컴퓨터의 파일과 명령은 매니저가 그 방에서, 방의
모든 그룹에 대해 허용해야 쓸 수 있습니다(`data/_portal/agent_commands.json`). 막아 둔 동안에도 포털 매니저가 방 설정에서 agent가 읽을 폴더를 정할 수 있습니다(`data/_portal/agent_folders.json`, 읽기만, 포털의 도구로 읽음. PDF는 poppler의 `pdftotext` 필요). agent를 쓸 수 있는 사람은 누구나 그 내용을 물어볼 수 있습니다. 숨긴 파일은 읽지 않지만, 보통 파일에 적힌 키나 비밀번호는 읽히니 더하기 전에 폴더 안을 확인하세요. 방의 그룹을 바꾸면 둘 다 지워집니다. agent의 대화는 방마다 하나이고, 전달하는 사람의 권한이 달라지면 새로 시작해 방의 글을 다시 읽습니다. **서버에서는 조심해서 허용하세요. 포털 매니저가 아닌
그룹 매니저(그룹이 없는 방은 그 방의 프로젝트 관리자)도 그 서버의 명령을 쓰게 됩니다. 허용하면 이들이 agent를 통해 포털 계정이 이 컴퓨터에서 할 수 있는 일을 합니다. 홈 폴더, API 키, 포털 데이터도 읽힙니다.** 기록, 대화 번호, 방에 올린 파일은 `data/_portal/agent_rooms/<방>/`에 있습니다.

**방에 내 세션 연결**(방 설정 → 켜 둔 내 세션): 글마다 agent를 실행하는 대신, 포털이 있는 컴퓨터에 켜 둔 세션 하나에 글을 넣습니다. 터미널과 방에서
같은 세션을 봅니다. agent를 연결한 포털 매니저가 켜고, 화면에 나온 명령(`scripts/room_session.py chat/<방>`)을 터미널에서 실행합니다. 세션은 그
사람이 준 권한을 모두 가지므로 그 사람만 쓸 수 있습니다. Codex는 세션이 Codex 데몬(`codex app-server daemon`)에 있어 터미널을 닫아도 됩니다. System 방의
예전 중계 프로그램은 여기에 필요 없습니다. Claude는 시험판 기능인 [채널](https://code.claude.com/docs/en/channels)을 씁니다. 터미널을 켜 두어야 하고, 켤 때마다 개발용 채널을 쓸지 묻습니다.
세션이 묻는 허락은 터미널에서만 답합니다. 포털과 세션이 같은 컴퓨터, 같은 계정에 있어야 합니다(컨테이너 안의 포털은 안 됨). 같은 계정의 다른 프로그램도 이 세션에 글을 넣을 수 있습니다. 파일과 명령을 허용한 다른 방의 agent도 그렇습니다.
