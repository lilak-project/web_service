import { Fragment, useState } from 'react'
import { Button, tr } from 'lilak-ui'
import { useLang } from '../../context/LangContext'
import { Line } from './ServerMap'
import Reveal from './Reveal'
import Tile from './ServiceTile'
import { whenShort } from './mapRules.js'

/**
 * McpMap — the MCP connections (GET /api/dashboard/mcp), drawn as the server map is: what a connection
 * reaches here, a line, the MCP. MCPs of one group share its one card, as tall as their rows. A line opens
 * the projects it reaches. Dashed amber = its token runs out soon, red = it ran out or reaches nothing.
 */
function open(href) {
  const [tab, id] = href.split(':')
  if (id) { try { sessionStorage.setItem('portal.mcpToken', id) } catch { /* private window */ } }
  window.dispatchEvent(new CustomEvent('portal:open-settings', { detail: tab }))
}

export function McpMap({ data, isManager }) {
  const { lang } = useLang()
  const [sel, setSel] = useState(null)
  const label = (svc) => data.services[svc]?.labels?.[lang] || data.services[svc]?.label || svc
  const tile = (svc) => <Tile small icon={data.services[svc]?.icon || 'box'} color={data.services[svc]?.color} look={data.services[svc]?.look} />
  const nameOf = (m) => (m.all ? tr('p_mm_all') : m.group || [...new Set(m.reach.map((r) => label(r.svc)))].join(', ') || tr('p_mm_nothing'))
  const word = (m) => (m.expired ? tr('p_mm_expired') : m.state === 'bad' ? tr('p_mm_nothing') : m.state === 'wait' ? tr('p_mm_days', m.days)
    : `${m.write ? '⇄' : '→'} ${tr(m.write ? 'p_mm_write' : 'p_mm_read')}`)
  const same = (a, b) => a && a.all === b.all && nameOf(a) === nameOf(b) && a.reach.length === b.reach.length
  const groups = data.mcps.reduce((out, m) => { if (same(out.at(-1)?.[0], m)) out.at(-1).push(m); else out.push([m]); return out }, [])
  return (
    <section className="set-panel sm">
      <header className="set-bar"><b>{tr('p_mm_title')}</b><span className="pl-dash-legend">{tr('p_mm_hint')}</span>
        {isManager && <Button variant="secondary" onClick={() => open('mcp')}>{tr('p_mm_menu')}</Button>}</header>
      <div className="sm-map">
        {data.mcps.length === 0 && <span className="sm-note">{tr('p_mm_empty')}</span>}
        {groups.map((g) => { const m = g[0], at = g.find((x) => x.id === sel); return (
          <div key={m.id}>
            <div className="sm-maprow two sm-multi">
              <div className="sm-srv" style={{ '--n': g.length }}>
                <div className="sm-name"><b>{nameOf(m)}</b><span className="sm-strip">{[...new Set(m.reach.map((r) => r.svc))].map((s) => <span key={s} title={label(s)}>{tile(s)}</span>)}</span></div>
                <div className="sm-note">{m.all ? tr('p_mm_all_note') : m.reach.length && m.reach.every((r) => !r.project) ? tr('p_mm_whole') : tr('p_mm_reach', m.reach.length)}</div>
              </div>
              {g.map((x, i) => (
                <Fragment key={x.id}>
                  {i > 0 && <span className="sm-again">{nameOf(m)}</span>}
                  <Line tone={x.state} thick on={sel === x.id} aria-expanded={sel === x.id} onClick={() => setSel(sel === x.id ? null : x.id)}>{word(x)}</Line>
                  <div className="sm-srv"><div className="sm-name"><b>{x.name}</b></div>
                    <div className="sm-note">{x.last ? tr('p_mm_last', whenShort(x.last, tr('p_sm_yesterday'))) : tr('p_mm_never')} · {tr('p_mm_until', x.expires.slice(0, 10))}</div></div>
                </Fragment>))}
            </div>
            <Reveal>{at && (
              <section className="set-panel sm-set">
                <header className="set-bar"><b>{nameOf(m)} {at.write ? '⇄' : '→'} {at.name}</b><span className="sp" />
                  <Button variant="secondary" onClick={() => open(at.href)}>{tr('p_mm_open')}</Button>
                  <Button variant="secondary" onClick={() => setSel(null)}>{tr('p_sm_close')}</Button></header>
                <div className="sm-setbody">{m.reach.length === 0 ? <span className="sm-note">{tr(m.all ? 'p_mm_all_note' : 'p_mm_nothing')}</span> : (
                  <div className="sm-loose">{m.reach.map((r) => (
                    <div key={`${r.svc}/${r.project}`} className="sm-card" title={`${label(r.svc)} ${r.project}`}>{tile(r.svc)}<span className="sm-svc">{label(r.svc)}</span>
                      <span className="sm-proj">{r.project || tr('p_mm_whole')}</span></div>))}</div>)}</div>
              </section>)}</Reveal>
          </div>
        ) })}
      </div>
      <div className="sm-legend">
        <span><i className="sm-key thick" />{tr('p_sm_k_ok')}</span><span><i className="sm-key wait" />{tr('p_mm_k_soon')}</span>
        <span><i className="sm-key bad" />{tr('p_mm_k_bad')}</span><span>{tr('p_mm_k_way')}</span>
      </div>
    </section>
  )
}
