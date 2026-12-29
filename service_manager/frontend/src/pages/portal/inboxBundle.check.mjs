// The inbox's job bundles, on made-up cards: node src/pages/portal/inboxBundle.check.mjs
import assert from 'node:assert/strict'
import { bundleCards, bundleTitle, oldestFirst } from './inboxBundle.js'

const src = { svc: 'inbox', proj: 'research' }
const t = (min) => new Date(Date.UTC(2026, 10, 29, 9, min)).toISOString()
const job = (id, min, extra = {}) => ({ id, kind: 'job', status: 'waiting', src, title: `skim run ${id}`,
  job: { recipe: 'dedx', project: 'SpiRIT', at: t(min) }, ...extra })

// shown newest first; the bundle keeps the sent order (its yes goes oldest first)
const list = [job('1199', 3), { id: 'n', kind: 'note', status: 'waiting', src }, job('1198', 2), job('1197', 1), job('1196', 0)]
const out = bundleCards(list)
assert.equal(out.length, 2)
assert.deepEqual(out[0].items.map((c) => c.id), ['1196', '1197', '1198', '1199'], 'sent order, at the first one shown')
assert.equal(out[1].id, 'n')
assert.equal(bundleTitle(out[0].items), 'skim run')

assert.ok(bundleCards([job('a', 0), job('b', 1)]).every((x) => !x.items), 'two are too few')
assert.ok(bundleCards([job('a', 0), job('b', 1), job('c', 2, { status: 'held' })]).every((x) => !x.items), 'a held one is not bundled')
const split = bundleCards([job('a', 0), job('b', 1), job('c', 2), job('d', 90), job('e', 91)])
assert.deepEqual(split.map((x) => (x.items ? x.items.length : x.id)), [3, 'd', 'e'], 'more than 30 minutes apart starts again')
const other = bundleCards([job('a', 0), job('b', 1), job('c', 2, { job: { recipe: 'dedx', project: 'AToM-X', at: t(2) } })])
assert.ok(other.every((x) => !x.items), 'another project is another bundle')
assert.equal(bundleTitle([job('a', 0, { title: 'x' }), job('b', 0, { title: 'y' })]), 'dedx', 'nothing shared: the recipe')
const same = bundleCards([1200, 1196, 1198].map((r) => job(`r${r}`, 0, { job: { recipe: 'dedx', project: 'SpiRIT', at: t(0), params: `{"run": ${r}, "first": 0}` } })))
assert.deepEqual(same[0].items.map((c) => c.id), ['r1196', 'r1198', 'r1200'], 'sent in the same second: by the parameters, as numbers')
// "Open oldest first": by when made; one second's by number; a day alone is that day's start; no day first.
const at2 = '2026-12-28T17:10:00+09:00'
assert.deepEqual(oldestFirst([{ id: 'p', createdAt: '2026-12-29T01:22:43+09:00' }, { id: 'x-n10', createdAt: at2 }, { id: 'x-n2', createdAt: at2 },
  { id: 'old', createdAt: '2026-12-19T10:10:00+09:00', date: '2026-12-29' }, { id: 'day', date: '2026-12-20' }, { id: 'none', date: '' }]).map((c) => c.id),
['none', 'old', 'day', 'x-n2', 'x-n10', 'p'])
console.log('ok')
