// Jobs and usage: what runs now, and how much of the machine (and of the portal's own memory
// limit, which is reached long before the machine's) is in use. Reads again only while shown.
import { useEffect, useRef, useState } from 'react'
import { Button, DataTable, useLang } from 'lilak-ui'
import { get } from '../api'
import { bar, bytes, muted, page, Refresh } from './Views'

const pct = (a, b) => (b ? Math.round((a / b) * 100) : 0)
const tone = (p) => (p >= 90 ? 'var(--dock-danger-text)' : p >= 75 ? 'var(--dock-warning-text)' : 'var(--dock-success-text)')
const span = (s) => {
  const d = Math.floor(s / 86400), h = Math.floor(s / 3600) % 24, m = Math.floor(s / 60) % 60
  const two = (n) => String(n).padStart(2, '0')
  return `${d ? `${d}d ` : ''}${d || h ? `${two(h)}:` : ''}${two(m)}:${two(s % 60)}`
}

function Line({ p, color }) {
  return (
    <div style={{ height: 6, borderRadius: 3, background: 'var(--dock-border-default)', overflow: 'hidden' }}>
      <div style={{ height: '100%', width: `${Math.min(100, p)}%`, background: color || tone(p) }} />
    </div>
  )
}

function Meter({ title, value, p, note, warn }) {
  return (
    <div style={{ flex: '1 1 220px', minWidth: 0, padding: 12, borderRadius: 8, border: '1px solid var(--dock-border-default)', background: 'var(--dock-surface)', display: 'flex', flexDirection: 'column', gap: 6 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8, fontSize: 'var(--fs-small, 12px)' }}>
        <span style={{ fontWeight: 600, minWidth: 0, overflowWrap: 'anywhere' }}>{title}</span>
        <span style={{ fontFamily: 'var(--font-mono)', flexShrink: 0 }}>{value} · {p}%</span>
      </div>
      <Line p={p} />
      <div style={muted}>{note}</div>
      {warn && <div style={{ ...muted, color: 'var(--dock-danger-text)' }}>{warn}</div>}
    </div>
  )
}

// A table with its own scroller would be squeezed to nothing by the page column.
const Wide = ({ children }) => <div style={{ flexShrink: 0 }}>{children}</div>
const H = ({ children }) => <div style={{ fontWeight: 600, marginTop: 8 }}>{children}</div>

