import { useEffect, useLayoutEffect, useRef, useState } from 'react'

/** How long a thing sliding shut is kept: longer than the longest slide (.45s, mapServers.css). */
export const SHUT = 480

/**
 * What a line of the maps opens (ServerMap, McpMap): slides open as a settings panel does (.set-foldbody),
 * and shut before it is taken away. No children = closed.
 */
export default function Reveal({ children }) {
  const box = useRef(null)
  const last = useRef(null)                       // kept on screen while it slides shut
  const here = !!children
  const [state, setState] = useState(children ? 'open' : 'gone')   // gone → (shut) → open → shut → gone; there from the start = open, no motion
  if (here) last.current = children
  useLayoutEffect(() => {
    if (!here) { setState((s) => (s === 'gone' ? s : 'shut')); return }
    void box.current?.offsetHeight                // the closed height is laid out first, or there is nothing to slide from
    setState('open')
  }, [here])
  useEffect(() => {
    if (here || state !== 'shut') return
    const t = setTimeout(() => { last.current = null; setState('gone') }, SHUT)
    return () => clearTimeout(t)
  }, [here, state])
  if (!here && state === 'gone') return null
  return <div ref={box} className={`set-foldbody sm-reveal${here && state === 'open' ? ' open' : ''}`}><div inert={here ? undefined : ''}>{here ? children : last.current}</div></div>
}
