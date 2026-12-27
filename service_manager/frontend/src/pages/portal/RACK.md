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

rack 서비스(racklist, `lilak_rack/racklist/rack.css`)의 편집 칸도 같은 직각을 씁니다. 높이는 이 절 끝의 세 변수입니다.

- **탭 색:** 연 기록의 탭은 그 서비스 색(다른 서비스 기록이면 그 서비스 색 `--tone`)으로 옅게 칠합니다.
  앞에 선 탭은 흰 바탕에 **왼쪽 3px 색 띠**입니다(위쪽 띠가 아닙니다 — 위쪽 띠는 DOCK의 표시).
- **키캡(keycap):** 드롭다운의 화살표와 기호 하나짜리 버튼(− + ‹ › ↑ ↓)의 디자인 이름입니다. 서비스 색 바탕에 아래쪽이 어두워
  솟아 보이고, 누르거나 목록이 열려 있으면 내려갑니다(rack.css `.rl-key`, lilak_ui `Select.css` `.lk-select-caret`).
- **접힌 탭:** 편집 탭 줄은 이름이 모두 들어가면 다 펴서 보입니다. 넘치면 보고 있는 탭만 이름을 보이고, 나머지는 13px로 접혀 왼쪽부터 번호만 보입니다.
  아무 탭에나, 또는 왼쪽 끝 탭 목록 버튼에 마우스를 0.25초 올리면 전부 펴지고(목록 버튼은 왼쪽 탭에 올린 것과 같습니다), 탭 줄을 벗어나 0.25초 뒤에 접힙니다. 목록 버튼을 누르면 버튼 줄에는 '탭리스트'라고 쓰고, 탭은 그 아래 줄부터 창 너비대로 한 줄씩 놓입니다. ⌥[ ⌥]로 옮길 때는 움직임 없이 바로 바뀝니다(rack.css `.rl-strip-fold`).
- **탭리스트:** 탭 줄 첫 버튼을 누르면 탭 줄이 아래로 늘어나 한 줄에 탭 하나씩 보입니다. 기록은 그만큼 내려갑니다.

**높이는 셋뿐이고, `rack.css`의 `:root` 한 곳에 있습니다.** 막대나 줄을 새로 만들 때 숫자를 쓰지 않고 이 변수를 씁니다.
바꿀 때도 여기만 바꾸면 전부 따라갑니다.

