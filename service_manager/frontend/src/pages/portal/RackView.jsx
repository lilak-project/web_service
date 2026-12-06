import { useEffect, useRef, useState } from 'react'
import { Icon, tr } from 'lilak-ui'
import { launcher, errText } from '../../api'
import { useLang } from '../../context/LangContext'
import { Panel, Row, Pill, fieldChip } from './Field'
import AdminEditor from './AdminEditor'
import ServiceManagePanel from './ServiceManagePanel'
import ServiceProjects from './ServiceProjects'
import ServiceSingle from './ServiceSingle'
import { copyText } from './copyText'
import { notify } from './settingsMsg'
import Tile from './ServiceTile'
import { cardKey } from './groupcards'

/**
 * RackView — the rack services (the ones built on racklist): which band each
 * sits in with the projects inside it, or their share sets (`tab`: 'map' | 'sets').
 * Two tabs of Home.
 *
 * A share set is {service: project}: those projects read each other's tags and
 * link each other's records. A project is in one set at most. Stored by the
 * portal (`/api/share-sets`, registry.share_sets); until a manager saves, the
 * sets come from the manifests' tag groups through the main projects. The
 * portal hands each page its set as `__PORTAL_SERVICE__.share` (racklist).
 */

// Only the services drawn with racklist — elog, nptoy … are other code and
// share nothing with these. Same rule as registry.link_project.

const SLOT_TONE = { ok: 'var(--dock-success-text)', warn: 'var(--dock-warning-text)', bad: 'var(--dock-danger-text)', hint: 'var(--dock-text-secondary)' }

const keyOf = (c) => (c.project_card ? `${c.name}/${c.project_card}` : c.name)
const isRack = (c) => !c.builtin && (c.kind === 'rack' || c.tags)
// Which of the account menu's three lists a service is in: NEON says so in its
// manifest (`look`), rack is the racklist services, everything else is DOCK.
// Special cards (live mode, previous, two back) are no service: a plain plate, no look frame.
export const SPECIAL = new Set(['live', 'prev', 'prev2', 'inbox'])
export const lookOf = (c) => (SPECIAL.has(c.builtin) ? 'plain' : c.look === 'neon' ? 'neon' : isRack(c) ? 'rack' : 'dock')
const LOOK_TITLE = { rack: 'rack_title', dock: 'p_home_tab_dock', neon: 'p_home_tab_neon' }

/** A set's name: typed freely, kept only on Enter or Update (it renames the set's sidebar group and
 *  what its tokens are shown as, so not on every keystroke). */
function SetName({ name, readOnly, onSave }) {
  const [v, setV] = useState(name)
  useEffect(() => { setV(name) }, [name])
  const ok = !readOnly && !!v.trim() && v.trim() !== name
  const save = () => { if (ok) onSave(v.trim()) }
  return (
    <span style={{ display: 'flex', gap: 6, alignItems: 'center', minWidth: 0 }}>
      <input value={v} readOnly={readOnly} onChange={(e) => setV(e.target.value)} style={{ flex: 1, minWidth: 0 }}
        onKeyDown={(e) => { if (e.key === 'Enter' && !e.nativeEvent.isComposing) { e.preventDefault(); save() } }} />
      {!readOnly && <button type="button" disabled={!ok} onClick={save}>{tr('p_update')}</button>}
    </span>
  )
}

function Swatch({ color }) {
  return <span style={{ width: 10, height: 10, flex: 'none', background: color || 'var(--dock-border-strong)' }} />
}

