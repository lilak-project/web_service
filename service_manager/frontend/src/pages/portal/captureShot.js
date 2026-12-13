import { launcher } from '../../api'

/** Command-mode `s`: one screen capture into this account's Screen captures (inbox).
 *  On the machine the portal runs on, the server takes the whole screen (POST /api/captures/shot);
 *  anywhere else it answers 501 and the browser takes one frame of the screen the person picks
 *  (getDisplayMedia, which asks each time), sent to POST /api/captures.
 *  Resolves to { ok, key, name }: key is the i18n message for a failure. */
export async function captureShot() {
  try {
    const r = await launcher.post('/captures/shot')
    return { ok: true, name: r.data.name }
  } catch (e) {
    const st = e?.response?.status
    if (st === 503) return { ok: false, key: 'p_cap_shot_perm' }
    if (st !== 501) return { ok: false, key: 'p_cap_shot_failed' }
  }
  if (!navigator.mediaDevices?.getDisplayMedia) return { ok: false, key: 'p_cap_shot_nobrowser' }
  let stream
  try {
    stream = await navigator.mediaDevices.getDisplayMedia({ video: true, audio: false })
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
