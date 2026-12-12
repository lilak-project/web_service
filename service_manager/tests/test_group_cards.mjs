// The sidebar's group cards (frontend/src/pages/portal/groupcards.js, issue #55), without a browser.
//   node service_manager/tests/test_group_cards.mjs
import assert from 'node:assert/strict'
import { afterFailedRefresh, cardKey, hiddenInLayout, firstFour, holdsSel, moveInSets, servicesTouched, setMember, setsRefused, staysOpen } from '../frontend/src/pages/portal/groupcards.js'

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

// a card as a linked group's member, and moving it between linked groups (sets)
assert.deepEqual(setMember(nlm), ['note', 'lm'])
assert.deepEqual(setMember({ name: 'hv' }), ['hv', ''])
assert.deepEqual(setMember(jb), ['jobboard', 'jobboard'])
assert.equal(setMember(flow), null)            // no main project: cannot join
assert.equal(setMember(links), null)
const S = [{ name: 'a', members: { note: 'x', hv: '' } }, { name: 'b', members: { note: 'lm' } }]
let r = moveInSets(S, ['note', 'lm'], 'a')      // into a: pushes a's note project out, leaves b
assert.deepEqual(r.sets, [{ name: 'a', members: { note: 'lm', hv: '' } }, { name: 'b', members: {} }])
assert.equal(r.pushed, 'x')
r = moveInSets(S, ['hv', ''], null)            // out of every set
assert.deepEqual(r.sets[0].members, { note: 'x' }); assert.equal(r.pushed, null)
assert.deepEqual(S[0].members, { note: 'x', hv: '' })   // the input is not touched

// a plain user's group page: the share-sets 403 is an empty list, not a red toast; other failures still show
assert.deepEqual(setsRefused({ response: { status: 403 } }), { sets: [] })
assert.equal(setsRefused({ response: { status: 500 } }), null)
assert.equal(setsRefused(new Error('net')), null)
console.log('share-sets 403 ok')

// "Same as my sidebar" carries what the manager sees, not just their own hidden list (review 2026-12-08):
// a special card never shown stays hidden, a set's hidden service stays hidden, one hidden by hand is hidden.
const L = { hidden: ['elog'], shown: ['@prev'] }
assert.equal(hiddenInLayout(L, '@inbox', true, true), true)       // never shown: stays off
assert.equal(hiddenInLayout(L, '@prev', true, true), false)       // shown by the manager
assert.equal(hiddenInLayout(L, 'inbox', true, false), true)       // a set keeps it off the cover
assert.equal(hiddenInLayout(L, 'elog', false, false), true)       // hidden by hand
assert.equal(hiddenInLayout(L, 'note', false, false), false)
console.log('copy-to-default hidden ok')

// #57: the folded bar opens for a look quickly (it waited a full second)
import { PEEK_MS } from '../frontend/src/pages/portal/groupcards.js'
assert.ok(PEEK_MS > 0 && PEEK_MS <= 400, PEEK_MS)
console.log('peek delay ok')

// #45: folded, a card has no border (its row would be clipped) and the logo does not shrink
import { readFileSync } from 'node:fs'
const css = readFileSync(new URL('../frontend/src/pages/portal/sidebar.css', import.meta.url), 'utf8')
assert.match(css, /\.pl-root\.mini \.pl-card \{ border-width: 0; \}/)
assert.match(css, /\.pl-root\.mini \.pl-logo \{ flex: none; \}/)
console.log('folded rail css ok')

// #47: Home's list/group choice is its own, kept apart from the sidebar's
import { readHomeView, writeHomeView } from '../frontend/src/pages/portal/groupcards.js'
const mem = new Map(), store = { getItem: (k) => mem.get(k) ?? null, setItem: (k, v) => mem.set(k, v) }
assert.equal(readHomeView(store, 'group'), 'group')          // nothing kept: the fallback (the sidebar's, once)
writeHomeView(store, 'list')
assert.equal(readHomeView(store, 'group'), 'list')           // kept: Home's own, whatever the sidebar is
writeHomeView(store, 'dashboard')
assert.equal(readHomeView(store, 'list'), 'dashboard')      // #56: the dashboard is one of Home's views
assert.equal(readHomeView({ getItem: () => 'nonsense' }, 'dashboard'), 'dashboard')
assert.equal(readHomeView({ getItem: () => { throw new Error('blocked') } }, 'list'), 'list')
console.log('home view ok')

// "make from template" (bug 2026-12-12: the new set showed 0 projects): every service it made a project in
// or joined is read again — the answer's `made` is `svc/proj`, its `joined` plain names.
assert.deepEqual(servicesTouched({ made: ['note/atomx', 'jobboard/atomx'], joined: ['note', 'jobboard', 'inbox'] }).sort(),
  ['inbox', 'jobboard', 'note'])
assert.deepEqual(servicesTouched({ made: ['note/x'] }), ['note'])
assert.deepEqual(servicesTouched({}), [])
assert.deepEqual(servicesTouched(null), [])
