import { useInbox } from './InboxView'
import { useIssues } from './FeedbackView'
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { Avatar, Button, Icon, MANAGER_COLOR, tr } from 'lilak-ui'
import { launcher, errText, store } from '../../api'
import { useLang } from '../../context/LangContext'
import AccountView, { managerGroup, settingsMenu, MANAGER_PAGES } from './AccountView'
import { findMenu } from './menufind'
import { SettingsStatus, notify } from './settingsMsg'
import LiveWall from './LiveWall'
import ServiceManagePanel from './ServiceManagePanel'
import ServiceProjects from './ServiceProjects'
import AdminEditor from './AdminEditor'
import { Panel } from './Field'
import ServiceSingle from './ServiceSingle'
import GroupManagePanel, { FixedGroupPanel } from './GroupManagePanel'
import RackView, { lookOf, SPECIAL } from './RackView'
import Tile from './ServiceTile'
import LinksView from './LinksView'
import IconLabView from './IconLabView'
import ArchivePanel from './ArchivePanel'
import HomeView from './HomeView'
import PortalChat from './PortalChat'
import { MyCardPanel } from './MyLayoutPanels'
import { homeGroup, ownMembers, serviceBands, projectCards, groupNames, accountOf, frameFor, framesSeen, frozenSizes, heldWidth, setMember, cardKey, cardAt, chatKey, homeKey, prevKey, shotKey, escPress, firstFour, holdsSel, staysOpen, frameAltKey, noProjects, hiddenWithGroup, startFolded, markIcon, PEEK_MS, readHomeView, writeHomeView, HOME_VIEW_DEFAULT } from './groupcards'
import ShortMark from './ShortMark'
import { captureShot } from './captureShot'
import { ShotView, CAPTURES_CHANGED, openCapture } from './Captures'
import CloseX from './CloseX'
import { moreIcons } from 'lilak-ui'
import './sidebar.css'

/** The card a selection is on. A service split into project cards has none of its
 *  own: {svc, proj} is the card of that project. */

/** The portal's own tools always band together: they are things you do TO the
 *  portal, not services it runs, and an admin should not have to file them. */
const SYSTEM_KEYS = []
// The account menu's first pages are Home's (HomeView), the rest are settings (AccountView).
const HOME_TABS = ['home', 'map', 'sets', 'store', 'data', 'auto']
const SYSTEM_ID = '@system'
const NOGROUP_ID = '@none'
// The name a materialised System band is stored under. Until something is
// dragged into it the band is synthetic — there is nothing to store, because
// its members are the same three builtins on every portal.
const SYSTEM_NAME = 'System'

/** The second bar: it steps out of the service bar, and folds back into it.
 *  Kept mounted through the fold — with the last contents it had, since the
 *  caller has already stopped passing them by then. */
function StepOut({ open, kind, children }) {
  // `live` is what is ON SCREEN, which lags `kind` by one fold: asked for a
  // different bar, this one folds away first and the next steps out after it,
  // so settings closing and manage opening read as two motions rather than a
  // column whose contents changed under you.
  const [live, setLive] = useState(open ? kind : null)
  const last = useRef(children)
  if (open && live === kind) last.current = children
  useEffect(() => { if (open && live === null) setLive(kind) }, [open, kind, live])
  const folding = live !== null && (!open || live !== kind)
  // The swap waits on animationend, which never fires if the browser is not
  // painting — a tab put in the background mid-fold left the OLD bar standing
  // (settings showing while manage mode was on). The same backstop the project
  // list has. The fold is --b2t (.38s); 600ms leaves room for a late frame, so
  // the timer only ever finishes a fold the browser abandoned.
  useEffect(() => {
    if (!folding) return
    const t = setTimeout(() => setLive(open ? kind : null), 600)
    return () => clearTimeout(t)
  }, [folding, open, kind])
  if (live === null) return null
  return (
    // Keyed on what it holds, so swapping remounts it and the step-out plays
    // again instead of the browser reusing a finished animation.
    <aside key={live} className={`pl-bar2${folding ? ' folding' : ''}`}
      onAnimationEnd={(e) => {
        // The box and its contents both animate; one of them is enough.
        if (folding && e.target === e.currentTarget) setLive(open ? kind : null)
      }}>
      <div className="pl-b2in">{last.current}</div>
    </aside>
  )
}

/** The order list with `key` lifted out and dropped next to `target`. */
function movedOrder(base, key, target, after) {
  const keys = base.filter((k) => k !== key)
  let at = keys.indexOf(target)
  if (at < 0) at = keys.length
  else if (after) at += 1
  keys.splice(at, 0, key)
  return keys
}

/**
 * SidebarPortal — the sidebar cover: services on the left, the selected one in a
 * panel on the right (mockups/portal-sidebar-a.html).
 *
 * A service opens according to its manifest `open`:
 *   'panel'  — an iframe inside the panel. Same origin (the portal serves /p/
 *              itself), so the session cookie and the proxy's base-href
 *              injection work exactly as in a tab.
 *   'window' — its own tab, only when the manifest asks for it. It describes
 *              the SERVICE, so it holds for its projects too.
 *
 * Groups are the portal's EXISTING ones (data/_portal/service_groups.json, made in
 * manage mode) rather than a per-manifest field, so a band can hold builtins too
 * and keeps carrying the visibility and grants the admin screens apply.
 *
 * It is the only cover: the classic card grid and the switch between the two
 * were removed once everything the grid did had a place here.
 */
const ARCHIVE_KEY = '#archive'
// Not 'portal-pin': that one was set by every expand, so an old value is no pin (2026-12-23).
const PIN_KEY = 'portal-pinned'
const WIDE = 900          // below this the bar collapses on its own
// Narrow enough that one open bar fills the screen: the bar still stands, it
// just starts folded and folds again whenever something opens beside it.
const PHONE = 640

/** Every tile is filled with its colour and carries a white glyph; the PICKED one
 *  is told apart by SHAPE — its plate rounds into a circle. A shape survives what
 *  the colour tricks did not: there is no outline to crop against the collapsed
 *  bar's clip edge, and it still reads when two services share a colour.
 *
 *  19px, not 17: inside a 30px plate a smaller glyph leaves so much margin that
 *  the icon reads as shrunken. */
/** Running / stopped, drawn the same way wherever it appears — the corner of a
 *  head of a project card. Running is a green play button;
 *  stopped is a tiny grey dot, which only has to say "nothing here is running".
 *  Sizes live in the stylesheet so the two can differ — the button needs room the
 *  dot does not. */
function RunDot({ on }) {
  return (
    <span className={`pl-run${on ? ' up' : ''}`}>
      {on && <Icon name="play" size={7} weight="fill" color="#fff" />}
    </span>
  )
}

/** Whether a framed page is the one in sight (`lilak:shown`). A page kept behind another also reads as hidden the
 *  way a page always does (document.hidden, visibilitychange), so what it polls can rest and what is typed is saved. */
const unseen = new WeakSet()          // the documents that were told they are out of sight
const renewed = new WeakSet()         // the frames `freshen` is loading again
const busyWins = new WeakSet()        // the pages that said they are busy (`lilak:busy`): never loaded again under it
/** A page the person loaded again (⌘R), not one its own link led to. */
const isReload = (frame) => {
  try { return frame.contentWindow.performance.getEntriesByType('navigation')[0]?.type === 'reload' } catch { return false }
}
moreIcons()          // the services' own icons are mostly in the later file: asked for with the page, not when the first card is drawn
function tellShown(frame, on) {
  try {
    const d = frame.contentDocument
    if (d && on === unseen.has(d)) {
      if (on) { unseen.delete(d); delete d.hidden; delete d.visibilityState; freshen(frame) }
      else {
        unseen.add(d)
        Object.defineProperty(d, 'hidden', { configurable: true, get: () => true })
        Object.defineProperty(d, 'visibilityState', { configurable: true, get: () => 'hidden' })
      }
      d.dispatchEvent(new Event('visibilitychange'))
    }
  } catch { /* external */ }
  try { frame.contentWindow?.postMessage({ type: 'lilak:shown', on }, window.location.origin) } catch { /* gone */ }
}
/** A page back in sight whose service was built anew, stopped or taken away meanwhile is loaded again:
 *  its address no longer answers with the script the page runs. */
async function freshen(frame) {
  const d = frame.contentDocument, mine = d.querySelector('script[type="module"][src]')?.getAttribute('src')
  if (!mine) return
  const html = await fetch(frame.getAttribute('src').split('#')[0], { cache: 'no-store' }).then((r) => r.text()).catch(() => null)
  if (html !== null && !html.includes(mine) && frame.contentDocument === d && !busyWins.has(frame.contentWindow)) { renewed.add(frame); frame.contentWindow.location.reload() }
}

/** A group's tile (#55): the first four of its services in a 2×2, a grey square
 *  for each place it has no service for. Same 30px box as a service's Tile. */
export function GroupTile({ items, iconFor }) {
  return (
    <span className="pl-av pl-gtile">
      {firstFour(items).map((c, i) => {
        if (!c) return <i key={i} className="none" />
        return (
          // Each quarter is framed by its service's look, like a full Tile (sidebar.css .pl-gtile > i).
          <i key={i} className={`look-${lookOf(c)}`} style={{ '--mark': c.color || 'var(--dock-text-secondary)' }}>
            <Icon name={iconFor ? iconFor(c.name, c.icon) : (c.icon || 'circle')} size={9} weight="fill"
              color={['rack', 'plain'].includes(lookOf(c)) ? '#fff' : 'var(--mark)'} />
          </i>
        )
      })}
    </span>
  )
}

/** The numbers services want on their icons, by name: those whose manifest says
 *  `capabilities.badge` answer GET /api/badge on their link project. Asked every
 *  minute while the page is in sight, and at once when a framed page saves. A
 *  caller the service refuses (it is a manager's number) simply sees none. */
export function useBadges(cards) {
  const [counts, setCounts] = useState({})
  // Per card: a service's card asks its main project, a project card (a service split
  // one card per project) asks its own project — the jobboard set's projects-job inbox
  // counts on its own card, not on the manage set's. Counts are keyed `svc/proj`.
  const asked = [...new Set(cards.filter((c) => c.badge && (c.project_card || c.badge_project))
    .map((c) => `${c.name}/${c.project_card || c.badge_project}`))].join(' ')
  useEffect(() => {
    if (!asked) return undefined
    let live = true
    const read = () => {
      if (document.visibilityState !== 'visible') return
      for (const at of asked.split(' ')) {
        fetch(`/pp/${at}/api/badge`, { headers: { Authorization: `Bearer ${localStorage.getItem('lilak_portal_token') || ''}` } })
          .then((r) => (r.ok ? r.json() : null))
          .then((d) => { if (live) setCounts((m) => ({ ...m, [at]: d?.count || 0 })) })
          .catch(() => {})
      }
    }
    const saved = (e) => { if (e.origin === window.location.origin && e.data?.type === 'lilak:saved') read() }
    read()
    const timer = setInterval(read, 60 * 1000)
    document.addEventListener('visibilitychange', read)
    window.addEventListener('message', saved)
    return () => {
      live = false
      clearInterval(timer)
      document.removeEventListener('visibilitychange', read)
      window.removeEventListener('message', saved)
    }
  }, [asked])
  return counts
}

/** Selection ⇄ URL. Without this the address bar never moves: a reload would land
 *  on the empty panel, Back would leave the portal, and a link to one project
 *  could not be sent to anyone. */
function readSel() {
  const q = new URLSearchParams(window.location.search)
  const s = q.get('s') || ''
  return s && s !== '@rack' ? { svc: s, proj: q.get('p') || '' } : null     // @rack: the old card, now tabs of Home
}
// The open menu page (Share sets, Accounts …) rides in the URL as ?m=, so a
// reload comes back to it instead of to Home.
// dock and neon services were their own pages; they are on the services page now.
const readMenu = () => { const m = new URLSearchParams(window.location.search).get('m') || ''; return m === 'dock' || m === 'neon' ? 'map' : m }
// A service's manage page opened inside the menu rides as ?g= (+ &w=1 when opened as the
// whole service, 2 when from its own card in service mode: no menu beside it), so a reload stays on it — under its menu page (?m=) — instead of Home.
function readManage() {
  const q = new URLSearchParams(window.location.search)
  const g = q.get('g') || ''
  return g ? (q.get('w') ? { svc: g.split('/')[0], proj: '', whole: true, bar: q.get('w') === '2' } : { svc: g, proj: '' }) : null
}
function writeSel(sel, menu, mg = null) {
  const q = new URLSearchParams(window.location.search)
  if (sel?.svc) { q.set('s', sel.svc); sel.proj ? q.set('p', sel.proj) : q.delete('p') }
  else { q.delete('s'); q.delete('p') }
  if (mg?.svc) { q.set('g', mg.svc); mg.whole ? q.set('w', mg.bar ? '2' : '1') : q.delete('w') }
  else { q.delete('g'); q.delete('w') }
  if (menu && menu !== 'home') q.set('m', menu)
  else q.delete('m')
  const qs = q.toString()
  window.history.replaceState(null, '', qs ? `${window.location.pathname}?${qs}` : window.location.pathname)
}

/** Slide a list open/closed for real (height + the cards travelling) instead of
 *  fading it. Keep rendering while the phase is 'leave'. */
function useSlide(open) {
  const ref = useRef(null)
  const [shown, setShown] = useState(open)
  const [phase, setPhase] = useState(null)
  useLayoutEffect(() => {
    // Reopened mid-fold counts as opening: left in 'leave', the fold would end
    // and unmount the list while the caret already says open.
    if (open && (!shown || phase === 'leave')) { setShown(true); setPhase('enter') }
    else if (!open && shown) { setPhase('leave') }
  }, [open])  // eslint-disable-line react-hooks/exhaustive-deps
  // --h is the height to grow to. A project list is fetched, so the first open
  // measures the "…" placeholder and the box would stop short of the rows that
  // land a moment later, then snap. Re-measure whenever the content resizes and
  // the animation retargets instead of jumping.
  useLayoutEffect(() => {
    const el = ref.current
    if (!el || !phase) return
    const measure = () => el.style.setProperty('--h', `${el.scrollHeight}px`)
    measure()
    if (phase === 'leave' || typeof ResizeObserver === 'undefined') return
    const ro = new ResizeObserver(measure)
    for (const kid of el.children) ro.observe(kid)
    return () => ro.disconnect()
  }, [phase, shown])
  // A BACKSTOP, because the open list's height must not depend on an event.
  // `.enter` holds max-height at the animation's first keyframe — 0 — and only
  // animationend takes the class off again. Any frame the browser does not
  // paint (a background tab, a hidden pane, a window that was never composited
  // since the click) leaves the animation at t=0 and the event never fires:
  // the card says open, the chevron turns, and the list sits at zero height.
  // The timer ends the phase whatever the compositor did.
  useEffect(() => {
    if (!phase) return
    const t = setTimeout(() => {
      if (phase === 'leave') setShown(false)
      setPhase(null)
    }, 600)
    return () => clearTimeout(t)
  }, [phase])
  const onAnimEnd = (e) => {
    // Children animate too and their animationend bubbles — only the container's
    // own end means the transition is over.
    if (e.target !== ref.current) return
    if (phase === 'leave') setShown(false)
    setPhase(null)
  }
  return { ref, shown, cls: phase || '', onAnimEnd }
}

/** A sliding list of small cards — used for a service's projects, a group's
 *  members and the modes rows, so all three open the same way. */
function Slider({ open, className = '', children }) {
  const slide = useSlide(open)
  if (!slide.shown) return null
  return (
    <div ref={slide.ref} className={`pl-projs ${className} ${slide.cls}`} onAnimationEnd={slide.onAnimEnd}>
      {children}
    </div>
  )
}

function ProjectList({ svc, color, sel, onPick, open }) {
  const { lang } = useLang()
  const [rows, setRows] = useState(null)

  useEffect(() => {
    // Fetched on every open; the last rows stay up while it loads.
    if (!open) return
    launcher.get(`/services/${svc}/projects`).then((r) => setRows(r.data)).catch(() => setRows((old) => old || []))
  }, [open, svc])  // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <Slider open={open} className="pl-plist">
      {rows === null && <div className="pl-proj" style={{ color: 'var(--dock-text-muted)' }}>…</div>}
      {rows?.length === 0 && (
        <div className="pl-proj" style={{ color: 'var(--dock-text-muted)' }}>{tr("p_no_projects")}</div>
      )}
      {(rows || []).map((p) => {
        const on = sel?.svc === svc && sel?.proj === p.name
        return (
          <button key={p.name} type="button" className={`pl-proj${on ? ' on' : ''}`}
            onClick={() => onPick(p.name)}>
            <RunDot on={!!p.running} />
            <span className="pl-txt">{p.name}</span>
            <span className="pl-out" role="button" tabIndex={-1} title={tr("p_new_tab")}
              onClick={(e) => { e.stopPropagation(); window.open(`/pp/${svc}/${p.name}/`, '_blank') }}>
              <Icon name="link" size={13} />
            </span>
          </button>
        )
      })}
    </Slider>
  )
}

