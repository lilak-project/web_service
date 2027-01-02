import { Icon, tr } from 'lilak-ui'

/** The mark of a shortcut: this card belongs to another group (`home`) and is shown here too. */
export default function ShortMark({ home }) {
  const text = tr('p_shortcut_of', home?.label || home?.name || tr('p_no_group'))
  return <span title={text} role="img" aria-label={text} style={{ display: 'inline-flex', verticalAlign: '-2px' }}>
    <Icon name="arrow-bend-up-right" size={13} color="var(--dock-text-secondary)" /></span>
}
