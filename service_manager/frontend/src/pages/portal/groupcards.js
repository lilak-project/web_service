// Group cards in the sidebar (#55): the rules SidebarPortal draws them by, kept
// free of React so tests/test_group_cards.mjs can run them without a browser.

/** A card's stable key — the one the cover and the saved order use, so a builtin
 *  ("@links"), a service ("elog") and a project card ("note/lm") share one list. */
export const cardKey = (c) => (c.builtin ? '@' + c.builtin : c.project_card ? `${c.name}/${c.project_card}` : c.name)

// A service drawn as project cards (split_cards) has no card of its own: `?s=activities` alone found
// nothing and sat on Home. It gets the service back from one of its project cards, so the panel asks
// for a project (2026-12-21).
export const cardAt = (cards, sel) => (cards || []).find((c) => cardKey(c) === sel?.svc)
  || (cards || []).find((c) => c.name === sel?.svc && c.project_card === sel?.proj)
  || (() => { const c = (cards || []).find((x) => x.name === sel?.svc && x.project_card && x.multi_project)
    return c ? { ...c, project_card: '', entry_project: '', split: true, label: c.service_label || c.label } : undefined })()   // each card opens its own project: not the service's entrance

/** How many service pages stay alive, the one in the panel among them: a page is 100 MB or more. */
export const FRAMES_ALIVE = 5
const bare = (f) => f.split('#')[0]
/** The account id a portal token is for, or '' (none, or not one of ours). Read, not checked: only to tell two apart. */
export const accountOf = (tok) => {
  try { return String(JSON.parse(atob(tok.split('.')[1].replace(/-/g, '+').replace(/_/g, '/'))).sub ?? '') } catch { return '' }
}
/** The frame that shows `src`: a page still alive at that address, whatever record it was first opened on
 *  (`#open=…`), else `src` itself. An address that asks for a record is always its own frame. */
export const frameFor = (src, alive) => (src && !src.includes('#') && alive.find((f) => bare(f) === src)) || src
/** The pages seen last after `shown` came up, newest first: only those that said they may be kept
 *  (`keep`, lilak:keep), one per address, the longest unseen dropped. */
export const framesSeen = (seen, shown, keep) =>
  [shown, ...seen.filter((f) => keep[f] && bare(f) !== bare(shown))].slice(0, FRAMES_ALIVE)

/** The width a frame is held at while the bars beside it travel (null: it follows the panel). Laid out
 *  once on the way, not at every step: the wider of where it was and where it is going, cut by the panel. */
export const heldWidth = (held, was, to, moving) => (moving ? Math.max(held ?? was, to) : null)
/** The size each frame out of sight keeps: the panel's when it was hidden, so a hidden page is not laid
 *  out again when a bar folds or the window changes. The one shown has none. */
export const frozenSizes = (old, frames, shown, size) =>
  Object.fromEntries(frames.filter((f) => f !== shown).map((f) => [f, old[f] || size]))

/** The group tile's four places: the group's first four cards, null where it has none. */
export const firstFour = (items) => [0, 1, 2, 3].map((i) => items[i] || null)

/** Whether the service in the panel (`sel`) is one of these cards. */
export const holdsSel = (items, sel) => !!sel?.svc && items.some((c) => sel.svc === cardKey(c)
  || (!!c.project_card && sel.svc === c.name && sel.proj === c.project_card))

/** Service mode: the bar by service, whatever group a card is in. One band a service with projects (`g.svc`, `card`:
 *  the one it is drawn from), where its first card stands; anything else (a portal tool, a service with no
 *  projects) is a card of its own. By look (`lookOf`): rack, neon, dock, then the rest (user, 2027-01-01);
 *  within one, the order the cards came in. */
const LOOKS = ['rack', 'neon', 'dock']
export const serviceBands = (cards, lookOf) => {
  const out = [], at = new Map()
  for (const c of cards || []) {
    if (c.builtin || !c.multi_project || !(c.project_card || c.projects_count)) { out.push({ g: null, solo: true, items: [c] }); continue }
    if (!at.has(c.name)) {
      const b = { g: { id: `svc:${c.name}`, svc: c.name, name: c.service_label || c.label || c.name }, card: c, items: [] }
      at.set(c.name, b); out.push(b)
    }
    at.get(c.name).items.push(c)
  }
  const rank = (b) => { const i = LOOKS.indexOf(lookOf(b.items[0])); return i < 0 ? LOOKS.length : i }
  return out.sort((a, b) => rank(a) - rank(b))
}

/** A service drawn as one card, as its projects' cards (`rows`: its projects as read; null = not yet): only those the
 *  account may enter. `of` is the card itself, for what is the service's and not the project's. */
export const projectCards = (c, rows) => rows && rows.filter((p) => p.can_enter).map((p) => ({ ...c, of: c, project_card: p.name, entry_project: p.name,
  running: p.running, label: p.label || p.name, labels: null, service_label: c.service_label || c.label }))

