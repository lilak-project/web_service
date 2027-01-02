import { Fragment, useEffect, useRef, useState } from 'react'
import { Button, tr } from 'lilak-ui'
import { launcher, errText } from '../../api'
import { useLang } from '../../context/LangContext'
import { Panel, Field, FieldActions, Pill, fieldInput, fieldMuted } from './Field'
import { notify } from './settingsMsg'
import SyncPanel from './SyncPanel'
import { IssueSync } from './FeedbackView'
import { tunnelUrl } from './mapRules.js'

/** From a service's screen: the Sync menu, with that service's (or project's) settings open. */
let focus = ''
let toIssues = false
export function openSyncMenu(svc, proj = '') {
  focus = proj ? `${svc}/${proj}` : `${svc}/`
  window.dispatchEvent(new CustomEvent('portal:open-settings', { detail: 'sync' }))
}

/** The same menu at its issue link. */
export function openIssueSync() {
  toIssues = true
  window.dispatchEvent(new CustomEvent('portal:open-settings', { detail: 'sync' }))
}

/**
 * SyncAll — every service's link to another portal, in one place (Settings → Sync).
 *
 * The service's own panel (manage mode) still links one service or one project;
 * this asks one main for all of them at once (one pin), approves another
 * server's whole request at once, and syncs every link now.
 *
 * A link's first sync never costs this server its data: a main with nothing
 * there is given this server's copy, and anything replaced is zipped to
 * data/_backups first.
 */
const mono = { fontFamily: 'var(--font-mono)' }

