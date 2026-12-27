import { Fragment, useEffect, useRef, useState } from 'react'
import { Button, Icon, tr } from 'lilak-ui'
import { launcher, errText, store, PORTAL_TOKEN_KEY } from '../../api'
import { useLang } from '../../context/LangContext'
import { Panel, Field, FieldActions, Row, Pill, fieldInput, fieldMuted } from './Field'
import { notify } from './settingsMsg'
import LogBox from './LogBox'
import { openSyncMenu } from './SyncAll'
import AdminEditor from './AdminEditor'
import ProjectFiles from './ProjectFiles'
import McpLine from './McpLine'
import { portsSay } from './ports'
import { downloadFrom } from './download'
import { dropped, nameOf, upload } from './webpagesUpload'

/**
 * ServiceProjects — INLINE project panel for a multi-project service, expanded
 * inside the service box (no popup).
 *
 * Everyone: the project list — enter / start the projects you're allowed, or
 * request access to the ones you aren't (per project, not all-or-nothing).
 * Managers also get: create a project, drag-and-drop (or pick) a .zip to import,
 * and export each project. Deletion lives in the admin Services screen.
 */
export default function ServiceProjects({ service, canManage, manage = false, onChanged, onEnter, onSettings, only, markOf }) {
  const { t } = useLang()
  const [adminOf, setAdminOf] = useState('')     // the project whose admins are open
  // Every button has a slot of fixed width, and a missing one leaves its slot empty:
  // the buttons of every project then stand in the same columns.
  const W = { btn: 100 }
  const slot = (w) => ({ width: w, flex: 'none', justifyContent: 'center' })
  const gap = (w) => <span style={{ width: w, flex: 'none' }} />
  const svc = service.name
  const canIE = !!service.import_export
  // webpages: a page is files the portal shows itself — nothing runs, so no start/stop/log/sync, and
  // a page goes in as a zip or a dropped folder (a manager: a new one; its admin too: a new copy).
  const isStatic = service.mode === 'static'
  const [swap, setSwap] = useState(null)          // { name, list }: a page's new copy, asked once more
  const swapRef = useRef(null)
  const swapFor = useRef('')
  // What came of the last create / import / drop, said where it was made: { state: 'busy' | 'ok' | 'bad', text, name }.
  // The page's message bar is at its foot, where nobody looked for it (2026-12-24).
  const [made, setMade] = useState(null)
  const madeRow = useRef(null)
  const isMade = (p) => made?.state === 'ok' && made.name === p.name
  const began = (text) => setMade({ state: 'busy', text })
  const failed = (e, fallback) => { const text = typeof e === 'string' ? e : errText(e, fallback); setMade({ state: 'bad', text }); setErr(text) }
  const done = async (name, text) => { await load(); setMade({ state: 'ok', text, name }); onChanged?.() }
  useEffect(() => { if (made?.name) madeRow.current?.scrollIntoView({ block: 'nearest', behavior: 'smooth' }) }, [made?.name, made?.state])
  async function putPage(name, list, replace) {
    if (!list.length) { failed(t('p_wp_nothing')); return }
    if (!name) { failed(t('p_wp_need_name')); return }
    setBusy(replace ? name : 'import'); began(t('p_proj_making', name, list.length))
    try {
      const { data } = await upload(svc, name, list, replace)
      setNewName(''); setSwap(null)
      const text = t(data.replaced ? 'p_wp_replaced' : 'p_wp_added', name, data.files)
      await done(name, text); notify(text, 'ok')
    } catch (e) {
      if (e?.response?.status === 409) { setSwap({ name, list }); setMade({ state: 'bad', text: t('p_wp_taken', name), name }) }     // replace it? asked under its row
      else failed(e, t('portal_proj_import_fail'))
    } finally { setBusy('') }
  }
  const rowDrop = (p) => (isStatic && p.can_manage ? {
    onDragOver: (e) => { e.preventDefault(); e.stopPropagation() },
    onDrop: async (e) => { e.preventDefault(); e.stopPropagation(); setDrag(false); const list = await dropped(e.dataTransfer); if (list.length) setSwap({ name: p.name, list }) },
  } : {})
  const [projects, setProjects] = useState(null)   // null = loading
  const [newName, setNewName] = useState('')
  const [busy, setBusy] = useState('')
  const setErr = (m) => m && notify(m, 'bad')
  const [drag, setDrag] = useState(false)
  const fileRef = useRef(null)
  // The project whose log is open under its row, "" = none. One at a time:
  // two logs open at once is two screens of text nobody reads together.
  const [logOf, setLogOf] = useState('')
  // The service's per-project settings files (manifest project_files) and the project whose are open.
  const [pfiles, setPfiles] = useState([])
  const [filesOf, setFilesOf] = useState('')
  // The project whose own sync link is open under its row, and the projects
  // that have one (each travels by its own partner and token, not the service's).
  const [linked, setLinked] = useState([])
  const loadLinked = () => launcher.get(`/admin/services/${svc}/sync`)
    .then((r) => setLinked(r.data.own_links || [])).catch(() => {})
  useEffect(() => { if (canManage && manage) loadLinked() }, [canManage, manage])  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (canManage && manage) launcher.get(`/services/${svc}/project-files`).then((r) => setPfiles(r.data || [])).catch(() => {})
  }, [canManage, manage, svc])
  // Which project the service's own card opens, "" = none (the list is shown).
  // ONE per service — the server keeps a single `entry_project`, so this
  // follows the service rather than remembering a press: a row that was the
  // entrance before someone else (or another tab) moved it must stop saying so.
  const [entry, setEntry] = useState(service.entry_project || '')
  useEffect(() => { setEntry(service.entry_project || '') }, [service.entry_project])
  // The one project the other services see (registry.link_project), "" for a
  // service with none; and the move a manager is being told about before it is made.
  const [rep, setRep] = useState(service.link_project || '')
  useEffect(() => { setRep(service.link_project || '') }, [service.link_project])
  const [repAsk, setRepAsk] = useState(null)        // { to, links_in, links_out, notes_by_title }
  const [delAsk, setDelAsk] = useState(null)       // {to, main, new_main}: the in-page delete step (#45)

  async function load() {
    try { setProjects((await launcher.get(`/services/${svc}/projects`)).data) }
    catch (e) { setErr(e?.response?.data?.detail || t('portal_proj_load_fail')) }
  }
  useEffect(() => { load() }, [])  // eslint-disable-line react-hooks/exhaustive-deps
  // A sync (or a join from a code) can bring projects.
  useEffect(() => {
    const again = () => { load(); if (canManage && manage) loadLinked() }
    window.addEventListener('portal:projects', again)
    return () => window.removeEventListener('portal:projects', again)
  })

  function enter(proj) {
    // SSO handoff (same origin): hand the self-UI service the portal token.
    const tok = store.get(PORTAL_TOKEN_KEY)
    if (tok) store.set('elog_token', tok)
    if (onEnter) { onEnter(proj); return }          // the cover shows it in its own panel
    window.open(`/pp/${svc}/${proj}/`, '_blank')
  }

  async function start(proj) {
    setBusy(proj); setErr('')
    // Managing, Start only starts — the project is entered with Enter when wanted.
    try { await launcher.post(`/services/${svc}/projects/${proj}/start`); if (!manage) enter(proj); await load() }
    catch (e) { setErr(e?.response?.data?.detail || t('portal_proj_start_fail')) }
    finally { setBusy('') }
  }
  async function stop(proj) {
    setBusy(proj)
    try { await launcher.post(`/services/${svc}/projects/${proj}/stop`); await load() }
    catch (e) { setErr(errText(e, t('p_failed'))) }
    finally { setBusy('') }
  }
  // manager: delete a project — stops it, drops its data dir + per-project grants.
  // First press asks what it would mean (main project? which one follows), the second deletes.
  async function askRemove(proj) {
    setBusy(proj); setErr('')
    try { setDelAsk({ to: proj, ...(await launcher.get(`/services/${svc}/projects/${proj}/delete-info`)).data }) }
    catch (e) { setErr(errText(e, t('p_failed'))) }
    finally { setBusy('') }
  }
  async function remove(proj) {
    setBusy(proj); setErr('')
    try {
      const { data } = await launcher.delete(`/services/${svc}/projects/${proj}`)
      setDelAsk(null)
      if (data?.main) setRep(data.new_main || '')
      await load(); onChanged?.()
    }
    catch (e) { setErr(e?.response?.data?.detail || t('portal_proj_delete_fail')) }
    finally { setBusy('') }
  }
  /** A manager nominates one project as the service's entrance — or clears it.
   *  It changes what the card does for everyone, so it is a manager's call. */
  async function setEntryProject(proj) {
    const want = proj === entry ? '' : proj
    setBusy(proj); setErr('')
    try {
      await launcher.put(`/services/${svc}/entry`, { project: want })
      setEntry(want)
      onChanged?.()
    } catch (e) { setErr(e?.response?.data?.detail || t('portal_entry_fail')) }
    finally { setBusy('') }
  }
  async function askRep(proj) {
    setBusy(proj); setErr('')
    try { setRepAsk({ to: proj, ...(await launcher.get(`/services/${svc}/link-project/impact`)).data }) }
    catch (e) { setErr(errText(e, t('p_failed'))) }
    finally { setBusy('') }
  }
  async function moveRep() {
    const proj = repAsk.to
    setBusy(proj); setErr('')
    try {
      await launcher.put(`/services/${svc}/link-project`, { project: proj })
      setRep(proj); setRepAsk(null); onChanged?.()
    } catch (e) { setErr(errText(e, t('p_failed'))) }
    finally { setBusy('') }
  }
  /** The whole project as a .zip — what Import on another portal takes back. */
  async function exportProject(proj) {
    setBusy(proj); setErr('')
    try { await downloadFrom(`/services/${svc}/projects/${proj}/export`, `${svc}-${proj}.zip`) }
    catch (e) { setErr(e?.response?.data?.detail || t('portal_proj_export_fail')) }
    finally { setBusy('') }
  }
  async function requestAccess(proj) {
    setBusy(proj); setErr('')
    try { await launcher.post('/access-requests', { service: svc, project: proj }); await load() }
    catch (e) { setErr(e?.response?.data?.detail || t('projects_request_fail')) }
    finally { setBusy('') }
  }

  // ── manager: create / import / export ──
  async function create() {
    const name = newName.trim()
    if (!name) return
    setBusy('+'); began(t('p_proj_making', name))
    try {
      const r = await launcher.post(`/services/${svc}/projects`, { name })
      const short = portsSay(r.data.ports)
      if (short) notify(short, 'warn')
      setNewName(''); await done(r.data.name || name, t('p_proj_made', r.data.name || name))
    }
    catch (e) { failed(e, t('portal_proj_create_fail')) }
    finally { setBusy('') }
  }
  async function importFile(file, name) {
    if (!file) return
    setBusy('import'); began(t('p_proj_making', file.name))
    const fd = new FormData()
    fd.append('file', file)
    if ((name || newName).trim()) fd.append('name', (name || newName).trim())
    try {
      const { data } = await launcher.post(`/services/${svc}/projects/import`, fd, { headers: { 'Content-Type': 'multipart/form-data' } })
      setNewName(''); await done(data.name, t('p_proj_made', data.name))
    }
    catch (e) { failed(e, t('portal_proj_import_fail')) }
    finally { setBusy('') }
  }

  const dropProps = (canManage && canIE) ? {
    onDragOver: (e) => { e.preventDefault(); setDrag(true) },
    onDragLeave: (e) => { e.preventDefault(); setDrag(false) },
    onDrop: async (e) => {
      e.preventDefault(); setDrag(false)
      if (isStatic) { const list = await dropped(e.dataTransfer); putPage(newName.trim() || nameOf(list), list, false); return }
      const f = [...(e.dataTransfer?.files || [])].find((x) => x.name.endsWith('.zip'))
      if (f) importFile(f)   // the server names it (strips export's `<svc>-` prefix)
      else failed(t('p_proj_need_zip'))
    },
  } : {}

  return (
    <div {...dropProps} className={`svc-mg${drag ? ' dropping' : ''}`}>
      {/* `only`: a project card's settings show that one project (its service's card shows them all). */}
      <Panel bare title={t('portal_proj_title')} hint={only ? undefined : projects ? String(projects.length) : '…'}>
        {canManage && manage && !service.split && <Row className="empty">{t('portal_entry_hint')}</Row>}
        {projects === null && <Row className="empty">…</Row>}
        {projects?.length === 0 && <Row className="empty">{t('portal_proj_empty')}</Row>}
        {(projects || []).filter((p) => !only || [only, made?.name, swap?.name].includes(p.name)).map((p) => {
          const viewOnly = p.view_only && !p.can_enter
          return (
            <Fragment key={p.name}>
            {/* The project the service's card opens straight into stands out. */}
            <Row className={`pl-projrow${entry === p.name ? ' entry' : ''}${isMade(p) ? ' made' : ''}`} {...rowDrop(p)}>
              {/* Its mark, and its id beside a name of its own: two projects may carry the same name. */}
              <span className="pl-projname" ref={made?.name === p.name ? madeRow : undefined}>
                {markOf?.(p)}
                <span>
                  <span className="mono">{p.label || p.name}</span>
                  {(isMade(p) || (p.label && p.label !== p.name)) && (
                    <span className="id">{p.label && p.label !== p.name ? p.name : ''}{isMade(p) && <b> {t('p_proj_new')}</b>}</span>
                  )}
                </span>
              </span>
              {rep === p.name && <span title={t('portal_rep_hint')}><Pill tone="ok">{t('portal_rep')}</Pill></span>}
              {viewOnly ? <Pill>{t('portal_proj_view_only')}</Pill>
                : isStatic ? null
                : p.can_enter ? (p.running
                    ? <Pill tone="ok">{t('projects_running', p.port)}</Pill>
                    : <Pill>{t(p.resting ? 'p_home_rest' : 'projects_stopped')}</Pill>)
                  : null}
              <span className="sp" />
              {/* Two lines of equal buttons, filled from the left: the first runs the project,
                  the second looks after it. Too narrow for the name beside them, they drop under
                  the name; narrower still, a line carries on below — never squeezed. */}
              <div className="pl-projbtns">
                <div className="pl-projline">
                {p.can_enter ? (
                  <Button variant="primary" disabled={busy === p.name} style={slot(W.btn)}
                    onClick={() => (p.running ? enter(p.name) : start(p.name))}>
                    {p.running ? t('portal_proj_open') : t('portal_proj_start')}
                  </Button>
                ) : p.can_request ? (
                  <Button variant="secondary" disabled={busy === p.name || p.requested} style={slot(W.btn)}
                    onClick={() => requestAccess(p.name)}>
                    {p.requested ? t('projects_requested') : t('projects_request')}
                  </Button>
                ) : (
                  <Button variant="primary" disabled style={slot(W.btn)}>{t('portal_proj_open')}</Button>
                )}
                {isStatic && p.can_manage && (
                  <Button variant="secondary" disabled={busy === p.name} style={slot(W.btn)} title={t('p_wp_replace_hint')}
                    onClick={() => { swapFor.current = p.name; swapRef.current?.click() }}>{t('p_wp_replace')}</Button>
                )}
                {manage && !isStatic && (p.can_enter && p.running
                  ? <Button variant="warning" disabled={busy === p.name} style={slot(W.btn)} onClick={() => stop(p.name)}>{t('projects_stop')}</Button>
                  : gap(W.btn))}
                {canManage && manage && !service.split && (   /* split: each project has a card that opens it */
                  <Button variant="secondary" disabled={busy === p.name} style={slot(W.btn)}
                    title={t('portal_entry_hint')} onClick={() => setEntryProject(p.name)}>
                    {entry === p.name ? t('p_entry_clear_short') : t('portal_entry_set')}
                  </Button>
                )}
                {canManage && manage && (rep && rep !== p.name
                  ? <Button variant="secondary" disabled={busy === p.name} title={t('portal_rep_hint')} style={slot(W.btn)}
                    onClick={() => askRep(p.name)}>{t('portal_rep_set')}</Button>
                  : null)}
                </div>
                {canManage && manage && (<div className="pl-projline">
                  {/* The service's own settings (name, icon, colour …): where the caller keeps them. */}
                  {onSettings && <Button variant="secondary" style={slot(W.btn)} onClick={onSettings}>{t('p_proj_settings')}</Button>}
                  <Button variant="secondary" title={t('p_proj_admins_hint')} style={slot(W.btn)}
                    onClick={() => setAdminOf((x) => (x === p.name ? '' : p.name))}>{t('p_adm_title')}</Button>
                  {canIE
                    ? <Button variant="secondary" disabled={busy === p.name} title={t('portal_proj_export_hint')} style={slot(W.btn)}
                      onClick={() => exportProject(p.name)}>{t('portal_proj_export')}</Button>
                    : null /* the whole service has no export: no row needs the column */}
                  {!isStatic && (
                    <Button variant="secondary" style={slot(W.btn)}
                      title={tr(linked.includes(p.name) ? 'p_sync_proj_linked' : 'p_sync_proj_open')}
                      onClick={() => openSyncMenu(svc, p.name)}>
                      Sync
                    </Button>
                  )}
                  {!isStatic && (
                    <Button variant="secondary" style={slot(W.btn)}
                      title={t('portal_proj_log_hint')}
                      onClick={() => setLogOf((x) => (x === p.name ? '' : p.name))}>
                      {t('portal_proj_log')}
                    </Button>
                  )}
                  {pfiles.length > 0 && (
                    <Button variant="secondary" style={slot(W.btn)}
                      title={t('p_projfile_hint')} aria-label={t('p_projfile')}
                      onClick={() => setFilesOf((x) => (x === p.name ? '' : p.name))}>{t('p_projfile')}</Button>
                  )}
                  {(
                    <Button variant="dangerSoft" disabled={busy === p.name} style={slot(W.btn)}
                      title={t('portal_proj_delete')}
                      onClick={() => (delAsk?.to === p.name ? setDelAsk(null) : askRemove(p.name))}>{t('portal_proj_delete')}</Button>
                  )}
                </div>)}
              </div>
            </Row>
            {swap?.name === p.name && (
              <Row className="empty">
                <span>{t('p_wp_replace_ask', p.label || p.name, swap.list.length)}</span>
                <span className="sp" />
                <Button variant="danger" disabled={busy === p.name} onClick={() => putPage(p.name, swap.list, true)}>{t('p_wp_replace_yes')}</Button>
                <Button variant="secondary" onClick={() => setSwap(null)}>{t('p_cancel')}</Button>
              </Row>
            )}
            {adminOf === p.name && <div className="pl-projadm"><AdminEditor scopes={[{ svc, proj: p.name }]} /></div>}
            {repAsk?.to === p.name && (
              <Row className="empty">
                <span>
                  {t('portal_rep_ask', repAsk.project, p.label || p.name)}
                  {repAsk.links_in > 0 && <>{' '}{t('portal_rep_in', repAsk.links_in)}</>}
                  {repAsk.links_out > 0 && <>{' '}{t('portal_rep_out', repAsk.links_out)}</>}
                  {repAsk.notes_by_title > 0 && <>{' '}{t('portal_rep_notes', repAsk.notes_by_title)}</>}
                </span>
                <span className="sp" />
                <Button variant="primary" disabled={busy === p.name} onClick={moveRep}>{t('portal_rep_set')}</Button>
                <Button variant="secondary" onClick={() => setRepAsk(null)}>{t('portal_proj_close')}</Button>
              </Row>
            )}
            {delAsk?.to === p.name && (
              <Row className="empty" style={{ display: 'block' }}>
                {delAsk.main && <div><b>{t('portal_del_main')}</b>{' '}
                  {delAsk.new_main
                    ? t('portal_del_main_next', projects.find((x) => x.name === delAsk.new_main)?.label || delAsk.new_main)
                    : t('portal_del_main_none')}</div>}
                <div>{t('portal_del_gone', p.label || p.name)}{canIE ? ' ' + t('portal_del_export') : ''}</div>
                <div>{t('portal_del_tidy')}</div>
                {delAsk.synced && <div>{t('portal_del_synced')}</div>}
                <div style={{ display: 'flex', gap: 6, marginTop: 8 }}>
                  <Button variant="danger" disabled={busy === p.name} onClick={() => remove(p.name)}>{t('portal_del_yes')}</Button>
                  <Button variant="secondary" onClick={() => setDelAsk(null)}>{t('portal_proj_close')}</Button>
                </div>
              </Row>
            )}
            {canManage && manage && <McpLine svc={svc} proj={p.name} />}
            {filesOf === p.name && <ProjectFiles svc={svc} proj={p.name} files={pfiles} />}
            {logOf === p.name && <div className="pl-projadm"><LogBox url={`/services/${svc}/projects/${p.name}/log`} /></div>}
            </Fragment>
          )
        })}
      </Panel>

      {/* manager: create a project + import a .zip (drag onto this box, or pick) */}
      {canManage && !service.single_project && (   /* also in a project card's settings: a new project (page) is made from any of them */
        <Panel title={t('portal_proj_create')} hint={isStatic ? t('p_wp_drop_hint') : canIE ? t('portal_proj_drop_hint') : undefined}>
          <Field label={t('portal_proj_new_ph')}>
            <input placeholder={t('portal_proj_new_ph')} value={newName}
              onChange={(e) => setNewName(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter') create() }}
              style={{ ...fieldInput, flex: 1 }} />
          </Field>
          <FieldActions>
            {!isStatic && <Button variant="primary" disabled={!newName.trim() || busy === '+'} onClick={create}>{t('portal_proj_create')}</Button>}
            {canIE && (
              <>
                <Button variant="secondary" disabled={busy === 'import'} onClick={() => fileRef.current?.click()}>
                  <Icon name="download" size={14} style={{ transform: 'rotate(180deg)' }} /> {t('portal_proj_import')}
                </Button>
                <input ref={fileRef} type="file" accept=".zip" hidden onChange={(e) => {
                  const f = e.target.files?.[0]; e.target.value = ''
                  if (f && isStatic) putPage(newName.trim() || nameOf([{ path: f.name }]), [{ file: f, path: f.name }], false)
                  else importFile(f)
                }} />
              </>
            )}
          </FieldActions>
          {made && (
            <div className={`pl-made ${made.state}`} role="status">
              <Icon name={made.state === 'ok' ? 'check' : made.state === 'bad' ? 'warning' : 'refresh'} size={14} /> {made.text}
            </div>
          )}
        </Panel>
      )}
      {/* A page's new copy, picked: asked once more under its row. */}
      {isStatic && <input ref={swapRef} type="file" accept=".zip" hidden onChange={(e) => {
        const f = e.target.files?.[0]; e.target.value = ''
        if (f) setSwap({ name: swapFor.current, list: [{ file: f, path: f.name }] })
      }} />}
    </div>
  )
}
