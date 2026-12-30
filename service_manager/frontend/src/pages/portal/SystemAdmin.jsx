import { useEffect, useState } from 'react'
import { Button, tr } from 'lilak-ui'
import { launcher } from '../../api'
import { useLang } from '../../context/LangContext'
import { Panel, Field, FieldActions, Pill, fieldInput, fieldMuted } from './Field'
import { notify } from './settingsMsg'
import { copyText } from './copyText'
import RecList from './RecList'
import CloseX from './CloseX'

const input = { ...fieldInput, width: 100 }

// A token's reach, one entry at a time: picked from the list (typing narrows it) or typed
// and Entered; × takes one out. Empty is the whole portal.
export function ScopePick({ id, opts, value, onChange }) {
  const [pick, setPick] = useState('')
  const parts = value ? value.split(',') : []
  const add = (v) => { v = v.trim(); if (v && !parts.includes(v)) onChange([...parts, v].join(',')); setPick('') }
  return (
    <>
      {parts.map((v) => (
        <Pill key={v}>{v} <CloseX title={tr('p_mcp_scope_drop', v)} onClick={() => onChange(parts.filter((x) => x !== v).join(','))} /></Pill>
      ))}
      <input style={{ ...fieldInput, width: 240 }} list={id} placeholder={tr(parts.length ? 'p_mcp_scope_more' : 'p_mcp_scope')}
        aria-label={tr('p_mcp_scope')} value={pick}
        onChange={(e) => { const v = e.target.value; if (opts.some(([k]) => k === v)) add(v); else setPick(v) }}
        onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); add(pick) } }} />
      <datalist id={id}>
        {opts.filter(([k]) => !parts.includes(k)).map(([k, label]) => <option key={k} value={k}>{label}</option>)}
      </datalist>
    </>
  )
}

export function useScopeOpts() {
  // What a scope may name: a share set, a whole service, or one project of a set.
  const [opts, setOpts] = useState([])
  useEffect(() => {
    Promise.all([launcher.get('/share-sets').catch(() => ({ data: {} })), launcher.get('/services').catch(() => ({ data: [] }))])
      .then(([ss, sv]) => {
        const sets = ss.data.sets || []
        setOpts([...new Map([
          ...sets.map((x) => [`set:${x.name}`, tr('p_mcp_scope_set', x.name)]),
          ...(sv.data || []).filter((x) => x.name && !x.builtin).map((x) => [x.name, x.service_label || x.label || x.name]),
          ...sets.flatMap((x) => Object.entries(x.members || {}).map(([svc, proj]) => [`${svc}/${proj}`, x.name])),
        ]).entries()])
      })
  }, [])
  return opts
}

