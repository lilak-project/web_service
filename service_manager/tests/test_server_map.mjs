// The server map's rules and words (ServerMap.jsx).   node service_manager/tests/test_server_map.mjs
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { isOpen, lineOf, placesOf, tunnelUrl, whenShort } from '../frontend/src/pages/portal/mapRules.js'

const b = { id: 'g', whole: true, state: 'ok' }
assert.equal(isOpen(b), false)                                   // linked whole and well: one line
assert.equal(isOpen({ ...b, state: 'bad' }), true)               // trouble opens itself
assert.equal(isOpen({ ...b, whole: false }), true)
assert.equal(isOpen(b, { g: true }), true)
assert.deepEqual([lineOf({ state: 'ok', dir: 'in' }).arrow, lineOf({ state: 'bad', dir: 'in' }).word], ['←', 'p_sm_w_bad'])
const now = new Date(2026, 11, 23, 0, 30)
assert.equal(whenShort(new Date(2026, 11, 23, 0, 5).toISOString(), 'y', now), '00:05')
assert.equal(whenShort(new Date(2026, 11, 22, 23, 50).toISOString(), 'y', now), 'y')
assert.equal(whenShort(new Date(2026, 10, 2).toISOString(), 'y', now), '11-02')
assert.equal(whenShort(null, 'y', now), '')

assert.equal(tunnelUrl({ name: 'stark-portal', port: 18026 }), 'http://stark.localhost:18026')   // not plain localhost: its cookies are shared by every port

const read = (p) => readFileSync(new URL(`../frontend/src/${p}`, import.meta.url), 'utf8')
const used = new Set([...(read('pages/portal/ServerMap.jsx') + read('pages/portal/McpMap.jsx')).matchAll(/'(p_[sm]m_\w+)'/g)].map((m) => m[1]))
for (const k of ['role_main', 'role_sub', 'only_here', 'not_there', 'w_bad', 'w_wait', 'ask_closed', 'ask_off', 'ask_old', 'ask_refused', 'ask_waits', 'ask_mute']) used.add(`p_sm_${k}`)
for (const f of ['ko', 'en']) for (const k of used) assert.ok(read(`i18n/${f}.js`).includes(`  ${k}:`), `${f}: ${k}`)
// Where a task goes: down to the project its token reaches, a group by its name, everywhere said so; the portal's own as they say.
const mcp = (scope, to, kinds = []) => placesOf({ kind: 'mcp', scope, to, kinds })
assert.deepEqual(mcp('note/note', ['note']), [{ svc: 'note', project: 'note' }])
assert.deepEqual(mcp('note/note', ['inbox']), [{ svc: 'note', project: 'note' }])                // says inbox, but leaves nothing there
assert.deepEqual(mcp('paperwork/paperwork,inbox/inbox', ['inbox'], ['purchase']), [{ svc: 'paperwork', project: 'paperwork' }, { svc: 'inbox', project: 'inbox' }])
assert.deepEqual(mcp('set:ko2520', ['note']), [{ set: 'ko2520' }, 'note'])
assert.deepEqual(mcp('', ['inbox'], ['tags']), [{ all: true }, 'inbox'])
assert.deepEqual([placesOf({ kind: 'portal', to: ['inbox'] }), placesOf({ kind: 'mcp', new: true, scope: '', to: ['note'] })], [['inbox'], ['note']])
// A card shared by several rows is told how many: --end (the server map) or --n (the MCP map), and the style takes either (2027-01-02: it took --end only).
assert.ok(/'--end'/.test(read('pages/portal/ServerMap.jsx')) && /'--n'/.test(read('pages/portal/McpMap.jsx')) && /var\(--end, span var\(--n\)\)/.test(read('pages/portal/mapServers.css')))
console.log('server map ok')
