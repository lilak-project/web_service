# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this directory is

`~/web_service/` is **not one project** — it is a co-located *stack* of separate
repos that together form the **LILAK Web Portal**. They sit side by side so they
can share a build/deploy context and the shared UI kit:

- **`service_manager/`** — the portal itself (FastAPI). Central accounts + a
  kind-agnostic service registry + reverse proxies + a React cover UI. Start here.
- **`lilak_elog/`** — the elog service, a managed multi-project app the portal
  *spawns and proxies* (its backend runs on the shared venv).
- **`asset_manager/`** — a managed multi-project static PWA service.
- **`lilak_ui/`** — the shared React component kit. **Source-aliased** (not npm
  published) by every frontend via Vite. Editing it affects all of them.
- **`lilak_rack/`** — the rack services (activities, authors, reference_manager, inventory, note,
  project_manager, inbox) in ONE repo with the `racklist/` frame they are drawn with and their shared
  backend `rackstore/`. Installed together (Service Manager → "rack services");
  services alias it as `racklist`. Its tests: `npx vitest run` + `tests/test_store_*.py`.
- **`data/`** — all runtime data, kept **outside** the code repos (see below).

Each sub-repo may have its own `CLAUDE.md`; this file is the cross-cutting map.

## Common commands

Run from `service_manager/`:

```bash
./build-all.sh      # shared .venv (portal + elog deps) + builds elog, portal, asset_manager frontends
./run.sh            # start the portal on :8025 (uvicorn --reload, watches only app/)
./stop.sh           # kill whatever listens on :8025
```

Build a single frontend (all of them alias the kit via `LILAK_UI_PATH`):

```bash
cd service_manager/frontend && LILAK_UI_PATH=~/web_service/lilak_ui npm run build
```

Run every automated check before a commit (backend security tests on a throwaway
data root, rack store tests, sync merge self-test, kit vitest, frontend build):

```bash
scripts/test-all.sh            # --quick skips the frontend build
```

A fixed bug leaves a test behind (`service_manager/tests/`, `lilak_rack/tests/test_store_*.py`).
Open maintenance work is tracked in `service_manager/MAINTENANCE.md`.

Docker deploy lives in `service_manager/deploy/` (multi-stage `Dockerfile`,
`docker-compose.yml` + `.dev.yml`, `stage.sh`, `make-mac-app.sh`).

**Before running the portal officially/publicly, read `service_manager/DEPLOYMENT.md`**
(bilingual KO/EN): how passwords + personal data are handled, and the env-var
hardening checklist (`PORTAL_SECRET_KEY`, `EMAIL_VERIFY_DEV_ECHO`,
`PORTAL_ALLOWED_ORIGINS`, TLS, …). The portal prints a `[SECURITY]` startup banner
naming any dev-only setting still active.

## Architecture (the parts that span files)

**The portal is generic over services via a manifest + adapters.** Each service is
described by `data/<name>/service.json` (kind, mode, capabilities, identity, start
recipe). `app/adapters/` turns that into behavior: `managed` = run as a subprocess,
`external` = forward to a remote URL+token. The portal core only knows the adapter
interface (status/start/stop/target_base/proxy_headers) — it has no per-service code.

**Two reverse proxies are the entry points:**
- `/p/<svc>/…` — a single service (proxy.py).
- `/pp/<svc>/<proj>/…` — one project of a multi-project service (project_mgmt.py).
Both auto-start the target on demand and **inject `<base href>` + `window.__PORTAL_BASE__`**
into proxied HTML. Any service frontend must therefore be base-path aware (Vite
`base:'./'`, `<base href="/">`, React Router `basename = window.__PORTAL_BASE__`).
See `service_manager/SERVICE_CONTRACT.md` (the rulebook) and `AI_SERVICE_GUIDE.md`
(intake questionnaire for adding a service).

**One shared venv runs the portal AND spawns service backends** (elog). That's why
`build-all.sh` installs both `requirements.txt` into one `service_manager/.venv`.

**Auth / SSO:** one JWT scheme (HS256) shared via `PORTAL_SECRET_KEY` (falls back to
`ELOG_SECRET_KEY`), so a portal token is trusted by managed backends. The proxy
forwards the user's JWT only to services with `identity.accepts_portal_token`. The
portal mints tokens carrying the account profile so a service can provision a local
user by email on entry.

