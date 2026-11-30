import Select from 'lilak-ui/components/Select.jsx'
import { useEffect, useState } from 'react'
import { Button, tr } from 'lilak-ui'
import { launcher } from '../../api'
import { Panel, Pill, Field, FieldActions, fieldInput, fieldMuted } from './Field'
import { notify } from './settingsMsg'
import RecList from './RecList'

/**
 * PathsAdmin — the host paths, outside the portal's data folder, each service may use
 * (app/routers/reach.py). A service asks the portal before it reads or writes one; a path
 * nobody answered waits here. A manager approves, blocks, adds or takes off paths per
 * service, lets one service (or all) use anything, or blocks one (or all) outright.
 * This portal's alone: nothing here is synced to another server.
 */
const TONE = { approved: 'ok', blocked: 'bad', waiting: 'warn' }

export default function PathsAdmin({ onChanged }) {
  const [d, setD] = useState(null)
  const [add, setAdd] = useState({ service: '', path: '' })
  const fail = (e) => notify(e?.response?.data?.detail || tr('p_failed'), 'bad')
  const took = (r) => { setD(r.data); onChanged?.(); window.dispatchEvent(new Event('portal:requests')) }
  useEffect(() => { launcher.get('/admin/reach').then((r) => setD(r.data)).catch(fail) }, [])
  if (!d) return null

  const word = { approved: tr('p_paths_approved'), blocked: tr('p_paths_blocked'), waiting: tr('p_req_waiting') }
  const mode = (service, m) => launcher.put('/admin/reach/mode', { service, mode: m }).then(took).catch(fail)
  const put = (service, path, status) => launcher.post('/admin/reach/paths', { service, path, status }).then(took).catch(fail)
  const drop = (service, path) => launcher.delete('/admin/reach/paths', { data: { service, path } }).then(took).catch(fail)
  const addPath = () => {
    if (!add.service || !add.path.trim()) { notify(tr('p_paths_need'), 'bad'); return }
    put(add.service, add.path.trim(), 'approved').then(() => setAdd((a) => ({ ...a, path: '' })))
  }
  const modes = (value, onPick, label) => (
    <Select value={value} onChange={(e) => onPick(e.target.value)} style={{ ...fieldInput, maxWidth: 200 }} aria-label={label}>
      <option value="list">{tr('p_paths_mode_list')}</option>
      <option value="allow">{tr('p_paths_mode_allow')}</option>
      <option value="block">{tr('p_paths_mode_block')}</option>
    </Select>
  )
  const waiting = d.services.flatMap((s) => s.paths.filter((p) => p.status === 'waiting').map((p) => ({ ...p, service: s.name })))
  const waitCols = [{ label: tr('p_rec_service'), w: 'minmax(80px, 160px)' }, { label: tr('p_paths_path') }, { label: tr('p_rec_why'), wide: true }]
  const pathCols = [{ label: tr('p_paths_path'), w: 'minmax(0, 2fr)' }, { label: tr('p_rec_state'), w: 'max-content' }, { label: tr('p_rec_why'), wide: true }]
  // What an opened line shows, and its buttons — the same as the rows had before.
  const facts = (p) => (
    <div className="facts">
      <span>{tr('p_rec_service')}</span><span>{p.service}</span>
      <span>{tr('p_paths_path')}</span><span className="mono">{p.path}</span>
      <span>{tr('p_rec_state')}</span><span><Pill tone={TONE[p.status]}>{word[p.status] || p.status}</Pill></span>
      {p.why && <><span>{tr('p_rec_why')}</span><span>{p.why}</span></>}
      {p.by && <><span>{tr('p_rec_by')}</span><span>{p.by}</span></>}
    </div>
  )
  const acts = (svc, p, canDrop) => (
    <div className="acts">
      {p.status !== 'approved' && <Button variant={p.status === 'waiting' ? 'primary' : 'secondary'} onClick={() => put(svc, p.path, 'approved')}>{tr('p_approve')}</Button>}
      {p.status !== 'blocked' && <Button variant="secondary" onClick={() => put(svc, p.path, 'blocked')}>{tr('p_paths_block')}</Button>}
      {canDrop && <Button variant="dangerSoft" onClick={() => drop(svc, p.path)}>{tr('p_remove_2')}</Button>}
    </div>
  )

  return (
    <div>
      <Panel title={tr('p_paths_all')}>
        <Field label={tr('p_paths_every')}>
          {modes(d.all, (m) => mode('', m), tr('p_paths_every'))}
          {d.all !== 'list' && <Pill tone={d.all === 'allow' ? 'warn' : 'bad'}>{tr(d.all === 'allow' ? 'p_paths_all_allowed' : 'p_paths_all_blocked')}</Pill>}
        </Field>
        <Field label={tr('p_what_this_is')}><span style={fieldMuted}>{tr('p_paths_hint')}</span></Field>
      </Panel>

      {waiting.length > 0 && (
        <Panel bare title={tr('p_paths_waiting')} hint={String(waiting.length)}>
          <RecList cols={waitCols} rows={waiting.map((p) => ({
            key: p.service + p.path,
            cells: [p.service, <span key="p" className="mono">{p.path}</span>, p.why || ''],
            detail: <>{facts(p)}{acts(p.service, p, false)}</>,
          }))} />
        </Panel>
      )}

      <Panel title={tr('p_paths_add')}>
        <Field label={tr('p_paths_add')}>
          <Select value={add.service} onChange={(e) => setAdd((a) => ({ ...a, service: e.target.value }))} style={{ ...fieldInput, maxWidth: 180 }}
            aria-label={tr('p_service_3')}>
            <option value="">{tr('p_service_3')}</option>
            {d.installed.map((n) => <option key={n} value={n}>{n}</option>)}
          </Select>
          <input value={add.path} onChange={(e) => setAdd((a) => ({ ...a, path: e.target.value }))} placeholder="/data/run"
            onKeyDown={(e) => { if (e.key === 'Enter') addPath() }} aria-label={tr('p_paths_path')}
            style={{ ...fieldInput, flex: 1, minWidth: 220, fontFamily: 'var(--font-mono)' }} />
        </Field>
        <FieldActions>
          <Button variant="primary" onClick={addPath}>{tr('p_paths_add_btn')}</Button>
          <span style={fieldMuted}>{tr('p_paths_add_hint')}</span>
        </FieldActions>
      </Panel>

      {/* Every service's paths in one list, the service's name (and its mode) over its own. */}
      <Panel bare title={tr('p_paths_by_service')} hint={String(d.services.reduce((n, x) => n + x.paths.length, 0))}>
        <RecList cols={pathCols} empty={tr('p_paths_nobody')} rows={d.services.flatMap((s) => [
          { key: `#${s.name}`, group: (
            <>
              <span>{s.label === s.name ? s.name : `${s.label} · ${s.name}`}</span>
              <span className="sub">{s.paths.length || tr('p_paths_none')}</span>
              <span className="sp" />
              {modes(s.mode, (m) => mode(s.name, m), tr('p_paths_mode_of', s.name))}
            </>
          ) },
          ...s.paths.map((p) => ({
            key: `${s.name}\n${p.path}`, dim: p.status === 'blocked',
            cells: [<span key="p" className="mono">{p.path}</span>, <Pill key="s" tone={TONE[p.status]}>{word[p.status] || p.status}</Pill>,
              [p.why, p.by].filter(Boolean).join(' · ')],
            detail: <>{facts({ ...p, service: s.name })}{acts(s.name, p, true)}</>,
          })),
        ])} />
      </Panel>
    </div>
  )
}
