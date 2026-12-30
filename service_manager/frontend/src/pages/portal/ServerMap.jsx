import { useEffect, useState } from 'react'
import { Button, Icon, tr } from 'lilak-ui'
import { launcher, errText } from '../../api'
import { useLang } from '../../context/LangContext'
import { fieldInput, Pill } from './Field'
import { IssueSync } from './FeedbackView'
import { notify } from './settingsMsg'
import { openSyncMenu } from './SyncAll'
import Tile from './ServiceTile'
import Reveal from './Reveal'
import SyncPanel from './SyncPanel'
import { isOpen, lineOf, whenShort } from './mapRules.js'
import './mapServers.css'

/**
 * ServerMap — the servers this portal is linked with, on Home's dashboard (GET /api/admin/sync-map).
 *
 * First a card a server and a line between those that are linked. A line opens the two servers side by side:
 * each group here beside the one there, a pair on ONE row, so a line is always straight and never crosses.
 * A group linked whole is folded into one thick line; a line opens that link's settings under its group.
 */
const go = (tab) => window.dispatchEvent(new CustomEvent('portal:open-settings', { detail: tab }))
const oops = (e) => notify(e?.response?.data?.detail || String(e), 'bad')

export const Line = ({ tone, thick, on, children, ...rest }) => (
  <button type="button" className={`set-plain sm-line ${tone || 'ok'}${thick ? ' thick' : ''}${on ? ' on' : ''}`} {...rest}><b>{children}</b></button>
)
const More = ({ names }) => names.map((n) => <span key={n} className="sm-more" title={tr('p_sm_more', n)}><i>+</i>{n}</span>)

export function ServerMap({ map, setMap, hereNote }) {
  const { lang } = useLang()
  const [at, setAt] = useState('')            // the server looked at beside this one
  const [naming, setNaming] = useState(null)  // { key, ids, name }
  const s = map.servers.find((x) => x.name === at)
  const rename = async (e) => {
    e.preventDefault()
    try { setMap((await launcher.put('/admin/sync-map/name', { ids: naming.ids, name: naming.name })).data); setNaming(null) } catch (err) { oops(err) }
  }
  const card = (name, ids, note, off) => (
    <div className={`sm-srv${off ? ' off' : ''}`}>
      {naming?.key === name
        ? <form onSubmit={rename}><input autoFocus style={{ ...fieldInput, width: '100%' }} value={naming.name} aria-label={tr('p_sm_rename')}
            onChange={(e) => setNaming({ ...naming, name: e.target.value })} onKeyDown={(e) => e.key === 'Escape' && setNaming(null)} /></form>
        : <div className="sm-name"><b>{name}</b>{ids?.length > 0 && (
          <button type="button" className="set-plain sm-pen" title={tr('p_sm_rename')} aria-label={tr('p_sm_rename')}
            onClick={() => setNaming({ key: name, ids, name })}><Icon name="edit" size={14} /></button>)}</div>}
      <div className="sm-note">{note}</div>
    </div>
  )
  if (s) return <Pair s={s} map={map} setMap={setMap} onBack={() => setAt('')} lang={lang} />
  const direct = new Set(map.servers.map((x) => x.name))
  return (
    <section className="set-panel sm">
      <header className="set-bar"><b>{tr('p_sm_title')}</b><span className="pl-dash-legend">{tr('p_sm_hint')}</span>
        <Button variant="secondary" onClick={() => go('sync')}>{tr('p_sm_menu')}</Button></header>
      <div className="sm-map">
        {map.servers.map((x, i) => {
          const far = x.beyond.filter((b) => !direct.has(b.name))
          return (
            <div className={`sm-maprow${far.length ? '' : ' two'}`} key={x.name}>
              {i === 0 ? card(map.here.name, map.here.ids, `${tr('p_sm_here', map.here.groups)}${hereNote ? ` · ${hereNote}` : ''}`) : <span className="sm-again">{map.here.name}</span>}
              <Line tone={x.bad ? 'bad' : x.wait ? 'wait' : ''} thick onClick={() => setAt(x.name)}>
                {x.bad ? tr('p_sm_bad', x.bad) : x.wait ? tr('p_sm_wait', x.wait) : `⇄ ${tr('p_sm_n', x.n)}`}</Line>
              {card(x.name, x.ids, [x.role && tr(`p_sm_role_${x.role}`), ...x.beyond.filter((b) => direct.has(b.name)).map((b) => `+${b.name}`)].filter(Boolean).join(' · ') || tr('p_sm_linked'))}
              {far.length > 0 && <div className="sm-far">{far.map((b) => (
                <div key={b.name}><span className="sm-line ok still"><b>{[b.issue && tr('p_sm_issues'), b.n > 0 && tr('p_sm_n', b.n)].filter(Boolean).join(' · ')}</b></span>
                  {card(b.name, map.ids[b.name] ? [map.ids[b.name]] : null, tr('p_sm_beyond', x.name))}</div>))}</div>}
            </div>
          )
        })}
        {map.servers.length === 0 && <div className="sm-maprow">{card(map.here.name, map.here.ids, tr('p_sm_here', map.here.groups))}<span className="sm-none">{tr('p_sm_empty')}</span></div>}
        {map.loose.length > 0 && <div className="sm-loose">{map.loose.map((x) => (
          <div key={x.name}>{card(x.name, x.ids, tr(x.up ? 'p_sm_tunnel_up' : 'p_sm_tunnel_down'), true)}</div>))}</div>}
      </div>
      <div className="sm-legend">
        <span><i className="sm-key" />{tr('p_sm_k_ok')}</span><span><i className="sm-key thick" />{tr('p_sm_k_group')}</span>
        <span><i className="sm-key wait" />{tr('p_sm_k_wait')}</span><span><i className="sm-key bad" />{tr('p_sm_k_bad')}</span><span>{tr('p_sm_k_way')}</span>
      </div>
    </section>
  )
}

