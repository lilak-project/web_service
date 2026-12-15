/**
 * Field — the pieces every Settings screen is built from (direction C, "묶음").
 *
 * A page is a grey ground holding white PANELS. A panel's title is its header
 * strip, and inside it everything is a row of one text size:
 *
 *   <Panel title="계정" hint="jungwoo · 매니저">
 *     <div className={FIELD_CARD_CLASS}>
 *       <Field label="이메일">a@b.c <Pill tone="ok">확인됨</Pill></Field>
 *       <FieldActions><Button>변경</Button></FieldActions>
 *     </div>
 *   </Panel>
 *
 * Field/FieldActions each emit TWO grid cells, so they only work as direct
 * children of a `.set-card` container (FieldActions leaves the label cell empty).
 */

import { useState } from 'react'
import { Icon } from 'lilak-ui'

import './settings.css'

// One step up from the old --fs-small: these rows are the page, not a footnote.
export const FIELD_TEXT = { fontSize: 'var(--fs-medium, 14px)' }

/** The rows grid. Kept as a style object for the call sites that spread it, but
 *  the look comes from `.set-card` (settings.css) — a grid needs a stylesheet to
 *  put a rule between rows and not after the last one. */
export const fieldGrid = {}
export const FIELD_CARD_CLASS = 'set-card'

/**
 * Panel — a white box on the grey ground with its name in the header strip.
 * `danger` paints the strip red; use it once per page, at the bottom, for the
 * things that cannot be undone.
 */
export function Panel({ title, hint, right, danger, bare, fold, open: openProp, onFold, strip, style, className, children, ...rest }) {
  // `fold`: the whole strip becomes the handle for its own body (what sits on its
  // right — a button, a select — keeps its own click). Local state, because
  // nothing outside the panel needs to know — and a panel you closed stays shut
  // while you work in the one below it.
  const [open, setOpen] = useState(openProp !== false)
  return (
    <section className={`set-panel${danger ? ' danger' : ''}${className ? ' ' + className : ''}`} style={style} {...rest}>
      {(title || hint || right || strip) && (
        <header className={`set-bar${strip ? ' tabs' : ''}${fold && !strip ? ' set-foldbar' : ''}`}
          onClick={fold && !strip ? () => { setOpen(!open); onFold?.(!open) } : undefined}>
          {strip}
          {!strip && (fold ? (
            // The click reaches the strip, which folds; the button is here for the keyboard.
            <button type="button" className={`set-plain set-fold${open ? ' open' : ''}`} aria-expanded={open}>
              {/* The frame stays put; only the caret inside it turns. */}
              <span className="set-fold-key"><Icon name="caret-right" size={14} weight="bold" /></span>
              <b>{title}</b>
            </button>
          ) : title && <b>{title}</b>)}
          {hint && <span className="hint">{hint}</span>}
          {!strip && <span className="sp" />}
          {fold && right ? <span style={{ display: 'contents' }} onClick={(e) => e.stopPropagation()}>{right}</span> : right}
        </header>
      )}
      {fold
        // Kept mounted and slid shut (grid rows 1fr → 0fr), so folding animates.
        ? <div className={`set-foldbody${open ? ' open' : ''}`} inert={open ? undefined : ''}>
            <div>{bare ? children : <div className={FIELD_CARD_CLASS}>{children}</div>}</div>
          </div>
        : bare ? children : <div className={FIELD_CARD_CLASS}>{children}</div>}
    </section>
  )
}

/** One record in a list panel: `<Row>` is a flex line with a rule above it. */
export function Row({ className, style, children, ...rest }) {
  return <div className={`set-row${className ? ' ' + className : ''}`} style={style} {...rest}>{children}</div>
}

/** The status vocabulary: tone is undefined | "ok" | "warn" | "bad". */
export function Pill({ tone, title, children }) {
  return <span className={`set-pill${tone ? ` ${tone}` : ''}`} title={title}>{children}</span>
}

/** Label cell + value cell. `align="start"` for a tall value (a wrapping chip list). */
/** `hint` = one plain line under the value, saying what the row does. */
export function Field({ label, align, hint, children }) {
  return (
    <>
      <span style={{ ...FIELD_TEXT,
        alignItems: align === 'start' ? 'flex-start' : undefined }}>{label}</span>
      <div style={{ ...FIELD_TEXT, color: 'var(--dock-text-primary)', minWidth: 0,
        display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>{children}
        {hint && <span className="set-fieldhint">{hint}</span>}</div>
    </>
  )
}

/** An empty label cell + a row of buttons in the value column. */
export function FieldActions({ children }) {
  return (
    <>
      <span className="set-actions" />
      <div className="set-actions" style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>{children}</div>
    </>
  )
}

/** Secondary text inside a row ("no grants yet"), at the page's one size. */
export const fieldMuted = { ...FIELD_TEXT, color: 'var(--dock-text-secondary)' }

/** A removable/plain chip — same text size and corner as everything else. */
export const fieldChip = {
  display: 'inline-flex', alignItems: 'center', gap: 4, ...FIELD_TEXT,
  padding: '0 4px 0 8px', borderRadius: 'var(--rack-radius, 0)',
  border: '1px solid var(--dock-border-strong)', background: 'color-mix(in srgb, var(--dock-text-primary) 12%, var(--dock-surface-2))' }

/** The one input style, for the places that cannot use a plain <input>. */
export const fieldInput = {
  height: 28, borderRadius: 'var(--rack-radius, 0)', ...FIELD_TEXT,
  padding: '0 9px', background: 'var(--dock-input-bg)', color: 'var(--dock-text-primary)',
  border: '1px solid var(--dock-input-border)', boxSizing: 'border-box', minWidth: 0 }

/** Deprecated: a heading above a card. Panels carry their own title now. */
export function SettingsHead({ title, hint, children }) {
  return (
    <div className="set-bar">
      <b>{title}</b>
      <span className="sp" />
      {hint && <span className="hint">{hint}</span>}
      {children}
    </div>
  )
}
