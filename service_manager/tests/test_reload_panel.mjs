// A reload with a service in the address (2026-12-21): Home must not flash while the cards load,
// and a service drawn only as project cards (?s=activities) must still be found.
//   node service_manager/tests/test_reload_panel.mjs
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { cardAt, cardKey } from '../frontend/src/pages/portal/groupcards.js'

const note = { name: 'note' }
const a1 = { name: 'activities', project_card: 'act', multi_project: true, label: 'act', service_label: 'Activities' }
const a2 = { name: 'activities', project_card: 'b', multi_project: true, label: 'b', service_label: 'Activities' }
const cards = [note, a1, a2]

assert.equal(cardAt(cards, { svc: 'note', proj: '' }), note)
assert.equal(cardAt(cards, { svc: 'activities/b', proj: '' }), a2)               // a project card by its key
assert.equal(cardAt(cards, { svc: 'activities', proj: 'act' }), a1)              // ?s=activities&p=act
const whole = cardAt(cards, { svc: 'activities', proj: '' })                       // ?s=activities alone
assert.equal(whole.project_card, '')
assert.equal(cardKey(whole), 'activities')
assert.equal(whole.label, 'Activities')
assert.equal(cardAt(cards, { svc: 'gone', proj: '' }), undefined)
assert.equal(cardAt([], { svc: 'note', proj: '' }), undefined)                     // cards not in yet

// The panel stays empty while the cards load; ProjectsPage says when they are.
const side = readFileSync(new URL('../frontend/src/pages/portal/SidebarPortal.jsx', import.meta.url), 'utf8')
// Every Home in the panel is the account menu's (it has a tab); the tab-less one with its own search
// was what flashed. A service the loaded cards lack goes to that Home; no empty "No group" band while loading.
const homes = side.match(/<HomeView[^>]*>/gs) || []
assert.ok(homes.length >= 1 && homes.every((h) => /\btab=\{/.test(h)), 'a HomeView without tab is back')
assert.match(side, /!cardsLoading && view === 'service' && sel\?\.svc && !selSvc\) \{ setSel\(null\); setView\('empty'\) \}/)
assert.match(side, /!lg && !\(cardsLoading && !rest\.length\)/)
const page = readFileSync(new URL('../frontend/src/pages/ProjectsPage.jsx', import.meta.url), 'utf8')
assert.match(page, /cardsLoading=\{projects === null\}/)
console.log('reload panel: ok')
assert.match(side, /view === 'settings' && HOME_TABS\.includes\(settingsTab\) && cardsLoading \? null/)
