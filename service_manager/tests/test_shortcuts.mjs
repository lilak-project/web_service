// #43: the Shortcuts page names every chat command, and every line it shows has words in both languages.
import assert from 'node:assert/strict'
import ko from '../frontend/src/i18n/ko.js'
import en from '../frontend/src/i18n/en.js'
import { CMDS } from '../frontend/src/pages/portal/chatcmd.js'
import { SHORTCUT_GROUPS } from '../frontend/src/pages/portal/shortcuts.js'

const keys = SHORTCUT_GROUPS.flatMap((g) => [g.title, g.hint, ...g.rows.map((r) => r[1])])
for (const k of keys) assert.ok(ko[k] && en[k], `missing words: ${k}`)
assert.deepEqual(SHORTCUT_GROUPS.find((g) => g.title === 'p_sc_g_chat').rows.length, CMDS.length + 3)   // ⌘I, ⌘J and ;, then every command
assert.ok(SHORTCUT_GROUPS.some((g) => g.rows.some((r) => r[0].includes('⌥W'))))   // the editor tab closes on ⌥W
assert.ok(!/⌘X|⌘W/.test(JSON.stringify(SHORTCUT_GROUPS)))      // neither old key
assert.ok(!/⌘F/.test(JSON.stringify(SHORTCUT_GROUPS)))         // the browser's own find (2026-12-25)
console.log('shortcuts ok')

// 2026-12-25: the rack services' ⌥ keys go into the panel by the key's place, not from a field being typed in, not AltGr
import { frameAltKey } from '../frontend/src/pages/portal/groupcards.js'
const alt = (code, o = {}) => !!frameAltKey({ altKey: true, code, key: '˜', target: { closest: () => o.field || null }, ...o })
assert.deepEqual([alt('KeyN'), alt('Digit0'), alt('Slash'), alt('KeyG', { shiftKey: true }), alt('KeyW', { shiftKey: true })], [true, true, true, true, true])
assert.deepEqual([alt('KeyN', { shiftKey: true }), alt('KeyN', { ctrlKey: true }), alt('KeyN', { metaKey: true }), alt('KeyN', { altKey: false }), alt('KeyE'), alt('KeyN', { field: {} })],
  [false, false, false, false, false, false])
console.log('rack alt keys ok')
