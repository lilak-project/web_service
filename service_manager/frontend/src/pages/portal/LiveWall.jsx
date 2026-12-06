import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Button, Icon, tr } from 'lilak-ui'
import { useLang } from '../../context/LangContext'
import LiveTiles from './LiveTiles'
import { lookOf } from './RackView'
import Tile from './ServiceTile'

/**
 * LiveWall — the live mode. A full-viewport surface (the portal header, tabs
 * and account menu are gone; only Done remains) filled from the top edge with
 * live cards, never scrolling. Cards take the height their numbers need (at
 * least twice a normal card); each card's real height is measured, and the
 * cards are packed into columns top-to-bottom, left-to-right, until the window
 * is full — that is one page. ◀ ▶ beside Done turn pages. Only cards whose
 * service answers `/api/live` are shown; hidden cards never are.
 */
const GAP = 12
const COL_MIN = 380
const MAX_COLS = 3
const BAR_H = 52

function pack(cards, heights, cols, areaH, fallbackH) {
  const pages = []
  let page = Array.from({ length: cols }, () => [])
  let colH = new Array(cols).fill(0)
  let c = 0
  for (const card of cards) {
    const h = Math.min(areaH, heights.get(card.name) ?? fallbackH)
    if (colH[c] > 0 && colH[c] + GAP + h > areaH) {
      c += 1
      if (c >= cols) { pages.push(page); page = Array.from({ length: cols }, () => []); colH = new Array(cols).fill(0); c = 0 }
    }
    page[c].push(card)
    colH[c] += (colH[c] > 0 ? GAP : 0) + h
  }
  if (page.some((col) => col.length)) pages.push(page)
  return pages.length ? pages : [Array.from({ length: cols }, () => [])]
}

