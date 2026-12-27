import { useEffect, useRef, useState } from 'react'
import { tr } from 'lilak-ui'

/**
 * A button over a large picture that answers for itself: it sinks while pressed, says it is at work,
 * then for a moment what came of it — a message elsewhere would lie under the picture.
 * `act` does the work: a throw, or false, is a failure. `sure` asks once more first (a delete).
 * `label` is text as shown (a project's name, say); the other wordings are dictionary keys.
 * Every wording takes its room from the start, so the button never changes size.
 * Another picture is another button: give it a `key`.
 */
const HOLD = { sure: 3000, ok: 2200, bad: 4000 }

export default function ToolButton({ label, sure, busy = "p_tool_busy", done = "p_tool_done", failed = "p_tool_failed", act, disabled, title, className = '' }) {
  const [st, setSt] = useState('')          // '' | sure | busy | ok | bad
  const working = useRef(false)             // two presses before a redraw are one
  useEffect(() => {
    if (!HOLD[st]) return undefined
    const t = setTimeout(() => setSt(''), HOLD[st])
    return () => clearTimeout(t)
  }, [st])
  const press = async (e) => {
    e.stopPropagation()                     // the picture's own press closes it
    if (working.current) return
    if (sure && st !== 'sure') { setSt('sure'); return }
    working.current = true
    setSt('busy')
    let ok = false
    try { ok = (await act()) !== false } catch { /* said on the button */ }
    working.current = false
    setSt(ok ? 'ok' : 'bad')
  }
  const says = { '': label, ...(sure && { sure: tr(sure) }), busy: tr(busy), ok: tr(done), bad: tr(failed) }
  return (
    <button type="button" className={`pl-tool set-plain ${st} ${className}`} title={title} disabled={disabled}
      aria-disabled={st === 'busy' || undefined} onClick={press}>
      <span className="pl-tool-says" aria-live="polite">
        {Object.entries(says).map(([k, v]) => <span key={k} className={k === st ? 'on' : ''} aria-hidden={k !== st || undefined}>{v}</span>)}
      </span>
    </button>
  )
}