/** A group's cards without its shortcuts (`links`: cards of another group, shown in this one too). */
export const ownMembers = (g) => (g?.links?.length ? (g.members || []).filter((k) => !g.links.includes(k)) : g?.members || [])
/** The group a card belongs to: one that holds it, not one that has a shortcut to it. */
export const homeGroup = (groups, key) => (groups || []).find((g) => ownMembers(g).includes(key))

/** The groups a project card is in, by name: its own card's, or its service's one card where that stands for this project. */
export const groupNames = (groups, c) => (groups || []).filter((g) => !g.loose && (ownMembers(g).includes(`${c.name}/${c.project_card}`)
  || (!!c.of && ownMembers(g).includes(c.name) && setMember(c.of)?.[1] === c.project_card))).map((g) => g.label || g.name)

/** Whether the open group stays open after `sel` changed: only while a multi-project
 *  service's project list has just opened inside it (no project picked yet). */
export const staysOpen = (card, sel, view) =>
  view === 'service' && !!card?.multi_project && !card.entry_project && !sel?.proj

/** Home's row for project `p` of a service drawn one card per project (`c.project_card`) is
 *  left out when the account hid that project's card, as the sidebar leaves it out. A hidden
 *  card is in `cards` with `hidden`, or — a manager's list drops hidden cards — missing while
 *  the project could be entered (a project the account may not enter has no card and stays
 *  a locked row). */
export const projectRowHidden = (c, p, cards) => {
  if (!c.project_card) return false
  const pc = (cards || []).find((x) => x.name === c.name && x.project_card === p.name)
  return pc ? !!pc.hidden : !!p.can_enter
}

/** Home has a row per project, so a service with none had no row at all (webpages, just installed). A
 *  manager, who can make its first, gets one for the service itself. `list`: its projects as read,
 *  not there yet (or not readable) = nothing to say. */
export const emptyOnHome = (c, list, isManager) => !!isManager && !!c.multi_project && !c.project_card && list?.length === 0

/** The service list after a refresh failed (the portal restarting, a dropped request): the cards
 *  already shown stay — emptied, the bar showed only "@live" until the page was reloaded (atomx,
 *  2026-12-03). Nothing yet: an empty list, so the bar stops waiting. */
export const afterFailedRefresh = (prev) => prev ?? []

/** The share-sets list refused: 403 is an account that may not see the sets (a plain user opening a
 *  group) — an empty list, said nowhere; anything else is a problem to show. */
export const setsRefused = (e) => (e?.response?.status === 403 ? { sets: [] } : null)

/** Is card `k` hidden in this account's own bar `L` — what the account actually sees? `cHidden`: the
 *  portal's own hidden (home.json, a set's); `byDefault`: a special card (live, prev, prev2, inbox)
 *  hidden until shown, which no manager has decided. ProjectsPage's `named` and "Same as my
 *  sidebar" both ask this, so the copy carries over exactly what the manager sees. */
// One's own Show wins over the portal's hidden too (a set's hidden project card, 2026-12-14: atomx's
// logbook/analysis stayed hidden though its key was in L.shown); only one's own Hide wins over that.
export const hiddenInLayout = (L, k, cHidden, byDefault) =>
  (L.hidden || []).includes(k) || (!(L.shown || []).includes(k) && (byDefault || !!cHidden))

/** How the service bar starts: only the pin is remembered (user, 2026-12-23). Unpinned it starts
 *  folded, a first visit too. A phone's bar is a drawer over the panel: folded when a service is
 *  already chosen, else open, pin or not. */
export const startFolded = ({ phone, chosen, pinned }) => (phone ? !!chosen : !pinned)

/** The cards that are hidden with their group: in a hidden group and in no shown one. Dropping the
 *  hidden groups alone left their cards filed nowhere, so No group showed them (atomx, 2026-12-24). */
export const hiddenWithGroup = (groups) => {
  const seen = new Set((groups || []).filter((g) => !g.hidden).flatMap((g) => g.members || []))
  return new Set((groups || []).filter((g) => g.hidden).flatMap(ownMembers).filter((k) => !seen.has(k)))
}

/** A multi-project service with no project yet: the bar leaves its card out, even from a group,
 *  outside manage mode — but not for a manager, who can make its first project: what is installed has
 *  a way in (user, 2026-12-24; till then only webpages had). One not wanted there is hidden by hand. */
export const noProjects = (c, isManager = false) => !isManager && !!c.multi_project && !c.project_card && !c.projects_count   // null: no projects folder yet (a fresh install)

/** A card as a linked group's member: [service, project]. A project card is its project, a service
 *  card its main project ("" for a one-project service). null: a portal tool, or no project to name. */
export const setMember = (c) => {
  if (!c || c.builtin) return null
  const proj = c.project_card || (c.multi_project ? (c.link_project || c.entry_project || '') : '')
  return c.multi_project && !proj ? null : [c.name, proj]
}

/** The sets after a card moves into the set named `to` (or out of every set: to = null).
 *  A set holds one project per service, so the one it held of that service goes: `pushed`. */
