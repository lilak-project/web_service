/**
 * Job candidates that belong together, for the inbox screen: waiting, from one inbox, the same
 * recipe for the same project, each sent within `gap` minutes of the one before — at least `least`
 * of them. Display only: each stays its own candidate, approved through its own decide.
 * → the list with such runs as { bundle, items } (items in the order they were sent, which is the
 * order a yes to all of them submits them in) at the place of the first of them shown.
 */
const at = (c) => Date.parse(c.job?.at || '') / 60000

export function bundleCards(list, { gap = 30, least = 3 } = {}) {
  const runs = new Map()                       // key -> [cards], sent order
  for (const c of list) {
    if (c.kind !== 'job' || c.status !== 'waiting' || !c.job?.recipe) continue
    const k = `${c.src?.svc}/${c.src?.proj}|${c.job.recipe}|${c.job.project}`
    runs.set(k, [...(runs.get(k) || []), c])
  }
  const home = new Map()                       // card -> its bundle
  for (const [k, cs] of runs) {
    // sent order; the inbox keeps it to the second, so within one by the parameters (run 1196 before 1200)
    cs.sort((a, b) => at(a) - at(b) || String(a.job.params || '').localeCompare(String(b.job.params || ''), undefined, { numeric: true })
      || String(a.id).localeCompare(String(b.id)))
    let run = []
    const flush = () => {
      if (run.length >= least) { const b = { bundle: `${k}|${run[0].id}`, items: run }; run.forEach((c) => home.set(c, b)) }
      run = []
    }
    for (const c of cs) {
      const last = run[run.length - 1]
      if (last && !(at(c) - at(last) <= gap)) flush()
      run.push(c)
    }
    flush()
  }
  const out = [], put = new Set()
  for (const c of list) {
    const b = home.get(c)
    if (!b) out.push(c)
    else if (!put.has(b)) { put.add(b); out.push(b) }
  }
  return out
}

/** The cards by when each was made, the oldest first (one that only says its day: at that day's start; no
 *  day at all: first). Those a task made in one second go by their id, numbers as numbers (…-n2 before …-n10). */
export function oldestFirst(list) {
  const made = (c) => Date.parse(c.createdAt || (c.date ? `${String(c.date).slice(0, 10)}T00:00` : '')) || 0
  return [...list].sort((a, b) => made(a) - made(b) || String(a.id).localeCompare(String(b.id), undefined, { numeric: true }))
}

/** A bundle's name: the words its candidates' titles start with alike, else the recipe. */
export function bundleTitle(items) {
  const words = items.map((c) => String(c.title || '').split(/\s+/).filter(Boolean))
  const same = []
  for (let k = 0; k < (words[0] || []).length; k++) {
    if (words.every((w) => w[k] === words[0][k])) same.push(words[0][k])
    else break
  }
  return same.length && same.length < words[0].length ? same.join(' ') : items[0].job.recipe
}
