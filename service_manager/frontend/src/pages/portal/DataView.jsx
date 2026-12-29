import { useEffect, useState } from 'react'
import { Button, Icon, tr } from 'lilak-ui'
import { launcher } from '../../api'
import { Panel, Row } from './Field'
import { notify } from './settingsMsg'

/**
 * DataView — the admin menu's Data (#47): how much web_service keeps on disk.
 * Summary first (the code tree, then every service's data by kind), then one row per
 * data folder with the same split. A service row opens to its projects and to cleaning
 * (backups → the portal trash, shown first; the trash can put a batch back or be emptied,
 * the one real delete). Approved outside paths are measured on request, never cleaned.
 * Every step that moves or deletes is a second press on the page — no window.confirm.
 */
const fail = (e) => notify(e?.response?.data?.detail || tr('p_failed'), 'bad')
const KINDS = [
  ['records', 'var(--dock-info-text)'],
  ['files', 'var(--dock-success-text)'],
  ['backup', 'var(--dock-warning-text)'],
  ['runtime', 'var(--dock-text-secondary)'],
]
const CODE = [
  ['code', 'var(--dock-info-text)'],
  ['deps', 'var(--dock-success-text)'],
  ['build', 'var(--dock-warning-text)'],
  ['git', 'var(--dock-text-secondary)'],
]

export const size = (b) => {
  if (!b) return '0'
  const u = ['B', 'KB', 'MB', 'GB', 'TB']
  const i = Math.min(u.length - 1, Math.floor(Math.log(b) / Math.log(1024)))
  return `${(b / 1024 ** i).toFixed(i < 2 ? 0 : 1)} ${u[i]}`
}

// One line: name, a bar split by kind (its length against `max`), the total, then each kind.
function Line({ name, icon, color, parts, d, max, onClick, title, children }) {
  return (
    <Row style={{ display: 'block' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, cursor: onClick ? 'pointer' : undefined }}
        onClick={onClick} title={title} role={onClick ? 'button' : undefined} tabIndex={onClick ? 0 : undefined}
        onKeyDown={onClick ? (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onClick() } } : undefined}>
        {icon ? <Icon name={icon} size={18} weight="fill" color={color || 'var(--dock-text-primary)'} style={{ flex: 'none' }} />
          : <span style={{ width: 18, flex: 'none' }} />}
        <b className="ell">{name}</b>
        <span className="sp" />
        <b className="mono">{size(d.total)}</b>
      </div>
      <div style={{ display: 'flex', height: 8, margin: '6px 0 4px 26px', width: `calc((100% - 26px) * ${max ? d.total / max : 0})`, minWidth: d.total ? 2 : 0, borderRadius: 2, overflow: 'hidden' }}>
        {parts.map(([k, c]) => d[k] > 0 && <span key={k} title={`${tr('p_data_k_' + k)} ${size(d[k])}`} style={{ flex: d[k], background: c }} />)}
      </div>
      <div className="sub" style={{ display: 'flex', flexWrap: 'wrap', gap: '2px 14px', marginLeft: 26 }}>
        {parts.map(([k, c]) => d[k] > 0 && (
          <span key={k}><span style={{ display: 'inline-block', width: 8, height: 8, borderRadius: 2, background: c, marginRight: 5 }} />
            {tr('p_data_k_' + k)} <span className="mono">{size(d[k])}</span></span>))}
      </div>
      {children}
    </Row>
  )
}

