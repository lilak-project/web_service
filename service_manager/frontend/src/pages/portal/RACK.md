# RACK

포털 화면의 공통 어휘. 회색 바닥에 흰 모듈이 위아래로 꽂히고, 모듈마다 색
명판이 붙습니다 — 19인치 랙에 꽂힌 계측 모듈과 같은 구조라 **RACK** 이라
부릅니다.

RACK이 아닌 쪽은 **DOCK** 입니다. kit 기본 화면(`AppShell`)이 그쪽이고, 둥근 카드와
알약 배지, 탭이 꽂힌 색 위쪽 바를 씁니다. elog, nptoy, analysis, stark_planner가
DOCK입니다. 설명은 `lilak_ui/README.md`에 있습니다.

## 규칙 셋

1. 화면은 **회색 바닥**입니다. 내용이 바닥에 직접 놓이지 않고 흰 **모듈** 위에 놓입니다.
2. 모듈의 제목은 위에 떠 있는 제목이 아니라 **명판**(`.set-bar`)입니다. 띠 색이 종류를 말하므로 굵게 쓰지 않습니다.
3. 모듈 안은 전부 한 크기의 **줄**입니다. 사실은 **표**(`.set-card`), 기록 목록은 **채널**(`.set-row`). 세로줄은 긋지 않습니다.

되돌릴 수 없는 것은 한 화면에 하나, 맨 아래, 빨간 명판 모듈로 모읍니다.

## 부품

| 부품 | 클래스 | 컴포넌트 | 무엇 |
|---|---|---|---|
| 모듈 | `.set-panel` | `Panel` | 바닥 위의 흰 상자 |
| 명판 | `.set-bar` | `Panel`의 `title`/`strip` | 모듈의 제목이자 종류 표시 |
| 표 | `.set-card` | `Field` · `FieldActions` | 이름/값 두 칸 격자 |
| 채널 | `.set-row` | `Row` | 기록 한 건 |
| 표시등 | `.set-pill` | `Pill` | 상태 |

부품은 전부 [`Field.jsx`](Field.jsx), 생김새는 [`settings.css`](settings.css),
화면 아래 한 줄짜리 알림은 [`settingsMsg.jsx`](settingsMsg.jsx).

**체크박스**는 부품 컴포넌트가 아니라 기본 `<input type="checkbox">` 그대로입니다(라벨 클릭, Tab,
키보드가 그대로 됩니다). 생김새는 키트 한 곳에서만 그립니다(`lilak_ui/src/theme/controls.css`):
15px 직각 네모, 1px 테두리, 체크하면 강조색 바탕에 흰 체크, 필터에서 뺀 값(indeterminate)은
가운데 가로줄, 누를 수 없으면 흐리게. 색은 변수 `--check-on`·`--check-mark`·`--check-edge`·`--check-bg`로만
정합니다 — 포털 화면은 기본값(DOCK 토큰), rack 서비스는 `lilak_rack/racklist/rack.css`의 `.rl`이 RACK 색
(`--rk-cite-t`, `--rk-panel`, `--rk-dim`)으로. rack.css에서 모양을 따로 그리지 않습니다.
노트 본문의 할 일 상자(`- [ ]`)는 같은 모양이되 글자 줄 안에 있어 글자 크기를 따릅니다(note.css `.nt-cm-box`).

## 명판 색

색이 화면의 종류를 말합니다.

색이 아니라 **종류**가 이름입니다 — 색은 언제든 바뀔 수 있고, 아래 목록의 명판
칸은 그때마다 고쳐 쓸 것이 아니니까요.

| 명판 | 변수 | 지금 색 | 어디에 |
|---|---|---|---|
| 설정 | `--plate-settings` | 회색 `--dock-surface-3` | 내 계정 · 그룹 · 초대 · 시스템 · 로그인 |
| 관리 | `--plate-manage` | 연한 겨자 `#f3e5bb` | 서비스·그룹을 고쳐 쓰는 화면 |
| 도구 | `--plate-tool` | 파랑 `--dock-info-bg` | 포털 자신을 다루는 붙박이 |
| 위험 | `--dock-danger-bg` | 빨강 | 되돌릴 수 없는 것 — 계정 삭제 · 서비스 보관 · 그룹 삭제 |

