import { launcher } from '../../api'

/** Command-mode `s`: one capture of the browser window into this account's Screen captures (inbox).
 *  On the machine the portal runs on, the server takes the browser window nearest the front — the
 *  one the portal is in (POST /api/captures/shot); anywhere else it answers 501 and the browser takes
 *  one frame of what the person picks, this tab offered first (getDisplayMedia, which asks each time),
 *  sent to POST /api/captures.
 *  Resolves to { ok, key, name }: key is the i18n message for a failure. */
export async function captureShot() {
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
  if (!navigator.mediaDevices?.getDisplayMedia) return { ok: false, key: 'p_cap_shot_nobrowser' }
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
    const png = await new Promise((ok) => cv.toBlob(ok, 'image/png'))
    const r = await launcher.post('/captures', png, { headers: { 'Content-Type': 'image/png' } })
    return { ok: true, name: r.data.name }
  } catch {
    return { ok: false, key: 'p_cap_shot_failed' }
  } finally {
    stream.getTracks().forEach((t) => t.stop())
  }
}