// Manager-only: the tokens Claude and Codex use at /mcp. A new one is shown once,
// here, and cannot be read back; only its hash is kept.
export function McpTokens({ onChanged }) {
  const [rows, setRows] = useState(null)
  // A token named by a link (a share set's token line): opened in the list below, once.
  const [want] = useState(() => {
    try { const v = sessionStorage.getItem('portal.mcpToken'); sessionStorage.removeItem('portal.mcpToken'); return v ? Number(v) : null } catch { return null }
  })
  const [form, setForm] = useState({ name: '', can_write: false, days: 180, scope: '' })
  const [made, setMade] = useState(null)
  const [sure, setSure] = useState(null)
  const fail = (e) => notify(e?.response?.data?.detail || String(e), 'bad')
  const load = () => { onChanged?.(); return launcher.get('/admin/mcp-tokens').then((r) => setRows(r.data)).catch(fail) }
  useEffect(() => { load() }, [])
  const opts = useScopeOpts()
  const [edit, setEdit] = useState(null)          // { id, scope } of the token whose reach is being changed
  const rescope = async () => {
    try { await launcher.put(`/admin/mcp-tokens/${edit.id}`, { scope: edit.scope }); setEdit(null); load() } catch (e) { fail(e) }
  }
  const [named, setNamed] = useState(null)        // { id, client } of the token whose MCP name is being changed
  const rename = async () => {
    try { await launcher.put(`/admin/mcp-tokens/${named.id}`, { client: named.client }); setNamed(null); load() } catch (e) { fail(e) }
  }

  const issue = async () => {
    try {
      const r = await launcher.post('/admin/mcp-tokens', { ...form, days: Number(form.days) })
      setMade({ name: form.name.trim(), token: r.data.token })
      setForm({ name: '', can_write: false, days: 180, scope: '' })
      load()
    } catch (e) { fail(e) }
  }
  const revoke = async (id) => {
    setSure(null)
    try { await launcher.delete(`/admin/mcp-tokens/${id}`); load() } catch (e) { fail(e) }
  }
  const copy = async () => {
    const ok = await copyText(made.token)
    notify(tr(ok ? 'p_mcp_copied' : 'p_mcp_copy_failed'), ok ? 'ok' : 'bad')
  }
  const state = (t) => (t.revoked ? <Pill tone="bad">{tr('p_mcp_revoked')}</Pill>
    : t.expired ? <Pill tone="warn">{tr('p_mcp_expired')}</Pill> : <Pill tone="ok">{tr('p_mcp_active')}</Pill>)
  // Stored in UTC without saying so.
  const day = (iso) => (iso ? new Date(`${iso}Z`).toLocaleString('sv').slice(0, 16) : tr('p_mcp_never'))

  return (
    <Panel fold title={tr('p_mcp_tokens')} right={<Button variant="secondary" onClick={load}>{tr('p_refresh')}</Button>}>
      <Field label={tr('p_what_this_is')}>{tr('p_mcp_hint')}</Field>
      <Field label={tr('p_mcp_new')}>
        <input style={{ ...fieldInput, width: 140 }} placeholder={tr('p_mcp_name')} aria-label={tr('p_mcp_name')} value={form.name}
          onChange={(e) => setForm({ ...form, name: e.target.value })} />
        <ScopePick id="mcp-scope-new" opts={opts} value={form.scope} onChange={(scope) => setForm({ ...form, scope })} />
        <input style={input} type="number" min="1" max="3650" aria-label={tr('p_mcp_days')} value={form.days}
          onChange={(e) => setForm({ ...form, days: e.target.value })} />
        <span style={fieldMuted}>{tr('p_mcp_days')}</span>
        <label style={fieldMuted}>
          <input type="checkbox" checked={form.can_write} onChange={(e) => setForm({ ...form, can_write: e.target.checked })} /> {tr('p_mcp_write')}
        </label>
        <Button variant="primary" disabled={!form.name.trim()} onClick={issue}>{tr('p_mcp_issue')}</Button>
      </Field>
      {made && (
        <Field label={made.name}>
          <input style={{ ...fieldInput, flex: 1, minWidth: 200, fontFamily: 'var(--font-mono)' }} readOnly value={made.token}
            aria-label={tr('p_mcp_tokens')} onFocus={(e) => e.target.select()} />
          <Button variant="primary" onClick={copy}>{tr('p_mcp_copy')}</Button>
          <Button variant="secondary" onClick={() => setMade(null)}>{tr('p_mcp_done')}</Button>
          <span style={fieldMuted}>{tr('p_mcp_once')}</span>
        </Field>
      )}
      {/* One line a token in columns; opened, its reach in full and the buttons (as the inbox's list). */}
      {rows && (
        <div style={{ gridColumn: '1 / -1', padding: 0, display: 'block', color: 'inherit' }}>
          <RecList openKey={want} cols={[{ label: tr('p_rec_name'), w: 'minmax(0, 1.6fr)' }, { label: tr('p_rec_reach') }, { label: tr('p_rec_owner'), w: 'minmax(0, .8fr)', wide: true },
            { label: tr('p_rec_expires'), w: 'max-content', wide: true }, { label: tr('p_rec_used'), w: 'max-content', wide: true },
            { label: tr('p_rec_state'), w: 'max-content' }]}
            rows={rows.map((t) => {
              const reach = t.scope_label ? `${opts.find(([k]) => k === t.scope_label)?.[1] || t.scope_label} (${t.scope_label})` : tr('p_mcp_all')
              return {
                key: t.id, dim: t.revoked,
                cells: [<span key="n" className="mono">{t.client || t.name}{t.can_write ? ' ✎' : ''}{t.client && t.client !== t.name && <span style={fieldMuted}> · {t.name}</span>}</span>, t.scope_label || tr('p_mcp_all'), t.owner,
                  t.expires_at.slice(0, 10), day(t.last_used_at), state(t)],
                detail: (
                  <>
                    <div className="facts">
                      <span>{tr('p_mcp_client')}</span><span className="mono">{t.client || tr('p_mcp_no_client')}</span>
                      <span>{tr('p_rec_reach')}</span><span>{reach}</span>
                      <span>{tr('p_rec_access')}</span><span>{t.can_write ? tr('p_mcp_write') : tr('p_mcp_read')}</span>
                      <span>{tr('p_rec_owner')}</span><span>{t.owner}</span>
                      <span>{tr('p_rec_expires')}</span><span>{t.expires_at.slice(0, 10)}</span>
                      <span>{tr('p_rec_used')}</span><span>{day(t.last_used_at)}</span>
                    </div>
                    {edit?.id === t.id && (
                      <div className="acts">
                        <ScopePick id={`mcp-scope-${t.id}`} opts={opts} value={edit.scope} onChange={(scope) => setEdit({ ...edit, scope })} />
                        <Button variant="primary" onClick={rescope}>{tr('p_save')}</Button>
                        <Button variant="secondary" onClick={() => setEdit(null)}>{tr('p_cancel')}</Button>
                      </div>
                    )}
                    {named?.id === t.id && (
                      <div className="acts">
                        <input style={{ ...fieldInput, width: 180 }} className="mono" placeholder="mcp-manage" aria-label={tr('p_mcp_client')}
                          value={named.client} onChange={(e) => setNamed({ ...named, client: e.target.value })}
                          onKeyDown={(e) => { if (e.key === 'Enter') rename() }} />
                        <Button variant="primary" onClick={rename}>{tr('p_save')}</Button>
                        <Button variant="secondary" onClick={() => setNamed(null)}>{tr('p_cancel')}</Button>
                        <span style={fieldMuted}>{tr('p_mcp_client_hint')}</span>
                      </div>
                    )}
                    {!t.revoked && edit?.id !== t.id && named?.id !== t.id && (
                      <div className="acts">
                        {sure !== t.id ? <>
                          <Button variant="secondary" onClick={() => setEdit({ id: t.id, scope: t.scope_label || '' })}>{tr('p_mcp_scope_edit')}</Button>
                          <Button variant="secondary" onClick={() => setNamed({ id: t.id, client: t.client || '' })}>{tr('p_mcp_client_edit')}</Button>
                          <Button variant="dangerSoft" onClick={() => setSure(t.id)}>{tr('p_mcp_revoke')}</Button>
                        </> : <>
                          <Button variant="primary" onClick={() => revoke(t.id)}>{tr('p_mcp_revoke_confirm')}</Button>
                          <Button variant="secondary" onClick={() => setSure(null)}>{tr('p_cancel')}</Button>
                        </>}
                      </div>
                    )}
                  </>
                ),
              }
            })} />
        </div>
      )}
    </Panel>
  )
}

