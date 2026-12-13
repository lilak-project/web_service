import { useEffect, useRef, useState } from 'react'
import { Button, tr } from 'lilak-ui'
import { launcher, errText } from '../../api'
import { Panel, Row } from './Field'
import { notify } from './settingsMsg'
import { copyText } from './copyText'

/**
 * The inbox's Screen captures panel: the browser windows this account captured (command-mode `s`,
 * captureShot.js; GET /api/captures, the account's own only), newest first as small pictures.
 * One opened is shown large; ← → (buttons or keys) step through, Esc closes. Each can be
 * copied as a picture, its full path copied, or deleted (two presses, no window.confirm).
 * The pictures need the sign-in header, so they are read as blobs, not by <img src>.
 * "Send to note" puts one into a note project this account may enter (note's own POST /api/file,
 * through the proxy, the way a picture dropped in the editor goes) and copies `![[name]]` to paste
 * into the note being edited. A portal with no note project to enter shows no such button.
 */
const SHOW = 24
const auth = () => ({ Authorization: `Bearer ${localStorage.getItem('lilak_portal_token') || ''}` })

function useBlobs(names) {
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

export default function Captures() {
  const [list, setList] = useState(null)
  const [more, setMore] = useState(false)
  const [at, setAt] = useState(-1)                 // the one shown large, -1 none
  const [arm, setArm] = useState('')               // a delete pressed once: its name
  const [notes, setNotes] = useState([])          // the note projects this account may enter
  const [pick, setPick] = useState('')             // "send to note" pressed with several: the capture's name
  useEffect(() => {
    launcher.get('/services/note/projects').then((r) => setNotes((r.data || []).filter((p) => p.can_enter).map((p) => p.name)))
      .catch(() => setNotes([]))
  }, [])
  const load = () => launcher.get('/captures').then((r) => setList(r.data || [])).catch(() => setList([]))
  useEffect(() => { load() }, [])
  const shown = (list || []).slice(0, more ? undefined : SHOW)
  const urls = useBlobs(shown.map((c) => c.name).concat(at >= 0 && list?.[at] ? [list[at].name] : []))
  const cur = at >= 0 ? list?.[at] : null

  useEffect(() => {
    if (!cur) return undefined
    const key = (e) => {
      if (e.key === 'Escape') setAt(-1)
      else if (e.key === 'ArrowLeft') setAt((i) => Math.max(0, i - 1))
      else if (e.key === 'ArrowRight') setAt((i) => Math.min(list.length - 1, i + 1))
      else return
      e.preventDefault()
    }
    window.addEventListener('keydown', key)
    return () => window.removeEventListener('keydown', key)
  }, [cur, list])
  useEffect(() => { if (!arm) return undefined; const t = setTimeout(() => setArm(''), 3000); return () => clearTimeout(t) }, [arm])

  const say = (ok, good, bad = 'p_cap_copy_failed') => notify(tr(ok ? good : bad), ok ? 'ok' : 'bad')
  const copyPic = (c) => copyPicture(urls[c.name]).then(() => say(true, 'p_cap_pic_copied'), () => say(false, '', 'p_cap_pic_failed'))
  const copyPath = (c) => copyText(c.path).then((ok) => say(ok, 'p_cap_path_copied'))
  const del = (c) => {
    if (arm !== c.name) { setArm(c.name); return }
    setArm('')
    launcher.delete(`/captures/${encodeURIComponent(c.name)}`)
      .then(() => { notify(tr('p_cap_deleted', c.name), 'ok'); setAt(-1); load() })
      .catch((e) => notify(errText(e), 'bad'))
  }
  const send = async (c, proj) => {
    setPick('')
    try {
      const fd = new FormData()
      fd.append('f', await (await fetch(urls[c.name])).blob(), c.name)
      const r = await fetch(`/pp/note/${encodeURIComponent(proj)}/api/file`, { method: 'POST', headers: auth(), body: fd })
      const j = await r.json().catch(() => ({}))
      if (!r.ok) throw new Error(j.detail || `${r.status}`)
      const ok = await copyText(`![[${j.name}]]`)
      notify(tr(ok ? 'p_cap_sent' : 'p_cap_sent_nocopy', proj, j.name), 'ok')
    } catch (e) { notify(tr('p_cap_send_failed', String(e.message || e)), 'bad') }
  }
  const tools = (c) => (
    <span className="pl-cap-tools">
      {notes.length > 0 && (pick === c.name
        ? notes.map((p) => <Button key={p} variant="secondary" onClick={() => send(c, p)}>{p}</Button>)
        : <Button variant="secondary" disabled={!urls[c.name]} title={tr('p_cap_send_hint')}
            onClick={() => (notes.length === 1 ? send(c, notes[0]) : setPick(c.name))}>{tr('p_cap_send')}</Button>)}
      <Button variant="secondary" disabled={!urls[c.name]} onClick={() => copyPic(c)}>{tr('p_cap_copy_pic')}</Button>
      <Button variant="secondary" onClick={() => copyPath(c)}>{tr('p_cap_copy_path')}</Button>
      <Button variant={arm === c.name ? 'danger' : 'secondary'} onClick={() => del(c)}>
        {tr(arm === c.name ? 'p_cap_delete_sure' : 'p_cap_delete')}</Button>
    </span>
  )

  return (
    <Panel bare fold title={tr('p_cap_title')} hint={list?.length ? `${list.length}` : undefined}>
      {list && !list.length && <Row className="empty">{tr('p_cap_none')}</Row>}
      {shown.length > 0 && (
        <div className="pl-cap-grid">
          {shown.map((c, i) => (
            <button key={c.name} type="button" className="pl-cap-thumb" title={c.path} onClick={() => setAt(i)}>
              {urls[c.name] ? <img src={urls[c.name]} alt={c.name} /> : <span className="pl-cap-wait" />}
              <span className="pl-cap-name">{c.name}</span>
            </button>
          ))}
        </div>
      )}
      {list && list.length > SHOW && !more && (
        <Row className="empty"><Button variant="secondary" onClick={() => setMore(true)}>{tr('p_cap_more', list.length - SHOW)}</Button></Row>
      )}
      {cur && (
        <div className="pl-cap-big" role="dialog" aria-label={cur.name} onClick={(e) => { if (e.target === e.currentTarget) setAt(-1) }}>
          <div className="pl-cap-bar">
            <span className="pl-cap-title">{cur.name} · {at + 1}/{list.length}</span>
            {tools(cur)}
            <Button variant="secondary" onClick={() => setAt(-1)}>{tr('p_cap_close')}</Button>
          </div>
          <div className="pl-cap-stage">
            <Button variant="secondary" className="pl-cap-step" aria-label={tr('p_cap_prev')} disabled={at <= 0} onClick={() => setAt(at - 1)}>‹</Button>
            {urls[cur.name] ? <img src={urls[cur.name]} alt={cur.name} /> : <span className="pl-cap-wait" />}
            <Button variant="secondary" className="pl-cap-step" aria-label={tr('p_cap_next')} disabled={at >= list.length - 1} onClick={() => setAt(at + 1)}>›</Button>
          </div>
        </div>
      )}
    </Panel>
  )
}
