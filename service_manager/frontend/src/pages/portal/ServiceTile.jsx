import { Icon, tr } from 'lilak-ui'

/**
 * A service's mark: its icon on a 30px plate (sidebar cards, Home rows). The frame
 * says which look the service is drawn in (`look`: rack | dock | neon | plain, RackView's lookOf):
 *   rack  the colour plate with a white ring just inside its edge;
 *   dock  a light plate, the icon in the service colour, a darker colour bar on top;
 *   plain whatever declares no look (a webpages page) and the special cards (live mode, previous …):
 *         the colour plate alone;
 *   neon  a dark plate, the icon in the service colour, the colour rising from the
 *         bottom edge and fading out.
 * Sizes and strengths are the --mark-* variables in sidebar.css, so they can be tuned.
 */
export default function Tile({ icon, color, look = 'rack', on, badge, busy, small }) {
  const c = color || 'var(--dock-text-secondary)'
  return (
    <span className={`pl-av look-${look}${small ? ' sm' : ''}${on ? ' round' : ''}`} style={{ '--mark': c }}>
      <Icon name={icon} size={small ? 14 : 19} weight="fill" color={look === 'rack' || look === 'plain' ? '#fff' : c} />
      {badge > 0 && <b className="pl-badge">{badge > 99 ? '99+' : badge}</b>}
      {busy && <i className="pl-busy" title={tr('p_service_busy')} />}
    </span>
  )
}