export default function SidebarPortal({
  user, isManager, cards, groups, liveCards, links, iconFor, fullOrder,
  onLogout, onRefresh, onSaveOrder, onRegroup, onCreateGroup, onSetMembers, onDeleteGroup,
  settingsTab, onSettingsTab, authCard, info, homeIcon, personal, cardsLoading,
}) {
  // Arranging the bar is everyone's now: an account arranges its own (personal.on);
  // a manager can switch to the shared default instead.
  const mineOn = !!personal?.on
  const [copyAsk, setCopyAsk] = useState(false)   // Default: "Same as my sidebar" asked once more
  // Signed out: the bar is a list of names and the panel is the login card.
  // Nothing opens, nothing is managed, and the foot has no account to show.
  const signedOut = !!authCard
  const badges = useBadges(cards || [])
  const inbox = useInbox()                         // its count on the account menu's inbox
  const issuesN = useIssues(user?.username, isManager)   // issues with something new, in their own colour

  // Logging out takes the settings bar with it — it belongs to an account, and
  // the cover would otherwise keep showing yesterday's menu beside the sign-in
  // panel. Also un-collapses, since settings was what collapsed the bar.
  useEffect(() => {
    if (!signedOut) return
    setView('empty'); setManage(false); setMini(false)
    miniBefore.current = null; viewBefore.current = null
  }, [signedOut])
  const { lang } = useLang()

  // Only the pin is remembered; a bar opened by anything but the reader's own hand lasts until the reload.
  const [mini, setMini] = useState(() => startFolded({
    phone: window.innerWidth < PHONE, chosen: readSel(), pinned: store.get(PIN_KEY) === '1' }))
  // Command mode: the keyboard is talking to the BAR, not to the service that
  // has the focus. Esc turns it on, the cards say which key is theirs, Esc (or
  // any click) turns it off.
  const [cmd, setCmd] = useState(false)
  const [cmdKeys, setCmdKeys] = useState([])    // card keys, in the order shown
  // Pinned = opened by hand (Expand sidebar, the logo, `; user, 2027-01-02): nothing that folds the
  // bar as a side effect may fold it — opening a service, picking a project, a narrower window —
  // and it starts open next time. Folding by hand takes the pin off.
  const [pinned, setPinned] = useState(() => store.get(PIN_KEY) === '1')
  const pinnedRef = useRef(pinned)
  pinnedRef.current = pinned
  /** Fold, unless the bar is pinned open. Every automatic fold goes through it. */
  const fold = useCallback(() => { if (!pinnedRef.current) setMini(true) }, [])
  // The old Service Manager card (?s=@store) lives on home now, opened.
  const storeLink = readSel()?.svc === '@store'
  const manageLink = storeLink ? null : readManage()
  const [sel, setSel] = useState(() => (storeLink ? null : manageLink || readSel()))        // { svc, proj } — mirrored in the URL
  // Live rides in the URL as ?m=live, so a reload stays on the wall.
  const [view, setView] = useState(() => (manageLink ? 'manage' : readMenu() === 'live' ? 'live' : readSel() && !storeLink ? 'service' : 'empty'))  // service|settings|live|empty|manage
  // A record another service asked to open here ({ svc, proj, id }): a link in
  // one service's panel (a paper on an activity) lands on that record in its
  // own. Only the services the portal itself frames may ask.
  const [deep, setDeep] = useState(null)
  useEffect(() => {
    const on = (e) => {
      if (e.origin !== window.location.origin) return
      const m = e.data
      if (!m || m.type !== 'lilak:open' || !m.svc) return
      setSel({ svc: String(m.svc), proj: String(m.proj || '') })
      setView('service')
      setDeep({ svc: String(m.svc), proj: String(m.proj || ''), id: String(m.id || '') })
    }
    window.addEventListener('message', on)
    return () => window.removeEventListener('message', on)
  }, [])
  // A framed page that is busy (note recording: `lilak:busy`) is kept alive,
  // hidden, while another is looked at — a new frame would end what it is
  // doing — and its card says so. { [frame src]: service name }.
  const [kept, setKept] = useState({})
  // The pages seen last stay alive too, hidden (FRAMES_ALIVE): coming back is the same page, not a load of its
  // megabytes again. Only a page that says it may (`lilak:keep`: racklist's, which rest while unseen and read
  // again when back); a DAQ screen or a viewer, polling and drawing on, goes as before.
  const [keep, setKeep] = useState({})          // { [frame src]: true }
  const [seen, setSeen] = useState([])          // frame srcs, newest first
  useEffect(() => {
    const on = (e) => {
      if (e.origin !== window.location.origin || !['lilak:busy', 'lilak:keep'].includes(e.data?.type)) return
      const f = [...document.querySelectorAll('iframe.pl-frame')].find((x) => x.contentWindow === e.source)
      const at = f?.getAttribute('src')
      if (!at) return
      if (e.data.type === 'lilak:keep') { setKeep((k) => (k[at] ? k : { ...k, [at]: true })); return }
      busyWins[e.data.on ? 'add' : 'delete'](e.source)
      // The project too (`/pp/<svc>/<proj>/`): one service can stand as
      // several cards, and only the one recording wears the dot.
      const [, svc = '', proj = ''] = /^\/pp?\/([^/]+)\/(?:([^/]+)\/)?/.exec(at) || []
      setKept((k) => {
        if (!e.data.on) { const { [at]: _gone, ...rest } = k; return rest }
        return { ...k, [at]: { svc, proj: at.startsWith('/pp/') ? proj : '' } }
      })
    }
    window.addEventListener('message', on)
    return () => window.removeEventListener('message', on)
  }, [])
  // Which card is the busy one: the card of that project — a split-off
  // project's own, or the service whose entry project it is — and the
  // service's card for any project of it that has no card of its own.
  const busyCard = (c) => Object.values(kept).some(({ svc, proj }) => {
    if (svc !== c.name) return false
    const mine = c.project_card || (c.multi_project ? c.entry_project : '') || ''
    if (mine) return mine === proj
    return !(cards || []).some((o) => o.name === svc && (o.project_card || o.entry_project) === proj)
  })
  // Asked once: leaving that panel drops the ask, or every return to it (a new
  // frame) would ask again — a filter the user has since cleared coming back.
  useEffect(() => {
    if (deep && (view !== 'service' || deep.svc !== sel?.svc || deep.proj !== (sel?.proj || ''))) setDeep(null)
  }, [deep, view, sel])
  // A Set, not one name: opening a service must not close another. Several
  // project lists can stand open at once.
  const [openSvcs, setOpenSvcs] = useState(() => {
    // Only a restored PROJECT has a list to reopen. Seeding on the service
    // alone pinned that card lit for the rest of the session: projOpen() is
    // half of what draws a card's ring, and a card with no project list has
    // nothing that ever takes it back out of this set — so the card selected
    // at load stayed pressed however many others you opened after it.
    const s0 = readSel()
    return new Set(s0?.svc && s0.proj ? [s0.svc] : [])
  })
  // List, groups or services ('service': one card a service, its projects of every group beside the bar): the bar's
  // choice on the account (prefs.homeView); Home keeps its own (#47, below).
  // Absent = groups; the bar's own switches save it.
  const [barView, setBarView] = useState(() => {
    try { const v = JSON.parse(user?.preferences_json || '{}').homeView; return ['list', 'service'].includes(v) ? v : 'group' } catch { return 'group' }
  })
  const flat = barView === 'list'
  const saveView = (v) => { setBarView(v); setFly(null); launcher.put('/account/prefs', { homeView: v }).catch((e) => notify(errText(e, tr('p_failed')), 'bad')) }
  // Home's own list / group switch (#47): it changes Home only, never the sidebar's group mode.
  // Nothing kept yet: groups (HOME_VIEW_DEFAULT); a view someone picked stays theirs.
  const [homeView, setHomeViewS] = useState(() => readHomeView(typeof localStorage === 'undefined' ? null : localStorage, HOME_VIEW_DEFAULT))
  const setHomeView = (v) => { setHomeViewS(v); writeHomeView(typeof localStorage === 'undefined' ? null : localStorage, v) }
  // The group open beside the bar (#55): its card key (`#g:<id>`), one at a time, not
  // remembered. In manage mode it is the group whose cards the manage bar lists.
  const [fly, setFly] = useState(() => (manageLink?.bar ? `#g:svc:${manageLink.svc}` : null))
  // Where the column stands: the bar's right edge, measured (the bar's width depends on
  // folded/compact and animates).
  const [flyLeft, setFlyLeft] = useState(0)
  // Manage mode: the bar becomes editable (drag to arrange, a button to make a
  // group) and picking a card shows its settings in the panel instead of running it.
  const [manage, setManage] = useState(false)
  // The archive: services whose data was deleted. Archiving happens from a
  // service's own manage panel, so restoring has to be reachable from manage
  // mode too — otherwise an archived service never comes back on this cover.
  const [archivedN, setArchivedN] = useState(0)
  const [archiveTick, setArchiveTick] = useState(0)
  // Projects deleted from the portal are archived too (data/_archive/_projects): counted here.
  const loadArchived = useCallback(() => {
    Promise.all(['/admin/archived', '/admin/archived-projects'].map((u) => launcher.get(u).then((r) => (r.data || []).length).catch(() => 0)))
      .then(([a, b]) => setArchivedN(a + b))
    setArchiveTick((n) => n + 1)
  }, [])
  const [drag, setDrag] = useState(null)        // key being dragged
  const [dropAt, setDropAt0] = useState(null)   // { key, after } | { gid } | { end: true }
  // Drops read the ref: a quick drop can come before the render with the last line shown,
  // and the line the user saw last is where the drop goes.
  const dropRef = useRef(null)
  const setDropAt = (v) => { const n = typeof v === 'function' ? v(dropRef.current) : v; dropRef.current = n; setDropAt0(n) }
  // dragover fires many times a second: only a changed target re-renders.
  const moveDrop = (v) => { if (JSON.stringify(dropRef.current) !== JSON.stringify(v)) setDropAt(v) }
  const [parked, setParked] = useState([])      // keys set down in the manage bar's tray
  const [dragG, setDragG] = useState(null)      // `#g:<id>` of the band being dragged
  // Opening settings leaves the service bar as it is — the menu steps out beside
  // it, it does not take its room. Only a phone, where the menu is a drawer over
  // everything, still folds the bar; miniBefore is what it folded FROM.
  const miniBefore = useRef(null)
  const viewBefore = useRef(null)

  // ── peeking ──────────────────────────────────────────────────────────────
  // Resting the pointer on the folded rail a moment (PEEK_MS) opens it; taking the
  // pointer away folds it again. It is a LOOK, not a decision: it is not
  // written down, so a reload still comes back folded, and the first press
  // inside makes it an ordinary open that stays.
  const peek = useRef(false)
  const peekT = useRef(null)
  const stopPeekTimer = () => { clearTimeout(peekT.current); peekT.current = null }
  function onSideEnter() {
    if (!mini || peek.current || manageRef.current) return
    if (window.innerWidth < PHONE) return          // a drawer, and there is no hover
    stopPeekTimer()
    peekT.current = setTimeout(() => { peek.current = true; setMini(false) }, PEEK_MS)
  }
  function onSideLeave() {
    stopPeekTimer()
    if (!peek.current || manageRef.current) return
    peek.current = false
    setMini(true)
  }
  // A press is a decision: whatever happens next, this is no longer a peek.
  const endPeek = () => { stopPeekTimer(); peek.current = false }
  /** Expand or fold by hand, which pins or unpins. A bar open only for a look counts as folded. A phone's
   *  bar is a drawer: no pin there. */
  const handFold = () => {
    const open = mini || peek.current
    endPeek(); setMini(!open)
    if (window.innerWidth >= PHONE) setPinned(open)
  }
  useEffect(() => stopPeekTimer, [])

  useEffect(() => { store.set(PIN_KEY, pinned ? '1' : '0') }, [pinned])
  useEffect(() => {
    // Collapsing hides the project lists; close them too, so expanding again does
    // not reveal a list the user last saw minutes ago.
    if (mini && !peek.current) setOpenSvcs(new Set())
  }, [mini])
  // A restored manage page lights its menu page again (?m=), as when it was opened.
  useEffect(() => { if (manageLink && readMenu()) onSettingsTab?.(readMenu()) }, [])   // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    writeSel(view === 'service' ? sel : null,
      view === 'settings' || view === 'manage' ? settingsTab : view === 'live' ? 'live' : '',
      view === 'manage' ? sel : null)
  }, [sel, view, settingsTab])

  // What `fit` needs to know without becoming a reason for it to re-run.
  useEffect(() => { if (manage && isManager) loadArchived() }, [manage, isManager, loadArchived])  // archive: a manager's
  const manageRef = useRef(false)
  manageRef.current = manage

  useEffect(() => {
    // The width rule only ever FOLDS. A window too narrow for 260px cannot show
    // the bar, so it closes — but it must not UNFOLD a bar the reader folded on
    // purpose, and it must not run on mount at all: doing both is what threw
    // the remembered choice away on every reload. The saved value is already
    // read by useState above, narrow first visits included.
    const fit = () => {
      const w = window.innerWidth
      if (w < PHONE) return                      // narrow: the user's choice stands
      // Managing needs the bar wide, whatever the window does: the grips, the
      // drop bands and the drag itself are not reachable at 64px. Read through
      // a ref, so this effect runs ONCE — with `manage` in its deps it re-ran
      // when the account finally loaded and re-collapsed a bar that a click
      // had just opened on purpose.
      if (manageRef.current) { setMini(false); return }
      if (w < WIDE) fold()
    }
    window.addEventListener('resize', fit)
    return () => window.removeEventListener('resize', fit)
  }, [fold])

  // One handler for the whole bar's keyboard. It also goes on the open service's
  // document: a service has the focus almost all the time, and the portal never
  // sees a key pressed in there.
  //
  //   `  (₩ on a Korean layout)  fold the bar / bring it back — the ONLY key
  //                              that does; command mode leaves the width alone
  //   Esc                        command mode on (only on: i or a click leaves it)
  //   1..4 · 0                   while it is on: a recent service, or the account
  //   Space                      while it is on: the chat (PortalChat)
  //
  // `\` is left alone: elog's drawer already has it.
  const foldKey = useRef(null)
  // The chat: speech bubbles over the page (PortalChat), opened by Esc → Enter.
  const [chatOpen, setChatOpen] = useState(false)
  // A project admin may make sets from a template (Share sets, read-only otherwise).
  const [canSets, setCanSets] = useState(false)
  useEffect(() => {
    if (isManager || !user) { setCanSets(!!isManager); return }
    launcher.get('/account').then((r) => setCanSets(!!r.data?.scoped_admin)).catch(() => {})
  }, [isManager, user?.id])  // eslint-disable-line react-hooks/exhaustive-deps
  // The settings bar: a find box over every page, and the user/admin half shown without one (#41).
  const [menuQ, setMenuQ] = useState('')
  const [menuSide, setMenuSide] = useState(MANAGER_PAGES.has(settingsTab) ? 'admin' : 'user')
  useEffect(() => { if (settingsTab && !menuQ) setMenuSide(MANAGER_PAGES.has(settingsTab) ? 'admin' : 'user') }, [settingsTab])   // eslint-disable-line react-hooks/exhaustive-deps
  const fullMenu = settingsMenu(isManager, lang, canSets)
  const hasAdminMenu = fullMenu.some(([k]) => MANAGER_PAGES.has(k))
  const shownMenu = menuQ.trim() ? findMenu(fullMenu, menuQ, tr)
    : hasAdminMenu ? fullMenu.filter(([k]) => MANAGER_PAGES.has(k) === (menuSide === 'admin')) : fullMenu
  // Access requests waiting for this account's answer + answers to its own it has not seen.
  const [reqN, setReqN] = useState(0)
  const [pathsN, setPathsN] = useState(0)          // host paths a service asked for, waiting for a manager
  const [mineN, setMineN] = useState(0)            // answers to this account's own requests, not yet seen
  useEffect(() => {
    if (!user) { setReqN(0); setPathsN(0); return }
    const ask = () => launcher.get('/access-requests').then((r) => {
      setReqN((r.data.to_resolve || 0) + (r.data.unseen || 0)); setPathsN(r.data.paths_waiting || 0); setMineN(r.data.unseen || 0)
    }).catch(() => {})
    ask()
    const t = setInterval(() => { if (document.visibilityState === 'visible') ask() }, 15000)
    window.addEventListener('portal:requests', ask)
    window.addEventListener('focus', ask)
    return () => { clearInterval(t); window.removeEventListener('portal:requests', ask); window.removeEventListener('focus', ask) }
  }, [user?.id])  // eslint-disable-line react-hooks/exhaustive-deps
  const [chatGo, setChatGo] = useState(null)        // { room, text, n } — a framed page asked for the chat
  const [agentFocus, setAgentFocus] = useState(null) // a run a framed page asked to show (Agents)
  const [unread, setUnread] = useState(0)
  const [atMe, setAtMe] = useState(0)               // of those, the ones that @mention this account
  const chatRef = useRef(false)
  chatRef.current = chatOpen
  // vim in the service in view (the note's editor): `/vim` in the chat asks it, and while it says
  // it is on ({ lilakVimOn }) the bars are dimmed — only from the frame in view, and off again
  // when another service comes up.
  const [vimOn, setVimOn] = useState(false)
  const sendVim = (v) => {
    const w = frameRef.current?.contentWindow
    if (!w) return false
    // Close the chat and hand the focus to the frame first, inside the user's own keypress:
    // the note can then focus its editor (Safari blocks a frame taking focus by itself).
    setChatOpen(false)
    try { frameRef.current.focus() } catch { /* gone */ }
    w.postMessage({ lilakVim: v }, '*')
    return true
  }
  useEffect(() => {
    const on = (e) => {
      if (typeof e.data?.lilakVimOn !== 'boolean') return
      if (!frameRef.current || e.source !== frameRef.current.contentWindow) return
      setVimOn(e.data.lilakVimOn)
    }
    window.addEventListener('message', on)
    return () => window.removeEventListener('message', on)
  }, [])
  // A chat room's own page (lilak_rack/chat) leaves the room under its bar to the portal's chat:
  // `lilak:chat-page` { room, top, view }, room '' while its settings are up. By the frame's address. `lilak:chat-talk` back
  // to it: its conversation's tab; `lilak:chat-size` { size }: the chat's, which its tabs take too.
  const [chatPages, setChatPages] = useState({})
  const [chatPageEl, setChatPageEl] = useState(null)
  useEffect(() => {
    const on = (e) => {
      if (e.origin !== window.location.origin || e.data?.type !== 'lilak:chat-page') return
      const f = [...(panelRef.current?.querySelectorAll('iframe.pl-frame') || [])].find((x) => x.contentWindow === e.source)?.getAttribute('src')
      if (!f) return
      const room = /^chat\/[A-Za-z0-9_-]{1,64}$/.test(e.data.room) ? e.data.room : ''
      setChatPages((all) => ({ ...all, [f]: room ? { room, top: Math.max(0, Number(e.data.top) || 0), view: e.data.view === 'files' ? 'files' : 'talk',
        talk: () => e.source?.postMessage({ type: 'lilak:chat-talk' }, window.location.origin),
        fit: (size) => e.source?.postMessage({ type: 'lilak:chat-size', size }, window.location.origin) } : null }))
    }
    window.addEventListener('message', on)
    return () => window.removeEventListener('message', on)
  }, [])
  // The chat starts where the page does: past the bar AND whatever column sits beside it (the
  // settings or manage menu), measured, not guessed from the bar's width — guessing put it over
  // the manage menu (issue #56).
  const mainRef = useRef(null)
  const [pcLeft, setPcLeft] = useState(72)
  useEffect(() => {
    const el = mainRef.current
    if (!el) return
    const at = () => setPcLeft(Math.round(el.getBoundingClientRect().left))   // against the sidebar, no gap
    at()
    const ro = new ResizeObserver(at)
    ro.observe(el)
    window.addEventListener('resize', at)
    return () => { ro.disconnect(); window.removeEventListener('resize', at) }
  }, [chatOpen])
  const sideRef = useRef(null)
  const chatHost = useRef(null)
  useLayoutEffect(() => {
    const side = sideRef.current, host = chatHost.current
    const account = side?.querySelector('.pl-user .pl-av')
    const brand = side?.querySelector('.pl-brand')
    if (!chatOpen || !host || !account || !brand) return
    const foot = account.closest('.pl-user')
    const measure = () => {
      const icon = account.getBoundingClientRect()
      host.style.setProperty('--pc-rail', side.getBoundingClientRect().right + 'px')
      host.style.setProperty('--pc-axis', (icon.left + icon.width / 2) + 'px')
      host.style.setProperty('--pc-foot', (foot.clientHeight) + 'px')
      host.style.setProperty('--pc-head', brand.getBoundingClientRect().height + 'px')
    }
    const ro = new ResizeObserver(measure)
    for (const el of [side, account, foot, brand]) ro.observe(el)
    measure()
    return () => ro.disconnect()
  }, [chatOpen, manage, signedOut])
  // While a bar folds or opens, the framed service keeps one width (--pl-fw) instead of being laid out at
  // every step of the way; it follows the panel again when nothing moves.
  const panelRef = useRef(null)
  const fitPanel = useRef(null)
  const panelSize = useRef(null)          // the panel as it last stood still
  useEffect(() => {
    const el = panelRef.current
    if (!el) return
    let held = null, timer = 0
    const fit = () => {
      clearTimeout(timer)
      const root = el.closest('.pl-root'), bars = [root.querySelector('.pl-side'), root.querySelector('.pl-bar2')]
      const wide = parseFloat(getComputedStyle(root).getPropertyValue('--b2w')) || 0
      const moving = bars.some((b) => b?.getAnimations().some((a) => a.playState === 'running'))
      const to = root.clientWidth - (root.classList.contains('mini') ? 64 : wide)
        - (bars[1] && !bars[1].classList.contains('folding') ? wide : 0)
      held = heldWidth(held, panelSize.current?.width ?? el.clientWidth, to, moving)
      if (held) { el.style.setProperty('--pl-fw', `${held}px`); timer = setTimeout(fit, 60) }
      else { el.style.removeProperty('--pl-fw'); panelSize.current = { width: el.clientWidth, height: el.clientHeight } }
    }
    fitPanel.current = fit
    fit()
    const ro = new ResizeObserver(fit)
    ro.observe(el)
    return () => { ro.disconnect(); clearTimeout(timer) }
  }, [])
  useLayoutEffect(() => { fitPanel.current?.() }, [mini])      // before the first step is drawn, not after it
  useEffect(() => {
    const el = sideRef.current
    if (!el || !fly) return undefined
    const at = () => setFlyLeft(Math.round(el.getBoundingClientRect().right))
    at()
    const ro = new ResizeObserver(at)
    ro.observe(el)
    return () => ro.disconnect()
  }, [fly])
  const offRef = useRef(() => {})
  const besideRef = useRef(false)
  // ── command mode (the user's note "명령모드") ──────────────────────────────
  // ONE mode, the portal's (2026-12-13: the service's own, racklist cmdkeys, is no longer turned on).
  // Esc, from anywhere — the bar, the service in the panel, a field — goes into it; Esc again does
  // nothing more (no toggling back). i or a click leaves it. While on, vi keys move a highlight
  // (j/k, gg/G; l into the settings menu, h back), Enter opens it, Space opens the chat, 1-4 the
  // services opened last, t theme, u folds every group, 0 the account, s a capture.
  const at = useRef({ zone: 'side', key: '', i: 0 })   // the highlight: a card (side) or a menu item (menu)
  const gPending = useRef(0)                           // the first g of gg
  const sideItems = () => [...(sideRef.current?.querySelectorAll('.pl-card[data-key]') || [])].filter((n) => n.offsetParent)
  const menuItems = () => [...(document.querySelectorAll('.pl-bar2 .pl-c2') || [])].filter((n) => n.offsetParent)
  const flyItems = () => [...(document.querySelectorAll('.pl-fly .pl-card[data-key]') || [])]
  const paint = () => {
    document.querySelectorAll('.cmd-at').forEach((n) => n.classList.remove('cmd-at'))
    const a = at.current
    const n = a.zone === 'menu' ? menuItems()[a.i] : a.zone === 'fly' ? flyItems()[a.i] : sideItems().find((x) => x.dataset.key === a.key)
    if (n) { n.classList.add('cmd-at'); n.scrollIntoView?.({ block: 'nearest' }) }
  }
  // The bar's fold as it was before command mode: leaving it (i) puts it back,
  // whatever ` did to it in between.
  const cmdRef = useRef(false)
  cmdRef.current = cmd
  const miniNow = useRef(mini)
  miniNow.current = mini
  const foldBase = useRef(null)
  // Going in leaves the bar as it is (opening it was tried 2026-12-14 and dropped): only a ` pressed
  // inside the mode is undone on the way out (the effect below).
  const openForCmd = () => { if (!cmdRef.current) foldBase.current = null }
  const byMouse = useRef(false)
  const setFold = (m) => { endPeek(); setMini(m) }
  const restoreFold = () => { const b = foldBase.current; foldBase.current = null; if (b != null && b !== miniNow.current) setFold(b) }
  const enterCmd = useCallback(() => {
    openForCmd()
    const nodes = sideItems()
    setCmdKeys(nodes.map((n) => n.dataset.key))
    // Start on the card in the panel, else the first.
    const here = nodes.find((n) => n.classList.contains('on')) || nodes[0]
    at.current = { zone: 'side', key: here?.dataset.key || '', i: 0 }
    setCmd(true)
    // Take the focus back from the service, or the next key goes to it again.
    try { window.focus(); sideRef.current?.focus({ preventScroll: true }) } catch { /* no focus */ }
  }, [])   // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (cmd) paint(); else document.querySelectorAll('.cmd-at').forEach((n) => n.classList.remove('cmd-at')) })
  // Out of command mode: the bar folds back as it was. Left by a click, only once the press is
  // over, so the card pressed is still under the pointer when the click lands.
  useEffect(() => {
    if (cmd) return
    // The press may be inside a service's frame, whose mouseup never reaches this window: a short
    // timer folds it then (whichever comes first; the second finds nothing to restore).
    if (byMouse.current) {
      byMouse.current = false
      const go = () => setTimeout(restoreFold, 0)
      window.addEventListener('mouseup', go, { once: true })
      setTimeout(() => { window.removeEventListener('mouseup', go); restoreFold() }, 600)
    }
    else restoreFold()
  }, [cmd])   // eslint-disable-line react-hooks/exhaustive-deps
  // Space / ⌘J fold the bar for the chat themselves: the fold to restore is dropped.
  const forChat = () => { foldBase.current = null; setCmd(false); endPeek(); setMini(true) }
  // Out of command mode into the service in the panel (i, or a service opened from the keys).
  const toService = () => {
    setCmd(false)
    try { frameRef.current?.focus(); frameRef.current?.contentWindow?.focus() } catch { /* none, or external */ }
  }
  // The services opened last, newest first: what 1-4 press. A recent entry is a
  // card key, or svc/proj of a service drawn as one card.
  const recentOpen = (n) => openKey((recent || [])[n])
  // Open a recent entry (a card key, or svc/proj). False when it is gone.
  const openKey = (k) => {
    if (!k) return false
    const [svc, proj = ''] = k.split('/')
    const c = (cards || []).find((x) => cardKey(x) === k) || (cards || []).find((x) => x.name === svc && x.project_card === proj)
      || (cards || []).find((x) => x.name === svc && !x.project_card)
    if (!c) return false
    if (proj && c.multi_project) pickProject(c, proj); else openService(c)
    return true
  }
  // The places Previous / Two back lead to: the recent list without the one in the panel now
  // (it is already open), so Previous goes back and, pressed again, forward to where you were.
  const backOf = (n) => {
    const here = view === 'service' && sel?.svc ? (sel.proj ? `${sel.svc}/${sel.proj}` : sel.svc) : ''
    const k = (recent || []).filter((x) => x !== here)[n] || ''
    if (!k) return { k: '' }
    const [svc, proj = ''] = k.split('/')
    const c = (cards || []).find((x) => cardKey(x) === k) || (cards || []).find((x) => x.name === svc && !x.project_card)
    return { k, name: c ? `${c.label || c.name}${proj && !c.project_card ? ` · ${proj}` : ''}` : k,
      // The card wears the shape of where it goes (its own plate and colour stay).
      icon: c && (iconFor ? iconFor(c.name, c.icon) : c.icon) }
  }
  const recentKeyOf = (n) => {
    const k = (recent || [])[n]
    if (!k) return ''
    const [svc, proj = ''] = k.split('/')
    const c = (cards || []).find((x) => cardKey(x) === k) || (cards || []).find((x) => x.name === svc && x.project_card === proj)
      || (cards || []).find((x) => x.name === svc && !x.project_card)
    return c ? cardKey(c) : ''
  }
  foldKey.current = (e) => {
    // ⌘I and ⌘J (Ctrl too), anywhere (a field, a service's frame): the chat, each on its own room, or the
    // list of rooms when it is there already (PortalChat). Before any service's own use of them (2027-01-01).
    const talk = chatKey(e)
    if (talk) {
      e.preventDefault()
      if (!e.repeat) window.dispatchEvent(new CustomEvent('lilak:chat-key', { detail: talk }))
      return
    }
    // ⌘S / Ctrl+S, anywhere, as command-mode s. A service that saves on it (nptool_runner's script)
    // takes it first and holds it back (defaultPrevented): then it is that service's, not a capture.
    if (shotKey(e)) {
      if (e.defaultPrevented) return
      e.preventDefault()                          // never the browser's "save page"
      takeShot()
      return
    }
    if (homeKey(e)) {
      if (e.ctrlKey && e.defaultPrevented) return   // note's vim: half a page up. ⌘U is Home there too
      e.preventDefault()                          // never the browser's "view source"
      if (!e.repeat && !signedOut) openSettings('home')
      return
    }
    if (prevKey(e)) {
      if (e.defaultPrevented) return              // an editor's own: a line's indent, vim's Esc
      e.preventDefault()                          // never the browser's Back
      if (!e.repeat && !signedOut) openKey(backOf(0).k)
      return
    }
    if (e.metaKey || e.ctrlKey || e.altKey) return
    const el = (e.target?.ownerDocument || document).activeElement
    const tag = (el?.tagName || '').toUpperCase()
    const typing = tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || el?.isContentEditable
    if (e.key === 'Escape') {
      // Inside the service Esc is the service's own key first; it only reaches
      // the portal when nothing there took it.
      if (e.defaultPrevented) return
      // Escape out of a field is the whole point of Escape: the field lets go,
      // and the keys mean the bar again.
      if (typing) { try { el.blur() } catch { /* gone already */ } }
      // The chat closes (its own Esc peels its layers first), an open group (#55) too, and the keys
      // go into command mode — never out of it: i or a click leaves (escPress).
      const esc = escPress({ cmd, chat: chatRef.current, fly, managing: manageRef.current })
      if (esc.closeChat) setChatOpen(false)
      if (esc.closeFly) {
        setFly(null)
        if (cmd && at.current.zone === 'fly') { at.current = { zone: 'side', key: at.current.key, i: 0 }; setTimeout(paint, 0) }
      }
      if (esc.enter) enterCmd()
      return
    }
    if (typing) return
    if (e.key === '`' || e.key === '₩') {
      if (manageRef.current) return               // managing holds the bar open
      e.preventDefault()
      // In command mode (or not): fold the bar if it is open, open it if folded.
      // The mode stays; leaving it (i) restores the fold, so in there it pins nothing.
      if (!cmd) { handFold(); return }
      if (foldBase.current == null) foldBase.current = peek.current ? true : miniNow.current
      setFold(!miniNow.current)
      setTimeout(paint, 0)
      return
    }
    // i (vi's insert): out of command mode, into the service, the bar as it was.
    if (e.key === 'i' && cmd) {
      e.preventDefault()
      toService()
      return
    }
    // Space: the chat, from command mode.
    if (e.key === ' ' && cmd) {
      e.preventDefault()
      forChat()
      setChatOpen(true)
      return
    }
    if (!cmd) return
    const a = at.current
    const list = a.zone === 'menu' ? menuItems() : a.zone === 'fly' ? flyItems() : sideItems()
    const idx = a.zone !== 'side' ? a.i : Math.max(0, list.findIndex((n) => n.dataset.key === a.key))
    const go = (i) => {
      const j = Math.max(0, Math.min(list.length - 1, i))
      if (a.zone !== 'side') at.current = { ...a, i: j }
      else at.current = { ...a, key: list[j]?.dataset.key || '' }
      paint()
    }
    const k = e.key
    if (k === 'g') { e.preventDefault(); if (Date.now() - gPending.current < 600) { gPending.current = 0; go(0) } else gPending.current = Date.now(); return }
    gPending.current = 0
    if (k === 'j' || k === 'ArrowDown') { e.preventDefault(); go(idx + 1); return }
    if (k === 'k' || k === 'ArrowUp') { e.preventDefault(); go(idx - 1); return }
    if (k === 'G') { e.preventDefault(); go(list.length - 1); return }
    // On a group's card l (or Enter) opens it beside the bar and the keys go into it; h comes back.
    if ((k === 'l' || k === 'ArrowRight' || k === 'Enter') && a.zone === 'side' && a.key.startsWith('#g:') && !manage) {
      e.preventDefault()
      if (fly !== a.key) list[idx]?.querySelector('.pl-row')?.click()
      setTimeout(() => { at.current = { zone: 'fly', key: a.key, i: 0 }; paint() }, 0)
      return
    }
    if ((k === 'h' || k === 'ArrowLeft') && a.zone === 'fly') {
      e.preventDefault()
      setFly(null)
      at.current = { zone: 'side', key: a.key, i: 0 }
      setTimeout(paint, 0); return
    }
    if ((k === 'l' || k === 'ArrowRight') && a.zone === 'side' && menuItems().length) {
      e.preventDefault()
      const m = menuItems()
      at.current = { zone: 'menu', key: '', i: Math.max(0, m.findIndex((n) => n.classList.contains('on'))) }
      paint(); return
    }
    if ((k === 'h' || k === 'ArrowLeft') && a.zone === 'menu') {
      e.preventDefault()
      at.current = { zone: 'side', key: a.key || sideItems()[0]?.dataset.key || '', i: 0 }
      paint(); return
    }
    if (k === 'Enter') {
      e.preventDefault()
      const n = list[idx]
      if (!n) return
      if (a.zone === 'menu') { n.click(); setTimeout(paint, 0); return }   // the menu stays: pick, look, pick again
      ;(n.querySelector('.pl-row') || n).click()
      // A service opened from here takes the keys (one command mode: the portal's).
      setTimeout(toService, 0)
      return
    }
    if (k === 't') {
      e.preventDefault()
      const next = neonPick === 'dark' ? 'bright' : 'dark'
      setNeonPick(next)
      launcher.put('/account/prefs', { theme: next }).catch(() => {})
      return
    }
    // s: a screen capture into this account's Screen captures (the inbox page), said in a short notice.
    if (k === 's') {
      e.preventDefault()
      // No "taking…" notice first: it would be in the picture (2026-12-14). Only the result is said.
      takeShot()
      return
    }
    if (k === 'u') { e.preventDefault(); setFly(null); setOpenSvcs(new Set()); setTimeout(paint, 0); return }
    const press = (sel2) => {
      // The whole bar, not the card list: the account card sits outside it, and
      // looking only in .pl-nav found nothing and did nothing.
      const n = sideRef.current?.querySelector(sel2)
      if (!n) return
      e.preventDefault()
      n.click()
    }
    if (k === '0') {
      // The account's menu, and the keys move on into it.
      press('.pl-user .pl-row')
      setTimeout(() => { const m = menuItems(); at.current = { zone: 'menu', key: a.key, i: Math.max(0, m.findIndex((n) => n.classList.contains('on'))) }; paint() }, 50)
      return
    }
    if (/^[1-4]$/.test(k)) {
      e.preventDefault()
      if (recentOpen(Number(k) - 1)) setTimeout(toService, 0)
    }
  }
  // ⌘R / Ctrl+R with the portal focused reloads the service in the panel,
  // not the portal. (Inside the panel the service does the same itself.)
  // ⌘F is the browser's own find everywhere: a service finds with ⌥F (2026-12-25).
  // ⇧⌘R is left to the browser.
  const frameRef = useRef(null)
  useEffect(() => {
    const on = (e) => {
      if ((e.metaKey || e.ctrlKey) && !e.shiftKey && !e.altKey && e.key.toLowerCase() === 'r' && frameRef.current) {
        e.preventDefault()
        try { frameRef.current.contentWindow.location.reload() } catch { frameRef.current.src = frameRef.current.src }
      }
      // A rack service's ⌥ keys right after opening it (the focus is still on the card pressed): handed to
      // the service. The focus follows only a key it took.
      if (!e.defaultPrevented && frameRef.current && frameAltKey(e)) {
        try {
          const f = frameRef.current, w = f.contentWindow
          const ev = new w.KeyboardEvent('keydown', { key: e.key, code: e.code, altKey: true, shiftKey: e.shiftKey, bubbles: true, cancelable: true })
          ;(w.document.activeElement || w.document.body).dispatchEvent(ev)
          if (ev.defaultPrevented) { e.preventDefault(); f.focus(); w.focus() }
        } catch { /* a frame we cannot reach */ }
      }
    }
    window.addEventListener('keydown', on)
    return () => window.removeEventListener('keydown', on)
  }, [])
  useEffect(() => {
    const on = (e) => foldKey.current(e)
    window.addEventListener('keydown', on)
    // A click is you pointing at what you want; the keys are not needed for it.
    const off = (e) => {
      if (cmdRef.current) byMouse.current = true
      setCmd(false)
      // A press outside the open group (and its card) closes it; managing keeps it, and a service's page beside its column.
      if (!manageRef.current && !besideRef.current && !e?.target?.closest?.('.pl-fly, .pl-gcard')) setFly(null)
    }
    offRef.current = off
    window.addEventListener('mousedown', off)
    return () => { window.removeEventListener('keydown', on); window.removeEventListener('mousedown', off) }
  }, [])

  /** Keys and clicks from a frame (and every same-origin frame inside it, now or
   *  later) come to the cover's handlers. A frame of another origin, or a
   *  browser PDF plugin, cannot be reached and keeps its keys. */
  const hookKeys = (frame) => {
    let doc
    try { doc = frame.contentDocument } catch { return }
    if (!doc || doc.__lilakKeys) return
    doc.__lilakKeys = true
    doc.addEventListener('keydown', (ev) => foldKey.current(ev))
    doc.addEventListener('mousedown', () => offRef.current())
    const inner = (fr) => { hookKeys(fr); fr.addEventListener('load', () => hookKeys(fr)) }
    doc.querySelectorAll('iframe').forEach(inner)
    try {
      new MutationObserver((ms) => ms.forEach((m) => m.addedNodes.forEach((n) => {
        if (n.tagName === 'IFRAME') inner(n)
        else n.querySelectorAll?.('iframe').forEach(inner)
      }))).observe(doc.documentElement, { childList: true, subtree: true })
    } catch { /* no observer */ }
  }

  const leaveSettings = useCallback(() => {
    // At phone width settings takes the screen and the bar was folded for it;
    // coming back restores what it was — but a pinned bar was not folded by a
    // decision of ours, so it comes back open.
    if (miniBefore.current !== null) {
      setMini(pinnedRef.current ? false : miniBefore.current)
      miniBefore.current = null
    }
    // Whatever was on screen before settings is no longer where we are going.
    viewBefore.current = null
  }, [])

  const openSettings = useCallback((tab) => {
    viewBefore.current = { view, sel }
    if (window.innerWidth < PHONE) {
      if (miniBefore.current === null) miniBefore.current = mini
      setMini(true)
    }
    // Settings and manage are two different jobs, and manage needs the bar wide:
    // leaving one for the other rather than stacking them keeps the bar readable.
    setManage(false)
    setSel(null)
    setView('settings')
    onSettingsTab?.(tab || 'home')
  }, [mini, view, sel, onSettingsTab])

  /** The account button opens the account menu on Home; pressed again it folds
   *  the service bar, the way pressing an open service card does. */
  // Nothing open is the account's Home: the settings bar on its first page.
  const firstHome = useRef(storeLink ? 'store'
    : (readMenu() && readMenu() !== 'live' && (isManager || !MANAGER_PAGES.has(readMenu()) || ['sets', 'invites'].includes(readMenu())) ? readMenu() : 'home'))
  useEffect(() => {
    if (signedOut || view !== 'empty') return
    setView('settings')
    onSettingsTab?.(firstHome.current)
    firstHome.current = 'home'
  }, [signedOut, view])   // eslint-disable-line react-hooks/exhaustive-deps

  const toggleSettings = useCallback(() => {
    if (view !== 'settings') { openSettings('home'); return }
    // Pressed again, it does what a service card does: the menu stays and the
    // service bar folds away (or comes back) — unless the bar is pinned.
    if (!pinnedRef.current) setMini((m) => !m)
  }, [view, openSettings])

  // An issue link in the chat (`#12`, the line a /issue leaves): the Issues page, which
  // opens that issue itself (FeedbackView.openIssue).
  useEffect(() => {
    const on = () => openSettings('feedback')
    window.addEventListener('portal:open-issue', on)
    return () => window.removeEventListener('portal:open-issue', on)
  }, [openSettings])
  // A page asks for a settings page (a share set's MCP button: the MCP page).
  useEffect(() => {
    const on = (e) => { viaButton.current = true; openSettings(e.detail) }
    window.addEventListener('portal:open-settings', on)
    return () => window.removeEventListener('portal:open-settings', on)
  }, [openSettings])

  // A framed page (the jobboard's chat button) opens the chat on a room with the
  // input filled in; `lilak:agent-run` shows one platform agent run in Agents.
  useEffect(() => {
    const on = (e) => {
      if (e.origin !== window.location.origin) return
      const m = e.data
      if (m?.type === 'lilak:chat') {
        setChatGo({ room: String(m.room || 'portal'), text: typeof m.text === 'string' ? m.text : '', n: Date.now() })
        setChatOpen(true)
      } else if (m?.type === 'lilak:agent-run' && m.id != null) {
        setAgentFocus(String(m.id))
        openSettings('agents')
      }
    }
    window.addEventListener('message', on)
    return () => window.removeEventListener('message', on)
  }, [openSettings])

  const openService = useCallback((s) => {
    if (signedOut) { setSel({ svc: cardKey(s), proj: '' }); return }
    leaveSettings()
    // A builtin is a portal tool, not a proxied URL: it opens in the panel as a
    // component. Everything else follows its manifest `open`.
    if (!s.builtin && s.open === 'window') { window.open(`/p/${s.name}/`, '_blank'); return }
    const key = cardKey(s)
    // Opening a service gives it the screen: the bar folds to the rail. Pressing
    // the one you are already on is how you get the bar back — and pressing it
    // again folds it away, so the rail is a handle for the bar as well as a
    // list of services.
    // Pressing what is already open folds the bar away — unless it is pinned,
    // which is the point of pinning.
    if (view === 'service' && sel?.svc === key) { if (!pinnedRef.current) setMini((m) => !m); return }
    setSel({ svc: key, proj: '' })
    setView('service')
    fold()
  }, [signedOut, leaveSettings, view, sel, fold])

  /** Manage mode: picking a card shows its settings in the panel, never runs it. */
  const openManage = useCallback((s) => {
    leaveSettings()
    setSel({ svc: cardKey(s), proj: '' })
    setView('manage')
    if (window.innerWidth < PHONE) fold()
  }, [fold])

  // `open` is a property of the SERVICE, so it governs its projects too: a service
  // whose chrome belongs in its own tab does not become panel-friendly just
  // because you reached it through a project.
  const pickProject = useCallback((s, proj) => {
    leaveSettings()
    if (s.open === 'window') { window.open(`/pp/${s.name}/${proj}/`, '_blank'); return }
    // Opening a project gives it the screen, exactly as opening a service does:
    // the bar folds to the rail, and pressing the project you are already in
    // brings the bar back — then folds it again.
    if (view === 'service' && sel?.svc === s.name && sel?.proj === proj) {
      if (!pinnedRef.current) setMini((m) => !m)
      return
    }
    setSel({ svc: s.name, proj })
    setView('service')
    fold()
  }, [view, sel, leaveSettings, fold])

  // Home's "recently opened": every service or project that got the panel,
  // newest first, kept on the account so another browser shows the same.
  const [recent, setRecent] = useState(() => {
    try { return JSON.parse(user?.preferences_json || '{}').recent || [] } catch { return [] }
  })
  useEffect(() => {
    if (signedOut || view !== 'service' || !sel?.svc) return
    const c = cardAt(cards, sel)
    if (!c || c.builtin || (c.multi_project && !sel.proj)) return
    const key = sel.proj ? `${sel.svc}/${sel.proj}` : sel.svc
    if (recent[0] === key) return
    const next = [key, ...recent.filter((k) => k !== key)].slice(0, 8)
    setRecent(next)
    launcher.put('/account/prefs', { recent: next }).catch(() => {})
  }, [signedOut, view, sel?.svc, sel?.proj, cards])  // eslint-disable-line react-hooks/exhaustive-deps

  const projOpen = (name) => openSvcs.has(name)
  const toggleProj = (name) => setOpenSvcs((o) => {
    const n = new Set(o); n.has(name) ? n.delete(name) : n.add(name); return n
  })
  // Picking a service shuts the open group (#55) — not a multi-project service whose
  // project list just opened inside it.
  useEffect(() => {
    if (manageRef.current || (sel?.bar && view === 'manage')) return
    if (!staysOpen(cardAt(cards, sel), sel, view)) setFly(null)
  }, [sel?.svc, sel?.proj, view])   // eslint-disable-line react-hooks/exhaustive-deps

  // Groups whose hidden cards are drawn anyway, dimmed (a group's menu → Show all cards).
  // Only looking: the hidden settings stay as they are. Kept in this browser, per account.
  const showKey = `lilak.showAll.${user?.username || user?.id || ''}`
  const [showAll, setShowAll] = useState(() => {
    try { return new Set(JSON.parse(localStorage.getItem(showKey) || '[]')) } catch { return new Set() }
  })
  const toggleShowAll = (gid) => setShowAll((s) => {
    const n = new Set(s); n.has(gid) ? n.delete(gid) : n.add(gid)
    try { localStorage.setItem(showKey, JSON.stringify([...n])) } catch { /* private mode */ }
    return n
  })

  // Cards laid out as bands: each group in its order, then whatever belongs to no
  // group. `cards` arrives in the cover's saved order and holds BUILTINS too
  // (@links, @store, …), so the two covers show the same things in the same order.
  const bands = useMemo(() => {
    const gone = hiddenWithGroup(groups)
    const list = (cards || []).filter((c) => manage || (!noProjects(c, isManager) && !gone.has(cardKey(c))))
    // A hidden card stays out unless its group was asked to show every card (showAll).
    const vis = (gid) => (c) => manage || !c.hidden || showAll.has(gid)
    // Signed out there is one kind of thing in the bar and no groups to read it
    // by, so it is a plain list whatever the reader's group-mode setting says.
    if (flat || signedOut) return [{ g: null, items: list.filter(vis(null)) }]
    const byKey = new Map(list.map((c) => [cardKey(c), c]))
    const taken = new Set()
    const out = []
    // System first, and always: the portal's own tools are not filed by hand —
    // unless an admin drags a service in, at which point the band is a stored
    // group like any other and the loop below draws it.
    const stored = (groups || []).find((g) => g.name === SYSTEM_NAME)
    if (!stored) {
      const sys = SYSTEM_KEYS.map((k) => byKey.get(k)).filter(Boolean)
      sys.forEach((c) => taken.add(cardKey(c)))
      const shown = sys.filter(vis(SYSTEM_ID))
      if (shown.length) out.push({ g: { id: SYSTEM_ID, name: tr("p_system"), fixed: true }, items: shown })
    }
    const gs = [...(groups || [])]
      .filter((g) => !g.hidden || (manage))
      .filter((g) => !g.loose || !signedOut)
      .sort((a, b) => (a.name === SYSTEM_NAME ? -1 : b.name === SYSTEM_NAME ? 1 : (a.order ?? 1000) - (b.order ?? 1000)))
    const filed = new Set(gs.flatMap((g) => g.members || []))
    let looseAt = -1
    for (const g of gs) {
      if (g.loose) { looseAt = out.length; out.push(null); continue }
      const items = (g.members || []).map((k) => byKey.get(k)).filter((c) => c && (g.share_set || !taken.has(cardKey(c))))   // a chat room stands in every linked group it is in
      // A builtin that did not exist when the System band was materialised is
      // still a system tool. Without this it lands in "No group", which no
      // admin asked for and which looks like a bug in the new tool.
      if (g.name === SYSTEM_NAME) {
        for (const k of SYSTEM_KEYS) {
          const c = !filed.has(k) && byKey.get(k)
          if (c && !taken.has(cardKey(c))) items.push(c)
        }
      }
      items.forEach((c) => { if (!g.links?.includes(cardKey(c))) taken.add(cardKey(c)) })     // hidden ones too: they stay out of No group; a shortcut takes no card from its own group
      const shown = items.filter(vis(g.id))
      // An empty group still shows in manage mode — otherwise a group you just
      // made vanishes and there is nothing to drag onto.
      if (shown.length || (manage)) out.push({ g, items: shown })
    }
    // In group mode EVERY card is in a band, so the eye reads one kind of thing
    // down the bar instead of bands and then loose cards.
    // Placed by its own stored order, like a group (or last, before it had one).
    const away = new Set((groups || []).filter((g) => g.hidden && !manage).flatMap(ownMembers))      // in a hidden group, seen by a shortcut only
    const left = list.filter((c) => !taken.has(cardKey(c)) && !away.has(cardKey(c))).filter(vis(NOGROUP_ID))
    // A special card (live mode, previous, inbox …) filed in no group stands alone between the
    // bands, where the order puts it, rather than inside No group.
    const solo = left.filter((c) => SPECIAL.has(c.builtin))
    const rest = left.filter((c) => !SPECIAL.has(c.builtin))
    const lg = (groups || []).find((g) => g.loose)
    const band = { g: { id: NOGROUP_ID, name: tr("p_no_group"), loose: true, hidden: !!lg?.hidden }, items: rest }
    if (looseAt >= 0) out[looseAt] = band
    else if (!lg && !(cardsLoading && !rest.length)) out.push(band)   // not an empty band while the cards load
    const pos = (k) => { const i = (fullOrder || []).indexOf(k); return i < 0 ? 1e9 : i }
    for (const c of solo.sort((a, b) => pos(cardKey(a)) - pos(cardKey(b)))) {
      const p = pos(cardKey(c))
      const at = out.findIndex((b) => b?.g && !b.g.fixed && pos(`#g:${b.g.loose ? 'none' : b.g.id}`) > p)
      out.splice(at < 0 ? out.length : at, 0, { g: null, solo: true, items: [c] })
    }
    return out.filter(Boolean)
  }, [cards, groups, flat, manage, isManager, signedOut, lang, showAll, fullOrder, cardsLoading])

  // Service mode. Managing arranges groups, so there the bar is in groups. A hidden card stays out here too; a
  // hidden group does not take its cards along (the group is not asked about).
  const bySvc = barView === 'service' && !manage && !signedOut
  const barBands = useMemo(() => (bySvc ? serviceBands((cards || []).filter((c) => !c.hidden && !noProjects(c, isManager)), lookOf) : bands),
    [bySvc, bands, cards, isManager])
  // A service's card was pressed there: its settings in the panel, its column beside them and not over them.
  const svcPage = bySvc && view === 'manage' && !!sel?.bar
  besideRef.current = svcPage
  const [svcRows, setSvcRows] = useState({})    // service → its projects as read, for one drawn as one card
  const flySvc = bySvc ? barBands.find((b) => b.g?.svc && `#g:${b.g.id}` === fly && !b.card.project_card)?.g.svc : ''
  useEffect(() => {
    if (!flySvc) return
    // Read at every opening; the last rows stay up meanwhile.
    launcher.get(`/services/${flySvc}/projects`).then((r) => setSvcRows((o) => ({ ...o, [flySvc]: r.data }))).catch(() => setSvcRows((o) => ({ ...o, [flySvc]: o[flySvc] || [] })))
  }, [flySvc])

  // ── manage mode: drag to arrange ────────────────────────────────────────
  // A chat room is in several: the open group's is the one meant.
  const gidOf = (key) => {
    const has = (groups || []).filter((g) => (g.members || []).includes(key))
    return (has.find((g) => gkey(g) === fly) || homeGroup(has, key) || has[0])?.id ?? null
  }
  // A shortcut in hand (its group's id): it moves within that group only. The card itself is its own group's.
  const shortDrag = useRef('')
  // A share set's group follows its set: nothing goes in or out by dragging. Said
  // while dragging (an X on the band, a no-drop cursor), not after the drop.
  const setLocked = (gid) => !!(gid && (groups || []).find((g) => g.id === gid)?.share_set)
  // Moving a card within its own set's group only reorders it, which is allowed.
  // A manager moves cards into and out of a linked group (its set changes, ProjectsPage.setRegroup);
  // a portal tool or a service with no main project cannot join one. Anyone else: linked groups are fixed.
  const canJoin = (key) => !!setMember((cards || []).find((c) => cardKey(c) === key))
  const refused = (gid) => shortDrag.current ? gid !== shortDrag.current : gid !== gidOf(drag) && (setLocked(gid) || setLocked(gidOf(drag)))
    && (!isManager || (setLocked(gid) && !canJoin(drag)))
  // Into a linked group that holds another project of the card's service: that one goes, said before the drop.
  const warned = useRef('')
  const warnPush = (gid) => {
    if (!isManager || !setLocked(gid) || gid === gidOf(drag) || warned.current === `${drag}>${gid}`) return
    const svc = drag.split('/')[0]
    const other = ((groups || []).find((x) => x.id === gid)?.members || []).find((k) => k !== drag && !(groups.find((x) => x.id === gid).links || []).includes(k) && k.split('/')[0] === svc)
    if (!other) return
    warned.current = `${drag}>${gid}`
    const c = (cards || []).find((x) => cardKey(x) === other)
    notify(tr('p_sg_push_out', c?.label || other), 'warn')
  }
  const noDrop = (e, gid) => { e.preventDefault(); e.stopPropagation(); e.dataTransfer.dropEffect = 'none'; moveDrop({ no: gid ?? NOGROUP_ID }) }
  const onDrop = async () => {
    const key = drag
    const at = dropRef.current
    setDrag(null); setDropAt(null)
    if (!key || !at || at.no) return
    if (shortDrag.current && shortDrag.current !== (at.key ? gidOf(at.key) : at.gid)) { notify(tr('p_shortcut_fixed'), 'bad'); return }
    setParked((p) => p.filter((k) => k !== key))
    if (at.gid === SYSTEM_ID) {
      const present = SYSTEM_KEYS.filter((k) => (cards || []).some((c) => cardKey(c) === k))
      try { await onCreateGroup?.(SYSTEM_NAME, [...present, key]) } catch { await onRefresh?.() }
      return
    }
    let gid = null
    let keys = null
    if (at.gid !== undefined) {
      gid = at.gid
      // Dropped on a band rather than on one of its cards: go to its end.
      const g = (groups || []).find((x) => x.id === at.gid)
      const members = (fullOrder || []).filter((k) => (g?.members || []).includes(k) && k !== key)
      keys = members.length ? movedOrder(fullOrder, key, members[members.length - 1], true) : null
    } else if (at.key) {
      if (at.key === key) return
      gid = gidOf(at.key)
      // Within one stored group the band shows its members in their stored
      // order, so the move is made on THAT list — as seen — not on the
      // cover's overall order, which the band does not follow.
      if (gid && gidOf(key) === gid) {
        const shown = (bands.find((b) => b.g?.id === gid)?.items || []).map(cardKey).filter((k) => k !== key)
        const i = shown.indexOf(at.key)
        if (i >= 0) {
          shown.splice(at.after ? i + 1 : i, 0, key)
          try { await onSetMembers?.(gid, shown) } catch { await onRefresh?.() }
          return
        }
      }
      keys = movedOrder(fullOrder, key, at.key, at.after)
    }
    try {
      if (gidOf(key) !== gid) await onRegroup?.(key, gid)
      if (keys) await onSaveOrder?.(keys)
      else await onRefresh?.()
    } catch { await onRefresh?.() }
  }
  // A card in hand is only a card: a group drag left over must not turn its drop into a reorder.
  const cardDragStart = (e, key) => { e.stopPropagation(); setDragG(null); setDrag(key)
    const g = (groups || []).find((x) => x.id === gidOf(key)); shortDrag.current = g?.links?.includes(key) ? g.id : ''
    e.dataTransfer.effectAllowed = 'move' }
  // A refused drop fires no drop event; if the last thing shown was "no", say why.
  const cardDragEnd = () => {
    if (dropRef.current?.no) notify(tr(shortDrag.current ? 'p_shortcut_fixed' : isManager ? 'p_sg_cannot_join' : 'p_group_fixed'), 'bad')
    warned.current = ''; setDrag(null); setDropAt(null)
  }
  const dragProps = (key) => (!manage ? {} : {
    draggable: true,
    onDragStart: (e) => cardDragStart(e, key),
    onDragEnd: cardDragEnd,
    onDragOver: (e) => {
      if (!drag || drag === key) return
      if (refused(gidOf(key))) return noDrop(e, gidOf(key))
      warnPush(gidOf(key))
      e.preventDefault(); e.stopPropagation()
      const r = e.currentTarget.getBoundingClientRect()
      moveDrop({ key, after: e.clientY > r.top + r.height / 2 })
    },
    onDrop: (e) => { if (!drag) return; e.preventDefault(); e.stopPropagation(); onDrop() },
  })
  const bandProps = (gid) => (!manage ? {} : {
    onDragOver: (e) => {
      if (!drag) return
      if (refused(gid)) return noDrop(e, gid)
      warnPush(gid)
      e.preventDefault()
      // In the gap between a band's cards the line goes to the nearest gap, not the
      // whole band: only the band's title (or an empty band) means "to its end".
      const cs = e.target.closest?.('.pl-gitems') && [...e.currentTarget.querySelectorAll('.pl-card[data-key]')]
        .filter((n) => n.closest('.pl-b2grp') === e.currentTarget && !n.parentElement.closest('.pl-card[data-key]'))
      if (cs?.length) {
        const c = cs.find((n) => { const r = n.getBoundingClientRect(); return e.clientY < r.top + r.height / 2 })
        return moveDrop(c ? { key: c.dataset.key, after: false } : { key: cs[cs.length - 1].dataset.key, after: true })
      }
      moveDrop({ gid })
    },
    onDrop: (e) => { e.preventDefault(); onDrop() },
  })
  // Reordering moves the OTHER cards, and a card that teleports to its new row
  // is a card you have to find again. FLIP: remember where each one was, and
  // when the order changes put it back there for a frame and let it travel.
  // Only when the ORDER changed — a band opening or the grips appearing move
  // cards too, and those have animations of their own.
  const navRef = useRef(null)
  const navThumb = useRef(null)
  const posRef = useRef(new Map())
  const seqRef = useRef('')
  useLayoutEffect(() => {
    const nodes = [...(navRef.current?.querySelectorAll('.pl-card[data-key]') || [])]
    const next = new Map(nodes.map((n) => [n.dataset.key, n.getBoundingClientRect().top]))
    const seq = nodes.map((n) => n.dataset.key).join('|')
    const reordered = seq !== seqRef.current && seqRef.current !== ''
    seqRef.current = seq
    if (reordered && manage) {
      for (const n of nodes) {
        const was = posRef.current.get(n.dataset.key)
        const now = next.get(n.dataset.key)
        // The one under the cursor is already where the hand put it.
        if (was == null || was === now || n.dataset.key === drag) continue
        n.style.transition = 'none'
        n.style.transform = `translateY(${was - now}px)`
        requestAnimationFrame(() => {
          n.style.transition = 'transform .18s ease'
          n.style.transform = ''
        })
      }
    }
    posRef.current = next
  })

  /** Dropped on the manage bar's target: the card leaves the cover. Same call
   *  the Hide button makes, so a card hidden by dragging is hidden the same way
   *  and comes back the same way. */
  const hideDropped = async () => {
    const card = (cards || []).find((c) => cardKey(c) === drag)
    setDrag(null); setDropAt(null)
    if (!card) return
    if (shortDrag.current) { notify(tr('p_shortcut_fixed'), 'bad'); return }      // it would hide the card itself
    setParked((p) => p.filter((k) => k !== cardKey(card)))
    // A hidden card dropped here comes back: the target is the switch, both ways.
    const hidden = !card.hidden
    if (mineOn) { await personal.hideCard(cardKey(card), hidden); return }
    try {
      if (card.builtin) await launcher.put('/admin/home-builtin', { key: card.builtin, hidden })
      else await launcher.put('/admin/home-service', { name: card.name, hidden })
    } catch (e) { notify(errText(e, tr('p_failed')), 'bad') }
    finally { await onRefresh?.() }
  }

  /** Dropped on the tray: set down there while the bar scrolls to where it goes. */
  const parkDropped = () => {
    const key = drag
    setDrag(null); setDropAt(null)
    if (shortDrag.current) { notify(tr('p_shortcut_fixed'), 'bad'); return }
    if (key) setParked((p) => (p.includes(key) ? p : [...p, key]))
  }

  // Holding a card near the bar's top or bottom edge scrolls it — slowly at
  // the rim of the zone, faster toward the edge. The bar is taller than the window.
  const dragging = drag || dragG
  // The manage bar's group list (#55) scrolls the same way while a card is held over it.
  const mgListRef = useRef(null)
  useEffect(() => {
    if (!dragging) return
    const E = 56
    let v = 0, el = null
    const over = (e) => {
      v = 0; el = null
      for (const n of [navRef.current, mgListRef.current]) {
        if (!n) continue
        const r = n.getBoundingClientRect()
        if (e.clientX < r.left || e.clientX > r.right) continue
        const top = e.clientY - r.top, bot = r.bottom - e.clientY
        // The bar also scrolls from just past its edge; the list only from inside it (the tray sits just above).
        const out = n === navRef.current ? -E : 0
        const s = top > out && top < E ? -(E - Math.max(top, 0)) / E : bot > out && bot < E ? (E - Math.max(bot, 0)) / E : 0
        if (s) { v = s; el = n; break }
      }
    }
    const t = setInterval(() => { if (v && el) el.scrollTop += v * 7 }, 16)
    window.addEventListener('dragover', over)
    return () => { window.removeEventListener('dragover', over); clearInterval(t) }
  }, [dragging])

  /** Where a band's drop puts a card: a real group, or out of every group.
   *  The synthetic System band takes drops too — the first one turns it into a
   *  stored group holding the builtins plus what you dropped. */
  const bandDrop0 = (g) => bandProps(g.fixed ? SYSTEM_ID : g.loose ? null : g.id)
  // Bands move like cards: by their header, onto another band's upper or lower half.
  // System stays first, so it neither moves nor takes a band above it.
  const gkey = (g) => `#g:${g.loose ? 'none' : g.id}`
  const movable = (g) => !g.fixed && g.name !== SYSTEM_NAME
  const bandDrop = (g) => {
    const p = bandDrop0(g)
    if (!manage) return p
    return {
      onDragOver: (e) => {
        if (!dragG) {
          // A special card held over a group's top or bottom edge stands alone above or below it.
          const r = e.currentTarget.getBoundingClientRect(), edge = r.height * 0.3
          if (soloCard(drag) && !g.fixed && (e.clientY < r.top + edge || e.clientY > r.bottom - edge)) {
            e.preventDefault(); e.stopPropagation()
            moveDrop({ band: gkey(g), after: e.clientY > r.bottom - edge, solo: true }); return
          }
          p.onDragOver?.(e); return
        }
        if (!movable(g) || gkey(g) === dragG) return
        e.preventDefault(); e.stopPropagation()
        const r = e.currentTarget.getBoundingClientRect()
        // One gap, one line: "below this band" is said as "above the next one",
        // and a gap next to the dragged band itself is no move, so no line.
        const order = bands.filter((b) => b.g && movable(b.g)).map((b) => gkey(b.g))
        let i = order.indexOf(gkey(g)) + (e.clientY > r.top + r.height / 2 ? 1 : 0)
        const at = i < order.length ? { band: order[i], after: false } : { band: order[order.length - 1], after: true }
        const from = order.indexOf(dragG)
        moveDrop(i === from || i === from + 1 ? null : at)
      },
      onDrop: (e) => {
        if (!dragG && dropRef.current?.solo) { e.preventDefault(); e.stopPropagation(); onDropSolo(); return }
        if (!dragG) { p.onDrop?.(e); return }
        e.preventDefault(); e.stopPropagation(); onDropG()
      },
    }
  }
  const bandGrip = (g) => (!manage || !movable(g) ? {} : {
    draggable: true,
    onDragStart: (e) => {
      e.stopPropagation()
      if (e.target !== e.currentTarget) return
      setDrag(null); setDragG(gkey(g)); e.dataTransfer.effectAllowed = 'move'
    },
    onDragEnd: () => { setDragG(null); setDropAt(null) },
  })
  const soloCard = (key) => SPECIAL.has((cards || []).find((c) => cardKey(c) === key)?.builtin)
  const onDropSolo = async () => {
    const key = drag, at = dropRef.current
    setDrag(null); setDropAt(null)
    if (!key || !at?.band) return
    try {
      if (gidOf(key)) await onRegroup?.(key, null)
      await onSaveOrder?.(movedOrder(fullOrder, key, at.band, at.after))
    } catch { await onRefresh?.() }
  }
  // A group let go off any band (a gap, System, the room under the list) still goes
  // to the last line shown; under the last group means the very end.
  const navDrop = !manage ? {} : {
    onDragOver: (e) => {
      if (!dragG) return
      e.preventDefault()
      const order = bands.filter((b) => b.g && movable(b.g)).map((b) => gkey(b.g))
      const last = order[order.length - 1]
      const el = last && navRef.current?.querySelector(`[data-key="${CSS.escape(last)}"]`)
      if (el && e.clientY > el.getBoundingClientRect().bottom) moveDrop(last === dragG ? null : { band: last, after: true })
    },
    onDrop: (e) => { if (!dragG) return; e.preventDefault(); onDropG() },
  }
  const onDropG = async () => {
    const key = dragG, at = dropRef.current
    setDragG(null); setDropAt(null)
    if (drag || !key || !at?.band || at.band === key) return
    try { await onSaveOrder?.(movedOrder(fullOrder, key, at.band, at.after)) } catch { await onRefresh?.() }
  }
  const draggedGroup = dragG && (groups || []).find((x) => `#g:${x.id}` === dragG)
  const dragHidden = !!(cards || []).find((c) => cardKey(c) === drag)?.hidden || !!draggedGroup?.hidden
  /** A band dropped on the hide target: hidden, or shown again if it was. */
  const hideDroppedG = async () => {
    const g = draggedGroup
    setDragG(null); setDropAt(null)
    if (!g) return
    if (mineOn) { await personal.hideGroup(g.id, !g.hidden); return }
    try { await launcher.put(`/admin/service-groups/${g.id}`, { hidden: !g.hidden }) }
    catch (e) { notify(errText(e, tr('p_failed')), 'bad') }
    finally { await onRefresh?.() }
  }
  /** The line drawn in the gap where a dragged card would land. */
  const dropLine = (key, after) =>
    (dropAt?.key === key && !!dropAt.after === after ? <div className="pl-dropline" /> : null)

  /** Manage on/off. Leaving it drops back to the empty panel rather than framing
   *  whatever card you happened to be editing.
   *  Manage always runs in GROUP mode: a flat list has no bands, so there is
   *  nothing to drop a card into and nowhere for a new group to appear. The
   *  reader's own setting is put back on the way out. */
  const toggleManage = () => {
    leaveSettings()
    setParked([])
    setFly(null)
    setManage((m) => {
      const next = !m
      setSel(null)
      setView(next ? 'manage' : 'empty')
      // Group mode is the reader's choice, not a condition of managing: it is
      // offered on the plinth below, the way the settings menu offers it.
      if (next) { setMini(false); setOpenSvcs(new Set()) }
      else personal?.setTarget('mine')     // a manager back from the default sees their own bar again
      return next
    })
  }
  const manageService = (name) => {
    const c = (cards || []).find((x) => x.name === name && !x.project_card) || (cards || []).find((x) => x.name === name)
    if (!c) return
    viaButton.current = true
    // `whole`: opened as the service (from rack/dock/neon services), not as one of its cards.
    // A service drawn as project cards has none of its own: named by itself (cardAt), not by its first card —
    // that showed the one project only (2026-12-24).
    setSel({ svc: c.project_card ? c.name : cardKey(c), proj: '', whole: true })
    setView('manage')
  }
  // Back through the pages walked inside the menu (settings pages and the manage
  // page a service row opened). Leaving the menu for a service empties it.
  const trail = useRef([])
  const [trailN, setTrailN] = useState(0)
  const prevLoc = useRef(null)
  const goingBack = useRef(false)
  const viaButton = useRef(false)                 // set by a button on a page that leads to another page
  useEffect(() => {
    const loc = { view, settingsTab, sel, manage }
    const inMenu = (l) => l && (l.view === 'settings' || l.view === 'manage')
    const id = (l) => `${l.view}|${l.view === 'settings' ? l.settingsTab : ''}|${l.sel?.svc || ''}|${l.manage}`
    const moved = !prevLoc.current || id(prevLoc.current) !== id(loc)
    if (goingBack.current) goingBack.current = false
    else if (moved && viaButton.current && inMenu(prevLoc.current) && inMenu(loc)) trail.current = [...trail.current, prevLoc.current].slice(-30)
    else if (moved) trail.current = []            // a menu click (or leaving the menu) starts afresh: no Back
    if (moved) viaButton.current = false
    prevLoc.current = loc
    setTrailN(trail.current.length)
  }, [view, settingsTab, sel, manage])
  const goBack = () => {
    const p = trail.current.pop()
    if (!p) return
    goingBack.current = true
    setManage(p.manage); setSel(p.sel); setView(p.view)
    if (p.view === 'settings') onSettingsTab?.(p.settingsTab)
  }
  // …and the manage bar lists its cards (#55).
  const openManageGroup = (g) => { setSel({ svc: `#g:${g.id}`, proj: '' }); setView('manage'); setFly(gkey(g)) }
  // A group card's right-click: into Manage sidebar with the group picked, as a service card's does.
  const arrangeGroup = (g) => {
    if (!manage) { leaveSettings(); setParked([]); setManage(true); setMini(false); setOpenSvcs(new Set()) }
    openManageGroup(g)
  }

  const enterLive = () => {
    leaveSettings()
    setView('live')
    fold()                                       // a wall wants the width
  }

  // The chat's /capture /live /prev /home. '' done, else the dictionary key of why not.
  const chatGoTo = (c) => {
    if (c === 'capture') {
      // The chat closes first, so the picture is of the page, not of the chat over it.
      setChatOpen(false)
      setTimeout(takeShot, 300)
      return ''
    }
    if (c === 'live') { enterLive(); return '' }
    if (c === 'home') { openSettings('home'); return '' }
    const b = backOf(0)
    return b.k && openKey(b.k) ? '' : 'pc_cmd_noprev'
  }

  const selSvc = cardAt(cards, sel)
  // Command-mode s (captureShot): the notice it leaves, gone by itself after a while.
  const [shot, setShot] = useState(null)
  // Taken: the screen blinks once, faintly, as a camera would (2026-12-14); a new key replays it.
  const [flash, setFlash] = useState(0)
  // While a capture is being made the logo is a moving camera (left out of a drawn picture).
  const [shooting, setShooting] = useState(false)
  const shootRef = useRef(false)
  // Done while the camera is mid-round: it finishes that round, then goes (before the next one starts).
  const shotOver = useRef(false)
  const startCamera = () => { shotOver.current = false; setShooting(true) }
  const endCamera = () => {
    if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) { setShooting(false); return }
    shotOver.current = true
    setTimeout(() => { if (shotOver.current) setShooting(false) }, 2000)   // a round (1.6 s) not seen to end: a hidden tab
  }
  // forChat: the chat's + menu takes it for a message — no notice (the chat attaches it or says why
  // not) and no System line. Resolves to captureShot's answer (null while another is being taken).
  function takeShot(forChat) {
    if (shootRef.current) return Promise.resolve(null)   // one at a time: a second press while busy does nothing
    shootRef.current = true
    return captureShot(startCamera, forChat !== true).then((r) => { shotDone(r, forChat === true); return r })
  }
  function shotDone(r, quiet) {
    shootRef.current = false
    endCamera()
    // Gone by a timer, not animationend: a hidden tab pauses the animation and would keep the white layer.
    if (r.ok) { setFlash((n) => n + 1); setTimeout(() => setFlash(0), 400) }
    // However it was taken (button, ⌘S, s, /capture): a bubble up top, pointing at whatever bar is out
    // now (the panel's left edge, measured then). The bottom corner was missed (2026-12-16).
    const left = Math.round(mainRef.current?.getBoundingClientRect().left || 72) + 14
    if (!quiet) setShot({ ...(r.ok ? { tone: 'ok', name: r.name } : { tone: 'bad', key: r.key }), left })
  }
  useEffect(() => {
    // Done: gone after 2 s, counted again from when the pointer leaves it. A failure stays until its ×
    // (it says what to fix, so give time to read it).
    if (!shot || shot.tone !== 'ok' || shot.view || shot.hover) return undefined   // shown large: stays until that closes
    const t = setTimeout(() => setShot(null), 2000)
    return () => clearTimeout(t)
  }, [shot])
  useEffect(() => {
    // The capture this notice names deleted (from its view, or the Inbox): the notice goes too.
    const gone = (e) => setShot((v) => (v && v.name === e.detail ? null : v))
    window.addEventListener(CAPTURES_CHANGED, gone)
    return () => window.removeEventListener(CAPTURES_CHANGED, gone)
  }, [])
  // The tab: "<host>", and " · <service>" while one is open (the page's own heading's name).
  const tabName = view === 'service' && selSvc ? (selSvc.label || selSvc.name) : ''
  useEffect(() => {
    if (info?.host) document.title = `${info.host}${tabName ? ` · ${tabName}` : ''}`
  }, [info?.host, tabName])
  // A multi-project service has nothing to show on its own — the panel asks for a
  // project instead of framing the service root.
  // A project card (key `svc/proj`) names its project itself: the frame is that project's, never `/p/svc/proj/`.
  const selProj = sel?.proj || selSvc?.project_card || ''
  const needProject = !!selSvc?.multi_project && !selProj
  // A single service this user may see but not enter — no grant yet, or an
  // email verification that has lapsed. Framing it would only show the proxy's
  // refusal; the panel instead says which of the two it is and, when it can,
  // offers to ask for access. (A multi-project service does this per project,
  // in its own project panel.)
  const locked = !!selSvc && !signedOut && !selSvc.builtin && !selSvc.multi_project
    && (selSvc.can_enter === false || !!selSvc.view_only)
  // Nothing is framed until the card is known (a reload starts before the cards arrive): a guess from the
  // key alone framed `/p/lilak_flow/flows/`, which started lilak_flow with no project (2026-12-09).
  const base = sel?.svc && selSvc && !needProject && !locked && !selSvc.builtin && !manage
    ? (selProj ? `/pp/${selSvc.name}/${selProj}/` : `/p/${selSvc.name}/`)
    : null
  // The record asked for rides along as #open=…, which the service reads.
  const src = base && deep?.id && deep.svc === sel.svc && deep.proj === (sel.proj || '')
    ? `${base}#open=${encodeURIComponent(deep.id)}` : base

  // The address named a service the cards (now in) do not have: Home, as with nothing open.
  useEffect(() => {
    if (!signedOut && !cardsLoading && view === 'service' && sel?.svc && !selSvc) { setSel(null); setView('empty') }
  }, [signedOut, cardsLoading, view, sel?.svc, selSvc])  // eslint-disable-line react-hooks/exhaustive-deps
  // A service gone from the cards (removed, no longer allowed) is not kept.
  const alive = signedOut ? [] : [...Object.keys(kept), ...seen.filter((f) => keep[f]
    && (!cards?.length || cards.some((c) => c.name === f.split('/')[2])))]
  const shownFrame = !(signedOut && view !== 'live') && view === 'service' && src ? frameFor(src, alive) : null
  const chatPage = shownFrame ? chatPages[shownFrame] : null
  useEffect(() => { setVimOn(false) }, [shownFrame])
  // Sorted: a frame that changes its place among the others is loaded again by the browser.
  const frames = [...new Set([...alive, ...(shownFrame ? [shownFrame] : [])])].sort()
  const frozen = useRef({})
  frozen.current = frozenSizes(frozen.current, frames, shownFrame, panelSize.current)
  useEffect(() => { if (shownFrame) setSeen((s) => framesSeen(s, shownFrame, keep)) }, [shownFrame])  // eslint-disable-line react-hooks/exhaustive-deps
  // Another account, or none: nothing of the last one's stays, a busy page included.
  const whose = useRef(null)
  useEffect(() => {
    const now = signedOut ? null : user?.id ?? null
    if (whose.current !== null && whose.current !== now) { setSeen([]); setKept({}); setKeep({}) }
    whose.current = now
  }, [signedOut, user?.id])
  // Signed out, or in as another, in another tab: this one starts over (its pages would go on writing
  // with the new account's token). The same account's renewed token is nothing.
  useEffect(() => {
    const on = (e) => {
      if (whose.current === null || (e.key !== null && e.key !== 'lilak_portal_token')) return
      if (accountOf(localStorage.getItem('lilak_portal_token')) !== String(whose.current)) window.location.reload()
    }
    window.addEventListener('storage', on)
    return () => window.removeEventListener('storage', on)
  }, [])
  // The keyboard does not stay in a page that went out of sight (a link in A opened B): typing would go
  // on in A, unseen. It goes to the one in sight, now or as that loads (onLoad: nothing else focused).
  useEffect(() => {
    const a = document.activeElement
    if (!a?.matches?.('iframe.pl-frame') || a.getAttribute('src') === shownFrame) return
    a.blur()
    if (shownFrame && loaded[shownFrame]) toService()
  }, [shownFrame])  // eslint-disable-line react-hooks/exhaustive-deps
  // A kept page is told when it is out of sight: it may stop what it is doing
  // after long enough unseen (note's recorder, after an hour).
  useEffect(() => {
    for (const f of document.querySelectorAll('iframe.pl-frame')) tellShown(f, f.getAttribute('src') === shownFrame)
  }, [shownFrame, frames.length])
  // A frame is shown once its page has loaded, the dark panel behind until then:
  // a browser that draws a page before its stylesheet (Safari) flashed it white.
  // Forgotten when the frame goes, so a page opened again waits again.
  const [loaded, setLoaded] = useState({})
  useEffect(() => {
    setLoaded((l) => (Object.keys(l).every((k) => frames.includes(k)) ? l
      : Object.fromEntries(Object.entries(l).filter(([k]) => frames.includes(k)))))
  }, [frames.join('\n')])  // eslint-disable-line react-hooks/exhaustive-deps

  // Bright or dark for NEON's DAQ screens and the rack services, the sidebar
  // with them; every other page has only its own.
  // The choice is the account's (prefs.theme), kept where those pages read it
  // (localStorage `lilak.theme`, this origin), so every open one follows the
  // storage event.
  const [neonPick, setNeonPick] = useState(() => {
    try {
      const mine = JSON.parse(user?.preferences_json || '{}').theme
      return mine === 'dark' || (!mine && localStorage.getItem('lilak.theme') === 'dark') ? 'dark' : 'bright'
    } catch { return 'bright' }
  })
  useEffect(() => {
    try { if (localStorage.getItem('lilak.theme') !== neonPick) localStorage.setItem('lilak.theme', neonPick) } catch { /* private window */ }
    // Safari's bar takes its colour from the page: older Safari from theme-color,
    // Safari 26 from a fixed element at the top (the cover's root, read only as
    // the page loads) or else from <body> (which it watches). So the root's
    // colour moves to <body> and the root goes clear: the bar then follows the
    // switch without a reload.
    const root = document.querySelector('.pl-root')
    if (root) {
      root.style.background = ''
      const bg = getComputedStyle(root).backgroundColor
      root.style.background = 'transparent'
      for (const el of [document.documentElement, document.body]) el.style.setProperty('background-color', bg, 'important')
      let meta = document.querySelector('meta[name="theme-color"]')
      if (!meta) { meta = document.createElement('meta'); meta.name = 'theme-color'; document.head.appendChild(meta) }
      meta.content = bg
    }
  }, [neonPick])
  // A page's own switch (NEON's) writes the same key: the account takes it too.
  useEffect(() => {
    const on = (e) => {
      if (e.key !== 'lilak.theme') return
      const next = e.newValue === 'dark' ? 'dark' : 'bright'
      setNeonPick(next)
      launcher.put('/account/prefs', { theme: next }).catch(() => {})
    }
    window.addEventListener('storage', on)
    return () => window.removeEventListener('storage', on)
  }, [])
  // The bar follows the choice itself, beside any page: waiting for the page to
  // say so left it bright while a page it had not seen yet was loading.
  const neonDark = neonPick === 'dark'

  // The NEON pages' skin (neon_ui/theme.ts): 'auto' = each service its own default
  // (watched screens NEON, operated ones TONG), or 'neon' / 'tong' for every one of them.
  // The account's (prefs.neonSkin, absent = auto), written where those pages read it
  // (localStorage `lilak.neon-skin`, removed for auto); each open page follows at once.
  const [neonSkin, setNeonSkin] = useState(() => {
    try {
      const prefs = JSON.parse(user?.preferences_json || '{}')
      const mine = 'neonSkin' in prefs ? prefs.neonSkin : localStorage.getItem('lilak.neon-skin')
      return mine === 'tong' || mine === 'neon' ? mine : 'auto'
    } catch { return 'auto' }
  })
  useEffect(() => {
    try {
      const now = localStorage.getItem('lilak.neon-skin')
      if (neonSkin === 'auto') { if (now !== null) localStorage.removeItem('lilak.neon-skin') }
      else if (now !== neonSkin) localStorage.setItem('lilak.neon-skin', neonSkin)
    } catch { /* private window */ }
  }, [neonSkin])
  // Chosen on My account (AccountView), which says so here.
  useEffect(() => {
    const on = (e) => setNeonSkin(e.detail === 'tong' || e.detail === 'neon' ? e.detail : 'auto')
    window.addEventListener('portal:neon-skin', on)
    return () => window.removeEventListener('portal:neon-skin', on)
  }, [])

  // Right click on a card: the things you do to a service besides opening it.
  const [ctx, setCtx] = useState(null)           // { s, x, y } a card's, { g, x, y } a group's
  // A touch held still on a group card opens its menu, as a right click does (iOS has no contextmenu).
  // Fired, the touch's own end is cancelled, so no click follows to open or shut the group.
  const longPress = (fire) => {
    let t = null, fired = false
    const clear = () => { clearTimeout(t); t = null }
    return {
      onTouchStart: (e) => { const p = e.touches[0]; fired = false; clear(); t = setTimeout(() => { fired = true; fire(p.clientX, p.clientY) }, 550) },
      onTouchMove: clear, onTouchCancel: clear,
      onTouchEnd: (e) => { clear(); if (fired) e.preventDefault() },
    }
  }
  useEffect(() => {
    if (!ctx) return
    const off = () => setCtx(null)
    const esc = (e) => { if (e.key === 'Escape') off() }
    window.addEventListener('mousedown', off); window.addEventListener('keydown', esc)
    window.addEventListener('blur', off); window.addEventListener('resize', off)
    return () => {
      window.removeEventListener('mousedown', off); window.removeEventListener('keydown', esc)
      window.removeEventListener('blur', off); window.removeEventListener('resize', off)
    }
  }, [ctx])
  const power = (s, act) => launcher.post(s.multi_project
      ? `/services/${s.name}/projects/${s.entry_project}/${act}` : `/projects/${s.name}/${act}`)
    .then(() => { notify(tr(act === 'start' ? 'p_ctx_started' : 'p_ctx_stopped'), 'ok'); onRefresh?.() })
    .catch((e) => notify(errText(e, tr('p_failed')), 'bad'))
  // A service's settings in Manage sidebar (its card menu, its projects' Settings button):
  // manage mode on if it was off, the service picked, and its settings panel brought into view.
  const goManage = (s) => {
    if (!manage) { leaveSettings(); setParked([]); setManage(true); setMini(false); setOpenSvcs(new Set()) }
    openManage(s)
    setTimeout(() => document.querySelector(`[data-svc-manage="${CSS.escape(s.name)}"]`)?.scrollIntoView({ block: 'start', behavior: 'smooth' }), 120)
  }
  const ctxMenu = () => {
    if (!ctx) return null
    // A group's menu, as a card's: its settings where a card's open (No group: its cards' show / hide).
    if (ctx.g) return ctxList([
      { k: 'all', icon: showAll.has(ctx.g.id) ? 'check' : 'eye', checked: showAll.has(ctx.g.id),
        text: tr('p_ctx_show_all'), run: () => toggleShowAll(ctx.g.id) },
      { k: 'mg', icon: 'gear', text: tr('p_ctx_manage'), run: () => arrangeGroup(ctx.g) },
    ])
    const s = ctx.s, isSplit = !s.of && (!!s.project_card || !!s.split)      // `of`: a project of a service drawn as one card (service mode)
    // A multi-project service with no main project has no page of its own.
    const path = s.builtin ? null : s.multi_project ? (s.entry_project ? `/pp/${s.name}/${s.entry_project}/` : null) : `/p/${s.name}/`
    const items = [
      path && { k: 'win', icon: 'link', text: tr('p_ctx_new_window'), run: () => window.open(path, '_blank') },
      // A service whose card goes straight into its main project still has others.
      s.multi_project && s.entry_project && !manage && { k: 'projs', icon: 'folder', text: tr('p_ctx_projects'),
        run: () => { leaveSettings(); setSel({ svc: cardKey(s.of || s), proj: '' }); setView('service'); fold() } },
      isManager && !s.builtin && (!s.multi_project || s.entry_project) && { k: 'run', icon: s.multi_project || !s.running ? 'play' : 'x',
        text: s.multi_project ? tr('p_ctx_start_entry', s.entry_project) : s.running ? tr('p_ctx_stop') : tr('p_ctx_start'),
        run: () => power(s, s.multi_project || !s.running ? 'start' : 'stop') },
      isManager && !s.builtin && s.multi_project && s.entry_project && { k: 'stop', icon: 'x',
        text: tr('p_ctx_stop_entry', s.entry_project), run: () => power(s, 'stop') },
      isManager && s.multi_project && { k: 'split', icon: 'folder', text: tr(isSplit ? 'p_ctx_unsplit' : 'p_ctx_split'),
        run: () => launcher.put('/admin/home-service', { name: s.name, split: !isSplit })
          .then(() => onRefresh?.()).catch((e) => notify(errText(e, tr('p_failed')), 'bad')) },
      { k: 'mg', icon: 'gear', text: tr('p_ctx_manage'), run: () => goManage(s.of || s) },
    ].filter(Boolean)
    return ctxList(items)
  }
  const ctxList = (items) => {
    if (!items.length) return null
    return (
      <div className="pl-ctx" role="menu" style={{ left: Math.min(ctx.x, window.innerWidth - 220), top: Math.min(ctx.y, window.innerHeight - 40 * items.length - 16) }}
        onMouseDown={(e) => e.stopPropagation()} onContextMenu={(e) => e.preventDefault()}>
        {items.map((it) => (
          <button key={it.k} type="button" role={'checked' in it ? 'menuitemcheckbox' : 'menuitem'}
            aria-checked={'checked' in it ? it.checked : undefined} onClick={() => { setCtx(null); it.run() }}>
            <Icon name={it.icon} size={14} />{it.text}
          </button>
        ))}
      </div>
    )
  }

  const serviceCard = (s, inFly = false) => {
    const key = cardKey(s)
    // its key while command mode is on: 1-4 are the services opened last
    const hot = cmd ? [0, 1, 2, 3].findIndex((n) => recentKeyOf(n) === key) : -1
    // Opening a service's projects counts as picking it: its tile fills, and the
    // card takes the selected border while the bar is expanded (collapsed, every
    // card's border is transparent, so the tile carries it alone).
    // In manage mode a card is a thing to arrange and edit, never a thing to run:
    // even a multi-project service opens its settings instead of its project list.
    // A service that has nominated one project as its entrance is not a list
    // either: pressing it goes straight in, which is what the nomination means.
    const multi = s.multi_project && !s.entry_project && !manage && !signedOut
    // The project list is hidden at 64px (.pl-root.mini .pl-plist), so a card
    // marked open while the bar is folded is a card that says it is showing
    // something it is not. One condition drives the chevron AND the list.
    // In the open group's column (#55) the list has room whatever the bar's width.
    const listOpen = multi && projOpen(key) && (!mini || inFly)
    // Lit when it is in the panel, or when its project list is SHOWN. Not when it
    // is merely in openSvcs: a card with no list (one project nominated, as
    // jobboard) never leaves that set, and stayed lit beside the one in the panel.
    const on = ((view === 'service' || view === 'manage' || signedOut)
      && (sel?.svc === key || (!!s.project_card && sel?.svc === s.name && sel?.proj === s.project_card))) || listOpen
      || (s.builtin === 'live' && view === 'live')
    // Previous / Two back: where they would go now, said under their name; faint with nowhere yet.
    const back = s.builtin === 'prev' || s.builtin === 'prev2' ? backOf(s.builtin === 'prev2' ? 1 : 0) : null
    return (
      <div key={key} style={{ display: 'contents' }}>
        {dropLine(key, false)}
        <div className={`pl-card${on ? ' on' : ''}${listOpen ? ' open' : ''}${back && !back.k ? ' idle' : ''}`
            + `${manage ? ' mg' : ''}${drag === key ? ' dragging' : ''}`
            + `${s.hidden ? ' off' : ''}${parked.includes(key) ? ' parked' : ''}`}
          data-key={key}
          onContextMenu={signedOut ? undefined : (e) => { e.preventDefault(); setCtx({ s, x: e.clientX, y: e.clientY }) }}
          {...dragProps(key)}>
          <button type="button" className="pl-row"
            onClick={() => {
              if (manage) { openManage(s); return }
              if (s.builtin === 'live') { view === 'live' ? setView('empty') : enterLive(); return }
              if (s.builtin === 'inbox') { viaButton.current = true; openSettings('inbox'); return }
              if (back) { if (back.k) openKey(back.k); return }
              // One project nominated: the card IS that project.
              if (!manage && !signedOut && s.multi_project && s.entry_project) {
                pickProject(s, s.entry_project); return
              }
              if (!multi) { openService(s); return }
              // A multi-project service has no page of its own. Picking it drops
              // its project list in the bar AND puts its projects in the panel —
              // the same panel manage mode uses, so making a project is where
              // looking at them already is. (Settings has to be left behind for
              // that; before, from settings, the click only expanded the bar and
              // the service looked like it had not opened at all.)
              const fromSettings = view === 'settings'
              if (fromSettings) leaveSettings()
              // Pressing the service already in the panel folds its list again.
              else if (sel?.svc === key && view === 'service' && projOpen(key)) { toggleProj(key); return }
              setSel({ svc: key, proj: '' })
              setView('service')
              // Collapsed, the project list is invisible — asking for it expands
              // the bar rather than doing nothing you can see (the group's column has room).
              if (mini && !inFly) setMini(false)
              setOpenSvcs((o) => new Set(o).add(key))
            }}>
            {/* Always rendered, opened by manage mode: mounting it moved every
                icon sideways in one jump, and a width that animates lets the
                row make room instead. */}
            <span className={`pl-grip${manage ? ' on' : ''}`} title={tr("p_drag_to_arrange")}>
              <Icon name="drag-handle" size={14} color="var(--dock-text-muted)" />
            </span>
            <Tile icon={back?.icon || (iconFor ? iconFor(s.name, s.icon) : (s.icon || 'circle'))}
              color={s.color} look={lookOf(s)} on={on} busy={busyCard(s)}
              badge={s.builtin === 'inbox' ? inbox.items.length : badges[`${s.name}/${s.project_card || s.badge_project}`]} />
            <span className="pl-txt">
              {s.label || s.name}
              {inFly && flyBand?.g.links?.includes(key) && <> <ShortMark home={homeGroup(groups, key)} /></>}
              {back && <small className="pl-sub">{back.k ? back.name : tr('p_card_prev_none')}</small>}
              {bySvc && inFly && <small className="pl-sub">{groupNames(groups, s).join(', ') || tr('p_no_group')}</small>}
              {multi && s.projects_count != null && <small>({s.projects_count})</small>}
            </span>
            {hot >= 0 && <kbd className="pl-key">{hot + 1}</kbd>}
            {multi && <span className="pl-chev"><Icon name="caret-right" size={13} color="var(--dock-text-muted)" /></span>}
          </button>
        </div>
        {multi && (
          <ProjectList svc={s.name} color={s.color} sel={view === 'service' ? sel : null}
            open={listOpen} onPick={(p) => pickProject(s, p)} />
        )}
        {dropLine(key, true)}
      </div>
    )
  }

  /** A group as one card (#55): its first four services in a 2×2 tile, its name and
   *  count. Pressed, its services open in a column beside the bar (`fly`); in manage
   *  mode it opens the group's settings and the manage bar lists its cards. Cards
   *  dropped on it go into the group; it is dragged by itself to reorder groups. */
  const groupCard = (g, items) => {
    const k = gkey(g)
    const name = g.label || g.name || tr("p_group")
    // The service in the panel is one of this group's: the card says so while it is shut.
    const inside = !manage && view === 'service' && holdsSel(items, sel)
    const picked = manage ? sel?.svc === `#g:${g.id}` : fly === k
    return (
      <div key={k} data-key={k} data-gid={g.id}
        className={`pl-card pl-gcard${picked ? ' on' : ''}${inside ? ' inside' : ''}${manage ? ' mg' : ''}`
          + `${dropAt?.gid === (g.fixed ? SYSTEM_ID : g.loose ? null : g.id) ? ' drop' : ''}`
          + `${dropAt?.no === g.id ? ' nodrop' : ''}`
          + `${dropAt?.band === k ? (dropAt.after ? ' gafter' : ' gbefore') : ''}`
          + `${g.hidden ? ' off' : ''}${dragG === k ? ' dragging' : ''}`}
        {...bandDrop(g)} {...bandGrip(g)}
        onContextMenu={manage || signedOut ? undefined : (e) => { e.preventDefault(); setCtx({ g, x: e.clientX, y: e.clientY }) }}
        {...(manage || signedOut ? {} : longPress((x, y) => setCtx({ g, x, y })))}>
        <button type="button" className="pl-row" aria-expanded={!manage ? fly === k : undefined}
          title={inside ? tr('p_group_inside', name) : undefined}
          onClick={() => {
            if (manage) { openManageGroup(g); return }
            setFly((f) => (f === k ? null : k))
          }}>
          <span className={`pl-grip${manage && movable(g) ? ' on' : ''}`} title={tr("p_drag_to_arrange")}>
            <Icon name="drag-handle" size={14} color="var(--dock-text-muted)" />
          </span>
          <GroupTile items={items} iconFor={iconFor} />
          <span className="pl-txt">{name}</span>
          {/* Made from a share set (Share sets → Make/Update group): its projects share tags and links. */}
          {g.share_set && (
            <span className="pl-gset" title={tr('p_group_from_set', g.share_set)}>
              <Icon name="link" size={13} weight="bold" />
            </span>
          )}
          <span className="pl-gcount">{items.length > 99 ? '99+' : items.length}</span>
        </button>
      </div>
    )
  }
  /** A service as one card (service mode): its own tile and name; pressed, its projects of every group stand in the
   *  column a group's services stand in, and a manager gets the service's settings in the panel. */
  const svcCard = (b) => {
    const { g, card: c, items } = b, k = gkey(g), n = flyItemsOf(b)?.length ?? c.projects_count
    const inside = view === 'service' && holdsSel(items, sel)
    const lit = fly === k || (svcPage && sel.svc === c.name)
    const menu = (x, y) => setCtx({ s: cardAt(cards, { svc: c.name }), x, y })
    return (
      <div key={k} data-key={k} className={`pl-card pl-gcard${lit ? ' on' : ''}${inside ? ' inside' : ''}`}
        onContextMenu={(e) => { e.preventDefault(); menu(e.clientX, e.clientY) }} {...longPress(menu)}>
        <button type="button" className="pl-row" aria-expanded={fly === k} title={mini ? g.name : undefined}
          onClick={() => {
            if (fly === k) { setFly(null); return }
            setFly(k)
            if (isManager) { leaveSettings(); setSel({ svc: c.name, proj: '', whole: true, bar: true }); setView('manage') }
          }}>
          <Tile icon={svcIcon(c)} color={c.color} look={lookOf(c)} on={lit || inside} busy={items.some(busyCard)} />
          <span className="pl-txt">{g.name}</span>
          <span className="pl-gcount">{n > 99 ? '99+' : n}</span>
        </button>
      </div>
    )
  }
  // A page's card has its number for an icon (webpages): the service's own is a window, as in its settings.
  const svcIcon = (c) => { const i = c.mode === 'static' ? 'app-window' : c.icon || 'circle'; return iconFor ? iconFor(c.name, i) : i }
  // What the column lists: a group's cards; a service's project cards, read when it is drawn as one card (null: not yet).
  const flyItemsOf = (b) => (b.g.svc && !b.card.project_card ? projectCards(b.card, svcRows[b.g.svc]) : b.items)
  // The open group's band: its cards for the column beside the bar, or the manage bar's list.
  const flyBand = fly ? barBands.find((b) => b.g && gkey(b.g) === fly) : null
  const flyCards = flyBand && !manage ? flyItemsOf(flyBand) : null
  // The chat starts past the open group's column (214px, --b2w), not under it.
  const pcAt = flyBand && !manage ? Math.max(pcLeft, flyLeft + 214 + 8) : pcLeft

  /** Manage mode's right side: everything the classic cover shows inside an
   *  opened card, minus the card. A group selected in the bar shows the group's
   *  own management band instead. */
  // Look the band up in `bands`, not in `groups`: System and No group are the
  // portal's own bands and have no stored group behind them.
  const selBand = sel?.svc?.startsWith('#g:')
    ? bands.find((b) => b.g && `#g:${b.g.id}` === sel.svc) : null
  const selGroup = selBand && !selBand.g.fixed && !selBand.g.loose ? selBand.g : null
  /** A service's own settings — the same panels wherever they are opened from
   *  (manage mode, My sidebar, rack/dock/neon services). Managers only. */
  const [wholeSvc, setWholeSvc] = useState('')   // a project card whose settings were widened to its service
  /** A project's own mark in its service's list: its card's (a page has its number), else the service's. */
  const projMark = (s) => (p) => {
    const icon = (cards || []).find((c) => c.name === s.name && c.project_card === p.name)?.icon || (s.mode === 'static' ? 'app-window' : s.icon)
    return <Tile small icon={iconFor ? iconFor(s.name, icon) : icon} color={s.color} look={lookOf(s)} />
  }
  const servicePanel = (selSvc) => {
    const key = cardKey(selSvc)
    const i = (fullOrder || []).indexOf(key)
    return (
      <>
        {/* Its projects first: what a manager opens this page for most. */}
        {/* A project card's settings are that project's; "Service settings" widens them to the whole service. */}
        {!selSvc.builtin && selSvc.project_card && (
          <div style={{ display: 'flex', justifyContent: 'flex-end', marginBottom: 8 }}>
            <Button variant="secondary" aria-pressed={wholeSvc === key} onClick={() => setWholeSvc(wholeSvc === key ? '' : key)}>
              <Icon name="gear" size={14} /> {tr('p_service_settings')}
            </Button>
          </div>
        )}
        {!selSvc.builtin && selSvc.multi_project && <ServiceProjects key={`${key}:${wholeSvc === key}`} service={selSvc} canManage manage onChanged={onRefresh}
          only={selSvc.project_card && wholeSvc !== key ? selSvc.project_card : undefined} markOf={projMark(selSvc)}
          onSettings={() => goManage(selSvc)} />}
        {!selSvc.builtin && !selSvc.multi_project && <ServiceSingle service={selSvc} canManage manage onChanged={onRefresh} />}
        {/* In a box like every other part of the page; it draws nothing for a non-manager. */}
        {!selSvc.builtin && isManager && (
          <Panel bare title={tr('p_adm_title')}><AdminEditor boxed scopes={[{ svc: selSvc.name, proj: '' }]} /></Panel>
        )}
        <div data-svc-manage={selSvc.name} />
        <ServiceManagePanel key={cardKey(selSvc)} service={'service_label' in selSvc ? { ...selSvc, label: selSvc.service_label, labels: selSvc.service_labels } : selSvc} builtinKey={selSvc.builtin || null}
          initialIcon={iconFor ? iconFor(selSvc.name, selSvc.icon) : selSvc.icon}
          first={i <= 0} last={i >= (fullOrder || []).length - 1}
          onMove={(dir) => {
            const keys = [...(fullOrder || [])]
            const j = i + dir
            if (i < 0 || j < 0 || j >= keys.length) return
            ;[keys[i], keys[j]] = [keys[j], keys[i]]
            onSaveOrder?.(keys)
          }}
          onChanged={onRefresh} />
        {selSvc.builtin === 'links' && <LinksView links={links || []} manage onChanged={onRefresh} />}
      </>
    )
  }
  // The manage bar's hide target: dropped here, a card or a group is hidden (or shown again).
  const hideTarget = (
    <div className={`pl-b2drop${flat ? '' : ' slim'}${dragging ? ' live' : ''}${dropAt?.hide ? ' over' : ''}`}
      onDragOver={(e) => { if (!dragging) return; e.preventDefault(); moveDrop({ hide: true }) }}
      onDragLeave={() => setDropAt((d) => (d?.hide ? null : d))}
      onDrop={(e) => { e.preventDefault(); dragG ? hideDroppedG() : hideDropped() }}>
      <Icon name={dragHidden ? 'eye' : 'eye-off'} size={14} />
      <span>{tr(dragHidden ? "p_drop_to_show" : "p_drop_a_card_here_to")}</span>
    </div>
  )
  // A group's page is its panel from Service groups — the same component (RackView onlyGroup), numbered
  // as there: name, Visibility (this page's own), project name, cards, MCP, admins; Delete asks which.
  const groupPanel = (g) => (
    <RackView key={g.id} tab="sets" cards={cards} sideGroups={bands.filter((b) => b.g).map((b) => b.g)} onlyGroup={g.id} own={mineOn}
      iconFor={iconFor} readOnly={!isManager}
      onChanged={() => { onRefresh?.(); if (isManager) loadArchived() }}
      onRenameGroup={mineOn ? (id, v) => personal.renameGroup(id, v) : undefined}
      onHideCard={mineOn ? (k, h) => personal.hideCard(k, h) : undefined}
      onDeleteGroup={(id) => { setSel(null); return mineOn ? personal.deleteGroup(id) : onDeleteGroup?.(id) }}
      // One's own layout cannot hide a linked group (personal.hideGroup keeps only its own groups).
      onHideGroup={mineOn && (g.share_set || g.own_of) ? undefined : (id, h) => (mineOn ? personal.hideGroup(id, h)
        : launcher.put(`/admin/service-groups/${id}`, { hidden: h }).then(() => onRefresh?.()).catch((e) => notify(errText(e), 'bad')))} />
  )
  const managePanel = (() => {
    // Arranging one's own bar: a card has its own name and can be hidden; a group
    // has a name, can be hidden or removed. Nothing here touches anyone else's.
    if (isManager && sel?.svc === ARCHIVE_KEY) {
      return <ArchivePanel always signal={archiveTick}
        onChanged={() => { loadArchived(); onRefresh?.() }} />
    }
    if (mineOn) {
      if (selBand && !selBand.g.loose && !selBand.g.fixed) {
        return <><h1 className="pl-mgtitle">{selBand.g.label || selBand.g.name || tr('p_group')}</h1>{groupPanel(selBand.g)}</>
      }
      // No group / System on one's own sidebar: its cards, each shown or hidden on this sidebar only.
      if (selBand) {
        return <FixedGroupPanel band={selBand} onHide={(c, h) => personal.hideCard(cardKey(c), h)} />
      }
      if (!selSvc) {
        return (
          <div className="pl-empty"><div>
            <div className="big">{tr("p_manage_mode")}</div>
            <div>{tr("p_my_layout_hint")}</div>
          </div></div>
        )
      }
      // Opened as the service: its name, and no one card's own settings (a service
      // split into project cards has several, and the first is not the service).
      if (sel?.whole) {
        return (
          <>
            <h1 className="pl-mgtitle">{selSvc.service_label || selSvc.label || selSvc.name}</h1>
            {isManager && !selSvc.builtin && servicePanel(selSvc)}
          </>
        )
      }
      return (
        <>
          <MyCardPanel card={selSvc} personal={personal} onChanged={onRefresh} />
          {isManager && !selSvc.builtin && servicePanel(selSvc)}
        </>
      )
    }
    if (!isManager) return null
    if (sel?.svc === ARCHIVE_KEY) {
      return <ArchivePanel always signal={archiveTick}
        onChanged={() => { loadArchived(); onRefresh?.() }} />
    }
    if (selGroup) {
      const mem = ownMembers(selGroup)      // a shortcut's service is another group's to set
        .map((k) => (cards || []).find((c) => cardKey(c) === k)).filter(Boolean)
      return (
        <>
          <h1 className="pl-mgtitle">{selGroup.label || selGroup.name || tr("p_group")}</h1>
          {groupPanel(selGroup)}
          {/* What only a shared group has: its members' own settings and what lands on all of them. */}
          <GroupManagePanel group={selGroup} members={mem} onChanged={onRefresh} />
        </>
      )
    }
    if (selBand) {
      return (
        <>
          <h1 className="pl-mgtitle">{selBand.g.label || selBand.g.name}</h1>
          <FixedGroupPanel band={selBand} onChanged={onRefresh} />
        </>
      )
    }
    if (!selSvc) {
      return (
        <div className="pl-empty">
          <div>
            <div className="big">{tr("p_manage_mode")}</div>
            <div>{tr("p_pick_a_service_or_a")}</div>
          </div>
        </div>
      )
    }
    return (
      <>
        <h1 className="pl-mgtitle">{(sel?.whole && selSvc.service_label) || selSvc.label || selSvc.name}</h1>
        {servicePanel(selSvc)}
      </>
    )
  })()

  /** What the panel shows for a builtin card, which has no URL to frame. */
  const builtinView = (b) => (
    b === 'iconlab' ? <IconLabView />
      : b === 'links' ? <LinksView links={links || []} onChanged={onRefresh} />
          : null
  )

  /** Rack services' go-to: a project named, that one; else as pressing its card. */
  const rackGo = (c, proj) => {
    if (proj) pickProject(c, proj)
    else if (c.multi_project && c.entry_project) pickProject(c, c.entry_project)
    else if (c.multi_project) { leaveSettings(); setSel({ svc: cardKey(c), proj: '' }); setView('service'); fold() }
    else openService(c)
  }

  /** How the bar is laid out: one button that says it, each press the next (user, 2027-01-01). Managing has no service
   *  mode (it arranges groups), so there it goes between the two. */
  const views = manage ? ['list', 'group'] : ['list', 'group', 'service']
  const viewAt = manage && !flat ? 'group' : barView
  const viewButton = (
    <button type="button" className="pl-c2" title={tr('p_bar_view_next')} onClick={() => saveView(views[(views.indexOf(viewAt) + 1) % views.length])}>
      <Icon name={{ list: 'list-bullets', group: 'tree', service: 'stack' }[viewAt]} size={15} />
      <span className="pl-txt">{tr('p_bar_view', tr(`p_home_view_${viewAt}`))}</span>
    </button>
  )

  return (
    <div className={`pl-root${mini ? ' mini' : ''}${view === 'settings' ? ' settings' : ''}`
      + `${manage ? ' managing' : ''}${cmd ? ' cmd' : ''}${neonDark ? ' neon-dark' : ''}${neonPick === 'dark' ? ' theme-dark' : ''}${vimOn && view === 'service' ? ' vim' : ''}`}>
      <aside className="pl-side" ref={sideRef} tabIndex={-1}
        onMouseEnter={onSideEnter} onMouseLeave={onSideLeave}
        onMouseDown={(e) => { if (!e.target.closest('.pl-logo')) endPeek() }}>
        <div className="pl-brand">
          <button type="button" className="pl-logo" disabled={manage}
            onClick={handFold}
            title={manage
              ? tr("p_not_while_managing")
              : tr("p_collapse_expand")}>
            <span className="pl-mark"><Icon name={markIcon(view, selSvc, iconFor)} size={26} />
              {shooting && <span className="pl-shooting" onAnimationIteration={() => { if (shotOver.current) setShooting(false) }}>
                <Icon name="camera" size={18} /></span>}</span>
            {/* WHICH portal: with a main and its mirrors (sync), the mark does
                not say which server this window is on; the host and the build do. */}
            <span className="sub" title={info ? `${info.host || '?'}${info.version ? ` · ${info.version}` : ''}` : ''}>
              {info ? <>{info.host || '?'}{info.version && <i>{info.version}</i>}</> : 'portal'}
            </span>
          </button>
          <span style={{ flex: 1 }} />
          {/* Bright/dark for NEON's pages and the rack services: the account's. */}
          <button type="button" className="pl-fold"
            title={neonPick === 'dark' ? 'Bright' : 'Dark'}
            onClick={() => {
              const next = neonPick === 'dark' ? 'bright' : 'dark'
              setNeonPick(next)
              launcher.put('/account/prefs', { theme: next }).catch(() => {})
            }}>
            <Icon name={neonPick === 'dark' ? 'sun' : 'moon'} size={14} color="var(--dock-text-secondary)" />
          </button>
          {/* A picture of the page (as /capture and command-mode s), into Inbox → Screen captures. Last, after the
              theme button (user, 2026-12-17). */}
          <button type="button" className="pl-fold" title={tr('p_cap_button')} aria-label={tr('p_cap_button')}
            onClick={() => chatGoTo('capture')}>
            <Icon name="camera" size={14} color="var(--dock-text-secondary)" />
          </button>
        </div>

        {/* Our own thumb, shown only while the list scrolls (as on Home): the
            native bar stood there all the time. */}
        <span className="pl-hthumb pl-sthumb" ref={navThumb} />
        <div className="pl-nav" ref={navRef} {...navDrop} onScroll={(e) => {
          const el = e.currentTarget, th = navThumb.current
          if (!th) return
          const h = el.clientHeight, sh = el.scrollHeight
          const len = Math.max(32, (h * h) / sh)
          th.style.height = `${len}px`
          th.style.top = `${el.offsetTop}px`
          th.style.transform = `translateY(${(el.scrollTop / Math.max(1, sh - h)) * (h - len)}px)`
          th.classList.add('on')
          clearTimeout(th._fade)
          th._fade = setTimeout(() => th.classList.remove('on'), 900)
        }}>
          {barBands.map((b) => (b.g?.svc ? svcCard(b) : b.g ? groupCard(b.g, b.items) : (
            <div key={b.solo ? `solo:${cardKey(b.items[0])}` : 'ungrouped'} style={{ display: 'contents' }}
              {...(manage && !b.solo ? bandProps(null) : {})}>
              {b.items.map((c) => serviceCard(c))}
            </div>
          )))}
        </div>

        {/* The account alone at the foot now: the modes moved into the settings
            bar, which is where the rest of "things about this portal" live.
            Not in manage mode: the account card is not something you manage,
            and one more card on the plinth is one more thing to mis-drag. */}
        {/* Signed out, the foot offers the one thing a visitor may open: the
            live wall, with what a manager opened to it. */}
        {signedOut && (liveCards || []).length > 0 && (
        <div className="pl-user">
          <div className={`pl-card${view === 'live' ? ' on' : ''}`}>
            <button type="button" className="pl-row" onClick={() => (view === 'live' ? setView('empty') : enterLive())}>
              <span className="pl-av" style={{ background: 'var(--dock-text-secondary)' }}>
                <Icon name="broadcast" size={19} weight="fill" color="#fff" />
              </span>
              <span className="pl-txt">{tr("p_live_mode")}</span>
            </button>
          </div>
        </div>
        )}
        {!signedOut && !(manage) && (
        <div className="pl-user">
          <div className={`pl-card${view === 'settings' ? ' on' : ''}`}>
            <button type="button" className="pl-row"
              onClick={toggleSettings}>
              <span className="pl-av" style={{ background: 'transparent' }}>
                <Avatar icon={user?.profile_shape}
                  color={isManager ? MANAGER_COLOR : user?.profile_color}
                  seed={user?.username} size={30} />
                {(unread > 0 || atMe > 0) && !chatOpen && <b title={tr("pc_chat_badge", unread, atMe)} className={`pc-unread pc-chat-count${atMe > 0 ? ' at' : ''}`}>{Math.max(unread, atMe) > 99 ? '99+' : Math.max(unread, atMe)}</b>}
                {/* What waits for this person's yes: access requests, and inbox candidates — the
                    inbox has no card of its own on the bar (hidden), so its count shows here. */}
                {/* The inbox holds what waits for this account (requests and paths included); beside it only the answers to its own requests. */}
                {mineN + inbox.items.length > 0 && <b className="pc-unread pc-reqs"
                  title={[mineN > 0 && `${tr('p_my_requests')} ${mineN}`,
                    inbox.items.length > 0 && `Inbox ${inbox.items.length}`].filter(Boolean).join(' · ')}>
                  {mineN + inbox.items.length > 99 ? '99+' : mineN + inbox.items.length}</b>}
                {issuesN > 0 && <b className="pc-unread pc-issues" title={`${tr('p_feedback')} ${issuesN}`}>{issuesN > 99 ? '99+' : issuesN}</b>}
              </span>
              <span className="pl-txt">{user?.username}</span>
              {/* INSIDE the row, like a service card's: folded, the key is
                  placed against the row it presses, and a kbd outside one has
                  no box to sit in — it ended up in the bar's own corner. */}
              {cmd && <kbd className="pl-key">0</kbd>}
            </button>
          </div>
        </div>
        )}
      </aside>

      {/* The open group (#55): a column beside the bar, over the page rather than
          pushing it, with the group's services one under another. */}
      {flyBand && !manage && (
        <aside className={`pl-fly${svcPage ? ' beside' : ''}`} style={{ '--fly-left': `${flyLeft}px` }} role="dialog" aria-label={flyBand.g.label || flyBand.g.name || tr("p_group")}>
          <div className="pl-b2head">
            <b>{flyBand.g.label || flyBand.g.name || tr("p_group")}</b>
            {flyCards && <span className="pl-gcount">{flyCards.length}</span>}
          </div>
          <div className="pl-nav2">
            {(flyCards || []).map((c) => serviceCard(c, true))}
            {flyCards?.length === 0 && <div className="pl-gempty">{tr(flyBand.g.svc ? 'p_no_projects' : 'p_group_empty')}</div>}
          </div>
        </aside>
      )}

      {/* Live takes the whole right side — no panel inset, because a wall wants
          every pixel it can get. */}
      {/* Settings is a SECOND bar of the same shape one step in, not a page that
          replaces the first: the service bar stays, so there is always a way out
          and you can still see what is running. */}
      {/* Also over a service's page opened from a menu page: you are still in the menu. */}
      <StepOut open={(manage) || view === 'settings' || (view === 'manage' && !manage && !svcPage)}
        kind={manage ? 'manage' : 'settings'}>
        {manage ? (
          <>
          <div className="pl-b2head"><b>{tr("p_manage")}</b></div>
          <div className="pl-nav2">
            {/* Whose bar this is: a manager picks; everyone else always arranges their own. */}
            {isManager && (
              <div className="pl-b2seg" role="tablist">
                {[['mine', tr('p_layout_mine')], ['default', tr('p_layout_default')]].map(([k, text]) => (
                  <button key={k} type="button" role="tab" aria-selected={personal?.target === k}
                    className={personal?.target === k ? 'on' : ''} onClick={() => personal?.setTarget(k)}>{text}</button>
                ))}
              </div>
            )}
            {mineOn && personal?.has && (
              <button type="button" className="pl-c2" onClick={() => personal.reset()}>
                <Icon name="refresh" size={15} />
                <span className="pl-txt">{tr('p_layout_reset')}</span>
              </button>
            )}
            {/* The other way: the shared default made the same as this manager's own bar. It changes
                everyone's default, so it asks once more, in the page. */}
            {isManager && !mineOn && personal?.has && (copyAsk ? <>
              <div className="sub" style={{ padding: '4px 6px', fontSize: 'var(--fs-small)', color: 'var(--dock-warning-text, #b45309)', whiteSpace: 'normal' }}>{tr('p_layout_copy_ask')}</div>
              <button type="button" className="pl-c2" onClick={() => { setCopyAsk(false); personal.copyToDefault() }}>
                <Icon name="check" size={15} /><span className="pl-txt">{tr('p_layout_copy_yes')}</span>
              </button>
              <button type="button" className="pl-c2" onClick={() => setCopyAsk(false)}>
                <Icon name="x" size={15} /><span className="pl-txt">{tr('p_cancel')}</span>
              </button>
            </> : (
              <button type="button" className="pl-c2" onClick={() => setCopyAsk(true)}>
                <Icon name="copy" size={15} />
                <span className="pl-txt">{tr('p_layout_copy')}</span>
              </button>
            ))}
            {/* What the cover DOES, then what you can do to it. Same items the
                settings menu carries, in the same class, so managing is one
                more bar beside the first rather than a mode that rearranges
                the one you had. */}
            {viewButton}
            <button type="button" className={`pl-c2${view === 'live' ? ' on' : ''}`}
              onClick={enterLive}>
              <Icon name="broadcast" size={15} />
              <span className="pl-txt">{tr("p_live_mode")}</span>
            </button>

            <div className="pl-sep" />
            {/* The new group opens in its settings, and the bar scrolls down to it. */}
            <button type="button" className="pl-c2" onClick={async () => {
              const id = await onCreateGroup?.()
              if (!id) return
              openManageGroup({ id })
              requestAnimationFrame(() => document.querySelector(`[data-gid="${CSS.escape(String(id))}"]`)
                ?.scrollIntoView({ block: 'nearest', behavior: 'smooth' }))
            }}>
              <Icon name="folder-plus" size={15} />
              <span className="pl-txt">{tr("p_new_group")}</span>
            </button>
            {/* Only when there is something in it: an empty archive is not a
                place anyone needs to go. */}
            {archivedN > 0 && (
              <button type="button" className={`pl-c2${sel?.svc === ARCHIVE_KEY ? ' on' : ''}`}
                onClick={() => { setSel({ svc: ARCHIVE_KEY, proj: '' }); setView('manage') }}>
                <Icon name="archive" size={15} />
                <span className="pl-txt">{tr("p_archive", archivedN)}</span>
              </button>
            )}
            {/* The room the bar has left over IS the target, and it is here
                before you pick a card up — a place you have to discover while
                already holding something is a place you drop things wrong.
                Dropping here is the Hide button, reached by the hand that is
                already holding the card. */}
            {/* Group mode: the hide target first, the tray under it, then the group's cards (#55). */}
            {!flat && hideTarget}
            {/* A tray to set a card down, scroll the bar, and pick it up again. */}
            <div className={`pl-b2tray${drag ? ' live' : ''}${dropAt?.park ? ' over' : ''}`}
              onDragOver={(e) => { if (!drag) return; e.preventDefault(); moveDrop({ park: true }) }}
              onDragLeave={() => setDropAt((d) => (d?.park ? null : d))}
              onDrop={(e) => { e.preventDefault(); parkDropped() }}>
              {parked.length === 0 && (<><Icon name="stack" size={14} /><span>{tr("p_park_hint")}</span></>)}
              {parked.map((k) => {
                const c = (cards || []).find((x) => cardKey(x) === k)
                if (!c) return null
                return (
                  // Drawn as the cards in the list below are (same parts, same size), only parked.
                  <div key={k} className={`pl-card mg pl-b2chip${drag === k ? ' dragging' : ''}`} draggable
                    onDragStart={(e) => cardDragStart(e, k)}
                    onDragEnd={cardDragEnd}>
                    <span className="pl-row">
                      <span className="pl-grip on"><Icon name="drag-handle" size={14} color="var(--dock-text-muted)" /></span>
                      <Tile icon={iconFor ? iconFor(c.name, c.icon) : (c.icon || 'circle')} color={c.color} look={lookOf(c)} />
                      <span className="pl-txt">{c.label || c.name}</span>
                    </span>
                  </div>
                )
              })}
            </div>
            {flat && hideTarget}
            {/* Group mode (#55): the group picked in the bar, its cards to arrange, hide or
                drag onto another group's card. Drops in its gaps land in this group. */}
            {!flat && (flyBand ? (
              <div className="pl-b2grp" data-gid={flyBand.g.id} {...bandDrop0(flyBand.g)}>
                <div className="pl-b2grphead">
                  <span className="pl-txt">{flyBand.g.label || flyBand.g.name || tr("p_group")}</span>
                  <span className="pl-gcount">{flyBand.items.length}</span>
                </div>
                {/* Only this list scrolls (the bar's buttons, targets and the group's name stay put). */}
                <div className="pl-gitems" ref={mgListRef}>
                  {flyBand.items.map((c) => serviceCard(c, true))}
                  {flyBand.items.length === 0 && <div className="pl-gempty">{tr("p_drop_things_here")}</div>}
                </div>
              </div>
            ) : <div className="pl-b2none">{tr('p_group_pick')}</div>)}
          </div>
          {/* Last of all, like Log out in the settings bar, and pinned at the foot: it
              stays in sight however far the bar above it scrolls. */}
          <div className="pl-nav2 pl-nav2foot">
            <div className="pl-sep" />
            <button type="button" className="pl-c2 out" onClick={toggleManage}>
              <Icon name="close" size={15} />
              <span className="pl-txt">{tr("p_exit_manage_mode")}</span>
            </button>
          </div>
          </>
        ) : (
          <>
          {/* A find box where the title was, and user/admin halves for whoever has both (#41). */}
          <div className="pl-b2head pl-b2find">
            <input type="search" value={menuQ} onChange={(e) => setMenuQ(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Escape' && menuQ) { e.stopPropagation(); setMenuQ('') } }}
              placeholder={tr('p_menu_find')} aria-label={tr('p_menu_find')} />
            {hasAdminMenu && (
              <span className="pl-b2side" role="group">
                {['user', 'admin'].map((k) => (
                  <button key={k} type="button" aria-pressed={menuSide === k} className={menuSide === k ? 'on' : ''}
                    onClick={() => { setMenuSide(k); setMenuQ('') }}>{tr('p_menu_' + k)}</button>
                ))}
              </span>
            )}
          </div>
          <div className="pl-nav2">
            {shownMenu.length === 0 && <div className="pl-b2none">{tr('p_menu_none')}</div>}
            {shownMenu.map(([key, , label], i, arr) => (
              <div key={key} style={{ display: 'contents' }}>
                {/* a rule where the personal half ends, instead of naming the halves */}
                {i > 0 && (key === 'me' || arr[i - 1][0] === 'feedback'
                  || (!menuQ.trim() && managerGroup(key) !== managerGroup(arr[i - 1][0]))) && <div className="pl-sep" />}
                <button type="button" className={`pl-c2${settingsTab === key ? ' on' : ''}`}
                  onClick={() => { if (view !== 'settings') { setSel(null); setView('settings') } onSettingsTab?.(key) }}>
                  <span className="pl-txt">{label}</span>
                  {key === 'me' && reqN > 0 && <b className="pl-badge" style={{ position: 'static' }}>{reqN > 99 ? '99+' : reqN}</b>}
                  {key === 'paths' && pathsN > 0 && <b className="pl-badge" style={{ position: 'static' }}>{pathsN > 99 ? '99+' : pathsN}</b>}
                  {key === 'inbox' && inbox.items.length > 0 && <b className="pl-badge" style={{ position: 'static' }}>{inbox.items.length > 99 ? '99+' : inbox.items.length}</b>}
                  {key === 'feedback' && issuesN > 0 && <b className="pl-badge pl-issues" style={{ position: 'static' }}>{issuesN > 99 ? '99+' : issuesN}</b>}
                  {MANAGER_PAGES.has(key) && <Icon name="crown" size={13} className="pl-c2mgr" aria-label={tr('p_manager')} />}
                </button>
              </div>
            ))}
          </div>
          {/* The modes are not pages — they change what the whole cover does — so they sit
              under the pages, fixed at the foot: only the pages scroll (issue #42). */}
          <div className="pl-nav2 pl-nav2foot">
            <div className="pl-sep" />
            {/* The same thing the logo does, named: from in here the logo is two
                bars away, and this is where the other switches live. Unlike the
                modes below it, this one says what pressing it will DO — the
                caret points the way the bar is about to move. */}
            <button type="button" className={`pl-c2${mini ? ' on' : ''}`}
              onClick={handFold}>
              <Icon name={mini ? 'caret-right' : 'caret-left'} size={15} />
              <span className="pl-txt">
                {mini ? tr("p_expand_sidebar") : tr("p_collapse_sidebar")}
              </span>
            </button>
            {/* The modes: how the bar is laid out (saved on the account), live, manage. */}
            {viewButton}
            <button type="button" className={`pl-c2${view === 'live' ? ' on' : ''}`}
              onClick={enterLive}>
              <Icon name="broadcast" size={15} />
              <span className="pl-txt">{tr("p_live_mode")}</span>
            </button>
            <button type="button" className={`pl-c2${manage ? ' on' : ''}`} onClick={toggleManage}>
              <Icon name="wrench" size={15} />
              <span className="pl-txt">{tr("p_manage_mode")}</span>
            </button>
            {/* Last of all: leaving is not a page and not a mode. */}
            <div className="pl-sep" />
            <button type="button" className="pl-c2 out" onClick={onLogout}>
              <Icon name="logout" size={15} />
              <span className="pl-txt">{tr("p_log_out")}</span>
            </button>
          </div>
          </>
        )}
      </StepOut>

      <main className="pl-main" ref={mainRef}>
        <div ref={panelRef} className={`pl-panel${view === 'settings' && MANAGER_PAGES.has(settingsTab) ? ' mgrpage' : ''}`}>
          {trailN > 0 && (view === 'settings' || view === 'manage') && (
            <button type="button" className="pl-back" onClick={goBack} title={tr('p_back')}>
              <Icon name="caret-left" size={14} /> {tr('p_back')}
            </button>
          )}
          {signedOut && view !== 'live' ? (
            <div className="pl-scroll pl-authpage">{authCard}</div>
          ) : view === 'settings' && HOME_TABS.includes(settingsTab) && cardsLoading ? null   // not "0 apps" before the cards come
          : view === 'settings' && HOME_TABS.includes(settingsTab) ? (
            <>
            <HomeView cards={cards} groups={groups} recent={recent} isManager={isManager}
              onRefresh={onRefresh} iconFor={iconFor} bands={bands} onRackGo={rackGo}
              tab={settingsTab} onTab={onSettingsTab} canSets={canSets}
              view={homeView} onView={setHomeView} onManage={toggleManage}
              onRegroup={onRegroup} onCreateGroup={() => onCreateGroup?.()}
              onSetMembers={onSetMembers} onDeleteGroup={onDeleteGroup} onManageService={manageService}
              onRenameGroup={mineOn ? personal.renameGroup : undefined}
              onHideCards={personal?.hideCard ? (keys) => { for (const k of keys) personal.hideCard(k, true) } : undefined}
              onInboxAll={() => { viaButton.current = true; openSettings('inbox') }}
              onOpen={(s, proj) => (proj ? pickProject(s, proj) : openService(s))} />
            {/* The same message bar every other menu page has at its foot. */}
            <SettingsStatus />
            </>
          ) : view === 'settings' ? (
            <>
              <div className="pl-scroll pl-setpage">
                <AccountView isManager={isManager} onChanged={onRefresh} onAccountGone={onLogout}
                  tab={settingsTab} onTab={onSettingsTab} hideMenu homeDefault={barView} agentFocus={agentFocus}
                  onHomeDefault={(v) => { setBarView(v); setFly(null) }} />
              </div>
              <SettingsStatus />
            </>
          ) : view === 'live' ? (
            // Framed, not fixed: the bar stays (collapsed), live fills the panel.
            <LiveWall framed cards={liveCards || []} iconFor={iconFor} onDone={() => setView('empty')} />
          ) : view === 'manage' ? (
            // The manage panels report through notify() like the settings pages,
            // so they need the same line at the foot to report INTO.
            <>
              {/* Keyed on the selection: every panel below seeds its form state
                  from props with useState, so without a remount React kept the
                  card you were editing a moment ago. The key goes HERE, on the
                  one container, rather than on the panels — they are siblings of
                  conditional ones, and a keyed child next to an unkeyed one is
                  where the old panels were surviving the switch. */}
              <div key={sel?.svc || '@none'} className="pl-scroll pl-mgpage">{managePanel}</div>
              <SettingsStatus />
            </>
          ) : view === 'service' && selSvc?.builtin ? (
            <>
              {/* A builtin is a third kind of page: not settings, not manage —
                  a tool the portal carries. It gets its own strip colour. */}
              <div key={selSvc.builtin} className="pl-scroll pl-mgpage pl-toolpage">
                <h1 className="pl-mgtitle">{selSvc.label || selSvc.name}</h1>
                {builtinView(selSvc.builtin)}
              </div>
              <SettingsStatus />
            </>
          ) : view === 'service' && needProject ? (
            // Not an empty page telling you to look left: the service's own
            // projects, managed here, with the same panel manage mode shows.
            <>
              <div key={sel.svc} className="pl-scroll pl-mgpage">
                <h1 className="pl-mgtitle">{selSvc.label || selSvc.name}</h1>
                <ServiceProjects service={selSvc} canManage={isManager} manage={isManager} markOf={projMark(selSvc)}
                  onChanged={onRefresh} onEnter={(proj) => pickProject(selSvc, proj)} onSettings={() => goManage(selSvc)} />
              </div>
              <SettingsStatus />
            </>
          ) : view === 'service' && locked ? (
            <>
              <div key={sel.svc} className="pl-scroll pl-mgpage">
                <h1 className="pl-mgtitle">{selSvc.label || selSvc.name}</h1>
                <ServiceSingle service={selSvc} canManage={false}
                  onRequest={async () => {
                    await launcher.post('/access-requests', { service: selSvc.name })
                    onRefresh?.()
                  }}
                  onChanged={onRefresh} />
                {selSvc.view_only && (
                  // The grant is there; what is missing is this year's email
                  // check. Say so, and point at where it is done.
                  <div className="pl-lockhint">
                    <span>{tr("p_your_email_verification_is_over")}</span>
                    <button type="button" className="pl-lockbtn" onClick={() => openSettings('me')}>
                      {tr("p_re_verify_in_my_account")}
                    </button>
                  </div>
                )}
              </div>
              <SettingsStatus />
            </>
          ) : null
          /* Nothing else draws here: a service still loading (or framed below), and view 'empty' for the
             one moment before it turns into the account menu's Home. The old tab-less Home with its own
             search was only ever seen in that moment, as a flash on reload (2026-12-21). */}
          {/* The service in the panel, and behind it any busy one (`kept`) and those
              seen last (`seen`), in one keyed list: going back to one is the same
              frame, not a new one. Hidden in place, not display: none, which would
              give the page no width and lose where its lists were scrolled to — and at
              the size it had (`frozen`), so folding a bar lays out only the one in sight. */}
          {frames.map((f) => (
            <iframe key={f} ref={f === shownFrame ? frameRef : undefined} src={f} title={f.split('/')[2]}
              className="pl-frame"
              style={f !== shownFrame ? { visibility: 'hidden', position: 'absolute', top: 0, left: 0, width: '100%', height: '100%', ...frozen.current[f] } : loaded[f] ? undefined : { visibility: 'hidden' }}
              allow="clipboard-read; clipboard-write; fullscreen; microphone; camera"
              onLoad={(e) => {
                if (loaded[f] && !renewed.delete(e.target) && isReload(e.target)) setSeen([f])          // loaded again (⌘R): the others are let go too
                setLoaded((l) => (l[f] ? l : { ...l, [f]: true }))
                tellShown(e.target, f === shownFrame)
                // Same origin for a proxied service; an external one throws and
                // simply does not get the shortcut.
                // Same origin all the way down: the service's own inner frames (a PDF
                // viewer, a preview) pass their keys on too, so Esc works from them.
                hookKeys(e.target)
                // A fresh load with nothing else focused: the keyboard goes to the
                // service, so its own keys (Scope's Space = next event) work at once.
                const idle = !document.activeElement || document.activeElement === document.body
                if (f === shownFrame && idle) { try { e.target.focus(); e.target.contentWindow.focus() } catch { /* external */ } }
              }} />
          ))}
          {chatPage && <div ref={setChatPageEl} className="pc-dock pl-chatpage" style={{ top: chatPage.top }} />}
        </div>
      </main>
      {ctxMenu()}
      {flash > 0 && <div key={flash} className="pl-flash" aria-hidden />}
      {shot && (
        <div className={`pl-shot ${shot.tone}`} role="status" style={{ left: shot.left }}
          onMouseEnter={() => setShot((v) => v && { ...v, hover: true })} onMouseLeave={() => setShot((v) => v && { ...v, hover: false })}>
          <span>{shot.tone === 'ok' ? tr('p_cap_shot_ok', shot.name) : tr(shot.key)}</span>
          {shot.tone === 'ok' && <button type="button" onClick={() => setShot({ ...shot, view: true })}>{tr('p_cap_shot_view')}</button>}
          {shot.tone === 'ok' && <button type="button" onClick={() => { openCapture(shot.name); setShot(null); viaButton.current = true; openSettings('inbox') }}>{tr('p_cap_shot_see')}</button>}
          <CloseX className="pl-shot-x" onClick={() => setShot(null)} title={tr('p_close')} />
        </div>
      )}
      {shot?.view && <ShotView name={shot.name} onClose={() => setShot(null)} />}
      {!signedOut && user && (
        <div ref={chatHost} className={manage ? '' : 'pc-dock'} style={{ display: 'contents', '--pc-left': `${pcAt}px` }}>
          <PortalChat open={chatOpen} onOpen={() => { forChat(); setChatOpen(true) }} page={chatPage && chatPageEl ? { ...chatPage, el: chatPageEl } : null} onClose={(why) => { setChatOpen(false); if (why === 'esc') enterCmd() }} user={user}
            here={view === 'service' && selSvc && !selSvc.builtin ? (selSvc.multi_project ? `${selSvc.name}/${selProj}` : selSvc.name) : ''}
            onUnread={(n, a) => { setUnread(n); setAtMe(a) }} go={chatGo}
            cards={cards || []} onMade={onRefresh} onVim={sendVim} onGo={chatGoTo} onShoot={() => takeShot(true)} onOpenCard={(c) => (c.multi_project && c.entry_project ? pickProject(c, c.entry_project) : openService(c))} />
        </div>
      )}
    </div>
  )
}