export default function Load({ tid, on, every }) {
  const { t } = useLang()
  const [d, setD] = useState(null)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const [by, setBy] = useState('rss')
  const now = useRef(tid)
  now.current = tid
  const load = () => {
    setBusy(true)
    return get(`/api/${tid}/load`)
      .then((x) => { if (now.current === tid) { setD(x); setErr('') } }, (e) => { if (now.current === tid) setErr(String(e.message || e)) })
      .finally(() => setBusy(false))
  }
  useEffect(() => { setD(null); setErr('') }, [tid])
  useEffect(() => {
    if (!tid || !on) return undefined
    let timer, over = false
    const again = () => { (document.hidden ? Promise.resolve() : load()).then(() => { if (!over) timer = setTimeout(again, every * 1000) }) }
    again()
    return () => { over = true; clearTimeout(timer) }
  }, [tid, on, every]) // eslint-disable-line react-hooks/exhaustive-deps

  const mono = { mono: true }
  const jobCols = [
    { key: 'label', header: t('col_job'), width: '30%', render: (j) => <span title={j.args}>{j.label || j.comm}{j.label && <span style={muted}> {j.comm}</span>}</span>, ...mono },
    { key: 'service', header: t('col_from'), render: (j) => (j.service ? j.service + (j.project && j.project !== j.service ? `/${j.project}` : '') : `${t('by_hand')} (${j.user})`) },
    { key: 'run', header: t('col_run'), ...mono },
    { key: 'progress', header: t('col_progress'), render: (j) => j.progress != null && (
      <span style={{ display: 'grid', gridTemplateColumns: '34px 1fr', alignItems: 'center', gap: 6 }}>{j.progress}%<Line p={j.progress} color="var(--dock-info-text)" /></span>) },
    { key: 'secs', header: t('col_time'), render: (j) => span(j.secs), ...mono },
    { key: 'cpu', header: t('col_cpu'), render: (j) => `${Math.round(j.cpu)}%`, ...mono },
    { key: 'rss', header: t('col_mem'), render: (j) => bytes(j.rss), ...mono },
    { key: 'pid', header: 'pid', muted: true, ...mono },
  ]
  const jobs = d?.jobs.filter((j) => j.job) || []
  const helpers = d?.jobs.filter((j) => !j.job) || []
  const used = d && d.mem.total - d.mem.available
  return (
    <div style={page}>
      <div style={bar}>
        <Refresh busy={busy && !d} onClick={load} />
        <span style={muted}>{d ? `${d.host} · ` : ''}{t('load_every', every)}</span>
      </div>
      {err && <div style={{ ...muted, color: 'var(--dock-danger-text)', whiteSpace: 'pre-wrap' }}>{err}</div>}
      {d && (
        <>
          <div style={{ ...bar, alignItems: 'stretch' }}>
            {d.limits.map((c) => {
              const name = c.path.split('/').pop().replace(/^([0-9a-f]{12})[0-9a-f]+$/, '$1')
              return (
                <Meter key={c.path} title={t('cap_title', name)} value={t('of', bytes(c.rss), bytes(c.limit))} p={pct(c.rss, c.limit)}
                  note={<>{name === 'lilak-portal.service' && <>{t('cap_portal')}<br /></>}{t('cap_note', bytes(c.cache), c.peak ? bytes(c.peak) : '-')}<br />{t('swap')} {t('of', bytes(c.swap || 0), c.swap_limit ? bytes(c.swap_limit) : t('no_limit'))}</>}
                  warn={c.oom ? t('cap_oom', c.oom) : ''} />
              )
            })}
            <Meter title={t('memory')} value={t('of', bytes(used), bytes(d.mem.total))} p={pct(used, d.mem.total)}
              note={`${t('swap')} ${t('of', bytes(d.mem.swap_used), bytes(d.mem.swap))}`} />
            <Meter title={t('cpu')} value={`${(d.cpu * d.cores / 100).toFixed(1)} / ${d.cores}`} p={Math.round(d.cpu)}
              note={t('cpu_note', d.cores, d.load.map((x) => x.toFixed(1)).join(' '))} />
          </div>

          <H>{t('jobs_title', jobs.length)}</H>
          {jobs.length ? <Wide><DataTable zebra scroll rowKey={(j) => j.pid} rows={jobs} columns={jobCols} /></Wide> : <div style={muted}>{t('jobs_none')}</div>}
          {helpers.length > 0 && (
            <>
              <H>{t('helpers_title', helpers.length)}</H>
              <Wide><DataTable zebra scroll rowKey={(j) => j.pid} rows={helpers} columns={jobCols.filter((c) => !['run', 'progress'].includes(c.key))} /></Wide>
            </>
          )}

          <H>{t('where_title')}</H>
          <DataTable zebra rowKey={(g) => g.place} rows={d.groups} columns={[
            { key: 'place', header: t('col_where'), render: (g) => t('place_' + g.place) },
            { key: 'n', header: t('col_count'), ...mono },
            { key: 'cpu', header: t('col_cpu'), render: (g) => `${Math.round(g.cpu)}%`, ...mono },
            { key: 'rss', header: t('col_mem'), render: (g) => bytes(g.rss), ...mono },
          ]} />
          <div style={muted}>{t('core_note')}</div>

          <div style={{ ...bar, marginTop: 8 }}>
            <span style={{ fontWeight: 600 }}>{t('procs_title')}</span>
            {[['rss', 'by_mem'], ['cpu', 'by_cpu']].map(([k, l]) => <Button key={k} variant={by === k ? 'primary' : 'secondary'} onClick={() => setBy(k)}>{t(l)}</Button>)}
          </div>
          <DataTable zebra rowKey={(p) => p.pid} rows={[...d.procs].sort((a, b) => b[by] - a[by]).slice(0, 15)} columns={[
            { key: 'comm', header: t('col_name'), ...mono },
            { key: 'user', header: t('col_user'), ...mono },
            { key: 'place', header: t('col_where'), render: (p) => t('place_' + p.place) },
            { key: 'cpu', header: t('col_cpu'), render: (p) => `${Math.round(p.cpu)}%`, ...mono },
            { key: 'rss', header: t('col_mem'), render: (p) => bytes(p.rss), ...mono },
            { key: 'secs', header: t('col_time'), render: (p) => span(p.secs), ...mono },
            { key: 'pid', header: 'pid', muted: true, ...mono },
          ]} />

          <H>{t('oom_title')}</H>
          {d.oom.length ? (
            <DataTable zebra rowKey={(o) => `${o.at}${o.pid}`} rows={d.oom} columns={[
              { key: 'at', header: t('col_when'), render: (o) => o.at.replace('T', ' '), ...mono },
              { key: 'comm', header: t('col_name'), ...mono },
              { key: 'pid', header: 'pid', muted: true, ...mono },
              { key: 'rss', header: t('col_mem'), render: (o) => bytes(o.rss), ...mono },
              { key: 'cgroup', header: t('col_why'), render: (o) => t(o.cgroup ? 'oom_cgroup' : 'oom_machine') },
            ]} />
          ) : <div style={muted}>{t('oom_none')}</div>}
        </>
      )}
    </div>
  )
}