## 치수

줄 좌우 13px · 모듈 사이 8px · 글자 한 크기 `--fs-medium` — **버튼과 태그도 예외가 아닙니다**
(kit 은 버튼을 12px/500 으로 그리므로 덮어씁니다).

**버튼 글자는 toolbox보다 길지 않습니다.** 버튼은 글자만큼의 너비라 close·flow처럼 짧은 것은 작습니다.
눌러서 글자가 바뀌는 버튼(잠그기/풀기, 간단히/다 보기, 폴더별/파일만, 복사/복사함)은 정확히 toolbox 너비라 눌러도
크기가 바뀌지 않습니다. 넘치는 글자는 말줄임으로 자르고 `title`에 다 씁니다. rack 서비스 쪽은 racklist `rl-swap`과
`--rk-swap-w`(4.75em)입니다(`lilak_rack/README.md`).

손잡이는 다섯이고, 전부 `settings.css` 의 `:root` 에 있습니다.

| 변수 | 값 | 무엇 |
|---|---|---|
| `--rack-col` | 940px | 화면의 칸 너비. 모든 랙 화면이 이 칸으로 가운데 정렬되고, 화면 이름도 그 위에 가운데로 앉습니다 |
| `--rack-row` | 36px | **한 줄의 높이. 명판·머리줄·기록줄이 전부 같습니다.** 채널(`.set-row`)에는 바닥(칩 목록이나 긴 글은 늘어납니다), 표 줄(`.set-row.cols`)에는 고정 — 넘치면 말줄임 |
| `--rack-ctl` | `--rack-row` − 8px | 줄 안에 들어가는 것(버튼·입력)의 높이. 줄을 키우면 같이 큽니다 |
| `--rack-weight` | 400 | 볼드는 쓰지 않습니다. 포털 서체가 400과 700만 싣고 있어서 500을 주면 브라우저가 700으로 그려버립니다 |
| `--rack-radius` | 0 | 모서리 |

랙은 볼트로 조인 쇠붙이라 전부 직각입니다. **판 안뿐 아니라 포털 전체** — 사이드바
카드와 아이콘 타일, 메뉴, 클래식 커버까지 같은 값을 씁니다 (`sidebar.css` 의
`--radius-md`/`--radius-lg` 도 여기에 묶여 있습니다).

둥근 채로 두는 것은 **둥근 물건을 그리는 것들**뿐입니다 — 표시등(`.set-pill`)의
둥근 끝은 그 모양이 곧 그 부품이고, 아바타와 아이콘 랩의 앱 아이콘 미리보기는
지금 디자인 중인 물건이지 크롬이 아닙니다.

모서리를 되살리려면 `--rack-radius` 하나만 바꾸면 됩니다.

## rack 서비스의 편집 탭

rack 서비스(racklist, `lilak_rack/racklist/rack.css`)의 편집 칸도 같은 직각·한 줄 높이를 씁니다.

- **탭 색:** 연 기록의 탭은 그 서비스 색(다른 서비스 기록이면 그 서비스 색 `--tone`)으로 옅게 칠합니다.
  앞에 선 탭은 흰 바탕에 **왼쪽 3px 색 띠**입니다(위쪽 띠가 아닙니다 — 위쪽 띠는 DOCK의 표시).
- **탭리스트:** 탭 줄 첫 버튼으로 칸 왼쪽에 탭 목록을 세웁니다. 목록은 기록을 덮지 않고 칸을 나눠 씁니다.
  오른쪽 끝을 끌어 너비를 정하고(기록에는 240px 이상 남김), 두 번 누르면 180px로 돌아갑니다. 너비는 브라우저에 남습니다.
- **하단 바:** 높이는 `--rk-row` 그대로이고, find 칸만 위아래 2px 남기고 그 안을 채웁니다.