| 변수 | 값 | 무엇 |
|---|---|---|
| `--rk-bar` | 32px | **막대.** 상단바 · 편집 탭 줄 · 편집창 버튼 줄(버튼이 두 줄이 될 때만 늘어남) · 목록의 열 제목줄 · 하단 바 · 도구 창 제목줄. 경계선을 넣은 높이 |
| `--rk-ctl` | `--rk-bar` − 8px (24px) | **막대 위의 것.** 버튼 · 아이콘 · 키캡 · 드롭다운 · 입력칸 · 하단 바의 find |
| `--rk-ctl` (편집창 막대 `.rl-acts` 안) | `--rk-bar` − 6px (26px) | 편집창 막대의 버튼은 줄을 거의 다 차지한다. 키캡(− + ‹ ›)과 드롭다운 화살표는 모두 24×26. 아이콘 버튼(`IconButton`, racklist/iconbutton.jsx)은 네모 없이 윗줄 탭 버튼처럼 26px 칸을 세로선으로 나눈다. 이름은 title에. 저장은 디스켓(저장할 것이 있으면 파랑), 취소와 닫기는 ×. 승인·보내기 같은 결정과 한 번 더 묻는 단계는 글자로 두고, 영어 글자 버튼은 첫 글자만 대문자. 기록이 무엇인지 정하는 칸 하나(note 형식, 서류 종류, 활동 구분, 논문 종류)는 이 줄 맨 왼쪽 드롭다운으로 둔다(필드에 `bar: true`) |
| 드롭다운 | — | 고르는 칸은 모두 키트의 `Select`, 적으면서 고르는 칸은 `Combo`(둘 다 `lilak_ui` Select.jsx, 같은 목록). 기본 `<select>`와 `<datalist>`는 쓰지 않는다. 고를 것이 6개 이상이면 찾기 칸이 나오고 `search={false}`로 끈다. 막대 위에서는 `steady`(가장 긴 항목 너비) |
| 아이콘 크기 | — | `racklist/iconsize.js`의 셋만 쓴다: **`IC` 17**(버튼인 아이콘) · `IC_ROW` 15(글자 줄 안의 폴더 · 파일 · 꺾쇠 · ×) · `IC_BIG` 20(숫자가 붙는 제목 막대의 탭 버튼). `size={17}`처럼 숫자로 적으면 `lilak_rack/tests/fontsize.test.js`가 잡는다 |
| 닫기 · 빼기 (×) | `RackX` | 모든 ×는 이 부품 하나다(`racklist/iconbutton.jsx`). 포털 자체 화면은 racklist를 쓰지 않아 같은 모양의 `CloseX`(`CloseX.jsx`)를 쓴다: 편집창의 닫기 아이콘, `IC`, 테두리 없음, 가리키면 빨강. 되돌릴 수 있는 자리는 `undo`. **저장하지 않고 닫기**는 ×가 아니라 문서에 ×가 든 `file-discard`다(`actions.jsx`의 `onCancel`). 글자 `×`를 쓰면 `tests/fontsize.test.js`가 잡는다 |
| 서비스 설정 | `SettingCard` · `RackSwitch` · `ServiceInfo` | rack 서비스의 설정 탭(`racklist/settings.jsx`). 구역마다 카드 하나: 아이콘·제목·저장이 든 띠, 그 아래 `RackField` 이름/값 표. 켬/끔과 고르기는 누르면 바로 저장, 글자를 쓰는 칸은 띠의 저장 아이콘으로 저장(동기화할 캘린더처럼 잘못 고르면 바로 일이 벌어지는 고르기도 저장 아이콘). 설명은 칸 아래 `.rl-hint`. 맨 아래 서비스 정보 카드(MCP, 문서 수)는 틀이 붙인다 |
| 다른 서비스와의 연결 | `RackLinks` · `LinkChip` | 편집창 막대의 연결 버튼 하나(`racklist/links.jsx`), 옆의 수는 몇 개인지. 누르면 드롭다운으로 노트(`note`), 그쪽에서 이 기록을 가리키는 것(`backlinks`), 이 기록이 가리키는 것(`ref`, `refs`), 속한 프로젝트가 나온다. 버튼은 모든 기록에 늘 있고, 연결이 있으면 청록(`--rk-proj`) 연한 바탕(`.rl-linked`), 연결도 만들 것도 없으면 흐리다. 목록은 둘로 나뉜다. 위는 그 서비스의 def가 정한 추천 연결(제목 없이)이고, 아직 없는 것은 `+` 줄에서 만들거나(`backlinks`의 `make`, 노트) 고른다(빈 `ref`·`refs`, `backlinks`의 `pick`). 아래는 직접 추가한 연결이다. 맨 끝의 "연결 추가"로 같은 공유 세트 안의 서비스를 고르고 그 기록을 고르면, 양쪽 기록의 `linked`(노트는 front matter)에 함께 적힌다(`racklist/linked.js`, 고를 수 있는 서비스는 그 안의 `KINDS`). `me`를 넘기지 않은 화면에서는 추가할 수 없다. `note`와 `backlinks`는 필드에 나오지 않고, `ref`와 `refs`는 고르는 곳이라 필드에도 있다. 그 서비스의 아이콘과 색을 쓰고, 누르면 옆 편집탭으로 열리며(포커스도 그 편집창으로 가서 ⌥W가 바로 듣고, 닫으면 링크를 누른 탭으로 돌아간다: 탭의 `from`) ⌘(Ctrl)클릭은 그 서비스로 간다(`openLink`) |
| 연한 테마 색 | `--rk-brand-l` | 서비스 색이 연하면(글자가 먹색이 되는 색) `brandStyle`이 이 선 색(검정 52% 투명)을 함께 줍니다. 상단바 아랫선·버튼·탭의 선이 이 색이 되고, 탭에는 윗줄, 첫 탭에는 왼쪽 줄도 생깁니다. 편집창 테두리는 밝은 화면에서만 바뀝니다. 고르지 않은 탭에 검정 음영을 넣지 않고, 열 제목줄·편집 탭 줄·눌린 버튼에는 테마 색을 입히지 않습니다. |
| **나** | 계정이 authors의 기록 하나를 "나로 지정"하면(편집창 단추, 포털 prefs `me`) 사람 이름이 나오는 곳에서 내 이름만 하늘색 칩(`--rk-me` 글자, `-bg` 바탕, `-l` 테두리) — `racklist/me.jsx`: `useMe`·`isMe`·`meClass(who)`·`<Who>`·`named(글자, who)`(목록 칸), 글 칸은 `person: true` 또는 `person: (rec, ctx) => 누구`. 링크는 기록 id로, 글자는 이름 전체가 같을 때만 |
| 파일 창 | `RackFileBrowser` | 폴더째 보여 주는 파일은 모두 이 부품 하나다(`racklist/filelist.jsx`, NEON 파일 창의 구성). 막대 한 줄(이전·다음·위로, 경로, 종류 드롭다운, 찾기) 아래 왼쪽은 폴더 나무, 오른쪽은 이름·종류·크기·날짜 표(제목을 눌러 정렬, 폴더가 먼저). 누른 파일은 목록 아래에, 창이 1000px보다 넓으면 옆에 보인다. 좁아지면 나무(520px)와 날짜가 빠진다. ↑↓ 옮기기 · Enter 열기 · Backspace 위로. 파일 목록과 주소는 밖에서 받고, 종류(`kinds`)와 파일별 도구(`tools`)는 서비스가 넣는다. 서버 폴더에서 고르는 탭(`RackBrowse`)도 같은 표를 쓴다. |
| 기호 (‹ › ↑ ↓ + − ▾ ✓ ★ …) | `Ico` | 버튼과 줄 안의 기호는 글자가 아니라 Phosphor다(`racklist/iconbutton.jsx`): `IC_ROW`, 굵게, 글자색을 따른다. 사전 문구의 앞뒤 기호(`← Back`, `✓ …`)는 `iconed(문구)`로 그린다. 글자로 두는 것: 변경 표시 ●, 열 제목의 정렬 화살표(`rl-arrow`), 문장 속 →, 설명 풍선. 글자로 쓰면 `tests/fontsize.test.js`가 잡는다 |
| 서비스 색의 단계 | `--rk-b10` `-b20` `-b30` `-b60`, `--rk-b`, `--rl-name` | 규칙마다 섞지 않고 rack.css의 단계를 쓴다: 10 칸 바탕, 20 연한 바탕과 띠, 30 마우스 올림, 60 테두리, `--rk-b` 막대와 표시, `--rl-name` 글자. 다른 서비스의 탭은 `--tone`만 주면 같은 단계가 나온다. 키캡과 막대 위의 옅은 흰 칸은 저마다 한 곳에서 정한다. `tests/colours.test.js`가 지킨다. |
| 뜻이 있는 색 | `--rk-danger`(바탕 `-bg`), `--rk-cite-t`(바탕 `--rk-cite`), `--rk-cal-now` | 빨강(위험·늦음·지우기), 파랑(고름·링크), 달력의 지금과 휴일. 밝게·어둡게 하나씩. 종류·상태·본문 표시의 색은 따로다. |
| 필터가 걸림 | `lit` | 제목 막대의 버튼은 막대의 두 색을 뒤집고(`.rl-lit`), 열 제목은 서비스 색 3px 밑줄과 작은 깔때기(`.rl-lit-head`). 빗금과 파랑은 쓰지 않는다. 고른 줄의 개수는 메뉴 버튼이 아니라 하단 줄 오른쪽에 적는다 |
| 글자 크기 | — | `rack.css`의 `:root`에 있는 변수만 쓴다: `--rk-fs-title` 22 · **`--rk-fs` 15**(기본) · `--rk-fs-sub` 13(안내 · 목록의 태그 · 보조 정보) · `--rk-fs-mark` 11(버튼 위 숫자 · 줄 번호). 달력만 전용: `--rk-cal-big` 28 · `-title` 22 · `-num` 13 · `-fs` 12 · `-mark` 11. 숫자로 적으면 `lilak_rack/tests/fontsize.test.js`가 잡는다. em은 노트 본문을 따라가는 것, pt는 인쇄에만. 도구 상자 안은 모두 15 |
| 도구 상자(toolbox)의 탭 | 줄 32px, 띠 26px | 모든 탭은 racklist `boxparts.jsx`의 부품으로 만든다. 맨 위는 테두리 없는 아이콘 버튼 줄(`BoxActs`, 묶음 사이는 `BoxGap`), 알릴 말은 `BoxNote`, 그 아래는 접히는 구역(`BoxSec`)이고 구역 안은 이름·값(`.rl-rec` + `RackField`)이나 목록(`.rl-tlist`)이다. 구역 띠와 이름 칸은 서비스 색을 연하게 깐다(띠가 더 진하다). 긴 설명은 줄로 쓰지 않고 버튼의 title에 둔다. |
| `--rk-row` | 26px | **줄.** 목록의 기록 한 줄, 상단바의 탭, 한 줄씩 펼친 탭 목록, 편집창 안 작은 표의 제목줄 |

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