**Cross-portal sync (`app/sync.py` + `routers/sync.py`).** A service can mirror the
same service on another server: the source is `main` (issues a URL + token), the copy
is `sub` (pulls, on demand or on a timer). Only files whose SHA-256 differs move, and
SQLite travels as a backup-API snapshot. A sub is served read-only (the proxy refuses
non-GET), because the next pull overwrites local edits — unless it is two-way (rack
services and note only, main must `accept_push`): then the sub also pushes, and
`app/sync_merge.py` merges a file changed on both sides against the last agreed copy.
The rack store (`lilak_rack/rackstore/rackstore/store.py`) keeps one file per record and adopts
records a sync changed underneath it. Accounts never sync — main's
grants are copied onto matching local accounts only when an admin asks. See
`DEPLOYMENT.md` §9. Pairing is a handshake: a sub asks by address, main's admin
approves (matching a pin) and the token is collected once — see
`service_manager/HANDSHAKE.md`, the one convention for every first contact
(elog ↔ device services, service → portal registration, portal ↔ portal). A link's
first sync never costs the sub its data: where main's project is empty or missing
the sub's copy is sent up whole (`PUT …/seed`, refused once main holds anything),
and anything it would replace is zipped to `data/_backups/sync-*.zip` first.
Settings → Sync does every service at once (one request + pin, approve all, sync all).

**Permissions are per-project.** `ServicePermission.project` (`""` = whole-service
grant covering all projects). Helpers in `app/permissions.py`. Invite codes
(`InviteCode`) let users self-grant. Email verification expires yearly
(`email_verified_at`, `VERIFY_VALID_DAYS`) → stale accounts go view-only until they
re-verify. Because a top-level navigation carries no `Authorization` header, the
proxies read the JWT from the **`lilak_portal_token` cookie** set by the frontend.

**The cover UI is the portal's OWN frontend** (`service_manager/frontend/`),
depending on `lilak_ui` only — not on elog. `ProjectsPage.jsx` holds the session
and the card list; `portal/SidebarPortal.jsx` is the one cover (a sidebar of
service cards beside a panel that frames the chosen service). The classic card
grid and its layout/size switches were removed. The portal also serves this
build; the elog/asset frontends are served by their own backends through the proxy.

## Conventions & gotchas

- **Data lives outside the repos** at `~/web_service/data/` (config default
  `ROOT.parent/data`, override `PORTAL_DATA_ROOT`): `_portal/portal.db` (accounts +
  permissions + service registry) and `<service>/` (manifest + that service's data,
  e.g. `data/elog/projects/<exp>/`). Moving the install = copy the repos + this folder.
- **`run.sh` watches only `app/`** (`uvicorn --reload --reload-dir app`) on purpose —
  building frontends or the venv writes thousands of files that would otherwise crash
  the reloader.
- The repos are independent; `~/web_service/` is the assembly point, not a monorepo.
  A managed service's manifest `start.cwd` is an **absolute host path**; hand-cloned
  services need it fixed up per machine (e.g. elog → `lilak_elog/backend`), while the
  Service Manager re-roots it automatically on install.
- **First run sets up the `admin` superuser**: a portal with zero accounts asks for
  its password instead of offering sign-up (`/api/auth/setup`, gated on the user
  count; `needs_setup` rides along on `/api/health`). Later signups are ordinary
  users.
- **Three looks: RACK, DOCK and NEON.** The portal cover and rack services are RACK
  (`service_manager/frontend/src/pages/portal/RACK.md`, `--rk-*`, `.rl-*`); the kit's own
  `AppShell` look (elog, nptoy, analysis, stark_planner …) is DOCK (`lilak_ui/README.md`),
  coloured with `--dock-<name>` tokens. Write `--dock-surface`, not `--surface` — the bare
  names no longer exist (`scripts/dock.py --check` must stay clean). DAQ screens (MTE first) are
  NEON (`neon_ui/NEON.md`, `@neon`, `--neon-*`, `.neon-*`): two hues only, cyan normal/picked
  and pink wrong, themes bright (default) and dark.
- **Type is decided in one place:** `lilak_ui/src/fonts/fonts.css` — the font files
  (Pretendard, IBM Plex Sans, D2 coding, kept in the kit, no CDN), `--font-sans` /
  `--font-mono`, and the `--fs-*` size scale (+ `--fs-plate` 15px, RACK's nameplate rank,
  which rack lists use as `--rk-fs`). Use the variables, not px numbers.