// Manager-only: the managed-service port window. Widening it lets more sessions
// run at once (each launched service claims one loopback port from this range).
// Start this portal on its own: a LaunchAgent on a Mac (next login), a systemd user unit on
// Linux without sudo (next boot). A system unit or Docker is shown, not changed (managed:false).
function Autostart() {
  const [a, setA] = useState(null)
  const fail = (e) => notify(e?.response?.data?.detail || String(e), 'bad')
  useEffect(() => { launcher.get('/admin/system/autostart').then((r) => setA(r.data)).catch(() => {}) }, [])
  if (!a?.available) return null
  const flip = () => launcher.put('/admin/system/autostart', { on: !a.on })
    .then((r) => { setA(r.data); notify(tr(r.data.on ? 'p_autostart_on_saved' : 'p_autostart_off_saved'), 'ok') }).catch(fail)
  const mac = a.mode === 'mac'
  return (
    <Panel title={tr(mac ? 'p_autostart' : 'p_autostart_boot')}>
      <Field label={tr(mac ? 'p_autostart_label' : 'p_autostart_label_server')}>
        {a.on ? <Pill tone="ok">{tr('p_autostart_yes')}</Pill> : <Pill>{tr('p_autostart_no')}</Pill>}
        {a.managed && <Button variant={a.on ? 'secondary' : 'primary'} onClick={flip}>{tr(a.on ? 'p_autostart_turn_off' : 'p_autostart_turn_on')}</Button>}
      </Field>
      <Field label="">{<span style={fieldMuted}>{tr(`p_autostart_hint${mac ? '' : '_' + a.mode}`)}</span>}</Field>
    </Panel>
  )
}

