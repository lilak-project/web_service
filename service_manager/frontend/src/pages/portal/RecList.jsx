import { useEffect, useState } from 'react'
import { Icon } from 'lilak-ui'
import { Row } from './Field'

/**
 * RecList — a list of records as the inbox draws them: one line a record inside a panel
 * (`.set-list`, a rule between lines, the open one tinted), here with named columns. A
 * line opens to show its details and buttons below it. Used by Outside paths and MCP tokens.
 *
 *   cols  — [{ label, w = 'minmax(0,1fr)', wide }]: `wide` columns are left out when the
 *           list is narrow (a container query, so it follows the panel, not the window).
 *   rows  — [{ key, cells: [node per col], detail, dim }] or [{ key, group: node }] for a
 *           heading line between records (a service's name over its paths).
 *   empty — shown when there are no rows.
 *   openKey — a row opened, and scrolled to, when the list first draws (a link to one record).
 */
export default function RecList({ cols, rows, empty, openKey }) {
  const [open, setOpen] = useState(() => new Set(openKey != null ? [openKey] : []))
  useEffect(() => {
    if (openKey != null) document.querySelector(`[data-rec="${openKey}"]`)?.scrollIntoView({ block: 'center' })
  }, [])   // eslint-disable-line react-hooks/exhaustive-deps
  const flip = (k) => setOpen((s) => { const n = new Set(s); n.has(k) ? n.delete(k) : n.add(k); return n })
  const track = (all) => `20px ${cols.filter((c) => all || !c.wide).map((c) => c.w || 'minmax(0,1fr)').join(' ')}`
  const vars = { '--rec-cols': track(true), '--rec-cols-narrow': track(false) }
  const cell = (c, i, node) => <span key={i} className={`rec-cell${c.wide ? ' rec-wide' : ''}`}>{node}</span>
  return (
    <div className="set-list rec-list" style={vars}>
      <div className="set-row cols head rec-line">
        <span />
        {cols.map((c, i) => cell(c, i, c.label))}
      </div>
      {rows.length === 0 && <Row className="empty">{empty}</Row>}
      {rows.map((r) => (r.group ? (
        <div key={r.key} className="set-row rec-group">{r.group}</div>
      ) : (
        <div key={r.key} data-rec={r.key} className={`rec${open.has(r.key) ? ' on' : ''}${r.dim ? ' dim' : ''}`}>
          <div className="set-row cols rec-line" role="button" tabIndex={0} aria-expanded={open.has(r.key)}
            onClick={() => flip(r.key)}
            onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); flip(r.key) } }}>
            <Icon name="caret-right" size={15} weight="bold" className="rec-caret" />
            {cols.map((c, i) => cell(c, i, r.cells[i]))}
          </div>
          {open.has(r.key) && <div className="rec-body">{r.detail}</div>}
        </div>
      )))}
    </div>
  )
}