export default function SyncAll() {
  const { lang } = useLang()
  const [rows, setRows] = useState(null)
  const [asked, setAsked] = useState([])
  const [url, setUrl] = useState('')
  const [live, setLive] = useState(true)
  const [pick, setPick] = useState(null)        // services ticked; null = every one not linked yet
  const [sent, setSent] = useState(null)        // { pin, results } of the last request
  const [allowTwo, setAllowTwo] = useState(true)
  const flash = (m, tone) => notify(m, tone)
  const err = (e) => flash(e?.response?.data?.detail || String(e), 'bad')

  const load = () => launcher.get('/admin/sync-all').then((r) => setRows(r.data)).catch(err)
  const loadAsked = () => launcher.get('/admin/sync-all/requests').then((r) => setAsked(r.data)).catch(() => {})
  useEffect(() => { load(); loadAsked() }, [])

  // While anything is moving (a sync running, a request waiting on main): look again.
  const moving = (rows || []).some((r) => r.busy || r.pending.some((p) => p.status === 'pending')
    || r.links.some((l) => l.busy))
  useEffect(() => {
    const a = moving ? setInterval(load, 4000) : null
    const b = setInterval(loadAsked, 10000)
    return () => { clearInterval(a); clearInterval(b) }
  }, [moving])  // eslint-disable-line react-hooks/exhaustive-deps

  if (!rows) return <div className="set-msg">…</div>

  const free = rows.filter((r) => !r.role && !r.split && !r.rooms)      // rooms: linked one by one
  const chosen = pick ?? new Set(free.map((r) => r.svc))
  const toggle = (svc) => setPick(() => {
    const n = new Set(chosen); n.has(svc) ? n.delete(svc) : n.add(svc); return n
  })
  const subs = rows.filter((r) => r.role === 'sub' || r.links.some((l) => l.role === 'sub'))

  async function request() {
    try {
      const { data } = await launcher.post('/admin/sync-all/request',
        { url: url.trim(), live, services: [...chosen] })
      setSent(data); setPick(new Set())   // sent: tick nothing again until the next pick
      const bad = data.results.filter((x) => !x.ok).length
      flash(tr('p_sa_sent', data.results.length - bad, data.pin), bad ? 'warn' : 'ok')
      load()
    } catch (e) { err(e) }
  }
  async function runAll() {
    try {
      const { data } = await launcher.post('/admin/sync-all/run')
      flash(tr('p_sa_started', data.started.filter((x) => x.job_id).length), 'ok')
      setTimeout(load, 500)
    } catch (e) { err(e) }
  }
  async function decide(g, action) {
    try {
      const { data } = await launcher.post('/admin/sync-all/requests/decide',
        { batch: g.batch, action, accept_push: allowTwo })
      const bad = data.results.filter((x) => !x.ok)
      flash(bad.length ? bad.map((x) => `${x.svc}: ${x.error}`).join(' · ')
        : (action === 'approve' ? tr('p_sa_approved', data.results.length) : tr('p_rejected')),
      bad.length ? 'warn' : 'ok')
      loadAsked(); load()
    } catch (e) { err(e) }
  }

  const state = (r) => {
    if (r.role === 'main') return <Pill tone="ok">main{r.accept_push ? ' ⇄' : ''}</Pill>
    if (r.role === 'sub') return <Pill tone={r.last_error ? 'bad' : 'ok'}>sub{r.two_way ? ' ⇄' : ' ←'}</Pill>
    const p = r.pending.find((x) => x.status === 'pending')
    if (p) return <Pill tone="warn">{tr('p_waiting')}</Pill>
    if (r.split) return <Pill>{tr('p_sl_was_split', r.split)}</Pill>
    return <Pill>{tr('p_off')}</Pill>
  }

  return (
    <>
      <Tunnels />
      <Groups />
      <Links rows={rows} reload={load} />
      <Others />
      <Panel title={tr('p_sa_requests')} hint={asked.length ? String(asked.length) : ''}>
        {asked.length === 0 && <Field label="">{<span style={fieldMuted}>{tr('p_sa_no_requests')}</span>}</Field>}
        {asked.map((g) => (
          <Fragment key={g.batch}>
            <Field label={tr('p_pin')}>
              <b style={mono}>{g.pin}</b>
              <span style={fieldMuted}>{g.from_name || '?'} ({g.from_url || '?'}) · {g.by || '?'}</span>
            </Field>
            <Field label={tr('p_sa_services')}>
              <span style={mono}>
                {g.items.map((it) => `${it.svc}${it.project ? `/${it.project}` : ''}${it.two_way ? ' ⇄' : ''}`).join(', ')}
              </span>
            </Field>
            <FieldActions>
              <label style={{ display: 'flex', alignItems: 'center', gap: 5, ...fieldMuted }}>
                <input type="checkbox" checked={allowTwo} onChange={(e) => setAllowTwo(e.target.checked)} />
                {tr('p_allow_two_way')}
              </label>
              <Button variant="primary" style={{ minWidth: 150 }} onClick={() => decide(g, 'approve')}>{tr('p_sa_approve_all', g.items.length)}</Button>
              <Button variant="dangerSoft" onClick={() => decide(g, 'reject')}>{tr('p_reject')}</Button>
            </FieldActions>
          </Fragment>
        ))}
      </Panel>

      <Panel title={tr('p_sa_services_here')}
        right={<Button variant="secondary" onClick={load}>{tr('p_refresh')}</Button>}>
        {rows.filter((r) => !r.rooms).map((r) => (
          <Field key={r.svc} label={r.svc}>
            {!r.role && !r.split && (
              <input type="checkbox" checked={chosen.has(r.svc)} onChange={() => toggle(r.svc)}
                title={tr('p_sa_include')} />
            )}
            {state(r)}
            {r.db && <Pill>{tr('p_sa_db')}</Pill>}
            <span style={{ ...fieldMuted, ...mono }}>
              {r.main_url || ''}
              {r.busy ? ` · ${tr('p_syncing')}` : r.last_sync ? ` · ${r.last_sync}` : ''}
              {r.last_error ? ` · ${r.last_error}` : ''}
              {r.pending.map((p) => (p.status === 'pending'
                ? ` · ${p.url} ${tr('p_pin')} ${p.bpin || p.pin}`
                : ` · ${p.url} ${p.error || p.status}`)).join('')}
              {r.links.length ? ` · ${tr('p_sa_own_links', r.links.length)}` : ''}
            </span>
          </Field>
        ))}
        <FieldActions>
          <Button variant="primary" disabled={!subs.length} onClick={runAll}>{tr('p_sa_sync_all')}</Button>
          <span style={fieldMuted}>{tr('p_sa_sync_all_hint')}</span>
        </FieldActions>
      </Panel>

      <Panel title={tr('p_sa_link_all')}>
        <Field label={tr('p_sa_main_address')}>
          <input style={{ ...fieldInput, flex: 1, minWidth: 220, ...mono }} value={url}
            onChange={(e) => setUrl(e.target.value)} placeholder="https://main.example.org" />
          <label style={{ display: 'flex', alignItems: 'center', gap: 5, ...fieldMuted }}>
            <input type="checkbox" checked={live} onChange={(e) => setLive(e.target.checked)} />
            {tr('p_live')}
          </label>
        </Field>
        <Field label={tr('p_what_this_is')}>{tr('p_sa_link_hint')}</Field>
        <FieldActions>
          <Button style={{ minWidth: 190 }} variant="primary" disabled={!url.trim() || !chosen.size} onClick={request}>
            {tr('p_sa_ask', chosen.size)}
          </Button>
          {sent && <span style={fieldMuted}>{tr('p_pin')} <b style={mono}>{sent.pin}</b></span>}
        </FieldActions>
        {sent && sent.results.filter((x) => !x.ok).map((x) => (
          <Field key={x.svc} label={x.svc}><span style={{ color: 'var(--dock-danger-text)' }}>{x.error}</span></Field>
        ))}
      </Panel>
      <History />
    </>
  )
}

