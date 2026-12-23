// The text and table views (jobs and usage: Load.jsx). Each asks the backend for a named, fixed command on the
// chosen target; nothing typed here reaches a shell.
import { useEffect, useState } from 'react'
import { Button, DataTable, Select, SubTabs, useLang } from 'lilak-ui'
import { get } from '../api'

export const bytes = (n) => {
  if (n == null) return ''
  const u = ['B', 'K', 'M', 'G', 'T', 'P']
  let i = 0
  while (n >= 1024 && i < u.length - 1) { n /= 1024; i++ }
  return `${n.toFixed(n < 10 && i ? 1 : 0)}${u[i]}`
}

function useRun(url) {
  const [r, setR] = useState(null)
  const [busy, setBusy] = useState(false)
  const load = () => {
    if (!url) return
    setBusy(true)
    get(url).then(setR, (e) => setR({ err: String(e.message || e), out: '' })).finally(() => setBusy(false))
  }
  useEffect(load, [url]) // eslint-disable-line react-hooks/exhaustive-deps
  return [r, busy, load]
}

export const page = { height: '100%', overflow: 'auto', padding: 16, display: 'flex', flexDirection: 'column', gap: 10 }
export const bar = { display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }
const pre = {
  margin: 0, padding: 10, fontFamily: 'var(--font-mono)', fontSize: 'var(--fs-tiny, 11px)', lineHeight: 1.45,
  background: 'var(--dock-surface-sunken, var(--dock-surface))', color: 'var(--dock-text-primary)',
  border: '1px solid var(--dock-border-default)', borderRadius: 8, whiteSpace: 'pre-wrap', wordBreak: 'break-all',
  overflow: 'auto', flex: 1, minHeight: 120,
}
export const muted = { color: 'var(--dock-text-muted)', fontSize: 'var(--fs-tiny, 11px)', fontFamily: 'var(--font-mono)' }

function Result({ r, busy, children }) {
  const { t } = useLang()
  if (!r) return <div style={muted}>{busy ? t('loading') : ''}</div>
  return (
    <>
      <div style={muted}>{r.cmd && `$ ${r.cmd}`}{r.ms != null && `  · ${r.ms} ms`}{r.rc ? `  · rc ${r.rc}` : ''}</div>
      {r.err && <div style={{ ...muted, color: 'var(--dock-danger-text)', whiteSpace: 'pre-wrap' }}>{r.err}</div>}
      {children || <pre style={pre}>{r.out || t('empty')}</pre>}
    </>
  )
}

export function Refresh({ busy, onClick }) {
  const { t } = useLang()
  return <Button variant="secondary" onClick={onClick} disabled={busy}>{busy ? t('loading') : t('refresh')}</Button>
}

function TextView({ tid, choices, lines: withLines = true }) {
  const { t } = useLang()
  const [which, setWhich] = useState(choices[0])
  const [lines, setLines] = useState(300)
  const [r, busy, load] = useRun(tid && `/api/${tid}/run/${which}?lines=${lines}`)
  return (
    <div style={page}>
      <div style={bar}>
        {choices.length > 1 && <SubTabs tabs={choices.map((c) => [c, t('cmd_' + c)])} active={which} onChange={setWhich} />}
        {withLines && (
          <Select value={String(lines)} onChange={(e) => setLines(Number(e.target.value))}>
            {[100, 300, 1000, 3000].map((n) => <option key={n} value={n}>{t('lines', n)}</option>)}
          </Select>
        )}
        <Refresh busy={busy} onClick={load} />
      </div>
      <Result r={r} busy={busy} />
    </div>
  )
}

export const Logs = ({ tid }) => <TextView tid={tid} choices={['journal', 'syslog', 'auth']} />
export const Logins = ({ tid }) => <TextView tid={tid} choices={['who', 'last', 'failed']} />
export const K8s = ({ tid }) => <TextView tid={tid} choices={['k8s_nodes', 'k8s_pods', 'k8s_top_nodes', 'k8s_top_pods']} lines={false} />

