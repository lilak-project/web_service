import { useEffect, useState } from 'react'
import { Button, tr } from 'lilak-ui'
import { launcher } from '../../api'
import { useLang } from '../../context/LangContext'
import { Line } from './ServerMap'
import AutoTaskForm from './AutoTaskForm'
import Reveal from './Reveal'
import Tile from './ServiceTile'
import { notify } from './settingsMsg'
import { placesOf, whenShort } from './mapRules.js'

/**
 * AutoTasks — what runs by itself (GET /api/admin/auto), a manager's: the task, who does it in the middle
 * (the portal, a service, an MCP token), where it goes. The admin menu's page: a line opens pause / take off /
 * put back; a scheduled task has an MCP token of its own, made here (AutoTaskForm). `summary` is Home's panel: a row for each one that does work, its tasks
 * together; a line opens them there to pause or take off, and only making a token goes to the page.
 */
const into = (el) => el?.scrollIntoView({ block: 'nearest' })      // the form opens under the list, perhaps off the screen
const WANT = 'portal.autoTask'         // the task whose form the page opens with, once
const openPage = (key) => {
  try { if (typeof key === 'string') sessionStorage.setItem(WANT, key) } catch { /* the page opens without it */ }
  window.dispatchEvent(new CustomEvent('portal:open-settings', { detail: 'auto' }))
}

