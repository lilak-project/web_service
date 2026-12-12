import { tr } from 'lilak-ui'
import { Panel, Row } from './Field'
import { SHORTCUT_GROUPS } from './shortcuts'

/** Shortcuts (#43): the keys the portal and its services answer, by where they work. */
export default function ShortcutsView() {
  return (
    <>
      {SHORTCUT_GROUPS.map((g) => (
        <Panel key={g.title} bare title={tr(g.title)}>
          <Row className="empty">{tr(g.hint)}</Row>
          {g.rows.map(([keys, what]) => (
            <Row key={keys} className="cols" style={{ gridTemplateColumns: 'minmax(150px, 220px) 1fr', height: 'auto', minHeight: 'var(--rack-row)' }}>
              <span className="mono" style={{ whiteSpace: 'nowrap' }}>{keys}</span>
              <span style={{ whiteSpace: 'normal' }}>{tr(what)}</span>
            </Row>
          ))}
        </Panel>
      ))}
    </>
  )
}