const wide = { gridColumn: '1 / -1' }   // a block across a panel's label/value grid
const when = (t) => (t ? (typeof t === 'number' ? new Date(t * 1000).toLocaleString() : String(t)) : '')
const linkPill = (m) => (m.role === 'main' ? <Pill tone="ok">main{m.accept_push ? ' ⇄' : ''}</Pill>
  : m.role === 'sub' ? <Pill tone={m.last_error ? 'bad' : 'ok'}>sub{m.two_way ? ' ⇄' : ' ←'}</Pill>
    : <Pill>{tr('p_off')}</Pill>)

/** A list that could not be read says so in its panel's place: gone without a word, it looked like there was none. */
const Unread = ({ title, why, again }) => (
  <Panel title={title} right={<Button variant="secondary" onClick={again}>{tr('p_refresh')}</Button>}>
    <Field label={tr('p_failed_to_load')}><span style={{ color: 'var(--dock-danger-text)' }}>{why}</span></Field>
  </Panel>
)

/** Sidebar groups: each one a bundle of its members' links — how many are linked,
 *  sync them all now, ask one main for the members not linked yet (one pin). */
function Groups() {
  const [groups, setGroups] = useState(null)
  const [why, setWhy] = useState('')
  const [open, setOpen] = useState('')        // the group shown member by member
  const [asking, setAsking] = useState('')    // the group whose address box is out
  const [url, setUrl] = useState('')
  const [pin, setPin] = useState({})          // gid → pin of the last request
  const [found, setFound] = useState(null)    // { gid, sets, error }: main's groups this one could follow
  const load = () => launcher.get('/admin/sync-all/groups').then((r) => { setGroups(r.data); setWhy('') }).catch((e) => setWhy(errText(e)))
  useEffect(() => { load() }, [])
  const moving = (groups || []).some((g) => g.members.some((m) => m.busy))
  useEffect(() => { const t = moving ? setInterval(load, 4000) : null; return () => clearInterval(t) }, [moving])
  if (why) return <Unread title={tr('p_syg_title')} why={why} again={load} />
  if (!groups) return null
  const shown = groups.filter((g) => g.members.length)
  if (!shown.length) return null
  async function run(g) {
    try {
      const { data } = await launcher.post(`/admin/sync-all/groups/${g.id}/run`)
      notify(tr('p_sa_started', data.started.filter((x) => x.job_id).length), 'ok')
      setTimeout(load, 500)
    } catch (e) { notify(e?.response?.data?.detail || String(e), 'bad') }
  }
  async function ask(g) {
    try {
      const { data } = await launcher.post(`/admin/sync-all/groups/${g.id}/request`, { url: url.trim(), live: true })
      const bad = data.results.filter((x) => !x.ok)
      setPin((p) => ({ ...p, [g.id]: data.pin })); setAsking('')
      notify(bad.length ? bad.map((x) => `${x.svc}/${x.project}: ${x.error}`).join(' · ')
        : tr('p_sa_sent', data.results.length, data.pin), bad.length ? 'warn' : 'ok')
    } catch (e) { notify(e?.response?.data?.detail || String(e), 'bad') }
  }
  // A set's name and members: main shares them, a sub follows them.
  async function act(call, done) {
    try { const { data } = await call(); done?.(data); load() } catch (e) { notify(e?.response?.data?.detail || String(e), 'bad') }
  }
  const at = (g, what) => `/admin/sync-all/groups/${g.id}/${what}`
  const find = (g) => act(() => launcher.get(at(g, 'pair')), (d) => setFound({ gid: g.id, ...d }))
  const follow = (g, s) => act(() => launcher.post(at(g, 'pair'), { url: s.url, id: s.id }),
    (d) => { setFound(null); notify(tr('p_syg_followed', d.name), 'ok') })
  return (
    <Panel title={tr('p_syg_title')} right={<Button variant="secondary" onClick={load}>{tr('p_refresh')}</Button>}>
      {shown.map((g) => {
        const travel = g.members.filter((m) => !m.only_here)      // the rest stay on this server and are not counted
        const linked = travel.filter((m) => m.via)
        const free = travel.filter((m) => !m.via && m.project)
        const one = found?.gid === g.id ? found : null
        const bad = linked.filter((m) => m.last_error).length
        const last = linked.map((m) => m.last_sync || '').sort().pop()
        const known = linked.find((m) => m.role === 'sub')?.main_url || ''
        return (
          <Fragment key={g.id}>
            <Field label={g.name}>
              <Pill tone={travel.length && linked.length === travel.length ? 'ok' : linked.length ? 'warn' : undefined}>
                {tr('p_syg_linked', linked.length, travel.length)}</Pill>
              {travel.length < g.members.length && <Pill>{tr('p_syg_only_here_n', g.members.length - travel.length)}</Pill>}
              {g.main && <Pill tone={g.main.error ? 'bad' : 'ok'}>{tr('p_syg_follows')}</Pill>}
              {bad > 0 && <Pill tone="bad">{tr('p_syg_errors', bad)}</Pill>}
              {linked.some((m) => m.busy) && <Pill tone="warn">{tr('p_syncing')}</Pill>}
              <span style={{ ...fieldMuted, ...mono, flex: 1 }}>{last ? when(last) : ''}
                {pin[g.id] ? ` · ${tr('p_pin')} ${pin[g.id]}` : ''}</span>
              <Button variant="secondary" onClick={() => setOpen(open === g.id ? '' : g.id)}>
                {tr(open === g.id ? 'p_syg_fold' : 'p_syg_members')}</Button>
              {free.length > 0 && <Button variant="secondary"
                onClick={() => { setAsking(asking === g.id ? '' : g.id); setUrl(known) }}>{tr('p_syg_link_free', free.length)}</Button>}
              <Button variant="primary" disabled={!linked.some((m) => m.role === 'sub')} onClick={() => run(g)}>
                {tr('p_syg_run')}</Button>
            </Field>
            {asking === g.id && (
              <Field label={tr('p_sa_main_address')}>
                <input style={{ ...fieldInput, flex: 1, minWidth: 220, ...mono }} value={url}
                  onChange={(e) => setUrl(e.target.value)} placeholder="https://main.example.org" />
                <Button variant="primary" disabled={!url.trim()} onClick={() => ask(g)}>{tr('p_syg_ask', free.length)}</Button>
              </Field>
            )}
            {open === g.id && g.set && linked.some((m) => m.role === 'main') && (
              <Field label={tr('p_syg_name')}>
                <Pill tone={g.share ? 'ok' : undefined}>{tr(g.share ? 'p_syg_shared' : 'p_syg_not_shared')}</Pill>
                <span style={{ ...fieldMuted, flex: 1 }}>{tr('p_syg_share_hint')}</span>
                <Button variant="secondary" style={{ minWidth: 150 }} onClick={() => act(() => launcher.put(at(g, 'share'), { on: !g.share }))}>
                  {tr(g.share ? 'p_syg_share_off' : 'p_syg_share_on')}</Button>
              </Field>
            )}
            {open === g.id && g.set && (g.main || linked.some((m) => m.role === 'sub')) && (
              <Field label={tr('p_syg_name')}>
                <span style={{ ...fieldMuted, flex: 1 }}>{g.main ? tr('p_syg_follows_name', g.main.url) : tr('p_syg_follow_hint')}
                  {g.main?.error && <span style={{ color: 'var(--dock-danger-text)' }}> · {g.main.error}</span>}</span>
                <Button variant="secondary" style={{ minWidth: 150 }}
                  onClick={() => (g.main ? act(() => launcher.delete(at(g, 'pair'))) : find(g))}>
                  {tr(g.main ? 'p_syg_unfollow' : 'p_syg_find')}</Button>
              </Field>
            )}
            {open === g.id && one && !g.main && (one.sets.length === 0
              ? <Field label=""><span style={fieldMuted}>{one.error || tr('p_syg_none_shared')}</span></Field>
              : one.sets.map((s) => (
                <Field key={`${s.url}${s.id}`} label={`  ${s.name}`}>
                  <span style={{ ...fieldMuted, ...mono, flex: 1 }}>{s.url} · {tr('p_syg_same', s.linked, Object.keys(s.members).length)}</span>
                  <Button variant="primary" onClick={() => follow(g, s)}>{tr('p_syg_follow')}</Button>
                </Field>
              )))}
            {open === g.id && g.members.map((m) => (
              <Field key={`${m.svc}/${m.project}`} label={`  ${m.svc}${m.project ? '/' + m.project : ''}`}>
                {m.via ? linkPill(m) : <Pill>{tr(m.only_here ? 'p_syg_only_here' : m.project ? 'p_syg_free' : 'p_syg_whole')}</Pill>}
                {m.not_there && <Pill tone="warn">{tr('p_syg_not_there')}</Pill>}
                {m.via === 'service' && <Pill tone="warn">{tr('p_sl_old')}</Pill>}
                <span style={{ ...fieldMuted, ...mono }}>{m.main_url || ''}{m.busy ? ` · ${tr('p_syncing')}`
                  : m.last_sync ? ` · ${when(m.last_sync)}` : ''}{m.last_error ? ` · ${m.last_error}` : ''}</span>
              </Field>
            ))}
            {open === g.id && (g.missing || []).map((m) => (
              <Field key={`-${m.svc}`} label={`  ${m.svc}${m.project ? '/' + m.project : ''}`}><Pill tone="warn">{tr('p_syg_missing')}</Pill></Field>
            ))}
          </Fragment>
        )
      })}
    </Panel>
  )
}

