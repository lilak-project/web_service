import { useState } from 'react'
import { Button, tr } from 'lilak-ui'
import { launcher } from '../../api'
import { Panel, Field, FieldActions, fieldInput, fieldMuted } from './Field'
import { notify } from './settingsMsg'
import { copyText } from './copyText'
import { ScopePick, useScopeOpts } from './SystemAdmin'

/**
 * AutoTaskForm — a scheduled task and the MCP token that is its own (POST /api/admin/auto/task).
 * `task`: one written down but not made (new:…), one that gets a new token (mcp:…), or none.
 * The token is in the answer once: the line to paste in a terminal stays until it is closed.
 */
export default function AutoTaskForm({ task, tools, kinds, onMade, onClose }) {
  const opts = useScopeOpts()
  const [f, setF] = useState({ name: task?.name || '', when: task?.when || '', client: task?.client || 'mcp-task-', scope: task?.scope || '',
    can_write: !!task?.can_write, tools: task?.tools || [], kinds: task?.kinds || [] })
  const [busy, setBusy] = useState(false)
  const [made, setMade] = useState('')
  const flip = (k, x) => () => setF({ ...f, [k]: f[k].includes(x) ? f[k].filter((y) => y !== x) : [...f[k], x] })
  const go = async () => {
    setBusy(true)
    try {
      const { token, client, ...rest } = (await launcher.post('/admin/auto/task', { ...f, key: task?.key || '' })).data
      if (token) setMade(`claude mcp add --scope user --transport http ${client} ${location.origin}/mcp --header "Authorization: Bearer ${token}"`)
      else { notify(tr('p_at_f_bound', client), 'ok'); onClose() }
      onMade(rest)
    } catch (e) { notify(e?.response?.data?.detail || tr('p_failed'), 'bad') } finally { setBusy(false) }
  }
  if (made) {
    return (
      <Panel title={f.name}>
        <Field label={f.client} hint={tr('p_at_f_once')}>
          <input readOnly className="mono" style={{ ...fieldInput, flex: 1, minWidth: 200 }} value={made} aria-label={tr('p_mcp_add_cmd')} onFocus={(e) => e.target.select()} />
          <Button variant="primary" onClick={() => copyText(made).then((ok) => notify(tr(ok ? 'p_mcp_copied' : 'p_mcp_copy_failed'), ok ? 'ok' : 'bad'))}>{tr('p_mcp_copy')}</Button>
          <Button variant="secondary" onClick={onClose}>{tr('p_mcp_done')}</Button>
        </Field>
      </Panel>
    )
  }
  const text = (k, max, more) => (
    <Field label={tr('p_at_f_' + k)}><input style={{ ...fieldInput, width: 280 }} maxLength={max} value={f[k]} aria-label={tr('p_at_f_' + k)} onChange={(e) => setF({ ...f, [k]: e.target.value })} {...more} />
      {more?.readOnly && <span style={fieldMuted}>{tr('p_at_f_existing')}</span>}</Field>)
  const checks = (k, all, name) => all.map((x) => (
    <label key={x} style={fieldMuted}><input type="checkbox" checked={f[k].includes(x)} onChange={flip(k, x)} /> {name(x)}</label>))
  return (
    <Panel title={tr('p_at_add')}>
      {text('name', 60)}
      {text('when', 80)}
      {text('client', 64, { className: 'mono', readOnly: !!task?.existing })}
      {!task?.existing && <>
        <Field label={tr('p_rec_reach')}><ScopePick id="at-scope" opts={opts} value={f.scope} onChange={(scope) => setF({ ...f, scope })} />
          <label style={fieldMuted}><input type="checkbox" checked={f.can_write} onChange={(e) => setF({ ...f, can_write: e.target.checked })} /> {tr('p_mcp_write')}</label></Field>
        <Field label={tr('p_at_f_kinds')}>{checks('kinds', kinds, (x) => tr('p_ib_k_' + x))}</Field>
      </>}
      <Field label={tr('p_at_f_tools')} align="start">
        <details style={{ flex: 1 }}><summary>{f.tools.length ? f.tools.join(', ') : tr('p_at_f_no_tools')}</summary>
          <div className="sm-tools mono">{checks('tools', tools, (x) => x)}</div></details></Field>
      <FieldActions>
        <Button variant="primary" disabled={busy || !f.name.trim() || !f.client.trim() || !f.tools.length} onClick={go}>{tr(task?.existing ? 'p_at_f_bind' : 'p_at_f_make')}</Button>
        <Button variant="secondary" onClick={onClose}>{tr('p_sm_close')}</Button>
      </FieldActions>
    </Panel>
  )
}