// The autostart services the portal starts again when they die (autostart.watch).
// Shown so a service the watchdog gave up on is seen, not just logged.
function Watch() {
  const [w, setW] = useState(null)
  useEffect(() => {
    const load = () => launcher.get('/admin/system/watch').then((r) => setW(r.data)).catch(() => {})
    load(); const t = setInterval(load, 15000); return () => clearInterval(t)
  }, [])
  if (!w?.services?.length) return null
  const pill = (r) => r.running ? <Pill tone="ok">{tr('p_watch_up')}</Pill>
    : r.stopped_by_hand ? <Pill>{tr('p_watch_stopped')}</Pill>
    : r.gave_up ? <Pill tone="bad">{tr('p_watch_gave_up')}</Pill>
    : <Pill tone="warn">{tr('p_watch_down')}</Pill>
  return (
    <Panel title={tr('p_watch')} hint={w.paused ? tr('p_watch_paused') : ''}>
      {w.services.map((r) => (
        <Field key={r.key} label={r.key}>
          {pill(r)}
          {r.revived > 0 && <span style={fieldMuted}>{tr('p_watch_revived', r.revived)}</span>}
          {r.last_error && <span style={{ ...fieldMuted, color: 'var(--dock-danger-text)' }}>{r.last_error}</span>}
        </Field>
      ))}
      <Field label="">{<span style={fieldMuted}>{tr('p_watch_hint', w.every)}</span>}</Field>
    </Panel>
  )
}

// Projects nobody used for this many hours are stopped (app/idle.py); opening one starts it again.
function Idle() {
  const [d, setD] = useState(null)
  const [hours, setHours] = useState('')
  const took = (r) => { setD(r.data); setHours(String(r.data.decided ? r.data.hours : r.data.default)) }
  useEffect(() => { launcher.get('/admin/system/idle').then(took).catch(() => {}) }, [])
  if (!d) return null
  const n = Number(hours)
  const bad = hours === '' || !Number.isInteger(n) || n < 0 || n > d.max
  const save = () => launcher.put('/admin/system/idle', { hours: n })
    .then((r) => { took(r); notify(tr('p_idle_saved'), 'ok') })
    .catch((e) => notify(e?.response?.data?.detail || String(e), 'bad'))
  return (
    <Panel title={tr('p_idle')}>
      <Field label={tr('p_idle_after')}>
        <input style={input} type="number" min={0} max={d.max} value={hours} aria-label={tr('p_idle_after')}
          onChange={(e) => setHours(e.target.value)} />
        <span style={fieldMuted}>{tr('p_idle_unit', bad ? null : n, d.default)}</span>
        <Button variant="primary" disabled={bad || (d.decided && n === d.hours)} onClick={save}>{tr('p_save')}</Button>
      </Field>
      {!d.decided && <Field label=""><span style={fieldMuted}>{tr('p_idle_undecided')}</span></Field>}
      {d.resting.length > 0 && <Field label={tr('p_home_rest')}>{d.resting.map((r) => <Pill key={r.key}>{r.key}</Pill>)}</Field>}
      <Field label="">{<span style={fieldMuted}>{tr('p_idle_hint')}</span>}</Field>
    </Panel>
  )
}

