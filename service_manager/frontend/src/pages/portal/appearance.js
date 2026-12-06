/** What a card's Save sends: only the fields the user changed. A field left as it
 *  was is not sent, so the server keeps it. Sending the whole form wiped a name
 *  the form had not loaded (label null after an icon change). */
export function appearanceBody(start, now) {
  const out = {}
  for (const k of ['icon', 'color', 'label']) {
    if (now[k] !== start[k]) out[k] = k === 'label' ? (now[k] || '').trim() : now[k]
  }
  return out
}
