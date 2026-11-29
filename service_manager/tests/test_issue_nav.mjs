// Issues page: the previous / next buttons step through the list as shown.
//   node service_manager/tests/test_issue_nav.mjs
import assert from 'node:assert/strict'
import { stepIssue } from '../frontend/src/pages/portal/issuenav.js'

const list = [{ id: 7 }, { id: 3 }, { id: 9 }]       // as shown: filtered and in screen order, not by id
assert.equal(stepIssue(list, 3, -1).id, 7)
assert.equal(stepIssue(list, 3, 1).id, 9)
assert.equal(stepIssue(list, 7, -1), null)            // the top: no previous
assert.equal(stepIssue(list, 9, 1), null)             // the bottom: no next
assert.equal(stepIssue(list, 4, 1), null)             // not in the list (filtered away)
assert.equal(stepIssue([], 1, 1), null)
console.log('issue nav ok')

// keepAtTop: the issue lands `gap` px under the top while the list moves under it.
// A fake scroll box: the issue's place in the content (`at`) changes as the issue
// above folds (−400 px over 16 frames) and a picture loads late (+0 for it, but the list grows).
{
  const { keepAtTop } = await import('../frontend/src/pages/portal/issuenav.js')
  let now = 0
  const frames = []
  const listeners = {}
  globalThis.performance = { now: () => now }
  globalThis.requestAnimationFrame = (f) => frames.push(f)
  globalThis.cancelAnimationFrame = () => {}
  globalThis.window = { addEventListener: (n, f) => { listeners[n] = f }, removeEventListener: (n) => { delete listeners[n] } }
  globalThis.document = { scrollingElement: null }
  const run = (n) => { for (let i = 0; i < n && frames.length; i++) { now += 16; frames.shift()() } }

  function box(at0, content, fold = 0) {
    const sc = { scrollTop: 0, clientHeight: 600, get scrollHeight() { return content() + (parseFloat(spacer.style.height) || 0) },
      getBoundingClientRect: () => ({ top: 0 }) }
    const spacer = { style: { height: '0px' } }
    const el = { parentElement: null, getBoundingClientRect: () => ({ top: at0 - Math.min(fold, (now / 16) * (fold / 16)) - sc.scrollTop }) }
    return { sc, el, spacer }
  }
  // Next: the long issue above folds while we glide.
  now = 0
  let b = box(1500, () => 5000, 400)
  keepAtTop(b.el, b.sc, { spacer: b.spacer })
  run(200)
  assert.ok(Math.abs(b.el.getBoundingClientRect().top - 12) < 1, 'next lands at the top: ' + b.el.getBoundingClientRect().top)
  assert.equal(frames.length, 0, 'and stops once still')
  // The last issue: the list is too short to bring it up, so the spacer grows.
  now = 0
  b = box(4800, () => 5000)
  keepAtTop(b.el, b.sc, { spacer: b.spacer })
  run(200)
  assert.ok(Math.abs(b.el.getBoundingClientRect().top - 12) < 1, 'the last one too')
  assert.ok(parseFloat(b.spacer.style.height) > 0, 'with room made under the list')
  // The user scrolls: it lets go.
  now = 0
  b = box(3000, () => 5000)
  keepAtTop(b.el, b.sc, { spacer: b.spacer })
  run(3)
  listeners.wheel()
  const top = b.el.getBoundingClientRect().top
  run(50)
  assert.equal(b.el.getBoundingClientRect().top, top, 'no more moving after a wheel')
  console.log('keepAtTop ok')
}
