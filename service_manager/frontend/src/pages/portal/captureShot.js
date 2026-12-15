import { launcher } from '../../api'

/** Command-mode `s`: one capture of the browser window into this account's Screen captures (inbox).
 *  On the machine the portal runs on, the server takes the browser window nearest the front — the
 *  one the portal is in (POST /api/captures/shot); anywhere else it answers 501 and the browser takes
 *  one frame of what the person picks, this tab offered first (getDisplayMedia, which asks each time),
 *  sent to POST /api/captures.
 *  Resolves to { ok, key, name }: key is the i18n message for a failure.
 *  busy() is called once the picture can no longer show what it marks (the logo's camera): never on the
 *  server's way (it shoots the real screen), after the frame is taken on the shared one, at once when drawn. */
export async function captureShot(busy = () => {}) {
  try {
    // Only the page, not the address bar: the toolbar's height rides along (the window's bottom is the page).
    const top = Math.max(0, Math.round(window.outerHeight - window.innerHeight))
    const r = await launcher.post('/captures/shot', null, { params: { top } })
    return { ok: true, name: r.data.name }
  } catch (e) {
    const st = e?.response?.status
    if (st === 503) return { ok: false, key: 'p_cap_shot_perm' }
    if (st === 409) return { ok: false, key: 'p_cap_shot_nowin' }
    if (st !== 501) return { ok: false, key: 'p_cap_shot_failed' }
  }
  // No screen sharing (an http address: Chrome hides mediaDevices there): the page draws itself.
  if (!navigator.mediaDevices?.getDisplayMedia) return drawPage(busy)
  let stream
  try {
    stream = await navigator.mediaDevices.getDisplayMedia({
      video: { displaySurface: 'browser' }, audio: false, preferCurrentTab: true, selfBrowserSurface: 'include',
    })
  } catch {
    return { ok: false, key: 'p_cap_shot_cancel' }
  }
  try {
    const v = Object.assign(document.createElement('video'), { srcObject: stream, muted: true })
    await v.play()
    await new Promise((ok) => requestAnimationFrame(() => requestAnimationFrame(ok)))
    const cv = Object.assign(document.createElement('canvas'), { width: v.videoWidth, height: v.videoHeight })
    cv.getContext('2d').drawImage(v, 0, 0)
    busy()
    const png = await new Promise((ok) => cv.toBlob(ok, 'image/png'))
    const r = await launcher.post('/captures', png, { headers: { 'Content-Type': 'image/png' } })
    return { ok: true, name: r.data.name }
  } catch {
    return { ok: false, key: 'p_cap_shot_failed' }
  } finally {
    stream.getTracks().forEach((t) => t.stop())
  }
}

// Left out of a drawn picture: the chat over the page and the capture's own notices.
const SKIP = ['pc-wrap', 'pc-dim', 'pl-shot', 'pl-flash', 'pl-shooting']
const keep = (n) => !(n.classList && SKIP.some((c) => n.classList.contains(c)))

/** Third way, where neither of the others can: the page drawn as a picture by the browser itself
 *  (modern-screenshot: DOM → SVG foreignObject → canvas), loaded only then. A frame is a document of
 *  its own that the drawing does not walk into, so each visible same-origin frame (a service, through
 *  the portal's proxy) is drawn apart and laid in its place. Limits: a WebGL canvas drawn without
 *  preserveDrawingBuffer comes out empty; a cross-origin frame stays blank. */
export async function drawPage(busy = () => {}) {
  busy()                                         // left out of the drawing (SKIP)
  try {
    const { domToCanvas } = await import('modern-screenshot')
    const scale = window.devicePixelRatio || 1
    const w = window.innerWidth, h = window.innerHeight
    const cv = await domToCanvas(document.body, { width: w, height: h, scale, filter: keep })
    const g = cv.getContext('2d')
    for (const fr of document.querySelectorAll('iframe')) {
      const r = fr.getBoundingClientRect()
      if (r.width < 2 || r.height < 2 || r.right < 0 || r.bottom < 0 || r.left > w || r.top > h) continue
      if (fr.closest('.' + SKIP.join(', .'))) continue
      let doc
      try { doc = fr.contentDocument } catch { doc = null }   // another origin: left blank
      if (!doc?.body) continue
      const fw = fr.clientWidth, fh = fr.clientHeight
      const inner = await domToCanvas(doc.body, { width: fw, height: fh, scale, filter: keep }).catch(() => null)
      if (inner) g.drawImage(inner, (r.left + fr.clientLeft) * scale, (r.top + fr.clientTop) * scale, fw * scale, fh * scale)
    }
    const png = await new Promise((ok) => cv.toBlob(ok, 'image/png'))
    const res = await launcher.post('/captures', png, { headers: { 'Content-Type': 'image/png' } })
    return { ok: true, name: res.data.name }
  } catch {
    return { ok: false, key: 'p_cap_shot_failed' }
  }
}
