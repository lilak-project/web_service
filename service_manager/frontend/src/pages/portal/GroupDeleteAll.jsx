import { useState } from 'react'
import { Button, Icon, tr } from 'lilak-ui'
import { launcher, errText } from '../../api'
import { Panel, Row, fieldInput, fieldChip } from './Field'
import { notify } from './settingsMsg'

/**
 * GroupDeleteAll — a group and the projects in it, archived at once (a manager's; the server checks).
 * The first press shows what goes (GET …/delete-all): the projects, the whole-service cards left
 * alone, the share set whose definition goes with it and the MCP tokens that lose that set (they
 * stay). Typing the group's name turns the button on. The projects go to Settings → Archive,
 * where they can be restored or deleted for good.
 */
export default function GroupDeleteAll({ gid, onDone }) {
  const [plan, setPlan] = useState(null)
  const [typed, setTyped] = useState('')
  const [busy, setBusy] = useState(false)
  const [gone, setGone] = useState(false)          // no such shared group (a personal one): nothing to offer
  const ask = async () => {
    try { setPlan((await launcher.get(`/admin/service-groups/${gid}/delete-all`)).data); setTyped('') }
    catch (e) { if (e?.response?.status === 404) setGone(true); else notify(errText(e), 'bad') }
  }
  const go = async () => {
    setBusy(true)
    try {
      const r = (await launcher.post(`/admin/service-groups/${gid}/delete-all`, { name: typed })).data
      notify(tr('p_gdel_done', r.archived.length), 'ok')
      setPlan(null)
      onDone?.()
    } catch (e) { notify(errText(e), 'bad') } finally { setBusy(false) }
  }
  if (gone) return null
  return (
    <Panel danger title={tr('p_gdel_title')}>
      {!plan ? (
        <Row style={{ gridColumn: '1 / -1' }}>
          <span style={{ flex: 1 }}>{tr('p_gdel_explain')}</span>
          <Button variant="dangerSoft" onClick={ask}><Icon name="archive" size={15} /> {tr('p_gdel_btn')}</Button>
        </Row>
      ) : (
        <Row style={{ gridColumn: '1 / -1', display: 'block', height: 'auto', paddingTop: 8, paddingBottom: 8 }}>
          <div>{plan.projects.length ? tr('p_gdel_projects', plan.projects.length) : tr('p_gdel_none')}</div>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4, margin: '4px 0' }}>
            {plan.projects.map((x) => <span key={`${x.service}/${x.project}`} style={fieldChip}>{x.service}/{x.project}{x.main ? ` · ${tr('p_gdel_main')}` : ''}</span>)}
          </div>
          {plan.kept.length > 0 && <div>{tr('p_gdel_kept', plan.kept.join(', '))}</div>}
          {plan.projects.some((x) => x.main) && <div>{tr('p_gdel_main_hint')}</div>}
          {plan.projects.some((x) => x.synced) && <div>{tr('p_gdel_synced')}</div>}
          {plan.set && <div>{tr('p_gdel_set', plan.set)}</div>}
          {plan.tokens.length > 0 && <div>{tr('p_gdel_tokens', plan.tokens.join(', '))}</div>}
          <div>{tr('p_gdel_restore_hint')}</div>
          <div style={{ display: 'flex', gap: 6, marginTop: 8, flexWrap: 'wrap' }}>
            <input value={typed} onChange={(e) => setTyped(e.target.value)} placeholder={tr('p_gdel_type', plan.group)}
              aria-label={tr('p_gdel_type', plan.group)} style={{ ...fieldInput, flex: '1 1 220px' }}
              onKeyDown={(e) => { if (e.key === 'Enter' && !e.nativeEvent.isComposing && typed === plan.group && !busy) go() }} />
            <Button variant="danger" disabled={typed !== plan.group || busy} onClick={go}>{tr('p_gdel_go')}</Button>
            <Button variant="secondary" onClick={() => setPlan(null)}>{tr('p_cancel')}</Button>
          </div>
        </Row>
      )}
    </Panel>
  )
}
