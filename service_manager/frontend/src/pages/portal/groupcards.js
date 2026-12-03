// Group cards in the sidebar (#55): the rules SidebarPortal draws them by, kept
// free of React so tests/test_group_cards.mjs can run them without a browser.

/** A card's stable key — the one the cover and the saved order use, so a builtin
 *  ("@links"), a service ("elog") and a project card ("note/lm") share one list. */
export const cardKey = (c) => (c.builtin ? '@' + c.builtin : c.project_card ? `${c.name}/${c.project_card}` : c.name)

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

export const noProjects = (c) => !!c.multi_project && !c.project_card && !c.projects_count   // null: no projects folder yet (a fresh install)