/** Every link this portal has, service by service: each project's own, and the
 *  service's link (the old way — it carries every project without a link of its own). */
function Links({ rows, reload }) {
  const [arm, setArm] = useState('')          // two presses: the first asks
  const [edit, setEdit] = useState(() => { const f = focus; focus = ''; return f })   // `svc/proj` whose settings are open
  const ref = useRef(null)
  useEffect(() => { if (edit) ref.current?.scrollIntoView({ block: 'start' }) }, [])  // eslint-disable-line react-hooks/exhaustive-deps
  // Every service (linked or not: its settings start a link), then its projects linked on their own.
  const list = rows.flatMap((r) => [
    { ...r, project: '', old: true },
    ...r.links.map((l) => ({ ...l, svc: r.svc })),
  ])
  async function act(svc, what) {
    setArm('')
    try {
      const { data } = await launcher.post(`/admin/services/${encodeURIComponent(svc)}/sync/${what}`)
      notify(tr(what === 'split' ? 'p_sl_split_done' : 'p_sl_unsplit_done', data.projects.length), 'ok')
      reload()
    } catch (e) { notify(e?.response?.data?.detail || String(e), 'bad') }
  }
  const btn = (svc, what) => {
    const k = `${svc}:${what}`
    return (
      <Button variant={arm === k ? 'primary' : 'secondary'} style={{ minWidth: 170 }}
        onClick={() => (arm === k ? act(svc, what) : setArm(k))}>
        {tr(arm === k ? 'p_sl_sure' : what === 'split' ? 'p_sl_split' : 'p_sl_unsplit')}
      </Button>
    )
  }
  const panel = (svc, proj) => (
    <div style={{ ...wide, padding: '4px 16px 14px' }}>
      <SyncPanel service={{ name: svc }} project={proj} onChanged={reload} />
    </div>
  )
  return (
    <Panel fold open={!!edit} title={tr('p_sl_title')} hint={String(list.filter((l) => l.role).length)}>
      {list.map((l) => {
        const k = `${l.svc}/${l.project}`
        const r = l.old && rows.find((x) => x.svc === l.svc)
        const loose = r ? r.projects.filter((p) => !r.links.some((x) => x.project === p)) : []
        return (
          <Fragment key={k}>
            {edit === k && <span ref={ref} style={wide} />}
            <Field label={l.project ? `${l.svc}/${l.project}` : l.svc}>
                {l.role ? linkPill(l) : l.split ? <Pill>{tr('p_sl_was_split', l.split)}</Pill> : <Pill>{tr('p_off')}</Pill>}
                {l.old && l.role && <Pill tone="warn">{tr('p_sl_old')}</Pill>}
                {l.live && <Pill>{tr('p_live')}</Pill>}
                <span style={{ ...fieldMuted, ...mono, flex: 1 }}>{l.main_url || ''}{l.busy ? ` · ${tr('p_syncing')}`
                  : l.last_sync ? ` · ${when(l.last_sync)}` : ''}{l.last_error ? ` · ${l.last_error}` : ''}</span>
                {l.old && l.role === 'sub' && btn(l.svc, 'split')}
                {l.old && !l.role && l.split && btn(l.svc, 'unsplit')}
                <Button variant={edit === k ? 'primary' : 'secondary'} onClick={() => setEdit(edit === k ? '' : k)}>
                  {tr(edit === k ? 'p_syg_fold' : 'p_sl_settings')}</Button>
            </Field>
            {edit === k && (r?.rooms ? <Field label=""><span style={fieldMuted}>{tr('p_sl_rooms')}</span></Field> : panel(l.svc, l.project))}
            {/* A project not linked on its own: its own link starts from its settings here. */}
            {edit === k && l.old && loose.length > 0 && (
              <Field label={tr('p_sl_one_project')}>
                {loose.map((p) => (
                  <Button key={p} variant="secondary" onClick={() => setEdit(`${l.svc}/${p}`)}>{p}</Button>))}
              </Field>
            )}
            {l.old && loose.includes(edit.slice(l.svc.length + 1)) && edit.startsWith(`${l.svc}/`) && edit !== k && (
              <>
                <span ref={ref} style={wide} />
                <Field label={edit}><Pill>{tr('p_off')}</Pill><span style={{ flex: 1 }} />
                  <Button variant="primary" onClick={() => setEdit('')}>{tr('p_syg_fold')}</Button></Field>
                {panel(l.svc, edit.slice(l.svc.length + 1))}
              </>
            )}
          </Fragment>
        )
      })}
      <Field label="">{<span style={fieldMuted}>{tr('p_sl_split_hint')}</span>}</Field>
    </Panel>
  )
}