function Pair({ s, map, setMap, onBack, lang }) {
  const [open, setOpen] = useState({})        // block id → opened or folded by hand
  const [offs, setOffs] = useState({})        // block id → its unlinked cards shown
  const [sel, setSel] = useState('')          // the line whose settings are open
  const [busy, setBusy] = useState(false)
  const L = (ko, en) => (lang === 'ko' ? ko : en)
  const pick = (k) => setSel(sel === k ? '' : k)
  const reload = () => launcher.get('/admin/sync-map').then((r) => setMap(r.data)).catch(() => {})
  const label = (svc) => map.services[svc]?.labels?.[lang] || map.services[svc]?.label || svc
  const tile = (svc) => <Tile small icon={map.services[svc]?.icon || 'box'} color={map.services[svc]?.color} look={map.services[svc]?.look} />
  const side = (r, left) => (
    <div className={`sm-card${r.link ? '' : ' off'}`} title={`${label(r.svc)} ${r.project}`}>
      {tile(r.svc)}<span className="sm-svc">{label(r.svc)}</span><span className="sm-proj">{r.project || label(r.svc)}</span>
      <span className="sm-tags">{left && r.stays && <em>{tr(`p_sm_${r.stays}`)}</em>}{!left && r.there && <em>{r.there}</em>}<More names={left ? r.more : r.more_there} /></span>
    </div>
  )
  const setTell = async () => {
    setBusy(true)
    try { setMap((await launcher.put('/admin/sync-map/tell', { id: s.tell_id, on: !s.tell })).data) } catch (e) { oops(e) }
    setBusy(false)
  }
  const runGroup = async (b) => {
    try { const { data } = await launcher.post(`/admin/sync-all/groups/${b.id}/run`); notify(tr('p_sa_started', data.started.filter((x) => x.job_id).length), 'ok'); setTimeout(reload, 2500) } catch (e) { oops(e) }
  }
  const panel = (title, body, more) => (
    <section className="set-panel sm-set">
      <header className="set-bar"><b>{title}</b><span className="sp" />{more}<Button variant="secondary" onClick={() => setSel('')}>{tr('p_sm_close')}</Button></header>
      <div className="sm-setbody">{body}</div>
    </section>
  )
  const settings = (b) => {
    if (sel === `g:${b.id}`) return panel(`${b.left} ⇄ ${b.right || s.name}`, <div className="sm-acts">
      <Pill tone={b.state === 'bad' ? 'bad' : b.state === 'wait' ? 'warn' : 'ok'}>{tr('p_syg_linked', b.linked, b.can)}</Pill>
      <Button variant="primary" onClick={() => runGroup(b)}>{tr('p_syg_run')}</Button>
      <Button variant="secondary" onClick={() => go('sync')}>{tr('p_sm_open_sync')}</Button></div>)
    const r = b.rows.find((x) => x.link && sel === `${b.id}:${x.svc}/${x.project}`)
    if (!r) return null
    const own = r.link.via === 'project' ? r.project : ''
    return panel(`${label(r.svc)}${r.project ? ` / ${r.project}` : ''}`, r.link.state === 'wait'
      ? <div className="sm-acts"><Pill tone="warn">{tr('p_waiting')}</Pill></div>
      : <>{r.link.error && <div className="sm-err">{r.link.error}</div>}{r.link.said && <div className="sm-note">{tr('p_sm_said', s.name)}</div>}<SyncPanel key={sel} service={{ name: r.svc }} project={own} onChanged={reload} /></>,
    <Button variant="secondary" onClick={() => openSyncMenu(r.svc, own)}>{tr('p_sm_open_sync')}</Button>)
  }
  const block = (b) => {
    const shown = isOpen(b, open), on = b.rows.filter((r) => r.link), off = b.rows.filter((r) => !r.link)
    const title = (name, left) => (
      <button type="button" className="set-plain sm-gh" aria-expanded={shown} onClick={() => setOpen({ ...open, [b.id]: !shown })}>
        <Icon name={shown ? 'caret-down' : 'caret-right'} size={14} /><b className={name === null ? 'dim' : ''}>{name === null ? tr('p_sm_unknown') : name || tr('p_sm_nogroup')}</b>
        {!shown && <span className="sm-strip">{on.map((r) => <span key={`${r.svc}/${r.project}`}>{tile(r.svc)}</span>)}</span>}
        {!shown && <span className="sm-tags"><More names={[...new Set(on.flatMap((r) => (left ? r.more : r.more_there)))]} /></span>}
      </button>)
    return (
      <div key={b.id || 'none'}>
        <div className="sm-block">
          <div className="sm-row head">{title(b.left, true)}
            {b.whole ? <Line thick tone={b.state} on={sel === `g:${b.id}`} onClick={() => pick(`g:${b.id}`)}>{b.state === 'ok' ? `⇄ ${tr('p_sm_n', b.linked)}` : tr(b.state === 'bad' ? 'p_sm_bad' : 'p_sm_wait', on.filter((r) => r.link.state === b.state).length)}</Line>
              : b.id ? <button type="button" className="set-plain sm-count" onClick={() => pick(`g:${b.id}`)}>{b.linked}/{b.can}</button> : <span />}
            {title(b.right)}</div>
          {shown && on.map((r) => {
            const k = `${b.id}:${r.svc}/${r.project}`, l = lineOf(r.link)
            return <div className="sm-row" key={k}>{side(r, true)}
              <Line tone={r.link.state} on={sel === k} onClick={() => pick(k)} title={r.link.error || (r.link.said ? tr('p_sm_said', s.name) : r.link.last ? new Date(r.link.last).toLocaleString() : '')}>
                {l.word ? tr(l.word) : <>{l.arrow}<span className="sm-when"> {whenShort(r.link.last, tr('p_sm_yesterday'))}</span></>}</Line>{side(r)}</div>
          })}
          {shown && (off.length > 0 || b.far_only.length > 0) && (
            <div className="sm-row">
              {off.length ? <button type="button" className="set-plain sm-card off fold" aria-expanded={!!offs[b.id]} onClick={() => setOffs({ ...offs, [b.id]: !offs[b.id] })}>
                <Icon name={offs[b.id] ? 'caret-down' : 'caret-right'} size={14} />{tr('p_sm_off', off.length)}</button> : <span />}<span />
              {b.far_only.length ? <button type="button" className="set-plain sm-card off fold" aria-expanded={!!offs[b.id]} onClick={() => setOffs({ ...offs, [b.id]: !offs[b.id] })}>
                <Icon name={offs[b.id] ? 'caret-down' : 'caret-right'} size={14} />{tr('p_sm_far_only', b.far_only.length)}</button> : <span />}
            </div>)}
          {shown && offs[b.id] && <div className="sm-row top">
            <div className="sm-stack">{off.map((r) => <div key={`${r.svc}/${r.project}`}>{side(r, true)}</div>)}</div><span />
            <div className="sm-stack">{b.far_only.map((m) => <div key={m} className="sm-card off"><span className="sm-proj">{m}</span></div>)}</div></div>}
        </div>
        <Reveal>{settings(b)}</Reveal>
      </div>
    )
  }
  const lone = (list) => <div className="sm-stack">{list.map((g, i) => <div key={i} className="sm-card off"><span>{g.name || tr('p_sm_nogroup')}</span><span className="sm-tags">{g.n}</span></div>)}</div>
  const ask = s.told ? tr('p_sm_told', whenShort(new Date(s.at * 1000).toISOString(), tr('p_sm_yesterday'))) + (s.ask && s.ask !== 'waits' ? ` · ${tr(`p_sm_ask_${s.ask}`)}` : '') : tr(`p_sm_ask_${s.ask || 'closed'}`)
  return (
    <section className="set-panel sm">
      <header className="set-bar"><Button variant="secondary" onClick={onBack}>← {tr('p_sm_back')}</Button></header>
      <Reveal><div className="sm-pair">
        <div className="sm-row heads"><div className="sm-srv"><b>{map.here.name}</b><div className="sm-note">{tr('p_sm_this')}</div></div><span />
          <div className="sm-srv"><b>{s.name}</b><div className="sm-note">{[s.role && tr(`p_sm_role_${s.role}`), ask].filter(Boolean).join(' · ')}</div></div></div>
        {s.blocks.map(block)}
        {s.issue && <div><div className="sm-block"><div className="sm-row">
          <div className="sm-card"><Tile small icon="bug" color="#64748b" /><span>{tr('p_sm_issues')}</span><span className="sm-tags"><More names={s.issue_more_here} /></span></div>
          <Line on={sel === 'issues'} onClick={() => pick('issues')}>{s.issue === 'out' ? '→' : '←'}</Line>
          <div className="sm-card"><Tile small icon="bug" color="#64748b" /><span>{tr('p_sm_issues')}</span><span className="sm-tags"><More names={s.issue_more} /></span></div></div></div>
          <Reveal>{sel === 'issues' && panel(tr('p_sm_issues'), <IssueSync L={L} />)}</Reveal></div>}
        {(s.lone.length > 0 || s.lone_there.length > 0) && <><div className="sm-sec">{tr('p_sm_lone')}</div><div className="sm-row top">{lone(s.lone)}<span />{lone(s.lone_there)}</div></>}
        {s.tell_id && <div className="sm-tell"><span>{tr('p_sm_tell', s.name)}</span>
          <Button variant="secondary" style={{ minWidth: 116 }} disabled={busy} onClick={setTell}>{tr(s.tell ? 'p_sm_tell_stop' : 'p_sm_tell_start')}</Button></div>}
      </div></Reveal>
    </section>
  )
}

/** The map's data: what this portal knows at once, then again after the main portal answered. null = not a manager, or it could not be read (said). */
export function useServerMap() {
  const [map, setMap] = useState(null)
  useEffect(() => {
    let gone = false
    const take = (r) => { if (!gone && Array.isArray(r.data?.servers)) setMap(r.data) }
    launcher.get('/admin/sync-map').then((r) => { take(r); if (r.data?.servers?.some((s) => s.issue === 'out')) return launcher.post('/admin/sync-map/ask').then(take).catch(() => {}) })
      .catch((e) => { if (!gone && ![401, 403].includes(e?.response?.status)) notify(`${tr('p_sm_unread')}: ${errText(e)}`, 'bad') })
    return () => { gone = true }
  }, [])
  return [map, setMap]
}
