import { useCallback, useEffect, useRef, useState } from 'react'
import { Button, tr } from 'lilak-ui'
import { launcher, errText } from '../../api'
import { Panel, Row } from './Field'
import { notify } from './settingsMsg'
import { copyText } from './copyText'
import ToolButton from './ToolButton'

/**
 * The inbox's Screen captures panel: the browser windows this account captured (command-mode `s`,
 * captureShot.js; GET /api/captures, the account's own only), newest first as small pictures.
 * One opened is shown large (CaptureViewer, also a capture notice's View); ← → step through, Esc
 * closes. Each can be copied as a picture, its full path copied, or deleted (two presses, no window.confirm).
 * The pictures need the sign-in header, so they are read as blobs, not by <img src>.
 * "Send to note" puts one into a note project this account may enter (note's own POST /api/file,
 * through the proxy, the way a picture dropped in the editor goes) and copies `![[name]]` to paste
 * into the note being edited. A portal with no note project to enter shows no such button.
 * Folded at first: nothing is read until it is opened. Twenty at a time, paged from its bar
 * (the list is cut here, so only the pictures on the page are fetched).
 */
const SHOW = 20
const auth = () => ({ Authorization: `Bearer ${localStorage.getItem('lilak_portal_token') || ''}` })

export function useBlobs(names) {
  const [urls, setUrls] = useState({})
  const made = useRef({})
  useEffect(() => {
    for (const n of names) {
      if (made.current[n]) continue
      made.current[n] = 'loading'
      launcher.get(`/captures/${encodeURIComponent(n)}`, { responseType: 'blob' })
        .then((r) => { made.current[n] = URL.createObjectURL(r.data); setUrls((u) => ({ ...u, [n]: made.current[n] })) })
        .catch(() => { delete made.current[n] })
    }
  }, [names.join('|')])  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => Object.values(made.current).forEach((u) => u !== 'loading' && URL.revokeObjectURL(u)), [])
  return urls
}

// The clipboard takes PNG only: a JPEG is drawn onto a canvas first.
async function copyPicture(url) {
  const blob = await (await fetch(url)).blob()
  let png = blob
  if (blob.type !== 'image/png') {
    const img = await createImageBitmap(blob)
    const cv = Object.assign(document.createElement('canvas'), { width: img.width, height: img.height })
    cv.getContext('2d').drawImage(img, 0, 0)
    png = await new Promise((ok) => cv.toBlob(ok, 'image/png'))
  }
  await navigator.clipboard.write([new ClipboardItem({ 'image/png': png })])
}

/** Said when a capture is deleted, so every list of them (Inbox panel, chat's recent, a capture notice) follows. */
export const CAPTURES_CHANGED = 'lilak-captures-changed'

/** One capture to show large in the Inbox panel (a capture notice's "see in the inbox"). Kept for a
 *  panel not yet mounted (the Inbox opens after this), said for one already there. */
const CAPTURE_OPEN = 'lilak-capture-open'
let pendingOpen = ''
export function openCapture(name) {
  pendingOpen = name
  window.dispatchEvent(new CustomEvent(CAPTURE_OPEN, { detail: name }))
}

/**
 * The large view of captures, the one part for the Inbox panel and a capture notice's View: one
 * capture over everything with its tools (Send to note, Copy picture, Copy full path, Delete, Close),
 * ← → through `list`, Esc closes. It takes the keyboard when it opens (a service frame that had it
 * would keep Esc to itself) and catches Esc first, so command mode does not take it too.
 */