export default function LiveWall({ cards, big, onDone, iconFor, framed = false }) {
  const { lang } = useLang()
  const areaRef = useRef(null)
  const [dims, setDims] = useState({ w: 0, h: 0 })
  const [page, setPage] = useState(0)
  const [heights, setHeights] = useState(() => new Map())
  const cardMin = big ? 190 : 160

  useLayoutEffect(() => {
    const el = areaRef.current
    if (!el) return
    const update = () => setDims({ w: el.clientWidth - 2 * GAP, h: el.clientHeight - 2 * GAP })
    update()
    const ro = new ResizeObserver(update)
    ro.observe(el)
    return () => ro.disconnect()
  }, [])

  // One observer for every card on screen: a card that grows (more tiles came
  // in) re-packs the pages so nothing is ever cut off or pushed off screen.
  // A card that leaves the DOM (it moved to another column or page) reports a
  // height of 0 on its way out; taking that as its size would repack it as
  // tiny, remount it, measure it tall again, repack… forever. So: only
  // connected elements count, heights are rounded to 8px steps, and a card
  // is unobserved the moment it unmounts.
  const roRef = useRef(null)
  const elsRef = useRef(new Map())            // key -> element currently mounted
  if (!roRef.current && typeof ResizeObserver !== 'undefined') {
    roRef.current = new ResizeObserver((entries) => {
      setHeights((prev) => {
        let next = null
        for (const e of entries) {
          if (!e.target.isConnected) continue
          const key = e.target.getAttribute('data-live-key')
          const raw = e.target.getBoundingClientRect().height
          if (!key || raw < 40) continue
          const h = Math.ceil(raw / 8) * 8
          if ((prev.get(key) ?? 0) !== h) { next = next || new Map(prev); next.set(key, h) }
        }
        return next || prev
      })
    })
  }
  useEffect(() => () => roRef.current?.disconnect(), [])
  // One stable ref callback per key (a fresh function each render would make
  // React detach/attach the ref on every render).
  const refFns = useRef(new Map())
  const observe = useCallback((key) => {
    let fn = refFns.current.get(key)
    if (!fn) {
      fn = (el) => {
        const ro = roRef.current
        if (!ro) return
        const prev = elsRef.current.get(key)
        if (el) { if (prev && prev !== el) ro.unobserve(prev); elsRef.current.set(key, el); ro.observe(el) }
        else if (prev) { ro.unobserve(prev); elsRef.current.delete(key) }
      }
      refFns.current.set(key, fn)
    }
    return fn
  }, [])

  const cols = Math.max(1, Math.min(MAX_COLS, Math.floor((dims.w + GAP) / (COL_MIN + GAP))))
  const pages = pack(cards, heights, cols, Math.max(cardMin, dims.h), cardMin)
  const cur = Math.min(page, pages.length - 1)
  useEffect(() => { if (page !== cur) setPage(cur) }, [cur, page])
  const columns = pages[cur]
  // Absolute positions for the current page: column x from the equal column
  // width, y from the measured heights stacked with the gap.
  const colW = cols > 0 ? Math.floor((dims.w - GAP * (cols - 1)) / cols) : dims.w
  const placed = []
  columns.forEach((col, c) => {
    let y = 0
    for (const card of col) {
      placed.push({ card, left: GAP + c * (colW + GAP), top: GAP + y, width: colW })
      y += Math.min(Math.max(cardMin, dims.h), heights.get(card.name) ?? cardMin) + GAP
    }
  })

  useEffect(() => {
    const onKey = (e) => {
      if (e.key === 'Escape') onDone?.()
      else if (e.key === 'ArrowRight' || e.key === 'PageDown') setPage((p) => Math.min(pages.length - 1, p + 1))
      else if (e.key === 'ArrowLeft' || e.key === 'PageUp') setPage((p) => Math.max(0, p - 1))
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [pages.length, onDone])

  const dot = (p) => (p.multi_project ? 'var(--dock-info-text)' : p.running ? 'var(--ok-text, #2f9e44)' : 'var(--dock-text-muted)')

  // `framed`: fill the box we are given instead of the window. The sidebar cover
  // keeps its bar — live takes the right panel, not the screen.
  return (
    <div style={{
      ...(framed
        ? { flex: 1, minWidth: 0, minHeight: 0 }
        : { position: 'fixed', inset: 0, zIndex: 900 }),
      background: 'var(--dock-app-bg)', color: 'var(--dock-text-primary)', display: 'flex', flexDirection: 'column' }}>
      {/* the one bar: pager + Done */}
      <div style={{ height: BAR_H, flexShrink: 0, display: 'flex', alignItems: 'center', gap: 8, padding: '0 14px', borderBottom: '1px solid var(--dock-border-subtle)' }}>
        <Icon name="broadcast" size={18} color="var(--dock-warning-text, #e67700)" />
        <span style={{ fontSize: 'var(--fs-small, 12px)', color: 'var(--dock-text-muted)' }}>{tr("p_live_2")} · {cards.length}</span>
        <span style={{ flex: 1 }} />
        {pages.length > 1 && (
          <>
            <Button variant="secondary" size="sm" disabled={cur === 0} onClick={() => setPage((p) => Math.max(0, p - 1))} title={tr("p_previous")}><Icon name="caret-left" size={15} /> {tr("p_prev")}</Button>
            <span style={{ fontFamily: 'var(--font-mono)', fontSize: 'var(--fs-small, 12px)', color: 'var(--dock-text-secondary)', minWidth: 48, textAlign: 'center' }}>{cur + 1} / {pages.length}</span>
            <Button variant="secondary" size="sm" disabled={cur >= pages.length - 1} onClick={() => setPage((p) => Math.min(pages.length - 1, p + 1))} title={tr("p_next")}>{tr("p_next")} <Icon name="caret-right" size={15} /></Button>
            <span style={{ width: 8 }} />
          </>
        )}
        <Button variant="primary" size="sm" onClick={onDone} style={{ minWidth: 76, justifyContent: 'center' }}>{tr("p_done")}</Button>
      </div>
      {/* the wall: every card of the page is one absolutely-placed box in ONE
          container, so a card that moves to another column keeps its DOM node
          (no remount, no flash) and simply slides to its new place. */}
      <div ref={areaRef} style={{ flex: 1, minHeight: 0, position: 'relative', overflow: 'hidden' }}>
        {cards.length === 0 && (
          <div style={{ textAlign: 'center', paddingTop: 80, color: 'var(--dock-text-muted)', fontSize: 'var(--fs-small, 12px)' }}>
            {tr("p_no_service_supports_live_yet")}
          </div>
        )}
        {placed.map(({ card: p, left, top, width }) => (
          <div key={p.name} ref={observe(p.name)} data-live-key={p.name}
            // A NEON service's card is drawn in NEON (sidebar.css .pl-neon-card): its
            // two hues, square corners. The others keep the cover's look.
            className={p.look === 'neon' ? 'pl-neon-card' : undefined}
            style={{ position: 'absolute', left, top, width, transition: 'left .18s ease, top .18s ease',
              minHeight: cardMin, maxHeight: Math.max(cardMin, dims.h), overflow: 'hidden', border: '1.5px solid var(--dock-border-strong, #94a3b8)', borderRadius: p.look === 'neon' ? 0 : 16, background: 'var(--dock-surface)', display: 'flex', flexDirection: 'column' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 12, padding: '12px 18px 6px', flexShrink: 0 }}>
              <Tile icon={iconFor(p.name, p.icon)} color={p.color} look={lookOf(p)} />
              <span style={{ fontSize: 'var(--fs-xlarge)', fontWeight: 600, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{p.label || p.name}</span>
              <span style={{ marginLeft: 'auto', width: 10, height: 10, borderRadius: 999, background: dot(p), flexShrink: 0 }} />
            </div>
            <LiveTiles service={p} big wall square={p.look === 'neon'} pad="4px 18px 16px" />
          </div>
        ))}
      </div>
    </div>
  )
}
