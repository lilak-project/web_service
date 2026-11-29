import Select from 'lilak-ui/components/Select.jsx'
import { useEffect, useState } from 'react'
import { tr } from 'lilak-ui'
import { launcher, errText } from '../../api'
import { notify } from './settingsMsg'
import { Field, Panel, fieldInput, fieldMuted } from './Field'

/** Settings → My account: where this account's own writes land when nothing names a
 *  place — chat `/todo`, the Daily note, an MCP proposal from a token bound to no set.
 *  A share set, and per service a project over it. Saved as prefs `home`
 *  ({set: id, over: {svc: proj}}); read back through /api/account/home. */
export default function HomePlace() {
  const [d, setD] = useState(null)              // { home, sets }
  const [projs, setProjs] = useState({})        // { svc: [{name, label}] }
  const load = () => launcher.get('/account/home').then((r) => setD(r.data)).catch(() => setD({ home: {}, sets: [] }))
  useEffect(() => { load() }, [])
  const home = d?.home || {}
  const set = (d?.sets || []).find((s) => s.id === home.set)
  // The services to place: the chosen set's, and note always (/todo writes there).
  const svcs = [...new Set(['note', ...Object.keys(set?.members || {})])]
  useEffect(() => {
    svcs.filter((s) => !projs[s]).forEach((s) => launcher.get(`/services/${s}/projects`)
      .then((r) => setProjs((p) => ({ ...p, [s]: r.data || [] }))).catch(() => setProjs((p) => ({ ...p, [s]: [] }))))
  }, [svcs.join()])   // eslint-disable-line react-hooks/exhaustive-deps
  const save = async (next) => {
    try {
      await launcher.put('/account/prefs', { home: next })
      notify(tr('p_home_place_saved'), 'ok'); load()
    } catch (e) { notify(errText(e, tr('p_failed')), 'bad') }
  }
  if (!d) return null
  const sel = { ...fieldInput, flex: 'none', minWidth: 200 }
  return (
    <Panel title={tr('p_home_place')} hint={tr('p_home_place_hint')}>
      <Field label={tr('p_home_place_set')}>
        <Select value={home.set || ''} onChange={(e) => save({ ...home, set: e.target.value })} style={sel}>
          <option value="">{tr('p_home_place_none')}</option>
          {d.sets.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
        </Select>
        <span style={fieldMuted}>{tr('p_home_place_set_hint')}</span>
      </Field>
      {svcs.map((svc) => {
        const def = set?.members?.[svc]
        return (
          <Field key={svc} label={svc}>
            <Select value={home.over?.[svc] || ''} style={sel}
              onChange={(e) => save({ ...home, over: { ...(home.over || {}), [svc]: e.target.value } })}>
              <option value="">{def ? tr('p_home_place_from_set', def) : tr('p_home_place_main')}</option>
              {(projs[svc] || []).map((p) => <option key={p.name} value={p.name}>{p.label || p.name}</option>)}
            </Select>
          </Field>
        )
      })}
    </Panel>
  )
}