/** The other kinds of sync, seen from here: issues (sub → main → GitHub),
 *  permissions (moved by hand only), Google Calendar (runs on stellarpiece). */
function Others() {
  const { lang } = useLang()
  const L = (ko, en) => (lang === 'ko' ? ko : en)
  const [here] = useState(() => { const t = toIssues; toIssues = false; return t })
  const [gcal, setGcal] = useState(null)
  const [why, setWhy] = useState('')
  useEffect(() => { launcher.get('/admin/sync-all/gcal').then((r) => setGcal(r.data)).catch((e) => setWhy(errText(e))) }, [])
  const at = (t) => (t ? (typeof t === 'number' ? new Date(t * 1000).toLocaleString() : new Date(t).toLocaleString()) : '—')
  return (
    <>
      <IssueSync L={L} folded={!here} show={here} />
      <Panel title={tr('p_so_title')}>
        <Field label={tr('p_so_grants')}><span style={fieldMuted}>{tr('p_so_grants_hint')}</span></Field>
        {(gcal || []).filter((g) => g.here).map((g) => (
          <Fragment key={g.project}>
            <Field label={`Google Calendar · ${g.project}`}>
              <Pill tone="ok">{tr('p_so_gcal_here')}</Pill>
              <span style={fieldMuted}>{g.auto ? tr('p_so_gcal_auto', g.auto) : ''}{g.onEdit ? ` · ${tr('p_so_gcal_onedit')}` : ''}</span>
            </Field>
            {Object.entries(g.sides).map(([side, st]) => (
              <Field key={side} label={`  ${side}`}>
                {st.error ? <Pill tone="bad">{tr('p_so_gcal_error')}</Pill> : st.held ? <Pill tone="warn">{tr('p_so_gcal_held')}</Pill> : <Pill tone="ok">ok</Pill>}
                <span style={{ ...fieldMuted, ...mono }}>{tr('p_so_gcal_last', at(st.autoAt), at(st.pushAt))}</span>
                {(st.error || st.held?.why) && <span style={{ color: st.error ? 'var(--dock-danger-text)' : undefined }}>{st.error || st.held.why}</span>}
              </Field>
            ))}
          </Fragment>
        ))}
        {why && <Field label="Google Calendar"><span style={{ color: 'var(--dock-danger-text)' }}>{tr('p_failed_to_load')}: {why}</span></Field>}
        {gcal && !gcal.some((g) => g.here) && (
          <Field label="Google Calendar"><span style={fieldMuted}>{tr('p_so_gcal_hint')}</span></Field>)}
      </Panel>
    </>
  )
}