## 랙에 꽂힌 화면

`scripts/rack.py --write` 가 만들고 `--check` 가 지킵니다. 명판 칸만 손으로 채웁니다.

<!-- rack:begin -->

| 화면 | 명판 | 부품 |
|---|---|---|
| `ProjectsPage.jsx` | 설정 | 모듈·표 |
| `portal/AccountView.jsx` | 설정 | 모듈·표·채널·표시등 |
| `portal/AdminEditor.jsx` | 관리 | 표·채널·표시등 |
| `portal/AgentsView.jsx` | 설정 | 모듈·표·채널·표시등 |
| `portal/ArchivePanel.jsx` | 관리 | 모듈·채널 |
| `portal/DataView.jsx` | 설정 | 모듈·채널 |
| `portal/FeedbackView.jsx` | 설정 | 모듈·채널·표시등 |
| `portal/GroupManagePanel.jsx` | 관리 | 모듈·표·채널·표시등 |
| `portal/GroupsAdmin.jsx` | 설정 | 모듈·표·채널 |
| `portal/GuideView.jsx` | 설정 | 모듈 |
| `portal/HandshakeRegister.jsx` | — | 모듈 |
| `portal/HomePlace.jsx` | 설정 | 모듈·표 |
| `portal/HomeView.jsx` | 설정 | 모듈·채널·표시등 |
| `portal/IconLabView.jsx` | 도구 | 모듈·표·채널 |
| `portal/InboxView.jsx` | 설정 | 모듈·표·채널·표시등 |
| `portal/InvitesAdmin.jsx` | 설정 | 모듈·표·채널·표시등 |
| `portal/LinksView.jsx` | 도구 | 모듈·채널 |
| `portal/McpLine.jsx` | 관리 | 채널 |
| `portal/McpView.jsx` | 설정 | 모듈·표·표시등 |
| `portal/MyLayoutPanels.jsx` | 관리 | 모듈·표 |
| `portal/NewAccount.jsx` | 설정 | 모듈·표 |
| `portal/PasskeysPanel.jsx` | 설정 | 모듈·표 |
| `portal/PathsAdmin.jsx` | 설정 | 모듈·표·표시등 |
| `portal/ProjectFiles.jsx` | 관리 | 채널 |
| `portal/RackView.jsx` | 도구 | 모듈·채널·표시등 |
| `portal/RecList.jsx` | 설정 | 채널 |
| `portal/ServiceManagePanel.jsx` | 관리 | 모듈·표·채널·표시등 |
| `portal/ServiceProjects.jsx` | 관리 | 모듈·표·채널·표시등 |
| `portal/ServiceSingle.jsx` | 관리 | 모듈·표·표시등 |
| `portal/ShortcutsView.jsx` | 설정 | 모듈·채널 |
| `portal/SidebarPortal.jsx` | 관리 | 모듈 |
| `portal/StoreView.jsx` | 도구 | 모듈·표·채널·표시등 |
| `portal/SyncAll.jsx` | 설정 | 모듈·표·표시등 |
| `portal/SystemAdmin.jsx` | 설정 | 모듈·표·표시등 |

<!-- rack:end -->

`—` 는 아직 어느 화면에도 걸려 있지 않은 모듈입니다.

## 룰을 바꿀 때

1. `Field.jsx` 나 `settings.css` 를 고칩니다.
2. `python3 scripts/rack.py --check` — 표가 어긋나면 알려줍니다.
3. 표의 화면을 전부 한 번씩 열어봅니다. 명판 색이 셋이므로 최소 세 장.
4. 화면을 새로 만들거나 지웠으면 `--write` 로 표를 갱신하고 명판 칸을 채웁니다.

`⚠직접마크업` 표시는 `Field.jsx` 의 부품을 쓰지 않고 `set-` 클래스를 직접
그린 화면입니다 — 부품을 고쳐도 따라오지 않으니 먼저 부품으로 되돌리세요.