// `plain`: pictures that are not this account's captures ({ name, url }, an issue's): only Copy picture and Close.
export function CaptureViewer({ list, at, setAt, onClose, plain = false }) {
  const [notes, setNotes] = useState([])          // the note projects this account may enter
  const [pick, setPick] = useState('')             // "send to note" pressed with several: the capture's name
  const [said, setSaid] = useState(null)           // { ok, text }: more than a button can say (what to paste, why it failed)
  const box = useRef(null)
  const c = list[at]
  const urls = useBlobs(c && !plain ? [c.name] : [])
  useEffect(() => {
    if (plain) return
    launcher.get('/services/note/projects').then((r) => setNotes((r.data || []).filter((p) => p.can_enter).map((p) => p.name)))
      .catch(() => setNotes([]))
  }, [])
  useEffect(() => {
    box.current?.focus()
    const key = (e) => {
      if (e.key === 'Escape') onClose()
      else if (e.key === 'ArrowLeft') setAt((i) => Math.max(0, i - 1))
      else if (e.key === 'ArrowRight') setAt((i) => Math.min(list.length - 1, i + 1))
      else return
      e.preventDefault(); e.stopPropagation()
    }
    window.addEventListener('keydown', key, true)
    return () => window.removeEventListener('keydown', key, true)
  }, [list.length, onClose, setAt])
  useEffect(() => { if (!said) return undefined; const t = setTimeout(() => setSaid(null), 7000); return () => clearTimeout(t) }, [said])
  useEffect(() => setSaid(null), [c?.name])
  if (!c) return null
  const url = plain ? c.url : urls[c.name]
  // A failure's reason is said under the buttons; the throw tells the button itself.
  const fail = (text) => { setSaid({ text }); throw new Error(text) }
  const del = async () => {
    await launcher.delete(`/captures/${encodeURIComponent(c.name)}`).catch((e) => fail(errText(e)))
    notify(tr('p_cap_deleted', c.name), 'ok')
    window.dispatchEvent(new CustomEvent(CAPTURES_CHANGED, { detail: c.name }))
    onClose()
  }
  const send = async (proj) => {
    setSaid(null)
    try {
      const fd = new FormData()
      fd.append('f', await (await fetch(url)).blob(), c.name)
      const r = await fetch(`/pp/note/${encodeURIComponent(proj)}/api/file`, { method: 'POST', headers: auth(), body: fd })
      const j = await r.json().catch(() => ({}))
      if (!r.ok) throw new Error(j.detail || `${r.status}`)
      const ok = await copyText(`![[${j.name}]]`)
      setSaid({ ok: true, text: tr(ok ? 'p_cap_sent' : 'p_cap_sent_nocopy', proj, j.name) })
    } catch (e) { fail(tr('p_cap_send_failed', String(e.message || e))) }
  }
  const out = (e) => { if (e.target === e.currentTarget) onClose() }
  return (
    <div className="pl-cap-big" role="dialog" aria-label={c.name} tabIndex={-1} ref={box} onClick={out}>
      <div className="pl-cap-bar">
        <span className="pl-cap-title">{list.length > 1 ? `${c.name} · ${at + 1}/${list.length}` : c.name}</span>
        <span className="pl-cap-tools">
          {/* Several note projects: the button stays down while they are listed beside it. */}
          {!plain && notes.length > 1 && <button type="button" className="pl-tool set-plain" disabled={!url} title={tr('p_cap_send_hint')}
            aria-pressed={pick === c.name} onClick={() => setPick(pick === c.name ? '' : c.name)}>{tr('p_cap_send')}</button>}
          {!plain && notes.length > 0 && (notes.length === 1 || pick === c.name) && notes.map((p) => (
            <ToolButton key={`${c.name} ${p}`} label={notes.length === 1 ? tr('p_cap_send') : p} title={tr('p_cap_send_hint')} disabled={!url}
              busy="p_tool_sending" done="p_tool_sent" failed="p_tool_not_sent" act={() => send(p)} />))}
          <ToolButton key={`pic ${c.name}`} label={tr('p_cap_copy_pic')} disabled={!url} done="p_mcp_copied"
            act={() => copyPicture(url).catch(() => fail(tr('p_cap_pic_failed')))} />
          {!plain && <ToolButton key={`path ${c.name}`} label={tr('p_cap_copy_path')} disabled={!c.path} done="p_mcp_copied" act={() => copyText(c.path)} />}
          {!plain && <ToolButton key={`del ${c.name}`} label={tr('p_cap_delete')} sure="p_cap_delete_sure" className="del" act={del} />}
        </span>
        <button type="button" className="pl-tool set-plain" onClick={onClose}>{tr('p_cap_close')}</button>
        {said && <span className={`pl-cap-said ${said.ok ? 'ok' : 'bad'}`} role="status">{said.text}</span>}
      </div>
      <div className="pl-cap-stage" onClick={out}>
        {list.length > 1 && <button type="button" className="pl-tool set-plain pl-cap-step" aria-label={tr('p_cap_prev')} disabled={at <= 0} onClick={() => setAt(at - 1)}>‹</button>}
        {url ? <img src={url} alt={c.name} /> : <span className="pl-cap-wait" />}
        {list.length > 1 && <button type="button" className="pl-tool set-plain pl-cap-step" aria-label={tr('p_cap_next')} disabled={at >= list.length - 1} onClick={() => setAt(at + 1)}>›</button>}
      </div>
    </div>
  )
}

