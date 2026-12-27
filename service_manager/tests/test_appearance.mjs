// The card Save body (frontend/src/pages/portal/appearance.js): changing the icon must not touch the name.
//   node service_manager/tests/test_appearance.mjs
import assert from 'node:assert/strict'
import { appearanceBody } from '../frontend/src/pages/portal/appearance.js'

const start = { icon: 'flask', color: '#7048e8', label: '' }
assert.deepEqual(appearanceBody(start, { ...start, icon: 'lego-smiley' }), { icon: 'lego-smiley' })   // no label key
assert.deepEqual(appearanceBody(start, { ...start, color: '#7c7e83' }), { color: '#7c7e83' })
assert.deepEqual(appearanceBody({ ...start, label: 'Dummy DAQ' }, { ...start, label: ' DAQ ' }), { label: 'DAQ' })
assert.deepEqual(appearanceBody({ ...start, label: 'Dummy DAQ' }, { ...start, label: '' }), { label: '' })   // clearing on purpose still works
assert.deepEqual(appearanceBody(start, start), {})
console.log('appearance ok')

// every × that is pressed is CloseX: none written as a letter, no small x icon in a button of its own
import { readdirSync, readFileSync } from 'node:fs'
const dir = new URL('../frontend/src/pages/portal/', import.meta.url)
for (const f of readdirSync(dir).filter((x) => x.endsWith('.jsx') && x !== 'CloseX.jsx')) {
  assert.doesNotMatch(readFileSync(new URL(f, dir), 'utf8'), />\s*(?:[×✕✖]|&times;|<Icon name="x"[^>]*\/>)\s*<\/(?:button|span)>/, f)
}
console.log('one × ok')