// Cleaning one service (or one project): press → see what would move → press again.
function Clean({ svc, proj = '', bytes, onDone }) {
  const [pv, setPv] = useState(null)
  const [busy, setBusy] = useState(false)
  if (!bytes) return null
  const look = () => { setBusy(true); launcher.get('/admin/system/data/clean', { params: { service: svc, project: proj } })
    .then((r) => setPv(r.data)).catch(fail).finally(() => setBusy(false)) }
  const go = () => { setBusy(true); launcher.post('/admin/system/data/clean', { service: svc, project: proj, count: pv.count })
    .then((r) => { notify(tr('p_data_clean_done', r.data.moved, size(r.data.total)), 'ok'); setPv(null); onDone() })
    .catch((e) => { fail(e); setPv(null) }).finally(() => setBusy(false)) }
  if (!pv) return <Button variant="dangerSoft" disabled={busy} onClick={look}>{tr('p_data_clean', size(bytes))}</Button>
  return (
    <div style={{ display: 'grid', gap: 6, padding: '6px 0' }}>
      <span style={{ color: 'var(--dock-danger-text)' }}>{tr('p_data_clean_what', pv.count, size(pv.total))}</span>
      <span className="sub">{tr('p_data_clean_keep')}</span>
      {/* block, not grid: a grid with a max height squeezes the clipped (.ell) lines to nothing */}
      <div className="sub mono" style={{ maxHeight: 160, overflow: 'auto' }}>
        {pv.sample.map((x) => <span key={x.path} className="ell" style={{ display: 'block' }}>{size(x.size)} · {x.path}</span>)}
        {pv.count > pv.sample.length && <span style={{ display: 'block' }}>{tr('p_data_more', pv.count - pv.sample.length)}</span>}
      </div>
      <div style={{ display: 'flex', gap: 6 }}>
        <Button variant="danger" disabled={busy || !pv.count} onClick={go}>{tr('p_data_clean_go')}</Button>
        <Button variant="secondary" onClick={() => setPv(null)}>{tr('p_cancel')}</Button>
      </div>
    </div>
  )
}

function Trash({ stamp, onDone }) {
  const [t, setT] = useState(null)
  const [ask, setAsk] = useState(false)
  const load = () => launcher.get('/admin/system/data/trash').then((r) => setT(r.data)).catch(fail)
  useEffect(() => { load() }, [stamp])
  if (!t) return null
  const after = () => { setAsk(false); load(); onDone() }
  const restore = (b) => launcher.post('/admin/system/data/trash/restore', { batch: b })
    .then((r) => { notify(tr('p_data_restored', r.data.restored, r.data.kept), 'ok'); after() }).catch(fail)
  const empty = () => launcher.post('/admin/system/data/trash/empty', { expect: t.total })
    .then((r) => { notify(tr('p_data_emptied', size(r.data.deleted)), 'ok'); after() }).catch((e) => { fail(e); after() })
  const right = t.total > 0 && (ask
    ? <span style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
        <span style={{ color: 'var(--dock-danger-text)' }}>{tr('p_data_empty_ask', size(t.total))}</span>
        <Button variant="danger" onClick={empty}>{tr('p_data_empty_go')}</Button>
        <Button variant="secondary" onClick={() => setAsk(false)}>{tr('p_cancel')}</Button>
      </span>
    : <Button variant="dangerSoft" onClick={() => setAsk(true)}>{tr('p_data_empty')}</Button>)
  return (
    <Panel title={tr('p_data_trash')} hint={size(t.total)} right={right} bare>
      <Row className="sub" style={{ display: 'block' }}>{tr('p_data_trash_hint', t.path)}</Row>
      {!t.batches.length && <Row className="empty">{tr('p_data_trash_none')}</Row>}
      {t.batches.map((b) => (
        <Row key={b.batch}>
          <span className="mono">{b.batch}</span>
          <span className="sub ell">{b.services.join(', ')} · {tr('p_data_files_n', b.count)}</span>
          <span className="sp" />
          <b className="mono">{size(b.total)}</b>
          <Button variant="secondary" onClick={() => restore(b.batch)}>{tr('p_data_restore')}</Button>
        </Row>
      ))}
    </Panel>
  )
}

function Outside({ label }) {
  const [list, setList] = useState(null)
  const [busy, setBusy] = useState('')
  useEffect(() => { launcher.get('/admin/system/data/outside').then((r) => setList(r.data)).catch(fail) }, [])
  if (!list) return null
  const measure = (x) => { setBusy(x.path); launcher.post('/admin/system/data/outside/size', { service: x.service, path: x.path })
    .then((r) => setList((l) => l.map((y) => (y.service === x.service && y.path === x.path ? { ...y, ...r.data } : y))))
    .catch(fail).finally(() => setBusy('')) }
  return (
    <Panel title={tr('p_data_outside')} hint={String(list.length)} bare>
      <Row className="sub" style={{ display: 'block' }}>{tr('p_data_outside_hint')}</Row>
      {!list.length && <Row className="empty">{tr('p_data_outside_none')}</Row>}
      {list.map((x) => (
        <Row key={x.service + x.path}>
          <b>{label(x.service)}</b>
          <span className="mono ell" title={x.path}>{x.path}</span>
          <span className="sp" />
          {x.at != null && <span className="sub">{tr('p_data_files_n', x.count)}{x.partial ? ` · ${tr('p_data_partial')}` : ''}</span>}
          {x.at != null && <b className="mono">{x.partial ? '≥ ' : ''}{size(x.total)}</b>}
          <Button variant="secondary" disabled={!!busy} onClick={() => measure(x)}>
            {busy === x.path ? tr('p_data_measuring') : x.at != null ? tr('p_data_refresh') : tr('p_data_measure')}</Button>
        </Row>
      ))}
    </Panel>
  )
}