export default function AutoTasks({ summary = false }) {
  const { lang } = useLang()
  const [data, setData] = useState(null)
  const [sel, setSel] = useState('')
  const [busy, setBusy] = useState(false)
  const [offs, setOffs] = useState(false)
  const [form, setForm] = useState(null)      // the task being given a token ({} for one not on the list)
  useEffect(() => { launcher.get('/admin/auto').then((r) => {
    if (!Array.isArray(r.data?.tasks)) return
    setData(r.data)
    if (summary) return
    try { const k = sessionStorage.getItem(WANT); sessionStorage.removeItem(WANT); const t = k && r.data.tasks.find((x) => x.key === k); if (t) { setSel(k); setForm(t) } } catch { /* no storage */ }
  }).catch((e) => { if (e?.response?.status === 503) notify(e.response.data?.detail || tr('p_failed'), 'bad') }) }, [])
  if (!data) return null

  const say = (v) => (typeof v === 'string' ? v : v?.[lang] || v?.en || '')
  const svc = (n) => data.services[n]
  const label = (n) => svc(n)?.labels?.[lang] || svc(n)?.label || n
  const when = (sec) => whenShort(new Date(sec * 1000).toISOString(), tr('p_sm_yesterday'))
  const put = async (key, state) => {
    setBusy(true)
    try { setData((await launcher.put('/admin/auto', { key, state })).data); if (state === 'off' && !summary) setSel('') }
    catch (e) { notify(e?.response?.data?.detail || tr('p_failed'), 'bad') } finally { setBusy(false) }
  }
  const word = (t) => (t.new ? 'new' : t.gone ? 'gone' : t.state !== 'on' ? t.state : t.set === false ? 'unset' : t.asks ? 'on' : 'noask')
  const tone = { new: 'none', gone: 'bad', paused: 'wait', off: 'none', unset: 'none', on: 'ok', noask: 'ok' }
  const doer = (t) => (t.kind === 'portal' ? tr('p_at_portal') : t.kind === 'service' ? label(t.via) : t.via || '?')
  const goes = (list) => list.map((x) => {
    const n = x.svc || x, s = typeof n === 'string' && svc(n)
    return (
      <span key={JSON.stringify(x)} className="sm-name" title={x.all ? tr('p_mm_all_note') : undefined}>
        {x.set ? <Tile small icon="squares-four" look="plain" /> : s && <Tile small icon={s.icon || 'box'} color={s.color} look={s.look} />}
        <span className="sm-svc">{x.set ? tr('p_at_group', x.set) : x.all ? tr('p_mm_all') : typeof n === 'string' ? label(n) : say(n)}</span>
        {x.project && <span className="sm-proj">{x.project}</span>}
      </span>)
  })
  // The portal's issues are no service, so nothing said a task reads them: the one that does says so before where it writes.
  const reads = (list) => list.some((t) => t.tools?.includes('list_issues')) && <><span className="sm-name"><Tile small icon="bug" color="#64748b" /><span className="sm-svc">{tr('p_sm_issues')}</span></span>→</>
  const able = (t) => t.asks && !t.fixed
  const last = (t) => `${t.new || t.fixed || word(t) === 'unset' || word(t) === 'noask' ? '' : t.last ? tr('p_at_last', when(t.last)) : tr('p_at_never')}${t.state !== 'on' && t.by ? ` · ${tr('p_at_by', t.by, when(t.at))}` : ''}`
  const acts = (t) => {
    const can = able(t)
    return <>
      {t.kind === 'mcp' && t.state !== 'off' && <Button variant={t.new ? 'primary' : 'secondary'} onClick={() => (summary ? openPage(t.key) : setForm(t))}>{tr(t.existing ? 'p_at_f_bind' : t.new ? 'p_at_f_make' : 'p_at_f_remake')}</Button>}
      {can && !t.new && !t.gone && <Button variant="secondary" disabled={busy} onClick={() => put(t.key, t.state === 'on' ? 'paused' : 'on')}>{tr(t.state === 'on' ? 'p_at_pause' : t.state === 'off' ? 'p_at_again' : 'p_at_resume')}</Button>}
      {can && t.state !== 'off' && <Button variant="secondary" disabled={busy} onClick={() => put(t.key, 'off')}>{tr('p_at_drop')}</Button>}
    </>
  }
  const row = (t) => {
    const w = word(t), can = able(t)
    return (
      <div key={t.key}>
        <div className="sm-maprow two">
          <div className={`sm-srv${w === 'on' || w === 'noask' ? '' : ' off'}`}><div className="sm-name"><b title={say(t.name)}>{say(t.name)}</b></div><div className="sm-note">{say(t.when)}</div></div>
          <Line tone={tone[w]} on={sel === t.key} aria-expanded={sel === t.key} onClick={() => setSel(sel === t.key ? '' : t.key)}>
            {doer(t)}</Line>
          <div className="sm-srv">
            <div className="sm-name">{reads([t])}{goes(placesOf(t))}
              <span className="sm-tags"><b>{tr(`p_at_${w}`)}</b></span></div>
            <div className="sm-note">{last(t) || '\u00a0'}</div>
          </div>
        </div>
        <Reveal>{sel === t.key && form?.key !== t.key && (
          <section className="set-panel sm-set"><div className="sm-setbody sm-acts">
            <span style={{ flex: 1, minWidth: 200 }}>{w === 'gone' && `${tr('p_at_t_gone')} `}{t.new ? tr(t.existing ? 'p_at_t_bind' : 'p_at_t_new') : !can ? tr(t.fixed ? 'p_at_t_fixed' : 'p_at_t_noask') : t.state === 'on' ? tr('p_at_t_on') : tr('p_at_t_paused')}{can && t.kind === 'mcp' && !t.new && ` ${tr('p_at_t_mcp')}`}</span>
            {acts(t)}
            <Button variant="secondary" onClick={() => setSel('')}>{tr('p_sm_close')}</Button>
          </div></section>)}</Reveal>
      </div>
    )
  }
  const live = data.tasks.filter((t) => t.state !== 'off'), gone = data.tasks.filter((t) => t.state === 'off')
  const self = live.filter((t) => t.kind !== 'mcp'), mcp = live.filter((t) => t.kind === 'mcp')
  if (summary) {
    const sum = (list) => {
      const id = list[0].kind + list[0].via
      const words = list.map((t) => (word(t) === 'noask' ? 'on' : word(t))), n = (w) => words.filter((x) => x === w).length
      const worst = ['gone', 'paused', 'on', 'unset', 'new'].find(n)
      return (
        <div key={id}>
          <div className="sm-maprow two">
            <div className="sm-srv">{list.map((t) => <div key={t.key} className="sm-name"><span className="sm-task" title={`${say(t.name)} · ${say(t.when)}`}>{say(t.name)}</span></div>)}</div>
            <Line tone={tone[worst]} on={sel === id} aria-expanded={sel === id} onClick={() => setSel(sel === id ? '' : id)}>{doer(list[0])}</Line>
            <div className="sm-srv">
              <div className="sm-name sm-goes">{reads(list)}{goes(list.flatMap((t) => (word(t) === 'unset' ? [] : placesOf(t))).filter((x, i, a) => a.findIndex((y) => JSON.stringify(y) === JSON.stringify(x)) === i))}</div>
              <div className="sm-note">{['on', 'paused', 'gone', 'unset', 'new'].filter(n).map((w) => tr(`p_at_${w}`) + (list.length > 1 ? ` ${n(w)}` : '')).join(' · ')}</div>
            </div>
          </div>
          <Reveal>{sel === id && (
            <section className="set-panel sm-set"><div className="sm-setbody">
              {list.map((t) => (
                <div key={t.key} className="sm-acts sm-one">
                  <span className="sm-what"><b>{say(t.name)}</b> <span className="sm-note">{[say(t.when), tr(`p_at_${word(t)}`), last(t)].filter(Boolean).join(' · ')}</span>
                    {(t.fixed || word(t) === 'noask' || t.gone) && <span className="sm-note"> · {tr(t.fixed ? 'p_at_t_fixed' : t.gone ? 'p_at_t_gone' : 'p_at_t_noask')}</span>}</span>
                  {acts(t)}
                </div>))}
              <div className="sm-acts" style={{ justifyContent: 'flex-end' }}><Button variant="secondary" onClick={() => setSel('')}>{tr('p_sm_close')}</Button></div>
            </div></section>)}</Reveal>
        </div>
      )
    }
    const by = (list) => Object.values(list.reduce((o, t) => { (o[t.kind + t.via] ||= []).push(t); return o }, {})).map(sum)
    return (
      <section className="set-panel sm">
        <header className="set-bar"><b>{tr('p_at_title')}</b><span className="pl-dash-legend">{tr('p_at_sum_hint')}</span>
          <Button variant="secondary" onClick={() => openPage()}>{tr('p_at_menu')}</Button></header>
        <div className="sm-map sm-auto">
          <span className="sm-sec">{tr('p_at_self')}</span>{by(self)}
          <span className="sm-sec">{tr('p_at_mcp')}</span>{mcp.length ? by(mcp) : <span className="sm-note">{tr('p_at_mcp_none')}</span>}
        </div>
      </section>
    )
  }
  return (
    <section className="set-panel sm">
      <header className="set-bar"><b>{tr('p_at_title')}</b><span className="hint">{tr('p_at_hint')}</span></header>
      <div className="sm-map sm-auto">
        <span className="sm-sec">{tr('p_at_self')}</span>
        {self.map(row)}
        <span className="sm-sec">{tr('p_at_mcp')}</span>
        {mcp.length ? mcp.map(row) : <span className="sm-note">{tr('p_at_mcp_none')}</span>}
        {form ? <div ref={into}><AutoTaskForm key={form.key || ''} task={form.key ? form : null} tools={data.tools || []} kinds={data.kinds || []} onMade={setData} onClose={() => { setForm(null); setSel('') }} /></div>
          : <div><Button variant="secondary" onClick={() => setForm({})}>{tr('p_at_add')}</Button></div>}
        {gone.length > 0 && <div><Button variant="secondary" aria-expanded={offs} onClick={() => setOffs(!offs)}>{tr('p_at_offs', gone.length)}</Button></div>}
        {offs && gone.map(row)}
      </div>
      <div className="sm-legend">
        <span><i className="sm-key" />{tr('p_at_on')}</span><span><i className="sm-key wait" />{tr('p_at_paused')}</span>
        <span><i className="sm-key none" />{tr('p_at_unset')} · {tr('p_at_off')}</span><span><i className="sm-key bad" />{tr('p_at_gone')}</span><span>{tr('p_at_k_way')}</span>
      </div>
    </section>
  )
}
