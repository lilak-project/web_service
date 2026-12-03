// The sidebar's group cards (frontend/src/pages/portal/groupcards.js, issue #55), without a browser.
//   node service_manager/tests/test_group_cards.mjs
import assert from 'node:assert/strict'
import { afterFailedRefresh, cardKey, firstFour, holdsSel, staysOpen } from '../frontend/src/pages/portal/groupcards.js'

const note = { name: 'note' }, jb = { name: 'jobboard', multi_project: true, entry_project: 'jobboard' }
const flow = { name: 'lilak_flow', multi_project: true }, nlm = { name: 'note', project_card: 'lm' }
const links = { builtin: 'links' }

// keys
assert.deepEqual([note, nlm, links].map(cardKey), ['note', 'note/lm', '@links'])

// the 2×2: the first four, a blank (null) for each place with no service
assert.deepEqual(firstFour([note, jb]), [note, jb, null, null])
assert.deepEqual(firstFour([note, jb, flow, nlm, links]), [note, jb, flow, nlm])
assert.deepEqual(firstFour([]), [null, null, null, null])

// "open inside": the service in the panel is one of the group's cards
assert.equal(holdsSel([note, jb], { svc: 'jobboard', proj: 'jobboard' }), true)
assert.equal(holdsSel([nlm], { svc: 'note', proj: 'lm' }), true)       // a project card
assert.equal(holdsSel([nlm], { svc: 'note', proj: 'other' }), false)   // another project of it
assert.equal(holdsSel([note], { svc: 'elog', proj: '' }), false)
assert.equal(holdsSel([note], null), false)

// picking shuts the group, except while a multi-project service's list just opened in it
assert.equal(staysOpen(note, { svc: 'note' }, 'service'), false)
assert.equal(staysOpen(jb, { svc: 'jobboard', proj: '' }, 'service'), false)   // one project nominated: goes straight in
assert.equal(staysOpen(flow, { svc: 'lilak_flow', proj: '' }, 'service'), true)
assert.equal(staysOpen(flow, { svc: 'lilak_flow', proj: 'flows' }, 'service'), false)
assert.equal(staysOpen(flow, { svc: 'lilak_flow', proj: '' }, 'settings'), false)
assert.equal(staysOpen(undefined, null, 'empty'), false)
console.log('group cards ok')

// Home leaves out a project whose card the account hid (the lm group read 1 in the bar, 4 on Home)
import { projectRowHidden } from '../frontend/src/pages/portal/groupcards.js'
const noteLm = { name: 'note', project_card: 'lilak_managers', hidden: true }, noteMine = { name: 'note', project_card: 'note' }
const proj = (name, can_enter = true) => ({ name, can_enter })
assert.equal(projectRowHidden(noteMine, proj('lilak_managers'), [noteLm, noteMine]), true)    // hidden card, listed with `hidden`
assert.equal(projectRowHidden(noteMine, proj('lilak_managers'), [noteMine]), true)            // a manager's list drops it
assert.equal(projectRowHidden(noteMine, proj('note'), [noteLm, noteMine]), false)
assert.equal(projectRowHidden(noteMine, proj('locked', false), [noteMine]), false)          // may not enter: no card, stays a locked row
assert.equal(projectRowHidden({ name: 'elog', multi_project: true }, proj('exp1'), []), false)  // not split per project: every project
console.log('home rows ok')

// A multi-project service with no project is left out of the bar (rack services all install at once)
import { noProjects } from '../frontend/src/pages/portal/groupcards.js'
assert.equal(noProjects({ name: 'authors', multi_project: true, projects_count: 0 }), true)
assert.equal(noProjects({ name: 'authors', multi_project: true, projects_count: 2 }), false)
assert.equal(noProjects({ name: 'inventory', multi_project: true, projects_count: null }), true)    // fresh install: no projects folder
assert.equal(noProjects({ name: 'elog', multi_project: false, projects_count: null }), false)   // one-project service
assert.equal(noProjects({ name: '@store', builtin: 'store' }), false)
assert.equal(noProjects({ name: 'note', multi_project: true, project_card: 'lm', projects_count: 0 }), false)
console.log('no-project cards ok')

// a failed refresh keeps the cards already shown (atomx: the bar fell to "@live" alone after a restart)
assert.deepEqual(afterFailedRefresh([note, jb]), [note, jb])
assert.deepEqual(afterFailedRefresh(null), [])
