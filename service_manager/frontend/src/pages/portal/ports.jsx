// The service ports: how many a thing about to be made will take, how many are left, and — when they are
// short — that a manager's yes in the inbox widens them (app/ports.py).
import { useEffect, useState } from 'react'
import { tr } from 'lilak-ui'
import { launcher } from '../../api'
import { Row } from './Field'

/** The ports left ({free, start, end, to, state}), read again when `tick` changes; null until known. */
export function usePorts(tick) {
  const [p, setP] = useState(null)
  useEffect(() => { launcher.get('/admin/system/ports/room').then((r) => setP(r.data?.free >= 0 ? r.data : null), () => setP(null)) }, [tick])
  return p
}

/** What to say after something was made: '' when the ports suffice. */
export const portsSay = (p) => (p?.short ? tr(`p_ports_${p.state}`, p.to) : '')

/** One line under what is about to be made. */
export function PortsLine({ ports, need = 0 }) {
  if (!ports) return null
  const short = need > ports.free
  return (
    <Row className="sub" style={{ flexWrap: 'wrap', gap: 6, height: 'auto', paddingTop: 6, paddingBottom: 6 }}>
      <span>{need ? tr('p_ports_need', need, ports.free) : tr('p_ports_left', ports.free)}</span>
      {short && <span style={{ color: 'var(--dock-warning-text)' }}>{tr(`p_ports_${ports.state}`, ports.to)}</span>}
    </Row>
  )
}
