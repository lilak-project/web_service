/** The issue before (d = -1) or after (d = 1) the one with `id` in the list as shown
 *  (its tab and filters applied), or null at either end. */
export function stepIssue(list, id, d) {
  const i = list.findIndex((r) => r.id === id)
  return i < 0 ? null : list[i + d] || null
}

/** Bring `el` to the top of its scrolling box `sc` (`gap` px under it) and keep it there
 *  while the list moves: the issue above folding, this one opening (ExpandBox animates
 *  both, 260 ms) and pictures that load late. Each frame closes part of the distance,
 *  so it glides and lands where the issue is NOW, not where it was when asked.
 *  `spacer` is an empty block under the list: grown when the list is too short to bring
 *  `el` up. Stops once still (and `ms` has passed), after `max` ms, or when the user
 *  scrolls. Returns the stop function. */
export function keepAtTop(el, sc, { spacer = null, gap = 12, ms = 1200, max = 3000 } = {}) {
  const win = sc === document.scrollingElement
  const t0 = performance.now()
  let last = t0, alive = true, raf = 0
  const ro = typeof ResizeObserver === 'function' ? new ResizeObserver(() => { last = performance.now() }) : null
  if (ro) { ro.observe(el); if (el.parentElement) ro.observe(el.parentElement) }
  const quit = () => stop()
  const evs = ['wheel', 'touchstart', 'keydown']
  evs.forEach((n) => window.addEventListener(n, quit, { passive: true }))
  function stop() {
    if (!alive) return
    alive = false
    cancelAnimationFrame(raf); ro?.disconnect()
    evs.forEach((n) => window.removeEventListener(n, quit))
  }
  const step = () => {
    if (!alive) return
    const off = el.getBoundingClientRect().top - (win ? 0 : sc.getBoundingClientRect().top) - gap
    const room = sc.scrollHeight - sc.clientHeight - sc.scrollTop
    if (spacer && off > room + 0.5) spacer.style.height = `${(parseFloat(spacer.style.height) || 0) + Math.ceil(off - room)}px`
    sc.scrollTop += Math.abs(off) < 2 ? off : off * 0.3
    const now = performance.now()
    if ((Math.abs(off) < 1 && now - t0 > ms && now - last > 250) || now - t0 > max) return stop()
    raf = requestAnimationFrame(step)
  }
  raf = requestAnimationFrame(step)
  return stop
}
