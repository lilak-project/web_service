/** The server map's rules (ServerMap.jsx), apart from React so node can test them. */

/** A group linked whole and well is one line; anything else shows its projects. A click overrides. */
export const isOpen = (b, byHand = {}) => byHand[b.id] ?? !(b.whole && b.state === 'ok')

/** What a line says: a word when something is wrong or waiting, else which way data goes. */
export const lineOf = (l) => (l.state === 'bad' ? { word: 'p_sm_w_bad' } : l.state === 'wait' ? { word: 'p_sm_w_wait' }
  : { arrow: { both: '⇄', in: '←', out: '→' }[l.dir] })

/** Today: the time; yesterday: the word; before: month-day. */
export function whenShort(iso, yesterday, now = new Date()) {
  const d = iso ? new Date(iso) : null
  if (!d || Number.isNaN(+d)) return ''
  const two = (n) => String(n).padStart(2, '0')
  const day = (x) => new Date(x.getFullYear(), x.getMonth(), x.getDate())
  const ago = Math.round((day(now) - day(d)) / 864e5)
  return ago <= 0 ? `${two(d.getHours())}:${two(d.getMinutes())}` : ago === 1 ? yesterday : `${two(d.getMonth() + 1)}-${two(d.getDate())}`
}
