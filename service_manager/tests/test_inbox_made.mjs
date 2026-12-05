// "Open what it made" on a decided inbox candidate (frontend/src/pages/portal/inboxmade.js), without a browser.
//   node service_manager/tests/test_inbox_made.mjs
import assert from 'node:assert/strict'
import { opensMade } from '../frontend/src/pages/portal/inboxmade.js'

const made = { svc: 'activities', proj: 'activities', id: 'a1' }
assert.equal(opensMade({ status: 'approved', kind: 'activity', made }), true)
assert.equal(opensMade({ status: 'approved', kind: 'note', made: { svc: 'note', proj: 'note', id: '2026-12-04-x' } }), true)
assert.equal(opensMade({ status: 'approved', kind: 'job', made: { svc: 'jobboard', proj: 'jobboard', id: 7 } }), true)
assert.equal(opensMade({ status: 'discarded', kind: 'activity', made }), false)          // not a yes
assert.equal(opensMade({ status: 'held', kind: 'activity', made }), false)
assert.equal(opensMade({ status: 'approved', kind: 'activity' }), false)                 // decided before `made` kept an id
assert.equal(opensMade({ status: 'approved', kind: 'activity', made: { svc: 'activities', proj: 'activities' } }), false)
for (const kind of ['note_delete', 'record_delete', 'file_delete', 'tags']) {
  assert.equal(opensMade({ status: 'approved', kind, made }), false, kind)                // a bin, or several places
}
console.log('inbox made ok')
