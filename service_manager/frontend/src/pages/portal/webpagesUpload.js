// webpages (a `mode: static` service): a page is put in as a .zip or as a dropped folder, whose
// files go up named by their paths (app/routers/webpages.py takes a wrapping folder off). 2026-12-22
import { launcher } from '../../api'

/** What was dropped: [{ file, path }] — a folder read through, file by file; a zip as it is. */
export async function dropped(dt) {
  const entries = [...(dt?.items || [])].map((i) => i.webkitGetAsEntry?.()).filter(Boolean)
  if (!entries.length) return [...(dt?.files || [])].map((f) => ({ file: f, path: f.name }))
  const out = []
  const walk = async (e, at) => {
    if (e.isFile) { out.push({ file: await new Promise((ok, bad) => e.file(ok, bad)), path: at + e.name }); return }
    const r = e.createReader()
    for (;;) {   // readEntries hands them out in batches (100 in Chrome) until an empty one
      const batch = await new Promise((ok, bad) => r.readEntries(ok, bad))
      if (!batch.length) break
      for (const c of batch) await walk(c, `${at}${e.name}/`)
    }
  }
  for (const e of entries) await walk(e, '')
  return out
}

/** A page name from what was dropped: the folder's or the zip's, in the letters a name may have. */
export function nameOf(list) {
  const first = list[0]?.path || ''
  const base = first.includes('/') ? first.split('/')[0] : first.replace(/\.zip$/i, '')
  return base.replace(/[^A-Za-z0-9_-]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 64)
}

export function upload(svc, name, list, replace = false) {
  const fd = new FormData()
  for (const { file, path } of list) fd.append('files', file, path)
  fd.append('replace', replace ? 'true' : 'false')
  return launcher.post(`/webpages/${svc}/${name}/upload`, fd, { headers: { 'Content-Type': 'multipart/form-data' } })
}
