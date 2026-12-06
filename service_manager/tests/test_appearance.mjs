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