export default function SystemAdmin() {
  const { lang } = useLang()
  const [d, setD] = useState(null)          // server status
  const [start, setStart] = useState('')
  const [end, setEnd] = useState('')
  const [msg, setMsg] = useState('')
  const flash = (m, tone) => { setMsg(m); notify(m, tone); setTimeout(() => setMsg(''), 3000) }

  const load = () => launcher.get('/admin/system/ports').then((r) => {
    setD(r.data); setStart(String(r.data.start)); setEnd(String(r.data.end))
  }).catch((e) => flash(e?.response?.data?.detail || String(e), 'bad'))
  useEffect(() => { load() }, [])

  const save = async () => {
    try {
      const r = await launcher.put('/admin/system/ports', { start: Number(start), end: Number(end) })
      setD(r.data); flash(tr("p_port_range_saved"), 'ok')
    } catch (e) { flash(e?.response?.data?.detail || String(e), 'bad') }
  }

  const [restarting, setRestarting] = useState(null)   // names being restarted
  const [sure, setSure] = useState(false)              // two-step: no window.confirm in the portal frame
  const restart = async () => {
    setSure(false)
    try {
      const r = await launcher.post('/admin/system/restart')
      setRestarting(r.data.restarting)
      flash(tr('p_restart_started', r.data.restarting.length), 'ok')
    } catch (e) { flash(e?.response?.data?.detail || String(e), 'bad') }
  }

  if (!d) return <div className="set-msg">{msg || '…'}</div>

  const slots = (Number(end) - Number(start) + 1)
  const dirty = Number(start) !== d.start || Number(end) !== d.end
  const bad = !(start && end) || Number(end) < Number(start) || slots < 1

  return (
    <>
      <Autostart />
      <Watch />
      <Idle />
      <Panel title={tr("p_service_port_pool")} hint={msg}
        right={<Button variant="secondary" onClick={load}>{tr("p_refresh")}</Button>}>
        <Field label={tr("p_in_use")}>
          <Pill>{tr("p_total")} {d.total}</Pill>
          <Pill tone="warn">{tr("p_in_use_2")} {d.in_use}</Pill>
          <Pill tone={d.free ? 'ok' : 'bad'}>{tr("p_free")} {d.free}</Pill>
        </Field>

        <Field label={tr("p_range")}>
          <input style={input} type="number" value={start} onChange={(e) => setStart(e.target.value)} />
          <span style={fieldMuted}>–</span>
          <input style={input} type="number" value={end} onChange={(e) => setEnd(e.target.value)} />
          <span style={{ color: bad ? 'var(--dock-danger-text)' : 'var(--dock-text-secondary)' }}>
            = {Number.isFinite(slots) ? slots : '?'} {tr("p_slots")}
          </span>
        </Field>
        <FieldActions>
          <Button variant="primary" disabled={!dirty || bad} onClick={save}>{tr("p_save")}</Button>
          <span style={fieldMuted}>
            {tr("p_default_allowed_up_to_slots", d.default_start, d.default_end, d.min, d.max, d.max_slots)}
          </span>
        </FieldActions>

        <Field label={tr("p_what_this_is")}>
          {tr("p_each_running_session_claims_one", d.portal_port)}
        </Field>
      </Panel>

      <Panel title={tr('p_restart_all')}>
        <Field label={tr('p_what_this_is')}>{tr('p_restart_all_hint')}</Field>
        <FieldActions>
          {sure
            ? <>
                <Button variant="primary" onClick={restart}>{tr('p_restart_confirm')}</Button>
                <Button variant="secondary" onClick={() => setSure(false)}>{tr('p_cancel')}</Button>
              </>
            : <Button variant="secondary" onClick={() => setSure(true)}>{tr('p_restart_all')}</Button>}
          {restarting && <span style={fieldMuted}>{restarting.join(', ') || tr('p_restart_none')}</span>}
        </FieldActions>
      </Panel>
    </>
  )
}
