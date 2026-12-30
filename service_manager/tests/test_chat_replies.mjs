// Exercise the room and thread selectors with the same loaded messages.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { runInNewContext } from 'node:vm'

const src = readFileSync(new URL('../frontend/src/pages/portal/PortalChat.jsx', import.meta.url), 'utf8')
const selectors = src.slice(src.indexOf('const live = useMemo'), src.indexOf('const openThread ='))
const result = runInNewContext(selectors + '\n;({ view, replies, threadLines })', {
  room: 'portal', me: null, open: true, useMemo: fn => fn(), thread: 1, cleared: 0, locals: [],
  msgs: [{ id: 1 }, { id: 2 }, { id: 3, reply_to_id: 1, via: 'mcp-analysis' },
    { id: 4, reply_to_id: 3 }, { id: 5, reply_to_id: 1, deleted: true }],
})
assert.deepEqual(Array.from(result.view, m => m.id), [1, 2, 3, 4])
assert.deepEqual(Array.from(result.threadLines, m => m.id), [1, 3, 4])
assert.equal(result.replies[1], 2)
assert.ok(src.includes('m.reply_to_id && <button type="button" className="pc-quote pc-original"'))
assert.ok(src.includes("goToOriginal(m.reply_to_id)"))
console.log('chat replies ok')

const { pendingSince, oldNotice } = await import('../frontend/src/pages/portal/codexWait.js')
const start = Date.parse('2026-12-29T12:00:00Z')
const items = [{ id: 1, body: '@codex hello', created_at: '2026-12-29T12:00:00' }]
assert.equal(pendingSince(items).get(1), start)
items.push({ via: 'mcp', reply_to_id: 1, body: '⏳ 자동 안내 · test' })
assert.ok(oldNotice(items[1]))
items.push({ via: 'mcp', reply_to_id: 1, body: '[진행] checking' })
assert.deepEqual([...pendingSince(items)], [[1, start]])
items.push({ via: 'mcp', reply_to_id: 1, body: 'done' })
assert.equal(pendingSince(items).size, 0)

const { isNetworkError } = await import('../frontend/src/pages/portal/codexWait.js')
for (const code of ['ERR_NETWORK', 'ETIMEDOUT', 'ECONNABORTED']) assert.ok(isNetworkError({ code }))
assert.ok(isNetworkError({ message: 'Network Error' }))
assert.ok(isNetworkError({ response: { status: 503 } }))
assert.equal(isNetworkError({ response: { status: 403 } }), false)
assert.equal(isNetworkError({ code: 'ERR_CANCELED' }), false)
