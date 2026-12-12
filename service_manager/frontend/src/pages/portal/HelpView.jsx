import { useEffect, useState } from 'react'
import { Markdown, tr } from 'lilak-ui'
import { launcher } from '../../api'
import { Panel, Row } from './Field'

/**
 * Help (#55, #27): the portal's guides, release notes and each service's HELP.md — markdown kept in the
 * repositories (service_manager/docs, …/HELP.md), shown read-only. The note service shows the same files.
 */
const KINDS = [['portal', 'p_help_portal'], ['release', 'p_help_releases'], ['service', 'p_help_services']]

export default function HelpView() {
  const [list, setList] = useState(null)
  const [doc, setDoc] = useState(null)
  const open = (id) => launcher.get('/help/doc', { params: { id } }).then((r) => setDoc(r.data?.body != null ? r.data : null)).catch(() => setDoc(null))
  useEffect(() => {
    launcher.get('/help').then((r) => {
      const l = Array.isArray(r.data) ? r.data : []           // an older portal answers with its page
      setList(l); if (l.length) open(l[0].id)
    }).catch(() => setList([]))
  }, [])
  if (list === null) return null
  return (
    <div style={{ display: 'grid', gridTemplateColumns: 'minmax(180px, 240px) minmax(0, 1fr)', gap: 12, alignItems: 'start' }}>
      <div>
        {KINDS.map(([k, title]) => {
          const rows = list.filter((d) => d.kind === k)
          return rows.length ? (
            <Panel key={k} bare title={tr(title)}>
              {rows.map((d) => (
                <Row key={d.id} role="button" tabIndex={0} className={doc?.id === d.id ? 'on' : ''}
                  style={{ cursor: 'pointer', fontWeight: doc?.id === d.id ? 600 : undefined }}
                  onClick={() => open(d.id)} onKeyDown={(e) => { if (e.key === 'Enter') open(d.id) }}>
                  {d.title}
                </Row>
              ))}
            </Panel>
          ) : null
        })}
        {list.length === 0 && <Row className="empty">{tr('p_help_none')}</Row>}
      </div>
      {doc && (
        <Panel bare title={doc.title} hint={doc.date || undefined}>
          <div style={{ padding: '8px 16px' }}><Markdown>{doc.body}</Markdown></div>
        </Panel>
      )}
    </div>
  )
}
