import { useEffect, useState } from 'react'
import { Button, tr } from 'lilak-ui'
import { launcher } from '../../api'
import { Row, fieldInput, fieldMuted } from './Field'
import { notify } from './settingsMsg'
import { copyText } from './copyText'

// Which MCP connection reaches this project, as the line a person hands an agent
// ("MCP: lilak-jobboard › note/notes-job"): the portal's answer (GET /api/mcp-route), best fit
// first; the rest folded. Same shape as racklist's McpRoute.
const name = (r) => r.client || r.token
const lineOf = (r, svc, proj) => `MCP: ${name(r)} › ${proj ? `${svc}/${proj}` : svc}`

export default function McpLine({ svc, proj }) {
  const [got, setGot] = useState(null)
  useEffect(() => {
    launcher.get('/mcp-route', { params: { svc, ...(proj ? { proj } : {}) } }).then((r) => setGot(r.data)).catch(() => setGot(null))
  }, [svc, proj])
  if (!got) return null
  const [best, ...rest] = got.routes || []
  const line = best ? lineOf(best, svc, proj) : ''
  const copy = () => copyText(line).then((ok) => notify(tr(ok ? 'p_mcp_copied' : 'p_mcp_copy_failed'), ok ? 'ok' : 'bad'))
  return (
    <Row className="empty" style={{ display: 'block' }}>
      {best ? (
        <>
          <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
            <input readOnly className="mono" style={{ ...fieldInput, flex: 1, minWidth: 200 }} value={line}
              title={`${line}\n${got.url || ''}`} aria-label="MCP" onFocus={(e) => e.target.select()} />
            <Button variant="secondary" onClick={copy}>{tr('p_mcp_copy')}</Button>
          </div>
          {rest.length > 0 && (
            <details style={fieldMuted}>
              <summary>{tr('p_mcp_route_more', rest.length)}</summary>
              {rest.map((r) => <div key={`${r.token}:${r.client}`} className="mono">
                {lineOf(r, svc, proj)} · {tr(r.write ? 'p_mcp_write' : 'p_mcp_read')}</div>)}
            </details>
          )}
        </>
      ) : <span style={fieldMuted}>{tr('p_mcp_route_none')}</span>}
    </Row>
  )
}
