import { useEffect, useState } from 'react'
import { tr, CardMap } from 'lilak-ui'
import { launcher } from '../../api'
import { ServerMap, useServerMap } from './ServerMap'

/**
 * Home's dashboard (#56), from GET /api/dashboard/links: what needs doing on top (red first), then the
 * map in three columns (host → service → MCP, the kit's CardMap); a manager gets the hosts as the server map
 * (ServerMap) in place of the first column. A to-do picks its card on
 * the map; a picked card's lines go dark, the rest fade. Amber = to look at, red = broken or blocked.
 */
const COLS = [['host', 'var(--dock-info-text)'], ['service', 'var(--dock-success-text)'], ['mcp', 'var(--dock-nav-accent)']]

function go(href) {
  const [tab, id] = href.split(':')
  if (tab === 'mcp' && id) { try { sessionStorage.setItem('portal.mcpToken', id) } catch { /* private window */ } }
  window.dispatchEvent(new CustomEvent('portal:open-settings', { detail: tab }))
}

export default function DashboardView() {
  const [data, setData] = useState(null)
  const [picked, setPicked] = useState(null)
  const [servers, setServers] = useServerMap()
  // Anything but the expected shape (an older portal answering with its page) draws as nothing to show.
  const shape = (d) => (Array.isArray(d?.cards) && Array.isArray(d?.links) ? { todos: [], ...d } : { todos: [], cards: [], links: [] })
  useEffect(() => { launcher.get('/dashboard/links').then((r) => setData(shape(r.data))).catch(() => setData(shape(null))) }, [])
  if (!data) return null

  const byId = Object.fromEntries(data.cards.map((c) => [c.id, c]))
  const hosts = !servers
  const cards = data.cards.filter((c) => hosts || c.col !== 'host').map((c) => ({ ...c, hint: c.value || c.title,
    title: c.id === 'svc:*' ? tr('p_dash_all') : c.id === 'svc:~rest' ? tr('p_dash_rest_title') : c.title,
    value: c.vkey ? tr(`p_dash_v_${c.vkey}`, ...(c.vargs || [])) : c.value }))
  const act = (t) => {
    const href = t.href || byId[t.card]?.href
    return href ? <button type="button" className="set-plain pl-dash-act" onClick={() => go(href)}>{tr('p_dash_settings')}</button> : <span />
  }
  const here = byId['host:here']
  return (
    <>
    {servers && <ServerMap map={servers} setMap={setServers} hereNote={here?.vkey ? tr(`p_dash_v_${here.vkey}`, ...here.vargs) : ''} />}
    <section className="set-panel pl-dash">
      <header className="set-bar"><b>{tr('p_dash_todo', data.todos.length)}</b><span className="pl-dash-legend">{tr('p_dash_urgent_first')}</span></header>
      {data.todos.length === 0 ? <div className="set-row empty">{tr('p_dash_todo_none')}</div> : data.todos.map((t, i) => (
        <div key={i} className={`pl-dash-todo${picked === t.card ? ' on' : ''}`}>
          <span className={`pl-dash-tag ${t.tag}`}>{tr(`p_dash_tag_${t.tag}`)}</span>
          <button type="button" className="set-plain pl-dash-todo-text" title={tr(`p_dash_t_${t.key}`, ...t.args)}
            onClick={() => setPicked(picked === t.card ? null : t.card)}>{tr(`p_dash_t_${t.key}`, ...t.args)}</button>
          <span className="pl-dash-where">{tr(`p_dash_src_${t.src || byId[t.card]?.col}`)}</span>
          {act(t)}
        </div>
      ))}
      <CardMap columns={COLS.filter(([k]) => hosts || k !== 'host').map(([k, color]) => ({ key: k, color, title: tr(`p_dash_col_${k}`) }))} cards={cards} links={data.links.filter((l) => hosts || !`${l.from}${l.to}`.includes('host:'))}
        picked={cards.some((c) => c.id === picked) ? picked : null} onPick={setPicked} empty={<div className="set-row empty">{tr('p_dash_empty')}</div>} />
      <div className="pl-dash-legend pl-dash-foot">{tr('p_dash_legend')}</div>
    </section>
    </>
  )
}