export default function DataView({ cards = [] }) {
  const [u, setU] = useState(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [open, setOpen] = useState('')
  const load = (refresh) => {
    setBusy(true); setErr('')
    launcher.get('/admin/system/data', { params: refresh ? { refresh: 1 } : {} })
      .then((r) => setU(r.data)).catch((e) => setErr(e?.response?.data?.detail || String(e))).finally(() => setBusy(false))
  }
  useEffect(() => { load(false) }, [])

  const card = (name) => cards.find((c) => c.name === name && !c.project_card) || cards.find((c) => c.name === name)
  const label = (name) => (name === '_portal' ? tr('p_data_portal') : name === '_backups' ? tr('p_data_backups') : card(name)?.service_label || card(name)?.label || name)
  const svcs = (u?.services || []).filter((s) => s.total > 0).sort((a, b) => b.total - a.total)
  const max = Math.max(u?.web_service?.total || 0, u?.data?.total || 0)

  const refresh = (
    <Button variant="secondary" style={{ flex: 'none' }} disabled={busy} onClick={() => load(true)}>
      <Icon name="refresh" size={13} /> {tr('p_data_refresh')}
    </Button>
  )
  return (
    <>
      <Panel title={tr('p_data_summary')} right={refresh} bare
        hint={busy ? tr('p_data_measuring') : u ? tr('p_data_at', new Date(u.at * 1000).toLocaleString()) : ''}>
        {err && <Row className="empty">{err}</Row>}
        {u && <>
          <Line name="web_service" icon="terminal" parts={CODE} d={u.web_service} max={max} />
          <Line name={tr('p_data_all')} icon="stack" parts={KINDS} d={u.data} max={max} />
          <Row><span style={{ width: 18, flex: 'none' }} /><b>{tr('p_data_total')}</b><span className="sp" />
            <b className="mono">{size(u.web_service.total + u.data.total)}</b></Row>
          <Row className="sub" style={{ display: 'block' }}>{tr('p_data_scope', u.root)}</Row>
        </>}
      </Panel>
      {u && (
        <Panel fold open={false} title={tr('p_data_services')} hint={tr('p_home_count', svcs.length)} bare>
          {svcs.map((s) => (
            <Line key={s.name} name={<>{label(s.name)}{s.projects?.length ? <span className="sub"> · {tr('p_data_projects', s.projects.length)}</span> : null}</>}
              icon={card(s.name)?.icon} color={card(s.name)?.color} parts={KINDS} d={s} max={svcs[0]?.total}
              title={tr('p_data_open')} onClick={() => setOpen(open === s.name ? '' : s.name)}>
              {open === s.name && (
                <div style={{ margin: '8px 0 4px 26px', display: 'grid', gap: 4 }}>
                  <div><Clean svc={s.name} bytes={s.clean} onDone={() => load(true)} /></div>
                  {(s.projects || []).map((p) => (
                    <div key={p.name} style={{ borderTop: '1px solid var(--dock-border-default)', paddingTop: 4 }}>
                      <Line name={p.name} parts={KINDS} d={p} max={s.total} />
                      <div style={{ marginLeft: 26 }}><Clean svc={s.name} proj={p.name} bytes={p.clean} onDone={() => load(true)} /></div>
                    </div>
                  ))}
                </div>
              )}
            </Line>
          ))}
        </Panel>
      )}
      {u && <Trash stamp={u.at} onDone={() => load(true)} />}
      {u && <Outside label={label} />}
    </>
  )
}
