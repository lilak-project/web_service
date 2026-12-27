import { Icon } from 'lilak-ui'

/** The portal's one × : shuts, drops or takes off what it stands on, its word in `title`. The same
 *  close icon rack services wear (racklist RackX), at that size wherever it is (sidebar.css .pl-x). */
export default function CloseX({ className = '', ...rest }) {
  return <button type="button" className={`set-plain pl-x ${className}`.trim()} aria-label={rest.title} {...rest}><Icon name="x" size={17} /></button>
}