/** The capture just taken (a capture notice's View): the same large view as the Inbox panel's. */
export function ShotView({ name, onClose }) {
  const [list, setList] = useState([{ name }])
  useEffect(() => {
    // Its full path comes with the list (the notice knows only the name).
    launcher.get('/captures').then((r) => { const c = (r.data || []).find((x) => x.name === name); if (c) setList([c]) }).catch(() => {})
  }, [name])
  return <CaptureViewer list={list} at={0} setAt={() => {}} onClose={onClose} />
}

export default function Captures() {
  const [list, setList] = useState(null)
  const [open, setOpen] = useState(() => !!pendingOpen)
  const [page, setPage] = useState(0)
  const [at, setAt] = useState(-1)                 // the one shown large, -1 none
  const [want, setWant] = useState(() => pendingOpen)   // a capture asked for by name: shown once listed
  const [unfold, setUnfold] = useState(0)          // the panel remade open (it keeps its own fold)
  const load = () => launcher.get('/captures').then((r) => setList(r.data || [])).catch(() => setList([]))
  useEffect(() => { if (open) load() }, [open])  // eslint-disable-line react-hooks/exhaustive-deps
  const pages = Math.max(1, Math.ceil((list || []).length / SHOW))
  const pg = Math.min(page, pages - 1)             // a delete on the last page can empty it
  const shown = (list || []).slice(pg * SHOW, pg * SHOW + SHOW)
  const urls = useBlobs(shown.map((c) => c.name))
  const cur = at >= 0 ? list?.[at] : null
  useEffect(() => { if (at >= 0) setPage(Math.floor(at / SHOW)) }, [at])   // ← → in the large view turn the page too

  useEffect(() => {
    // A capture deleted anywhere (here, or from a capture notice's view) leaves this list too.
    const changed = () => { if (open) load() }
    window.addEventListener(CAPTURES_CHANGED, changed)
    return () => window.removeEventListener(CAPTURES_CHANGED, changed)
  }, [open])  // eslint-disable-line react-hooks/exhaustive-deps
  const close = useCallback(() => setAt(-1), [])
  useEffect(() => {
    pendingOpen = ''
    const ask = (e) => { pendingOpen = ''; setWant(e.detail); setAt(-1); setUnfold((k) => k + 1); setOpen(true); load() }
    window.addEventListener(CAPTURE_OPEN, ask)
    return () => window.removeEventListener(CAPTURE_OPEN, ask)
  }, [])  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    const i = want && list ? list.findIndex((c) => c.name === want) : -1
    if (i >= 0) { setWant(''); setAt(i) }          // any page: `at` turns the page
  }, [want, list])

  return (
    <Panel key={unfold} bare fold open={open} onFold={(o) => { setOpen(o); if (!o) setAt(-1) }} title={tr('p_cap_title')}
      right={open && list?.length > SHOW && (
        <span className="pl-cap-pager">
          <Button variant="secondary" aria-label={tr('p_cap_page_prev')} title={tr('p_cap_page_prev')} disabled={pg <= 0} onClick={() => setPage(pg - 1)}>‹</Button>
          <span>{tr('p_cap_page', pg * SHOW + 1, pg * SHOW + shown.length, list.length)}</span>
          <Button variant="secondary" aria-label={tr('p_cap_page_next')} title={tr('p_cap_page_next')} disabled={pg >= pages - 1} onClick={() => setPage(pg + 1)}>›</Button>
        </span>)}
      hint={open && list?.length && list.length <= SHOW ? `${list.length}` : undefined}>
      {list && !list.length && <Row className="empty">{tr('p_cap_none')}</Row>}
      {shown.length > 0 && (
        <div className="pl-cap-grid">
          {shown.map((c, i) => (
            <button key={c.name} type="button" className="pl-cap-thumb" title={c.path} onClick={() => setAt(pg * SHOW + i)}>
              {urls[c.name] ? <img src={urls[c.name]} alt={c.name} /> : <span className="pl-cap-wait" />}
              <span className="pl-cap-name">{c.name}</span>
            </button>
          ))}
        </div>
      )}
      {cur && <CaptureViewer list={list} at={at} setAt={setAt} onClose={close} />}
    </Panel>
  )
}
