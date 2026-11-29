import { useEffect, useRef, useState } from 'react'
import { Button, Icon, PICKER_ICONS, PROJECT_ICONS, iconText, searchIcons } from 'lilak-ui'

// Shared visual icon picker (used by ServiceManagePanel). Icons
// render in DUOTONE — the house style for service marks.
export const ICON_CHOICES = Array.from(new Set(PICKER_ICONS && PICKER_ICONS.length ? PICKER_ICONS : PROJECT_ICONS))
// The mark a brand-new service starts with, before anyone picks one.
export const DEFAULT_ICON = 'baby'
export const ICON_WEIGHT = 'fill'

/**
 * IconPick — a button showing the current icon; click for a grid of the actual
 * icons (no typing names blind). The popover is position:fixed so an ancestor's
 * overflow:hidden (the expanded service card) can't clip it; it flips above when
 * there's no room below.
 */
export default function IconPick({ value, onChange, disabled, color }) {
  const [open, setOpen] = useState(false)
  const [pos, setPos] = useState(null)
  const [q, setQ] = useState('')
  const [txt, setTxt] = useState('')     // a letter icon, stored as `txt:ABC`
  const ref = useRef(null)
  const btnRef = useRef(null)

  // 7 cells + gaps + padding + border, and room for the grid's scrollbar (always drawn on some Macs).
  const POP_W = 7 * 30 + 6 * 4 + 16 + 2 + 16, POP_H = 300
  function place() {
    const b = btnRef.current?.getBoundingClientRect()
    if (!b) return
    let left = Math.min(b.left, window.innerWidth - POP_W - 8)
    let top = b.bottom + 4
    if (top + POP_H > window.innerHeight - 8) top = Math.max(8, b.top - POP_H - 4)
    setPos({ top, left: Math.max(8, left) })
  }
  function toggle() { if (!open) { setQ(''); setTxt(iconText(value)); place() } setOpen((o) => !o) }

  // Search the way phosphoricons.com does — name OR the icon's own tags, so "nut"
  // finds `acorn` even though the word isn't in the name.
  const shown = searchIcons(q, ICON_CHOICES)

  useEffect(() => {
    if (!open) return
    const away = (e) => { if (ref.current && !ref.current.contains(e.target)) setOpen(false) }
    // Close on PAGE scroll/resize (the popover is position:fixed to a rect), but
    // NOT when scrolling inside the popover's own icon grid.
    const onScroll = (e) => { if (ref.current && ref.current.contains(e.target)) return; setOpen(false) }
    const onResize = () => setOpen(false)
    document.addEventListener('mousedown', away)
    window.addEventListener('scroll', onScroll, true)
    window.addEventListener('resize', onResize)
    return () => {
      document.removeEventListener('mousedown', away)
      window.removeEventListener('scroll', onScroll, true)
      window.removeEventListener('resize', onResize)
    }
  }, [open])

  return (
    <>
      <span ref={btnRef} style={{ display: 'inline-flex' }}>
        <Button variant="secondary" disabled={disabled} onClick={toggle}
          style={{ width: 52, justifyContent: 'center' }} title={value}>
          <Icon name={value} size={18} weight={ICON_WEIGHT} color={color || undefined} />
        </Button>
      </span>
      {open && pos && (
        <div ref={ref} style={{
          position: 'fixed', zIndex: 1000, top: pos.top, left: pos.left, width: POP_W,
          display: 'flex', flexDirection: 'column', gap: 6, padding: 8, maxHeight: POP_H,
          backgroundColor: 'var(--dock-surface)', border: '1px solid var(--dock-border-default)', borderRadius: 8,
          boxShadow: '0 6px 20px rgba(0,0,0,.18)',
        }}>
          <input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="search…"
            style={{ height: 28, borderRadius: 'var(--rack-radius, 0)', fontSize: 'var(--fs-medium, 14px)', padding: '0 9px',
              backgroundColor: 'var(--dock-input-bg)', color: 'var(--dock-text-primary)', border: '1px solid var(--dock-input-border)' }} />
          {/* Letters instead of a drawing: 1–3 in one row, 4 as 2×2; A–Z and 0–9. */}
          <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
            <input value={txt} maxLength={4} placeholder="ABC" aria-label="letters"
              onChange={(e) => setTxt(e.target.value.toUpperCase().replace(/[^A-Z0-9]/g, '').slice(0, 4))}
              onKeyDown={(e) => { if (e.key === 'Enter' && txt) { onChange('txt:' + txt); setOpen(false) } }}
              style={{ flex: 1, minWidth: 0, height: 28, borderRadius: 'var(--rack-radius, 0)', fontSize: 'var(--fs-medium, 14px)', padding: '0 9px',
                fontFamily: 'var(--font-mono)', backgroundColor: 'var(--dock-input-bg)', color: 'var(--dock-text-primary)', border: '1px solid var(--dock-input-border)' }} />
            <button type="button" className="set-plain" disabled={!txt} title={txt ? 'txt:' + txt : ''}
              onClick={() => { onChange('txt:' + txt); setOpen(false) }}
              style={{ display: 'grid', placeItems: 'center', width: 30, height: 30, borderRadius: 6, cursor: txt ? 'pointer' : 'default', flex: 'none',
                border: value === 'txt:' + txt ? '2px solid var(--dock-btn-primary-bg)' : '1px solid var(--dock-input-border)',
                backgroundColor: value === 'txt:' + txt ? 'var(--dock-info-bg, var(--dock-surface-2))' : 'var(--dock-surface)', opacity: txt ? 1 : 0.4 }}>
              {txt ? <Icon name={'txt:' + txt} size={16} color={color || undefined} /> : <span style={{ fontSize: 'var(--fs-tiny, 11px)' }}>Aa</span>}
            </button>
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(7, 30px)', gap: 4, overflowY: 'auto', overflowX: 'hidden', scrollbarGutter: 'stable' }}>
            {shown.map((ic) => (
              // set-plain: the grid lives inside a settings panel, whose one
              // button rule would give each 30px cell 11px of side padding and
              // shove the icon out of it.
              <button key={ic} type="button" title={ic} className="set-plain"
                onClick={() => { onChange(ic); setOpen(false) }}
                style={{
                  display: 'grid', placeItems: 'center', width: 30, height: 30, borderRadius: 6, cursor: 'pointer',
                  border: ic === value ? '2px solid var(--dock-btn-primary-bg)' : '1px solid var(--dock-input-border)',
                  backgroundColor: ic === value ? 'var(--dock-info-bg, var(--dock-surface-2))' : 'var(--dock-surface)',
                }}>
                <Icon name={ic} size={16} weight={ICON_WEIGHT} color={color || undefined} />
              </button>
            ))}
            {shown.length === 0 && <span style={{ gridColumn: '1 / -1', fontSize: 'var(--fs-tiny, 11px)', color: 'var(--dock-text-muted)', padding: 4 }}>no match</span>}
          </div>
        </div>
      )}
    </>
  )
}