export default function RackView({ tab, look = 'rack', cards: allCards, bands = [], onGo, onManage, onChanged, onHideCards, readOnly = false, iconFor, onlySet, sideGroups = [] }) {
  // sideGroups: the sidebar's groups in its order (not No group): the sets' panels stand in that order,
  // and a group that is no set is listed with them, unlinked, and may become one (Link projects).
  // onlySet: a set's id or name — only that set's panel (a set group's page shows it), the same parts as here.
  // A service's settings open as their own page (the manage panel) when the host can show it; else inline.
  const openSvc = (name) => (onManage ? onManage(name) : flip(name))
  // readOnly: a project admin sees the sets and makes new ones from a template; only a manager rearranges them.
  const { lang } = useLang()

  const groups = bands
    .map((b) => ({ g: b.g, items: b.items.filter(isRack) }))
    .filter((b) => b.items.length)
  // A service split into project cards is still one service here. The list and set tabs take
  // every card (hidden ones too — this is where a manager finds them).
  // Sets too: a set holds a project whether or not its card is hidden in the bar (the inbox, say).
  // Sets take every service, whatever its look (a DAQ screen beside an analysis set): only the map keeps to one look.
  const all = tab === 'sets' && allCards ? allCards.filter((c) => !c.builtin)
    : tab === 'map' && allCards ? allCards.filter((c) => !c.builtin && lookOf(c) === look) : groups.flatMap((b) => b.items)
  const services = [...new Map(all.map((s) => [s.name, s])).values()]
  // What is unfolded: a service (`svc`) shows what Manage sidebar shows for it and its admins.
  const [open, setOpen] = useState(() => new Set())
  const flip = (k) => setOpen((o) => { const n = new Set(o); if (n.has(k)) n.delete(k); else n.add(k); return n })
  const byName = Object.fromEntries(services.map((s) => [s.name, s]))
  const cardOf = (svc, proj) => all.find((c) => c.name === svc && c.project_card === proj)
  // A card that opens one project is named after it; the service's own name is then service_label (or none).
  const label = (svc) => { const s = byName[svc]; return !s ? svc : s.service_label ? s.service_label : (s.labels?.[lang] || s.label || s.name) }

  // svc -> [project] | null (failed)
  const [projects, setProjects] = useState({})
  const multi = services.filter((s) => s.multi_project).map((s) => s.name).join(',')
  const loadProjects = (svc) => launcher.get(`/services/${svc}/projects`)
    .then((r) => setProjects((p) => ({ ...p, [svc]: r.data || [] })))
    .catch(() => setProjects((p) => ({ ...p, [svc]: null })))
  useEffect(() => { for (const svc of multi ? multi.split(',') : []) loadProjects(svc) }, [multi])  // eslint-disable-line react-hooks/exhaustive-deps

  // New project, from the overview: one service's input open at a time.
  const [adding, setAdding] = useState(null)   // { svc, at (card), name, busy, err }
  const create = () => {
    const name = adding.name.trim()
    if (!name) return
    setAdding((a) => ({ ...a, busy: true, err: null }))
    launcher.post(`/services/${adding.svc}/projects`, { name })
      .then(() => { loadProjects(adding.svc); setAdding(null) })
      .catch((e) => setAdding((a) => ({ ...a, busy: false, err: errText(e) })))
  }

  const [sets, setSets] = useState(null)
  const [stored, setStored] = useState(false)
  const [dirty, setDirty] = useState(false)
  const [msg, setMsg] = useState(null)        // { tone, text }
  const take = (d) => { setSets(d.sets || []); setStored(!!d.stored); setDirty(false) }
  useEffect(() => {
    launcher.get('/share-sets').then((r) => take(r.data)).catch((e) => setMsg({ tone: 'bad', text: errText(e) }))
  }, [])

  // A set made from a template in one go: the projects it lacks are made, then joined.
  const [tpls, setTpls] = useState([])
  const [mk, setMk] = useState({ tpl: 0, name: '', hide: null })   // hide: services ticked, null = default
  // Ticked to start hidden: a service whose cards this account already hides, all of them (the inbox, say).
  // Ticked to start with: what the template keeps off the cover. Saved in the set (its `hidden`), and the
  // cover follows it; the set's own row below changes it later.
  const hideSet = mk.hide ?? new Set(tpls[mk.tpl]?.hidden || [])
  const loadTpls = () => launcher.get('/share-sets/templates').then((r) => setTpls(r.data || [])).catch(() => {})
  useEffect(() => { loadTpls() }, [sets])   // eslint-disable-line react-hooks/exhaustive-deps
  // A set's shape kept as a template (a manager's): { i, name } while its name is being asked for.
  const [asTpl, setAsTpl] = useState(null)
  const saveTpl = async (st) => {
    try {
      await launcher.post('/share-sets/templates', { name: asTpl.name.trim(), set: st.id || st.name })
      setAsTpl(null); loadTpls()
      notify(tr('p_share_tpl_saved', asTpl.name.trim()), 'ok')
    } catch (e) { notify(errText(e), 'bad') }
  }
  // A saved template removed: asked once in place (the template's own detail row).
  const [tplDel, setTplDel] = useState(false)
  const delTpl = async (t) => {
    setTplDel(false)
    try { await launcher.delete(`/share-sets/templates/${encodeURIComponent(t.name)}`); setMk((m) => ({ ...m, tpl: 0, hide: null })); loadTpls() }
    catch (e) { notify(errText(e), 'bad') }
  }
  // The set just made: scrolled to, and its title bar blinks once.
  const [flash, setFlash] = useState('')
  useEffect(() => {
    if (!flash) return
    const el = document.querySelector(`[data-set-name="${CSS.escape(flash)}"]`)
    el?.scrollIntoView({ behavior: 'smooth', block: 'start' })
    const t = setTimeout(() => setFlash(''), 1600)
    return () => clearTimeout(t)
  }, [flash, sets])
  const make = async () => {
    const t = tpls[mk.tpl]
    // An empty name is the template's.
    const name = mk.name.trim() || t.name
    try {
      const project = name.replace(/\s+/g, '_')     // each service's project is named after the set
      const r = await launcher.post('/share-sets/make', { name, project, services: t.services, hidden: t.services.filter((v) => hideSet.has(v)) })
      take(r.data)
      // The new project cards start hidden in this account's own bar where ticked.
      const hide = t.services.filter((v) => hideSet.has(v)).map((v) => `${v}/${project}`)
      if (hide.length) onHideCards?.(hide)
      setMsg({ tone: 'ok', text: tr('p_share_made', name, r.data.made.length, r.data.joined.length) })
      setMk({ ...mk, name: '', hide: null })
      setFlash(name)
      onChanged?.()
    } catch (e) { setMsg({ tone: 'bad', text: errText(e) }) }
  }

  // An MCP token bound to one set: an agent given it reads and writes that set's projects only.
  // Shown once, with the line that registers it in Claude Code. For whoever administers every project of
  // the set (a manager, or a project admin holding the whole set): the server says, by answering the list.
  const [tok, setTok] = useState(null)        // { i, write, made? }
  // The tokens bound to each set, by set id or name; a set missing here is not the viewer's to issue for.
  const [tokens, setTokens] = useState({})
  const setKeys = (sets || []).map((st) => st.id || st.name).join('|')
  const loadTokens = () => {
    Promise.all((sets || []).map((st) => launcher.get('/share-sets/mcp-tokens', { params: { set: st.id || st.name } })
      .then((r) => [st.id || st.name, r.data || []], () => null)))
      .then((rows) => setTokens(Object.fromEntries(rows.filter(Boolean))))
  }
  useEffect(loadTokens, [setKeys])  // eslint-disable-line react-hooks/exhaustive-deps
  const mayIssue = (st) => !!tokens[st.id || st.name]
  const boundTo = (st) => (tokens[st.id || st.name] || []).filter((t) => !t.revoked && !t.expired)
  const issueTok = async (st) => {
    try {
      const r = await launcher.post('/share-sets/mcp-tokens', { set: st.id || st.name, can_write: !!tok.write, days: 180 })
      setTok({ ...tok, made: r.data.token, client: r.data.client })
      loadTokens()
      // The sets may have been given their ids just now: take them, so the next save keeps them.
      launcher.get('/share-sets').then((x) => take(x.data)).catch(() => {})
    } catch (e) { setMsg({ tone: 'bad', text: errText(e) }) }
  }
  // The name the portal gave the token (lilak-<set>, numbered when taken): the same in MCP menu and the agent's prompt.
  const mcpLine = (st, token, client) => `claude mcp add --transport http --scope user ${client || `lilak-${st.name}`} ${window.location.origin}/mcp --header "Authorization: Bearer ${token}"`

  // What a set keeps off the cover: its own list, else (a set saved before sets had one) project_manager and inbox.
  const setHidden = (st) => new Set(Array.isArray(st.hidden) ? st.hidden : ['project_manager', 'inbox'])
  const edit = (fn) => { if (readOnly) return; setSets((old) => fn(structuredClone(old))); setDirty(true); setMsg(null) }
  const setOf = (svc, proj) => (sets || []).findIndex((s) => s.members?.[svc] === proj)

  // Every project of every rack service, as a card to click. A click picks it;
  // "move here" puts the picked ones in a set, "take out" leaves them in none.
  // A one-project service (GANIL DAQ, hv, elog) is one card, a member by "" — the service itself.
  const cards = services.flatMap((s) => (s.multi_project ? (projects[s.name] || [])
    .map((p) => ({ key: `${s.name}/${p.name}`, svc: s.name, proj: p.name, name: p.label || p.name, color: s.color }))
    : [{ key: s.name, svc: s.name, proj: '', name: label(s.name), color: s.color }]))
  const outside = cards.filter((c) => setOf(c.svc, c.proj) < 0)
  const [picked, setPicked] = useState(() => new Set())
  const pickedCards = cards.filter((c) => picked.has(c.key))
  // A set holds one project per service: a link to that service needs one place.
  const twoOfOne = new Set(pickedCards.map((c) => c.svc)).size < pickedCards.length
  const pickedInSet = pickedCards.some((c) => setOf(c.svc, c.proj) >= 0)
  const toggle = (k) => { if (readOnly) return; setMsg(null); setPicked((old) => { const n = new Set(old); if (n.has(k)) n.delete(k); else n.add(k); return n }) }
  const leave = (s, c) => { for (const t of s) if (t.members?.[c.svc] === c.proj) delete t.members[c.svc] }
  // Moving in a project of a service the set already holds pushes the old one out.
  const moveHere = (i, list = pickedCards) => {
    edit((s) => { for (const c of list) { leave(s, c); s[i].members = { ...s[i].members, [c.svc]: c.proj } } return s })
    setPicked(new Set())
  }
  const takeOut = (list = pickedCards) => { edit((s) => { for (const c of list) leave(s, c); return s }); setPicked(new Set()) }
  // Dragging carries the card under the mouse, and the other picked ones if it is
  // picked too. `at` is a set's index, or 'out' for the no-set panel.
  const dragged = useRef([])
  const [over, setOver] = useState(null)
  const drop = (at) => {
    const list = dragged.current
    dragged.current = []
    setOver(null)
    if (!list.some((c) => setOf(c.svc, c.proj) !== (at === 'out' ? -1 : at))) return
    if (at === 'out') { takeOut(list); return }
    if (new Set(list.map((c) => c.svc)).size < list.length) { setMsg({ tone: 'warn', text: tr('p_share_two_of_one') }); return }
    moveHere(at, list)
  }
  const zone = (at, panel) => (
    <div key={at} style={{ display: 'contents' }}
      onDragOver={(e) => { if (!dragged.current.length) return; e.preventDefault(); setOver(at) }}
      onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget)) setOver(null) }}
      onDrop={(e) => { e.preventDefault(); if (!readOnly) drop(at) }}>
      {panel}
    </div>
  )
  const zoneStyle = (at) => (over === at ? { outline: '2px solid var(--dock-info-text)', outlineOffset: -1 } : undefined)
  // A card's name is changed on the card: click the name, type, Enter (Esc drops it). The folder id stays.
  const [naming, setNaming] = useState(null)       // { key, v }
  const rename = async (c, v) => {
    setNaming(null)
    if (!v.trim() || v.trim() === c.name) return
    try { await launcher.put(`/services/${c.svc}/projects/${c.proj}/name`, { name: v.trim() }); loadProjects(c.svc); onChanged?.() }
    catch (e) { setMsg({ tone: 'bad', text: errText(e) }) }
  }
  // "Unify names": every card of a set as "<service> (<set>)". The first click only shows it on the
  // cards (old struck, new beside it); Apply saves, Cancel leaves the names as they were.
  const [unify, setUnify] = useState(null)          // the set index being previewed
  const unified = (st, c) => (c.proj ? `${label(c.svc)} (${st.name.trim()})` : c.name)
  const nameAll = async (st, inSet) => {
    setUnify(null)
    const todo = inSet.filter((c) => c.proj && unified(st, c) !== c.name)   // a one-project service has no project to name
    try {
      for (const c of todo) await launcher.put(`/services/${c.svc}/projects/${c.proj}/name`, { name: unified(st, c) })
      for (const v of new Set(todo.map((c) => c.svc))) loadProjects(v)
      if (todo.length) onChanged?.()
    } catch (e) { setMsg({ tone: 'bad', text: errText(e) }) }
  }
  const card = (c, to) => {                          // to: the name it would get (Unify names preview)
    const on = picked.has(c.key)
    const typing = naming?.key === c.key
    return (
      // Not a <button>: Firefox will not drag one.
      <div key={c.key} role="button" tabIndex={0} aria-pressed={on} draggable={!typing} onClick={() => typing || toggle(c.key)}
        onKeyDown={(e) => { if (typing) return; if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); toggle(c.key) } }}
        onDragStart={(e) => {
          dragged.current = on ? pickedCards : [c]
          e.dataTransfer.effectAllowed = 'move'
          e.dataTransfer.setData('text/plain', c.name)
        }}
        onDragEnd={() => { dragged.current = []; setOver(null) }}
        style={{ display: 'flex', alignItems: 'stretch', textAlign: 'left', padding: 0, minWidth: 130, cursor: 'grab',
          font: 'inherit', color: 'var(--dock-text-primary)',
          border: `1px solid ${on ? 'var(--dock-info-text)' : 'var(--dock-border-default)'}`,
          boxShadow: on ? 'inset 0 0 0 1px var(--dock-info-text)' : 'none',
          background: on ? 'var(--dock-info-bg)' : 'var(--dock-surface)' }}>
        <span style={{ width: 5, flex: 'none', background: c.color || 'var(--dock-border-strong)' }} />
        {/* The service's mark, as its sidebar card has it. */}
        <span style={{ display: 'flex', alignItems: 'center', paddingLeft: 8 }}>
          <Icon name={iconFor ? iconFor(c.svc, byName[c.svc]?.icon) : (byName[c.svc]?.icon || 'circle')} size={16}
            color={c.color || 'var(--dock-text-secondary)'} />
        </span>
        <span style={{ display: 'flex', flexDirection: 'column', padding: '4px 10px 4px 8px', lineHeight: 1.35 }}>
          <span style={{ color: 'var(--dock-text-secondary)', fontSize: 'var(--fs-small)' }}>{label(c.svc)}</span>
          {to !== undefined && to !== c.name
            ? <span><s style={{ color: 'var(--dock-text-secondary)' }}>{c.name}</s> → <b style={{ fontWeight: 600 }}>{to}</b></span>
            : typing
            // Drawn in the name's own place and size (its width taken when the edit began, the
            // edge inside): the card does not change size while you type.
            ? <input autoFocus value={naming.v} aria-label={label(c.svc)}
                style={{ display: 'block', width: naming.w, height: naming.h, minHeight: 0, minWidth: 0, boxSizing: 'border-box', margin: 0, padding: '0 2px',
                  font: 'inherit', lineHeight: 'inherit', color: 'inherit', background: 'var(--dock-surface)',
                  border: 0, outline: 'none', boxShadow: 'inset 0 0 0 1px var(--dock-info-text)', borderRadius: 0 }}
                onDoubleClick={(e) => e.stopPropagation()}
                onClick={(e) => e.stopPropagation()}
                onChange={(e) => setNaming({ key: c.key, v: e.target.value })}
                onKeyDown={(e) => { e.stopPropagation(); if (e.key === 'Enter' && !e.nativeEvent.isComposing) { e.currentTarget.dataset.cancel = '1'; rename(c, naming.v) } if (e.key === 'Escape') { e.currentTarget.dataset.cancel = '1'; setNaming(null) } }}
                onBlur={(e) => e.currentTarget.dataset.cancel || rename(c, naming.v)} />
            : <span title={readOnly || !c.proj ? undefined : tr('p_share_click_rename')} style={readOnly || !c.proj ? undefined : { cursor: 'text' }}
                onDoubleClick={readOnly || !c.proj ? undefined : (e) => { e.stopPropagation(); setNaming({ key: c.key, v: c.name, w: e.currentTarget.getBoundingClientRect().width, h: e.currentTarget.getBoundingClientRect().height }) }}>{c.name}</span>}
        </span>
      </div>
    )
  }

  // Every change saves itself, a moment after the last one (the name box types).
  // The answer does not replace `sets`: you may have typed on since it left.
  const latest = useRef(sets)
  latest.current = sets
  useEffect(() => {
    if (!dirty) return
    const sent = sets
    const t = setTimeout(() => launcher.put('/share-sets', { sets: sent })
      .then(() => { setStored(true); if (latest.current === sent) setDirty(false); setMsg({ tone: 'ok', text: tr('p_share_saved') }); onChanged?.() })
      .catch((e) => setMsg({ tone: 'bad', text: errText(e) })), 600)
    return () => clearTimeout(t)
  }, [sets, dirty])
  // Leaving the tab inside that moment must not lose the last move.
  const unsaved = useRef(false)
  unsaved.current = dirty
  useEffect(() => () => {
    if (unsaved.current) launcher.put('/share-sets', { sets: latest.current }).catch(() => {})
  }, [])

  const reset = () => launcher.delete('/share-sets')
    .then((r) => { take(r.data); setMsg({ tone: 'ok', text: tr('p_share_reset_done') }) })
    .catch((e) => setMsg({ tone: 'bad', text: errText(e) }))

  const slot = twoOfOne ? { tone: 'warn', text: tr('p_share_two_of_one') }
    : msg || (picked.size ? { text: tr('p_share_picked', picked.size) } : { tone: 'hint', text: tr('p_share_pick_hint') })
  // One list with the sidebar: its groups in its order, a set's panel where its group stands and a
  // group that is no set as an unlinked panel; a set with no group in sight (hidden, just added) after.
  const entries = (() => {
    if (onlySet) return (sets || []).map((_, i) => ({ i }))
    const out = [], used = new Set()
    for (const g of sideGroups) {
      if (g.loose || g.fixed) continue
      const i = g.share_set ? (sets || []).findIndex((s) => s.name === g.share_set) : -1
      if (i >= 0) { if (!used.has(i)) { used.add(i); out.push({ i }) } }
      // An empty group (no card it holds is shown) is not in the sidebar either.
      else if (!g.share_set && (g.members || []).some((k) => (allCards || []).some((c) => cardKey(c) === k && !c.hidden))) out.push({ g })
    }
    ;(sets || []).forEach((_, i) => { if (!used.has(i)) out.push({ i }) })
    return out
  })()
  // The shared groups as stored: only one of those can be linked (an account's own copy in its
  // layout gives way to the set's group by itself, ProjectsPage's fixedIds).
  const [shared, setShared] = useState([])
  const loadShared = () => launcher.get('/service-groups').then((r) => setShared(r.data || [])).catch(() => {})
  useEffect(() => { if (tab === 'sets' && !readOnly && !onlySet) loadShared() }, [tab, readOnly, onlySet])  // eslint-disable-line react-hooks/exhaustive-deps
  // A group's cards as set members: a project card is its project, a service card its main project
  // (or "" for a one-project service). Portal tools (@…), a service with no main project and a
  // second project of one service (a set holds one per service) cannot join: they are said.
  const linkOf = (g) => {
    const members = {}, skipped = []
    for (const k of g.members || []) {
      const c = (allCards || []).find((x) => cardKey(x) === k)
      const proj = c && (c.project_card || (c.multi_project ? (c.link_project || c.entry_project || '') : ''))
      if (!c || c.builtin || (c.multi_project && !proj) || c.name in members) { skipped.push(c?.label || k); continue }
      members[c.name] = proj
    }
    return { members, skipped }
  }
  const [linking, setLinking] = useState(null)      // the group id whose link is being asked
  const link = async (g) => {
    setLinking(null)
    const { members } = linkOf(g)
    const name = (g.name || '').trim()
    if ((sets || []).some((s) => s.name === name)) { setMsg({ tone: 'bad', text: tr('p_sg_link_dup', name) }); return }
    try {
      // The group is marked first, so the new set's sync adopts it (same id, place and order)
      // instead of making a second group; unmarked again if the set is refused.
      await launcher.put(`/admin/service-groups/${g.id}`, { share_set: name })
      try { take((await launcher.put('/share-sets', { sets: [...(sets || []), { name, members }] })).data) }
      catch (e) { await launcher.put(`/admin/service-groups/${g.id}`, { share_set: '' }).catch(() => {}); throw e }
      loadShared(); onChanged?.(); setFlash(name)
      setMsg({ tone: 'ok', text: tr('p_sg_linked', name) })
    } catch (e) { setMsg({ tone: 'bad', text: errText(e) }) }
  }
  const plainGroup = (g) => {
    const mine = shared.find((x) => x.id === g.id && !x.share_set)   // the stored group, when it is one
    const cardsOf = (g.members || []).map((k) => (allCards || []).find((x) => cardKey(x) === k)).filter(Boolean)
    const ask = linking === g.id && mine && linkOf(mine)
    return (
      <Panel key={`g:${g.id}`} title={g.label || g.name} hint={tr('p_sg_unlinked')} bare fold data-set-name={g.name}>
        <Row className="sub">{tr('p_sg_unlinked_explain')}</Row>
        <Row style={{ flexWrap: 'wrap', gap: 10, height: 'auto', paddingTop: 6, paddingBottom: 6 }}>
          {cardsOf.length ? cardsOf.map((c) => (
            <span key={cardKey(c)} style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
              <Tile small icon={iconFor ? iconFor(c.name, c.icon) : (c.icon || 'circle')} color={c.color} look={lookOf(c)} />
              {c.label || c.name}
            </span>
          )) : <span className="sub">{tr('p_share_empty')}</span>}
        </Row>
        {!readOnly && (ask ? (
          <Row style={{ background: 'var(--dock-info-bg)', flexWrap: 'wrap', gap: 6, height: 'auto', paddingTop: 6, paddingBottom: 6 }}>
            <span style={{ flex: '1 1 320px' }}>
              {tr('p_sg_link_ask', g.name, Object.keys(ask.members).length)}
              {ask.skipped.length > 0 && <> {tr('p_sg_link_skipped', ask.skipped.join(', '))}</>}
            </span>
            <button type="button" disabled={!Object.keys(ask.members).length} onClick={() => link(mine)}>{tr('p_sg_link_yes')}</button>
            <button type="button" onClick={() => setLinking(null)}>{tr('p_cancel')}</button>
          </Row>
        ) : (
          <Row>
            <span className="sub" style={{ flex: 1 }}>{mine ? '' : tr('p_sg_link_personal')}</span>
            <button type="button" disabled={!mine || dirty} title={dirty ? tr('p_share_tok_save_first') : undefined}
              onClick={() => setLinking(g.id)}>{tr('p_sg_link')}</button>
          </Row>
        ))}
      </Panel>
    )
  }
  const TWO = { gridTemplateColumns: 'minmax(140px, 200px) 1fr' }
  const onlyId = useRef(null)          // onlySet's set, held by id once found (see the sets' map)
  // In a group's settings (onlySet) nothing is put above the panel — the page must not move under the
  // pointer. A save says nothing; a problem goes to the page's own status line at its foot.
  useEffect(() => { if (onlySet && msg && msg.tone === 'bad') notify(msg.text, 'bad') }, [msg])   // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (onlySet && twoOfOne) notify(tr('p_share_two_of_one'), 'warn') }, [twoOfOne])   // eslint-disable-line react-hooks/exhaustive-deps
  // The MCP page (Settings → MCP), with one token opened there when it is named.
  const goMcp = (id) => {
    try { if (id != null) sessionStorage.setItem('portal.mcpToken', String(id)) } catch { /* private window */ }
    window.dispatchEvent(new CustomEvent('portal:open-settings', { detail: 'mcp' }))
  }
  // The state column is as wide as its button ("● 실행 중 →"), so it never runs into the set's name.
  const MAP_COLS = { gridTemplateColumns: 'minmax(120px, 1.2fr) minmax(100px, 1fr) 56px max-content minmax(90px, 1fr)', columnGap: 12 }

  return (
    <>
      {/* Service by service, not by sidebar group: one list, each service with all
          its projects. A service split into project cards is listed whole. */}
      {tab === 'map' && [{ g: null, items: services.map((s) => (s.project_card ? { ...s, project_card: null } : s)) }].map(({ g, items }) => {
        const nproj = items.reduce((n, s) => n + (s.multi_project && !s.project_card ? (s.projects_count || 0) : 1), 0)
        return (
          <Panel key={g?.id || '@all'} title={g?.name || tr(LOOK_TITLE[look])}
            hint={tr('p_map_band_hint', new Set(items.map((s) => s.name)).size, nproj)} bare>
            <Row className="cols head" style={MAP_COLS}>
              <span>{tr('p_map_col_service')}</span><span>{tr('p_map_col_project')}</span>
              <span>{tr('p_map_col_main')}</span><span>{tr('p_map_col_state')}</span><span>{tr('p_map_col_set')}</span>
            </Row>
            {items.flatMap((s) => {
              const all = projects[s.name]
              const list = s.project_card && all ? all.filter((p) => p.name === s.project_card) : all
              const at = keyOf(s)
              const head = (
                <span style={{ display: 'flex', alignItems: 'stretch', gap: 7, minWidth: 0, alignSelf: 'stretch' }}>
                  {/* The whole cell up to "+" is the way into the service's settings. */}
                  <span className={readOnly ? undefined : 'pl-rsvc'} role={readOnly ? undefined : 'button'} tabIndex={readOnly ? undefined : 0}
                    style={{ flex: 1, minWidth: 0, display: 'flex', alignItems: 'center', gap: 7 }}
                    onClick={readOnly ? undefined : () => openSvc(s.name)}
                    onKeyDown={readOnly ? undefined : (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); openSvc(s.name) } }}>
                    {/* Its mark, as Install services shows it (a square of its colour before it has one). */}
                    {s.icon ? <Icon name={s.icon} size={18} weight="fill" color={s.color || 'var(--dock-text-primary)'} style={{ flex: 'none' }} />
                      : <Swatch color={s.color} />}
                    <span style={{ overflowWrap: 'anywhere' }}>{label(s.name)}</span>
                    {s.hidden && <Pill>{tr('p_map_hidden')}</Pill>}
                  </span>
                  {s.multi_project && (
                    <button type="button" className="set-plain" title={tr('p_map_new_project')}
                      onClick={() => setAdding(adding?.at === at ? null : { svc: s.name, at, name: '' })}
                      style={{ alignSelf: 'center', flex: 'none', padding: '0 6px', font: 'inherit', cursor: 'pointer', lineHeight: 1.4,
                        border: '1px solid var(--dock-border-default)', background: adding?.at === at ? 'var(--dock-info-bg)' : 'var(--dock-surface)',
                        color: 'var(--dock-text-secondary)' }}>+</button>
                  )}
                </span>
              )
              const addRow = adding?.at === at && (
                <Row key={`${at}/+`} className="cols" style={MAP_COLS}>
                  <span />
                  <span style={{ gridColumn: '2 / -1', display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
                    <input autoFocus value={adding.name} placeholder={tr('p_map_new_project_name')}
                      onChange={(e) => { const v = e.target.value; setAdding((a) => ({ ...a, name: v })) }}
                      onKeyDown={(e) => { if (e.key === 'Enter') create(); if (e.key === 'Escape') setAdding(null) }} />
                    <button type="button" disabled={!adding.name.trim() || adding.busy} onClick={create}>{tr('portal_proj_create')}</button>
                    <button type="button" onClick={() => setAdding(null)}>{tr('p_cancel')}</button>
                    {adding.err && <Pill tone="bad">{adding.err}</Pill>}
                  </span>
                </Row>
              )
              const unfolded = open.has(s.name) && (
                // Not a table row (.cols is one fixed height): the open panel grows with what it holds.
                <Row key={`${at}/@`} style={{ display: 'block', height: 'auto', padding: '8px 12px 12px' }}>
                  <div style={{ minWidth: 0 }}>
                    {s.multi_project ? <ServiceProjects service={s} canManage manage onChanged={() => { loadProjects(s.name); onChanged?.() }}
                      onSettings={() => document.querySelector(`[data-svc-manage="${CSS.escape(s.name)}"]`)?.scrollIntoView({ block: 'start', behavior: 'smooth' })} />
                      : <ServiceSingle service={s} canManage manage onChanged={onChanged} />}
                    <AdminEditor scopes={[{ svc: s.name, proj: '' }]} />
                    <div data-svc-manage={s.name}>
                    <ServiceManagePanel service={'service_label' in s ? { ...s, label: s.service_label, labels: s.service_labels } : s}
                      onChanged={onChanged} />
                    </div>
                  </div>
                </Row>
              )
              const note = !s.multi_project ? tr('p_map_single') : list === undefined ? '…'
                : list === null ? tr('p_map_load_failed') : list.length === 0 ? tr('p_map_no_projects') : null
              if (note) {
                return [(
                  <Row key={at} className="cols" style={MAP_COLS}>
                    {head}<span className="sub">{note}</span><span /><span /><span />
                  </Row>
                ), unfolded, addRow]
              }
              return [...list.map((p, n) => {
                const k = setOf(s.name, p.name)
                const pk = `${s.name}/${p.name}`
                return [(
                  <Row key={pk} className="cols" style={MAP_COLS}>
                    {n === 0 ? head : <span />}
                    {/* a project's admins are set in the whole Manage view now, not unfolded here */}
                    <span style={{ overflowWrap: 'anywhere', display: 'flex', alignItems: 'center', gap: 5 }}>{p.label || p.name}</span>
                    <span>{p.name === s.link_project ? tr('p_map_main') : ''}</span>
                    {/* The state doubles as the way in: it opens this project of this service. */}
                    <button type="button" className="set-plain" disabled={!onGo} title={tr('p_map_go')}
                      onClick={() => onGo?.(cardOf(s.name, p.name) || s, p.name)}
                      style={{ display: 'flex', alignItems: 'center', gap: 5, justifySelf: 'start', padding: '1px 7px', font: 'inherit',
                        cursor: onGo ? 'pointer' : 'default', border: '1px solid var(--dock-border-default)', background: 'var(--dock-surface)' }}>
                      <span style={{ width: 6, height: 6, borderRadius: 3, flex: 'none',
                        background: p.running ? 'var(--dock-success-text, #15803d)' : 'var(--dock-border-strong)' }} />
                      <span className="sub">{p.running ? tr('p_map_on') : tr('p_map_off')}</span>
                      <span className="sub">→</span>
                    </button>
                    <span>{k >= 0 ? <Pill tone="ok">{sets[k].name}</Pill> : <span className="sub">—</span>}</span>
                  </Row>
                ), n === 0 && unfolded]
              }), addRow]
            })}
          </Panel>
        )
      })}

      {tab === 'sets' && <>
      {!onlySet && <>
      <Panel title={tr('p_share_sets')} hint={stored ? tr('p_share_stored') : tr('p_share_default')} bare
        right={(
          !readOnly && <span style={{ display: 'flex', gap: 6 }}>
            <button type="button" onClick={() => edit((s) => [...s, { name: tr('p_share_new_name', s.length + 1), members: {} }])}>
              {tr('p_share_add_set')}
            </button>
            {stored && <button type="button" onClick={reset}>{tr('p_share_reset')}</button>}
          </span>
        )}>
        <Row className="sub">{tr('p_share_explain')}</Row>
        <Row style={{ flexWrap: 'nowrap' }}>
          {/* One slot for what is being said here, two lines tall from the start, so a
              message arriving never moves the panels below. A click on a card clears it. */}
          <span style={{ flex: 1, minWidth: 0, height: '2.8em', lineHeight: 1.4, display: 'flex', alignItems: 'center', color: SLOT_TONE[slot.tone] }}>
            <span title={slot.text} style={{ display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical', overflow: 'hidden' }}>{slot.text}</span>
          </span>
          {!readOnly && <>
            <button type="button" disabled={!pickedInSet} onClick={() => takeOut()}>{tr('p_share_take_out')}</button>
            <button type="button" disabled={!picked.size} onClick={() => setPicked(new Set())}>{tr('p_share_clear')}</button>
          </>}
        </Row>
      </Panel>

      <Panel title={tr('p_share_tpl')} bare>
        <Row className="sub">{tr('p_share_tpl_explain')}</Row>
        <Row style={{ gap: 6, flexWrap: 'wrap' }}>
          {/* Buttons, not a <select>: in the portal frame a native menu swallowed the next click. */}
          {tpls.map((t, k) => {
            const on = mk.tpl === k
            // A tile like the set cards: picked = the same blue as a picked card. `set-plain` keeps the
            // panel's outlined-button rule off it.
            return (
              <button key={k} type="button" className="set-plain" aria-pressed={on} onClick={() => setMk({ ...mk, tpl: k })}
                style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-start', gap: 1, padding: '5px 12px', minWidth: 120,
                  font: 'inherit', textAlign: 'left', cursor: 'pointer', color: 'var(--dock-text-primary)',
                  border: `1px solid ${on ? 'var(--dock-info-text)' : 'var(--dock-border-default)'}`,
                  boxShadow: on ? 'inset 0 0 0 1px var(--dock-info-text)' : 'none',
                  background: on ? 'var(--dock-info-bg)' : 'var(--dock-surface)' }}>
                <span>{t.name}</span>
                <span style={{ color: 'var(--dock-text-secondary)', fontSize: 'var(--fs-small)' }}>{tr('p_share_tpl_n', t.services.length)}{t.saved ? ` · ${tr('p_share_tpl_mine')}` : ''}</span>
              </button>
            )
          })}
        </Row>
        <Row style={{ gap: 6, flexWrap: 'wrap' }}>
          <input placeholder={tr('p_share_tpl_name_ph', tpls[mk.tpl]?.name || '')} style={{ flex: '1 1 260px', maxWidth: 380 }} aria-label={tr('p_share_tpl_name')} value={mk.name}
            onChange={(e) => setMk({ ...mk, name: e.target.value })} />
          <button type="button" disabled={!tpls[mk.tpl] || dirty} title={dirty ? tr('p_share_tpl_save_first') : undefined} onClick={make}>{tr('p_share_tpl_make')}</button>
        </Row>
        {tpls[mk.tpl] && (
          <Row className="sub" style={{ flexWrap: 'wrap', gap: 6, height: 'auto', paddingTop: 6, paddingBottom: 6 }}>
            {tpls[mk.tpl].services.map((v) => (
              <label key={v} title={tr('p_share_tpl_hide_hint')} style={{ display: 'inline-flex', alignItems: 'center', gap: 4, padding: '1px 7px',
                border: '1px solid var(--dock-border-default)', background: hideSet.has(v) ? 'var(--dock-surface-sunken, transparent)' : 'var(--dock-surface)',
                color: hideSet.has(v) ? 'var(--dock-text-tertiary, var(--dock-text-secondary))' : 'var(--dock-text-primary)', cursor: readOnly ? 'default' : 'pointer' }}>
                {!readOnly && <input type="checkbox" checked={hideSet.has(v)}
                  onChange={() => setMk((m) => { const n = new Set(m.hide ?? hideSet); if (n.has(v)) n.delete(v); else n.add(v); return { ...m, hide: n } })} />}
                {label(v)}{hideSet.has(v) ? ` · ${tr('p_share_tpl_hidden')}` : ''}
              </label>
            ))}
            {/* Named by the template but not on this portal: said, so a set made without it is not a surprise. */}
            {/* A saved template (from a set) can go again; a built-in one cannot. */}
            {tpls[mk.tpl].saved && !readOnly && (tplDel
              ? <span style={{ display: 'inline-flex', gap: 6, alignItems: 'center', marginLeft: 'auto' }}>
                  {tr('p_share_tpl_del_ask', tpls[mk.tpl].name)}
                  <button type="button" onClick={() => delTpl(tpls[mk.tpl])}>{tr('p_share_tpl_del')}</button>
                  <button type="button" onClick={() => setTplDel(false)}>{tr('p_cancel')}</button>
                </span>
              : <button type="button" style={{ marginLeft: 'auto' }} onClick={() => setTplDel(true)}>{tr('p_share_tpl_del')}</button>)}
            {(tpls[mk.tpl].missing || []).map((v) => (
              <span key={v} title={tr('p_share_tpl_missing_hint')} style={{ display: 'inline-flex', alignItems: 'center', gap: 4, padding: '1px 7px',
                border: '1px dashed var(--dock-border-strong)', color: 'var(--dock-text-secondary)' }}>
                {v.replace(/_/g, ' ')} · {tr('p_share_tpl_missing')}
              </span>
            ))}
          </Row>
        )}
      </Panel>
      </>}

      {entries.map((e) => (e.g ? plainGroup(e.g) : ((st, i) => {
        // The set found first (by id or name) is held by its id: renaming it in its own Name box
        // must not lose the panel being typed in.
        if (onlySet) {
          if (onlyId.current == null && (st.id === onlySet || st.name === onlySet)) onlyId.current = st.id ?? `#${i}`
          if (onlyId.current !== (st.id ?? `#${i}`)) return null
        }
        const inSet = cards.filter((c) => st.members?.[c.svc] === c.proj)
        return (
          zone(i, <Panel title={st.name} hint={tr('p_share_n', inSet.length)} bare fold style={zoneStyle(i)}
            data-set-name={st.name} className={`rk-setp${flash === st.name ? ' set-flash' : ''}`}
            right={(
              <span style={{ display: 'flex', gap: 6, flexWrap: 'wrap', justifyContent: 'flex-end' }}>
                {/* The set's sidebar group follows it on its own (service_groups.sync_set_groups). */}
                {!readOnly && <>
                  <button type="button" disabled={!picked.size || twoOfOne} onClick={() => moveHere(i)}>{tr('p_share_move_here')}</button>
                  {inSet.length > 0 && <button type="button" disabled={!st.name.trim()} title={tr('p_share_click_rename')}
                    aria-pressed={unify === i} onClick={() => setUnify(unify === i ? null : i)}>{tr('p_share_name_all')}</button>}
                  <button type="button" onClick={() => edit((s) => s.filter((_, k) => k !== i))}>{tr('p_share_delete_set')}</button>
                  <button type="button" disabled={dirty || !st.name.trim()} title={dirty ? tr('p_share_tok_save_first') : tr('p_share_as_tpl_hint')}
                    aria-pressed={asTpl?.i === i} onClick={() => setAsTpl(asTpl?.i === i ? null : { i, name: st.name })}>{tr('p_share_as_tpl')}</button>
                </>}
                {/* To the MCP page (a manager's); a new token is made from the tokens' own line below. */}
                {!readOnly && <button type="button" title={tr('p_share_mcp_go')} onClick={() => goMcp()}>{tr('p_share_mcp')}</button>}
              </span>
            )}>
            {Object.keys(st.members || {}).length > 0 && (
              <Row className="sub" style={{ flexWrap: 'wrap', gap: 6, height: 'auto', paddingTop: 4, paddingBottom: 4 }}>
                <span title={tr('p_share_hidden_hint')}>{tr('p_share_hidden')}</span>
                {Object.keys(st.members).map((v) => {
                  const hid = setHidden(st).has(v)
                  return (
                    <label key={v} style={{ display: 'inline-flex', alignItems: 'center', gap: 4, padding: '1px 7px',
                      border: '1px solid var(--dock-border-default)', cursor: readOnly ? 'default' : 'pointer',
                      color: hid ? 'var(--dock-text-tertiary, var(--dock-text-secondary))' : 'var(--dock-text-primary)' }}>
                      {!readOnly && <input type="checkbox" checked={hid} onChange={() => edit((all) => {
                        const n = setHidden(all[i]); if (n.has(v)) n.delete(v); else n.add(v)
                        all[i].hidden = [...n].sort(); return all
                      })} />}
                      {label(v)}
                    </label>
                  )
                })}
              </Row>
            )}
            {mayIssue(st) && (
              <Row className="sub" style={{ display: 'block', height: 'auto', paddingTop: 4, paddingBottom: 4 }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                  <span style={{ flex: 1 }}>{tr('p_share_tok_bound')}</span>
                  <button type="button" disabled={dirty} title={dirty ? tr('p_share_tok_save_first') : undefined}
                    onClick={() => setTok(tok?.i === i ? null : { i, write: true })}>{tr('p_share_tok_new')}</button>
                </div>
                {/* One token a line; a manager's opens that token on the MCP page. */}
                {boundTo(st).length ? boundTo(st).map((t) => {
                  const line = <><span style={fieldChip} title={t.name}>{t.client || t.name}</span> · {t.can_write ? tr('p_mcp_write') : tr('p_mcp_read')} · {tr('p_mcp_used')} {t.last_used_at
                    ? new Date(`${t.last_used_at}Z`).toLocaleString('sv').slice(0, 16) : tr('p_mcp_never')}</>
                  return readOnly
                    ? <div key={t.id} style={{ padding: '2px 0' }}>{line}</div>
                    : <button key={t.id} type="button" className="set-plain" title={tr('p_share_mcp_go')} onClick={() => goMcp(t.id)}
                        style={{ display: 'block', width: '100%', textAlign: 'left', padding: '2px 0', font: 'inherit', color: 'inherit', background: 'none', border: 0, cursor: 'pointer' }}>{line}</button>
                }) : <div style={{ padding: '2px 0' }}>{tr('p_share_tok_none')}</div>}
              </Row>
            )}
            {asTpl?.i === i && (
              <Row style={{ background: 'var(--dock-info-bg)', flexWrap: 'wrap', gap: 6 }}>
                <span style={{ flex: '1 1 260px' }}>{tr('p_share_as_tpl_explain', st.name)}</span>
                <input value={asTpl.name} aria-label={tr('p_share_as_tpl')} style={{ flex: '0 1 200px' }}
                  onChange={(e) => setAsTpl({ ...asTpl, name: e.target.value })}
                  onKeyDown={(e) => { if (e.key === 'Enter' && !e.nativeEvent.isComposing && asTpl.name.trim()) saveTpl(st) }} />
                <button type="button" disabled={!asTpl.name.trim()} onClick={() => saveTpl(st)}>{tr('p_share_as_tpl_save')}</button>
                <button type="button" onClick={() => setAsTpl(null)}>{tr('p_cancel')}</button>
              </Row>
            )}
            {tok?.i === i && (
              <Row style={{ background: 'var(--dock-info-bg)', flexWrap: 'wrap', gap: 6 }}>
                {tok.made ? <>
                  <span style={{ flex: '1 1 100%' }}>{tr('p_share_tok_once')}</span>
                  <input readOnly value={mcpLine(st, tok.made, tok.client)} onFocus={(e) => e.target.select()} aria-label={tr('p_share_tok')}
                    style={{ flex: '1 1 320px', fontFamily: 'var(--font-mono)' }} />
                  <button type="button" onClick={() => copyText(mcpLine(st, tok.made, tok.client))
                    .then((ok) => setMsg({ tone: ok ? 'ok' : 'bad', text: tr(ok ? 'p_mcp_copied' : 'p_mcp_copy_failed') }))}>
                    {tr('p_mcp_copy')}</button>
                  <button type="button" onClick={() => setTok(null)}>{tr('p_mcp_done')}</button>
                </> : <>
                  <span style={{ flex: '1 1 260px' }}>{tr('p_share_tok_explain', st.name)}</span>
                  <label><input type="checkbox" checked={tok.write} onChange={(e) => setTok({ ...tok, write: e.target.checked })} /> {tr('p_mcp_write')}</label>
                  <button type="button" onClick={() => issueTok(st)}>{tr('p_mcp_issue')}</button>
                  <button type="button" onClick={() => setTok(null)}>{tr('p_cancel')}</button>
                </>}
              </Row>
            )}
            <Row className="cols" style={TWO}>
              <span className="sub">{tr('p_share_name')}</span>
              <SetName name={st.name} readOnly={readOnly} onSave={(v) => edit((s) => { s[i].name = v; return s })} />
            </Row>
            <Row>{inSet.length ? inSet.map((c) => card(c, unify === i ? unified(st, c) : undefined)) : <span className="sub">{tr('p_share_empty')}</span>}</Row>
            {unify === i && (() => {
              const n = inSet.filter((c) => unified(st, c) !== c.name).length
              return (
                <Row style={{ background: 'var(--dock-info-bg)', gap: 6 }}>
                  <span style={{ flex: 1 }}>{n ? tr('p_share_unify_ask', n, st.name.trim()) : tr('p_share_unify_none')}</span>
                  {n > 0 && <button type="button" onClick={() => nameAll(st, inSet)}>{tr('p_share_unify_apply')}</button>}
                  <button type="button" onClick={() => setUnify(null)}>{tr('p_cancel')}</button>
                </Row>
              )
            })()}
            {/* Admins of every project in the set at once (one per row of a set: n/all). */}
            {/* A project admin sees this on the sets that are wholly theirs (the API decides). */}
            {st.id && Object.keys(st.members || {}).length > 0 && (
              <AdminEditor key={`${st.id}:${JSON.stringify(st.members)}`} setKey={st.id}
                scopes={Object.entries(st.members).map(([svc, proj]) => ({ svc, proj }))} />
            )}
          </Panel>)
        )
      })(sets[e.i], e.i)))}

      {!onlySet && zone('out', <Panel title={tr('p_share_outside')} hint={tr('p_share_n', outside.length)} bare fold style={zoneStyle('out')}>
        <Row>{outside.length ? outside.map((c) => card(c)) : <span className="sub">{tr('p_share_empty')}</span>}</Row>
      </Panel>)}
      </>}
    </>
  )
}
