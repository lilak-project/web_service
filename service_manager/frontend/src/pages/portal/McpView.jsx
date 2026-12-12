import { useEffect, useState } from 'react'
import { Button, tr } from 'lilak-ui'
import { launcher } from '../../api'
import { Panel, Field, Pill, fieldChip, fieldInput, fieldMuted } from './Field'
import { notify } from './settingsMsg'
import { copyText } from './copyText'
import { McpTokens } from './SystemAdmin'

// Manager-only: which Claude/Codex clients reach /mcp, from where, as whom, through which share set.
// Connections are the MCP clients the portal saw in the last 7 days (kept in the DB).
const ago = (sec) => {
  const s = Math.max(0, Date.now() / 1000 - sec)
  return s < 60 ? tr('p_mcp_now') : s < 3600 ? tr('p_mcp_min_ago', Math.round(s / 60))
    : s < 86400 ? tr('p_mcp_hour_ago', Math.round(s / 3600)) : tr('p_mcp_day_ago', Math.round(s / 86400))
}
const LIVE = 15 * 60   // seen within this many seconds = connected now

export default function McpView() {
  const [conns, setConns] = useState(null)
  const [tokens, setTokens] = useState([])
  const [sets, setSets] = useState([])
  const [senders, setSenders] = useState([])
  const load = () => Promise.all([
    launcher.get('/admin/mcp-connections').then((r) => setConns(r.data)),
    launcher.get('/admin/mcp-tokens').then((r) => setTokens(r.data)),
    launcher.get('/share-sets').then((r) => setSets(r.data.sets || [])),
    launcher.get('/admin/senders').then((r) => setSenders(r.data.senders || [])),
  ]).catch((e) => notify(e?.response?.data?.detail || String(e), 'bad'))
  useEffect(() => { load(); const t = setInterval(load, 30000); return () => clearInterval(t) }, [])

  // Every set, plus any other scope a token carries ("" = the whole portal).
  const usable = tokens.filter((t) => !t.revoked && !t.expired)
  const scopes = [...new Set([...sets.map((s) => `set:${s.name}`), ...usable.map((t) => t.scope_label), ...(conns || []).map((c) => c.scope_label)])]
  const now = Date.now() / 1000
  const live = (conns || []).filter((c) => now - c.last < LIVE)

  // #50: one line a connection — who runs it, its MCP name, what it reaches, what it sends, when, last call.
  const sentBy = Object.fromEntries(senders.map((r) => [r.token_id, r]))
  const lastOf = (id) => Math.max(0, ...(conns || []).filter((c) => c.tid === id).map((c) => c.last))
  const reachOf = (t) => {
    const set = t.scope_label?.startsWith('set:') && sets.find((s) => `set:${s.name}` === t.scope_label)
    return set ? Object.entries(set.members || {}).map(([svc, proj]) => (proj ? `${svc}/${proj}` : svc))
      : t.scope_label ? t.scope_label.split(',') : [tr('p_mcp_all')]
  }
  const Tasks = (
    <Panel title={tr('p_mcp_tasks')} hint={tr('p_mcp_tasks_hint')}>
      {usable.map((t) => {
        const r = sentBy[t.id]
        const when = !r ? '' : r.reads === 'schedule' ? (r.reads_at || tr('p_ib_reads_schedule')) : tr('p_ib_reads_' + r.reads)
        const last = lastOf(t.id)
        return (
          <Field key={t.id} label={t.client || t.name} align="start">
            <span style={{ fontWeight: 600 }}>{r ? r.name : tr('p_mcp_task_none')}</span>
            {r?.task && <span style={fieldChip} className="mono" title={tr('p_mcp_task_sched')}>⏱ {r.task}</span>}
            {r && r.status !== 'approved' && <Pill tone="warn">{r.status}</Pill>}
            {reachOf(t).map((x) => <span key={x} style={fieldChip} className="mono">{x}</span>)}
            <Pill tone={t.can_write ? 'ok' : undefined}>{tr(t.can_write ? 'p_mcp_task_write' : 'p_mcp_task_read')}</Pill>
            {r && r.kinds.map((k) => <Pill key={k}>{tr('p_ib_k_' + k)}</Pill>)}
            {when && <span style={fieldMuted}>{when}</span>}
            <span style={fieldMuted}>· {last ? ago(last) : tr('p_mcp_task_never')}</span>
          </Field>
        )
      })}
    </Panel>
  )

  return (
    <>
      {Tasks}
      <Panel title={tr('p_mcp_by_set')} right={<Button variant="secondary" onClick={load}>{tr('p_refresh')}</Button>}>
        {scopes.map((sc) => {
          const tk = usable.filter((t) => t.scope_label === sc)
          const on = live.filter((c) => c.scope_label === sc)
          return (
            <Field key={sc || '*'} label={sc ? sc.replace(/^set:/, '') : tr('p_mcp_all')}>
              <Pill tone={tk.length ? 'ok' : undefined}>{tr('p_mcp_n_tokens', tk.length)}</Pill>
              <Pill tone={on.length ? 'ok' : undefined}>{tr('p_mcp_n_live', on.length)}</Pill>
              {tk.map((t) => <span key={t.id} style={fieldChip} className="mono" title={t.name}>{t.client || t.name}{t.can_write ? ' ✎' : ''}</span>)}
            </Field>
          )
        })}
      </Panel>

      <Panel fold open={false} title={tr('p_mcp_add_cmd')} hint={tr('p_mcp_add_cmd_hint')}>
        {usable.filter((t) => t.client).map((t) => {
          const cmd = `claude mcp add --transport http ${t.client} ${location.origin}/mcp --header "Authorization: Bearer <token>"`
          return (
            <Field key={t.id} label={t.client}>
              <span style={{ ...fieldMuted, minWidth: '4em', flex: 'none' }}>{t.scope_label ? t.scope_label.replace(/^set:/, '') : tr('p_mcp_all')}</span>
              <input readOnly className="mono" style={{ ...fieldInput, flex: 1, minWidth: 240 }} value={cmd} aria-label={tr('p_mcp_add_cmd')}
                onFocus={(e) => e.target.select()} />
              <Button variant="secondary" onClick={() => copyText(cmd).then((ok) => notify(tr(ok ? 'p_mcp_copied' : 'p_mcp_copy_failed'), ok ? 'ok' : 'bad'))}>
                {tr('p_mcp_copy')}</Button>
            </Field>
          )
        })}
      </Panel>

      <Panel fold open={false} title={tr('p_mcp_connections')} hint={tr('p_mcp_conn_hint')}>
        {conns && !conns.length && <Field label="—">{tr('p_mcp_no_conn')}</Field>}
        {(conns || []).map((c, i) => (
          <Field key={i} label={c.client || c.agent.split(' ')[0] || tr('p_mcp_unknown_client')}>
            <Pill tone={now - c.last < LIVE ? 'ok' : undefined}>{ago(c.last)}</Pill>
            <Pill>{c.scope_label ? c.scope_label.replace(/^set:/, '') : tr('p_mcp_all')}</Pill>
            <span style={fieldChip}>{c.token}{c.write ? ' ✎' : ''}</span>
            <span style={fieldChip}>{c.owner}</span>
            <span style={fieldMuted}>
              {c.where} · {tr('p_mcp_calls', c.calls)}{c.tool ? ` (${c.tool})` : ''} · {tr('p_mcp_since')} {ago(c.first)}
            </span>
          </Field>
        ))}
      </Panel>

      <McpTokens onChanged={load} />
    </>
  )
}