/** Link requests sent and received, kept folded: what was asked, of whom, how it went. */
function History() {
  const [rows, setRows] = useState(null)
  const [why, setWhy] = useState('')
  const load = () => launcher.get('/admin/sync-all/history').then((r) => { setRows(r.data); setWhy('') }).catch((e) => setWhy(errText(e)))
  useEffect(() => { load() }, [])
  if (why) return <Unread title={tr('p_sa_history')} why={why} again={load} />
  if (!rows) return null
  const when = (t) => (t ? new Date(t * 1000).toLocaleString() : '—')
  return (
    <Panel fold open={false} title={tr('p_sa_history')} hint={String(rows.length)}>
      {rows.length === 0 && <Field label="">{tr('p_sa_no_requests')}</Field>}
      {rows.map((r, i) => (
        <Field key={i} label={`${r.dir === 'sent' ? '→' : '←'} ${r.svc}${r.project ? '/' + r.project : ''}`}>
          <span style={{ ...fieldMuted, ...mono }}>{when(r.at)}</span>
          <span style={mono}>{r.url}{r.name ? ` (${r.name})` : ''}{r.by ? ` · ${r.by}` : ''}</span>
          <Pill tone={['joined', 'approved'].includes(r.status) ? 'ok' : ['pending', 'held'].includes(r.status) ? 'warn' : undefined}>{r.status}</Pill>
          {/* The other server held the request with an opinion: what it said. */}
          {(r.comments || []).map((m, j) => <span key={j} style={fieldMuted}>{m.by}: {m.text}</span>)}
          {r.pin && <span style={fieldMuted}>{tr('p_pin')} <b style={mono}>{r.pin}</b></span>}
          {r.error && <span style={{ color: 'var(--dock-danger-text)' }}>{r.error}</span>}
        </Field>))}
    </Panel>
  )
}