export function Users({ tid }) {
  const { t } = useLang()
  const [all, setAll] = useState(false)
  const [r, busy, load] = useRun(tid && `/api/${tid}/users`)
  const [hr, setHr] = useState(null)
  const [hb, setHb] = useState(false)
  const sizeHomes = () => { setHb(true); get(`/api/${tid}/run/homes`).then(setHr, (e) => setHr({ err: String(e.message) })).finally(() => setHb(false)) }
  useEffect(() => setHr(null), [tid])
  const size = Object.fromEntries((hr?.rows || []).map((x) => [x.path, x.size]))
  const rows = (r?.rows || []).filter((u) => all || u.login)
  return (
    <div style={page}>
      <div style={bar}>
        <Refresh busy={busy} onClick={load} />
        <Button variant="secondary" onClick={() => setAll(!all)}>{all ? t('login_only') : t('show_system')}</Button>
        <Button variant="secondary" onClick={sizeHomes} disabled={hb}>{hb ? t('loading') : t('home_size')}</Button>
        <span style={muted}>{t('n_accounts', rows.length)}</span>
      </div>
      {r?.err && <div style={{ ...muted, color: 'var(--dock-danger-text)' }}>{r.err}</div>}
      {hr?.err && <div style={{ ...muted, color: 'var(--dock-danger-text)' }}>{hr.err}</div>}
      <DataTable zebra stickyHeader rowKey={(u) => u.user} rows={rows} emptyText={busy ? t('loading') : t('empty')} columns={[
        { key: 'user', header: t('col_user'), mono: true },
        { key: 'uid', header: 'uid', mono: true, muted: true },
        { key: 'name', header: t('col_name') },
        { key: 'groups', header: t('col_groups'), render: (u) => [u.primary, ...u.groups.filter((g) => g !== u.primary)].join(', ') },
        { key: 'home', header: t('col_home'), mono: true, muted: true },
        { key: 'size', header: t('col_size'), mono: true, render: (u) => bytes(size[u.home]) },
        { key: 'shell', header: 'shell', mono: true, muted: true },
      ]} />
      {hr && <div style={muted}>{t('home_note')}</div>}
    </div>
  )
}

export function Disk({ tid }) {
  const { t } = useLang()
  const [df, busy, load] = useRun(tid && `/api/${tid}/run/df`)
  const [paths, setPaths] = useState([])
  const [pi, setPi] = useState(null)
  const [du, setDu] = useState(null)
  const [dbusy, setDbusy] = useState(false)
  useEffect(() => { setDu(null); setPi(null); if (tid) get(`/api/${tid}/du_paths`).then(setPaths, () => setPaths([])) }, [tid])
  const runDu = (i) => { setPi(i); setDbusy(true); get(`/api/${tid}/run/du?path=${i}`).then(setDu, (e) => setDu({ err: String(e.message) })).finally(() => setDbusy(false)) }
  const pct = (p) => (
    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
      <span style={{ minWidth: 32, textAlign: 'right' }}>{p}%</span>
      <span style={{ width: 60, flexShrink: 0, height: 6, borderRadius: 3, background: 'var(--dock-border-default)', overflow: 'hidden' }}>
        <span style={{ display: 'block', height: '100%', width: `${p}%`, background: p >= 90 ? 'var(--dock-danger-text)' : p >= 75 ? 'var(--dock-warning-text)' : 'var(--dock-success-text)' }} />
      </span>
    </span>
  )
  const top = du?.rows?.[0]?.size || 1
  return (
    <div style={page}>
      <div style={bar}><Refresh busy={busy} onClick={load} /></div>
      <Result r={df} busy={busy}>
        <DataTable zebra rowKey={(x) => x.mount} rows={df?.rows || []} columns={[
          { key: 'mount', header: t('col_mount'), mono: true },
          { key: 'fs', header: t('col_fs'), mono: true, muted: true },
          { key: 'type', header: t('col_type'), mono: true, muted: true },
          { key: 'size', header: t('col_size'), mono: true, render: (x) => bytes(x.size) },
          { key: 'used', header: t('col_used'), mono: true, render: (x) => bytes(x.used) },
          { key: 'avail', header: t('col_avail'), mono: true, render: (x) => bytes(x.avail) },
          { key: 'pct', header: '%', render: (x) => pct(x.pct) },
        ]} />
      </Result>
      <div style={{ ...bar, marginTop: 8 }}>
        <span style={{ fontWeight: 600 }}>{t('du_title')}</span>
        {paths.map((p, i) => (
          <Button key={p} variant={pi === i ? 'primary' : 'secondary'} onClick={() => runDu(i)} disabled={dbusy}>{p}</Button>
        ))}
        {dbusy && <span style={muted}>{t('du_wait')}</span>}
      </div>
      {du && (
        <Result r={du} busy={dbusy}>
          <DataTable zebra rowKey={(x) => x.path} rows={du.rows || []} columns={[
            { key: 'path', header: t('col_path'), mono: true },
            { key: 'size', header: t('col_size'), mono: true, render: (x) => bytes(x.size) },
            { key: 'bar', header: '', render: (x) => <span style={{ display: 'inline-block', height: 6, borderRadius: 3, width: `${Math.round((x.size / top) * 160)}px`, background: 'var(--dock-info-text)' }} /> },
          ]} />
          <div style={muted}>{t('du_note')}</div>
        </Result>
      )}
    </div>
  )
}
