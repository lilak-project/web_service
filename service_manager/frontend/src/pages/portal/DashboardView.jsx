import { useEffect, useState } from 'react'
import { launcher } from '../../api'
import { ServerMap, useServerMap } from './ServerMap'
import { McpMap } from './McpMap'
import AutoTasks from './AutoTasks'

/** Home's dashboard (#56): the servers (a manager's), then the MCP connections, then (a manager's) what runs by itself, drawn the same way. */
export default function DashboardView({ isManager }) {
  const [data, setData] = useState(null)
  const [servers, setServers] = useServerMap()
  useEffect(() => { launcher.get('/dashboard/mcp').then((r) => { if (Array.isArray(r.data?.mcps)) setData(r.data) }).catch(() => {}) }, [])
  const h = data?.here
  return (
    <>
      {servers && <ServerMap map={servers} setMap={setServers} hereNote={h ? `${h.version} · ${h.up}/${h.all}` : ''} />}
      {data && (servers || data.mcps.length > 0) && <McpMap data={data} isManager={isManager} />}
      {isManager && <AutoTasks summary />}
    </>
  )
}