- **Every UI string goes through a dictionary** (kit `i18n.jsx`, elog's `t()` model):
  each module registers `{ ko, en }` with `addStrings` (portal `src/i18n/`, rack kit
  `racklist/i18n/` + `strings.js`, each rack service `src-lilak/i18n/` + `strings.js`,
  imported first by every file that shows text) and calls `tr('key', …args)` anywhere,
  `trx()` when the sentence holds markup. One choice (`lilak-ui-lang`) covers the portal
  and every service on the origin; a rack service reloads when it changes. The choice is
  the account's (Settings → My account), applied on sign-in. Adding a language = one
  dictionary file per module. Stored values stay as stored (activity kinds are Korean
  in the data and translated only for display).
- **A lost session drops the whole cover to signed-out**: a 401 from the launcher API
  (`api.js` → `portal:signed-out`), or the portal's sign-in page loading inside a
  service frame (it posts `lilak-portal-signed-out` to the parent and draws nothing).
  While open, the cover renews its token (`POST /api/auth/refresh`, every 30 min).
  Signed out, the cover shows only PUBLIC services, and a live wall of the services a
  manager opened to visitors (`live_public`, `/api/public-live[/<svc>]`, numbers only).
- **Per-account settings live on the account** (`users.preferences_json`, `app/prefs.py`):
  `lang`, and `entry` — the project a multi-project service's card opens straight away
  ("open directly"; each account's own, falling back to the manifest's `entry_project`).
  `homeView` = list or groups for the service bar and Home together (absent = groups); the
  switch on Home saves it. The account menu (settings bar) is the cover's start: Home, then a manager's rack services / Share sets / dock services / Install services (HomeView), then the settings pages (AccountView), then group/live/manage mode. Nothing open = account menu on Home.
  `layout` = the account's own service bar (order, groups, hidden, its names for cards), made in
  Manage sidebar; absent = the shared default (home.json + service_groups.json). Everyone arranges
  their own; a manager switches Manage sidebar to "Everyone's default" to edit the shared one.
- **A rack service's data routes require a signed-in caller** (`lilak_portal_auth.signed_in`,
  `manager` for host-touching ones); `identity` alone is for whoami. The portal proxy lets
  some bearers through unchecked (service-to-service calls), so the service must check.
  Rack services bind `127.0.0.1` — only the portal reaches them.
- **How services reach each other** (2026-11-16): (1) they READ each other through links and tags;
  (2) what a person should hear about (inbox candidates, notifications, mentions, threads) goes UP to the
  portal, which gathers and draws it from the services' declared `capabilities` — services do not call
  each other for it; (3) a service that must WRITE in another service for a person asks the portal for a
  delegated token (`lilak_portal_auth.delegate(person_auth, "svc/proj")` → `POST /api/delegate`, shown
  the service's `PORTAL_SERVICE_KEY`): good only at that project's proxy and `/api/introspect`, for a few
  minutes, carrying `via` (the asking service; `identity()` returns it). It never passes the person's own
  token on. (4) A write the person makes on screen (racklist `addReference`) stays the exception.
- **Rack services link through one project each.** The manifest's `entry_project`
  (`registry.link_project`, chosen by a manager in the project list as "대표") is the only
  project the others see: tags, tagged search, tag renames, links, reverse lists. It rides
  to the page as `__PORTAL_SERVICE__.links`; racklist reads it with `linkProject(svc)`, and a
  def never names a project. Another project reads their main projects, they do not read it;
  its footer says so. A stored link keeps its `{svc, proj, id}`, so moving the main project
  does not rewrite links (the panel says how many stay behind), and the main one cannot be deleted.
- **Share sets decide which projects share** (portal account menu → Share sets, `registry.share_sets`,
  `data/_portal/share_sets.json`, `/api/share-sets`). A set is `{service: project}`; its projects
  read each other's tags and link each other's records; a project sits in one set at most. Until a
  manager saves, the sets are the manifests' `capabilities.tags` groups through the main projects.
  Each page gets its set as `__PORTAL_SERVICE__.share` (racklist `SHARE`, tags.js), and `links`
  is the main projects overlaid with that set. A project in no set reads its main project's set.
  **Each set is also a fixed sidebar group** (`service_groups.sync_set_groups`, run on every set change):
  named after the set, its members are the set's project cards (a service in two sets is split into
  project cards), marked `share_set`; the group API refuses to change its members or delete it, and a
  personal layout may move or fold it but not refill it. Sets are made from templates (`SET_TEMPLATES`:
  jobboard, manage, lilak flow) by a manager or a project admin (`/api/share-sets/make`).
  A project admin sees Share sets read-only and may only make (or fill up their own) sets from a template.
- **One install for every rack-framed service:** the catalog's `rack` entry carries `with: [log, pipeline]`
  (`store._chain`), so installing or updating rack services also does lilak_log (runboard, parameters) and
  lilak_pipeline (jobboard); those entries are `part_of: rack` and not offered on their own.
- **A multi-project service can be drawn as one card per project** (right-click its card; `home.json`
  `split_cards`, expanded by `projects.split_cards` in `/api/services`). A project card is the service with
  `project_card` + `entry_project`, its key is `svc/proj` in group members and the home order, so its projects
  can sit in different groups. Group-wide tiers and grants skip project cards (`_service_members`).
- **Three services were renamed 2026-11-21:** academic_activities → activities, author_manager → authors,
  asset_manager2 → inventory (`scripts/rename-services.py` moves a portal's data; `main.RENAMED` sends an
  old `/p`·`/pp` address on with a 307). The old `asset_manager` is another service and keeps its name.
- Adding a service = write `data/<name>/service.json` + a `Service` DB row (via the
  admin Services UI, the `/api/handshake` self-registration, or directly). Set
  `capabilities.multi_project` for elog-style services.
