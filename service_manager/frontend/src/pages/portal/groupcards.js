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
    return c ? { ...c, project_card: '', label: c.service_label || c.label } : undefined })()

/** The group tile's four places: the group's first four cards, null where it has none. */
export const firstFour = (items) => [0, 1, 2, 3].map((i) => items[i] || null)

/** Whether the service in the panel (`sel`) is one of these cards. */
export const holdsSel = (items, sel) => !!sel?.svc && items.some((c) => sel.svc === cardKey(c)
  || (!!c.project_card && sel.svc === c.name && sel.proj === c.project_card))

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

/** A multi-project service with no project yet (rack services all come in one install, most
 *  unused on a given portal): the bar leaves its card out, even from a group, outside manage
 *  mode — manage mode and Services still show it, to make the first project from. */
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

export const noProjects = (c, isManager = false) => !!c.multi_project && !c.project_card && !c.projects_count   // null: no projects folder yet (a fresh install)
  && !(isManager && c.mode === 'static')   // webpages is installed on its own, for its pages: a manager sees it empty, to add the first (atomx, 2026-12-22)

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
/** ⌘J / Ctrl+J (KeyJ: the place, so ㅓ on a Korean layout counts): open the chat and write. */
export const chatKey = (e) => (e.metaKey || e.ctrlKey) && !e.altKey && !e.shiftKey && e.code === 'KeyJ'
// ⌘S / Ctrl+S: a screen capture, by the key's place (ㄴ on a Korean layout too).
export const shotKey = (e) => (e.metaKey || e.ctrlKey) && !e.altKey && !e.shiftKey && e.code === 'KeyS'
// ⌘I / Ctrl+I: the chat, straight into /issue (ㅑ on a Korean layout too).
export const issueKey = (e) => (e.metaKey || e.ctrlKey) && !e.altKey && !e.shiftKey && e.code === 'KeyI'

export const escPress = ({ cmd, chat, fly, managing }) => ({ closeChat: !!chat, closeFly: !!fly && !managing, enter: !cmd })