export const moveInSets = (sets, [svc, proj], to) => {
  const out = structuredClone(sets)
  for (const st of out) if (st.members?.[svc] === proj) delete st.members[svc]
  const st = to == null ? null : out.find((s) => s.name === to)
  const pushed = st && st.members?.[svc] != null ? st.members[svc] : null
  if (st) st.members = { ...(st.members || {}), [svc]: proj }
  return { sets: out, pushed }
}

/** How long the pointer rests on the folded bar before it opens for a look (#57: 1 s felt slow; 0.35 s too eager, 0.6 s from 2026-12-14). */
export const PEEK_MS = 600

/** #47: Home's list / group switch is Home's own (the sidebar's group mode is not changed by it),
 *  remembered in this browser. `store` is localStorage (or a stand-in); `fallback` when none is kept. */
export const HOME_VIEW_KEY = 'portal.homeView'
// Home's view for someone who never picked one: groups (2026-12-17; was the dashboard, #56).
export const HOME_VIEW_DEFAULT = 'group'
export const readHomeView = (store, fallback) => {
  try { const v = store?.getItem(HOME_VIEW_KEY); return ['dashboard', 'list', 'group'].includes(v) ? v : fallback } catch { return fallback }
}
export const writeHomeView = (store, v) => { try { store?.setItem(HOME_VIEW_KEY, v) } catch { /* private window */ } }

/** The bar's mark: the open service's own icon, drawn bare (no plate) in the bar's ink; the lilak on Home,
 *  in the settings and in Live. Every kit icon has a line form; letters and page numbers are drawn as they are. */
export const markIcon = (view, svc, iconFor) => (view === 'service' && svc
  ? (iconFor ? iconFor(svc.name, svc.icon) : svc.icon) || 'lilak' : 'lilak')

/** The services whose project lists a "make from template" answer changed: the projects it made
 *  (`made`: `svc/proj`) and the services it joined (`joined`: names). Their lists must be read again,
 *  or the new set counts none of its projects until the page reloads. */
export const servicesTouched = (r) => [...new Set([...(r?.joined || []), ...(r?.made || []).map((k) => String(k).split('/')[0])])]

/** What one Esc does in the portal (2026-12-13: one command mode, the portal's). It closes the chat
 *  and an open group (not while managing), and goes INTO command mode — never out of it: i or a
 *  click leaves. `{ cmd, chat, fly, managing }` → `{ closeChat, closeFly, enter }`. */
/** ⌘I and ⌘J (Ctrl too), by the key's place, so ㅑ and ㅓ on a Korean layout count: 'i', 'j' or ''.
 *  Each opens the chat on a room of its own (chatcmd.js keyRoom). */
export const chatKey = (e) => ((e.metaKey || e.ctrlKey) && !e.altKey && !e.shiftKey && { KeyI: 'i', KeyJ: 'j' }[e.code]) || ''
// ⌘S / Ctrl+S: a screen capture, by the key's place (ㄴ on a Korean layout too).
export const shotKey = (e) => (e.metaKey || e.ctrlKey) && !e.altKey && !e.shiftKey && e.code === 'KeyS'
// ⌘U / Ctrl+U: the account's Home, by the key's place (ㅕ too). Not H: macOS hides the app on ⌘H (user, 2027-01-02).
export const homeKey = (e) => (e.metaKey || e.ctrlKey) && !e.altKey && !e.shiftKey && e.code === 'KeyU'
// ⌘[ / Ctrl+[: the Previous card, there and back (user, 2027-01-02).
export const prevKey = (e) => (e.metaKey || e.ctrlKey) && !e.altKey && !e.shiftKey && e.code === 'BracketLeft'

/** The ⌥ (Alt) keys a rack service answers (lilak_rack racklist/altkeys.jsx), handed into the panel while the
 *  focus is on the portal: by the key's place (on a Mac ⌥N types a letter of its own); Ctrl+Alt is AltGr and
 *  types too; and never from a field being typed in. */
const FRAME_ALT = new Set(['KeyN', 'KeyF', 'KeyA', 'KeyS', 'KeyW', 'KeyX', 'KeyR', 'KeyM', 'KeyG', 'KeyT', 'KeyJ', 'KeyK', 'KeyH', 'KeyL', 'Enter', 'Slash',
  'Minus', 'Equal', 'BracketLeft', 'BracketRight', 'Digit1', 'Digit2', 'Digit3', 'Digit4', 'Digit8', 'Digit9', 'Digit0'])
export const frameAltKey = (e) => e.altKey && !e.ctrlKey && !e.metaKey && FRAME_ALT.has(e.code)
  && (!e.shiftKey || e.code === 'KeyG' || e.code === 'KeyW')
  && !e.target?.closest?.('input, textarea, select, [contenteditable]:not([contenteditable="false"])')

export const escPress = ({ cmd, chat, fly, managing }) => ({ closeChat: !!chat, closeFly: !!fly && !managing, enter: !cmd })