// SSH tunnels from this Mac (~/.ssh/config Hosts with a LocalForward). The
// server answers an empty list anywhere but a Mac, so the panel stays away there.
function Tunnels() {
  const [list, setList] = useState([])
  const [busy, setBusy] = useState('')
  const load = () => launcher.get('/admin/system/tunnels').then((r) => setList(r.data)).catch(() => {})
  useEffect(() => { load(); const t = setInterval(load, 10000); return () => clearInterval(t) }, [])
  async function act(name, what) {
    setBusy(name)
    try { await launcher.post(`/admin/system/tunnels/${encodeURIComponent(name)}/${what}`) }
    catch (e) { notify(e?.response?.data?.detail || String(e), 'bad') }
    setBusy(''); load()
  }
  if (!list.length) return null
  return (
    <Panel title={tr('p_tunnels')} right={<Button variant="secondary" onClick={load}>{tr('p_refresh')}</Button>}>
      {list.map((t) => (
        <Field key={t.name} label={t.name}>
          {t.up ? <Pill tone="ok">{tr('p_tunnel_up')}</Pill> : <Pill>{tr('p_tunnel_down')}</Pill>}
          <span style={{ ...fieldMuted, ...mono, flex: 1 }}>localhost:{t.port} → {t.hostname || t.name} {t.to}</span>
          {t.up && <Button variant="secondary" onClick={() => window.open(tunnelUrl(t), '_blank')}>{tr('p_tunnel_open')}</Button>}
          <Button variant={t.up ? 'secondary' : 'primary'} style={{ minWidth: 90 }} disabled={busy === t.name}
            onClick={() => act(t.name, t.up ? 'down' : 'up')}>
            {busy === t.name ? '…' : tr(t.up ? 'p_tunnel_disconnect' : 'p_tunnel_connect')}
          </Button>
        </Field>
      ))}
      <Field label="">{<span style={fieldMuted}>{tr('p_tunnel_hint')}</span>}</Field>
    </Panel>
  )
}
