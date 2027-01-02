// The sidebar's group cards (frontend/src/pages/portal/groupcards.js, issue #55), without a browser.
//   node service_manager/tests/test_group_cards.mjs
import assert from 'node:assert/strict'
import { chatKey, homeKey, prevKey, shotKey, afterFailedRefresh, cardKey, escPress, hiddenInLayout, firstFour, holdsSel, moveInSets, servicesTouched, setMember, setsRefused, staysOpen } from '../frontend/src/pages/portal/groupcards.js'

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
const wp = { name: 'webpages', mode: 'static', multi_project: true, projects_count: null }
assert.deepEqual([noProjects(wp), noProjects(wp, true)], [true, false])    // a manager sees an empty webpages
assert.equal(noProjects({ name: 'authors', multi_project: true, projects_count: 0 }, true), false)   // …and any other empty service (2026-12-24)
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
// A set's hidden card shown again on one's own sidebar (its key in L.shown) is shown there (2026-12-14, atomx).
assert.equal(hiddenInLayout({ hidden: [], shown: ['logbook/analysis'] }, 'logbook/analysis', true, false), false)
assert.equal(hiddenInLayout({ hidden: ['logbook/analysis'], shown: [] }, 'logbook/analysis', true, false), true)
console.log('copy-to-default hidden ok')

// Only the pin remembers the bar's width (user, 2026-12-23): unpinned starts folded, a first visit too.
import { startFolded } from '../frontend/src/pages/portal/groupcards.js'
assert.deepEqual([startFolded({ pinned: false }), startFolded({ pinned: true }), startFolded({ pinned: false, chosen: {} })], [true, false, true])
assert.deepEqual([startFolded({ phone: true, pinned: true, chosen: {} }), startFolded({ phone: true, pinned: false })], [true, false])   // a phone's drawer: as before
{ const src = (await import('node:fs')).readFileSync(new URL('../frontend/src/pages/portal/SidebarPortal.jsx', import.meta.url), 'utf8')
  assert.ok(!/portal-mini|'portal-pin'\n/.test(src) && (src.match(/setPinned\(/g) || []).length === 1, 'only a fold by hand pins')
  assert.equal((src.match(/onClick=\{handFold\}/g) || []).length, 2, 'the logo and Expand sidebar pin (user, 2027-01-02)') }
console.log('sidebar pin ok')

// #57: the folded bar opens for a look quickly (it waited a full second)
import { PEEK_MS } from '../frontend/src/pages/portal/groupcards.js'
assert.equal(PEEK_MS, 600)   // 2026-12-14: 0.6 s, the user's choice
console.log('peek delay ok')

// #45: folded, a card's row fits inside its border (it was clipped; the 41px is checked at the foot) and the logo does not shrink
import { readFileSync } from 'node:fs'
const css = readFileSync(new URL('../frontend/src/pages/portal/sidebar.css', import.meta.url), 'utf8')
assert.match(css, /\.pl-root\.mini \.pl-logo \{ flex: none; \}/)
console.log('folded rail css ok')

// #47: Home's list/group choice is its own, kept apart from the sidebar's
import { readHomeView, writeHomeView, HOME_VIEW_DEFAULT } from '../frontend/src/pages/portal/groupcards.js'
assert.equal(readHomeView({ getItem: () => null }, HOME_VIEW_DEFAULT), 'group')   // 2026-12-17: never picked → groups
assert.ok(/readHomeView\([^)]*localStorage, HOME_VIEW_DEFAULT\)/.test(readFileSync(new URL('../frontend/src/pages/portal/SidebarPortal.jsx', import.meta.url), 'utf8')), 'Home starts from the default')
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

// One command mode (2026-12-13): Esc always goes in, never out (no toggling back to a service mode);
// it closes the chat and an open group on the way (a group stays while managing).
assert.deepEqual(escPress({ cmd: false }), { closeChat: false, closeFly: false, enter: true })
assert.deepEqual(escPress({ cmd: true }), { closeChat: false, closeFly: false, enter: false })   // pressed again: stays in
assert.deepEqual(escPress({ cmd: false, chat: true, fly: 'g1' }), { closeChat: true, closeFly: true, enter: true })
assert.deepEqual(escPress({ cmd: true, fly: 'g1', managing: true }), { closeChat: false, closeFly: false, enter: false })
// …and nothing in the portal turns a service's own command mode on any more.
const sp = readFileSync(new URL('../frontend/src/pages/portal/SidebarPortal.jsx', import.meta.url), 'utf8')
assert.ok(!sp.includes("type: 'lilak:cmd'") && !sp.includes('svc-cmd'), 'the service command mode is gone')
// The chat's writing box has no send button (Enter sends).
const pc = readFileSync(new URL('../frontend/src/pages/portal/PortalChat.jsx', import.meta.url), 'utf8')
const compose = pc.slice(pc.indexOf('className="pc-compose"'), pc.indexOf('{err && <div className="pc-err">'))
assert.ok(compose.includes('pc-tools') && !compose.includes('onClick={send}'), 'no send button in the chat box')
console.log('one command mode ok')

// The chat's boxes (2026-12-13): every message box starts with its kind cell (sender's icon, issue mark …),
// and the boxes and the writing box share one height, --pc-box-h (the kind cell is that wide: a square).
{
  const lines = (pc.match(/className=\{?[`"]pc-line(?![-\w])/g) || []).length
  const kinds = (pc.match(/className="pc-kind"/g) || []).length
  assert.ok(lines >= 4 && kinds >= lines, `a kind cell in every message box (${kinds}/${lines})`)
  const css = readFileSync(new URL('../frontend/src/pages/portal/chat.css', import.meta.url), 'utf8')
  assert.ok(/\.pc-line \{[^}]*min-height: var\(--pc-box-h\)/.test(css), 'a message box is one box tall')
  assert.ok(/\.pc-kind \{[^}]*width: calc\(var\(--pc-box-h\)/.test(css), 'its kind cell is as wide as that')
  assert.ok(/\.pc-wrap \{ --pc-box-h: 44px;/.test(css), 'one box = a sidebar card (44px)')
  assert.ok(/\.pc-row \{[^}]*min-height: var\(--pc-box-h\)/.test(css) && /\.pc-tools > button \{[^}]*height: var\(--pc-box-h\)/.test(css), 'the writing bar and its tiles are that tall')
  assert.ok(!/pc_older|pc_newest/.test(pc) && /<HistoryScroll list=\{listRef\}/.test(pc), 'no older / newest buttons: the list scrolls (atomx, 2026-12)')
  assert.ok(!/className="pc-time"/.test(pc), 'a message box draws only its icon and text')
  assert.ok(/<div className="pc-row">\s*\{\/\*[^*]*\*\/\}\s*<span className="pc-kind"><Avatar/.test(pc), 'my own icon in front of the writing bar')
  assert.ok(!/warning-circle/.test(pc) && /ISSUE\[m\.kind\]/.test(pc), "an issue's box wears its kind's mark from the issue list")
  assert.ok(/\.pc-tools > button \{[^}]*border-radius: 0/.test(css), 'square tiles')
  assert.ok(!/pc-grip|className="pc-atts">\{atts\.map/.test(pc), 'no grip tile, no chip row over the bar')
  assert.ok(/panel === 'atts'/.test(pc) && /typing && picking && \(/.test(pc) && /pc-badge/.test(pc), "the attach and room tiles open their lists in the history's place")
  assert.ok(/pc-glyph">\/</.test(pc) && /!typing && !panel/.test(pc), '/commands and @names list in the history\'s place')
  assert.ok(chatKey({ metaKey: true, code: 'KeyJ', key: 'ㅓ' }) && chatKey({ ctrlKey: true, code: 'KeyJ', key: 'j' }), '⌘J / Ctrl+J, Korean layout too')
  assert.ok(!chatKey({ metaKey: true, shiftKey: true, code: 'KeyJ' }) && !chatKey({ code: 'KeyJ', key: 'j' }), 'not ⇧⌘J, not a bare j')
  // ⌘S / Ctrl+S captures, from anywhere; a service that saves on it takes it first; the logo becomes a camera
  // that the drawn picture leaves out, still under reduced motion.
  assert.ok(shotKey({ metaKey: true, code: 'KeyS', key: 'ㄴ' }) && shotKey({ ctrlKey: true, code: 'KeyS', key: 's' }), '⌘S / Ctrl+S, Korean layout too')
  assert.ok(!shotKey({ metaKey: true, shiftKey: true, code: 'KeyS' }) && !shotKey({ code: 'KeyS', key: 's' }), 'not ⇧⌘S, not a bare s')
  { const spx = readFileSync(new URL('../frontend/src/pages/portal/SidebarPortal.jsx', import.meta.url), 'utf8')
    const csx = readFileSync(new URL('../frontend/src/pages/portal/captureShot.js', import.meta.url), 'utf8')
    const ssx = readFileSync(new URL('../frontend/src/pages/portal/sidebar.css', import.meta.url), 'utf8')
    assert.ok(/if \(shotKey\(e\)\) \{\s*if \(e\.defaultPrevented\) return\s*e\.preventDefault\(\)/.test(spx), "⌘S: a service's own save goes first")
    assert.ok(/shooting && <span className="pl-shooting" onAnimationIteration=/.test(spx) && /'pl-shooting'\]/.test(csx), 'the camera is left out of the drawn picture')
    assert.ok(/drawPage\(busy = \(\) => \{\}, note = true\) \{\s*busy\(\)/.test(csx) && !/shot', null[^\n]*\n[^\n]*busy/.test(csx), "busy on the drawn way, not on the server's real-screen shot")
    assert.ok(/prefers-reduced-motion: reduce\) \{ \.pl-shooting > svg \{ animation: none/.test(ssx), 'reduced motion: the icon only')
    // 2026-12-16: the camera turns once and snaps, again and again; only it moves (the cover stands still,
    // so the lilak never shows round it).
    assert.ok(/\.pl-shooting > svg \{ animation: pl-snap [^}]*infinite; will-change: transform/.test(ssx) && /25% \{ transform: rotate\(360deg\) scale\(1\)/.test(ssx)
      && /33% \{ transform: rotate\(360deg\) scale\(1\.18\)/.test(ssx) && /48%, 100% \{/.test(ssx) && !/\.pl-shooting \{[^}]*animation/.test(ssx), 'turn, snap, rest; the cover still')
    // 2026-12-16: a whole round is always seen; a shot done mid-round lets the round end first.
    assert.ok(/onAnimationIteration=\{\(\) => \{ if \(shotOver\.current\) setShooting\(false\) \}\}/.test(spx) && /shootRef\.current = false\s*endCamera\(\)/.test(spx), 'the camera finishes its round') }
  // ⌘U / Ctrl+U: Home, by the key's place.
  assert.deepEqual([{ ctrlKey: true, code: 'KeyU', key: 'ㅕ' }, { metaKey: true, code: 'KeyU', key: 'u' }, { metaKey: true, altKey: true, code: 'KeyU' }, { code: 'KeyU' }].map((e) => !!homeKey(e)), [true, true, false, false])
  assert.ok(/if \(homeKey\(e\)\) \{\s*if \(e\.ctrlKey && e\.defaultPrevented\) return/.test(readFileSync(new URL('../frontend/src/pages/portal/SidebarPortal.jsx', import.meta.url), 'utf8')), "Ctrl+U: an editor's own goes first")
  // ⌘[ / Ctrl+[: the Previous card; an editor's own goes first.
  assert.deepEqual([{ ctrlKey: true, code: 'BracketLeft' }, { metaKey: true, code: 'BracketLeft' }, { metaKey: true, shiftKey: true, code: 'BracketLeft' }, { code: 'BracketLeft' }].map((e) => !!prevKey(e)), [true, true, false, false])
  assert.ok(/if \(prevKey\(e\)\) \{\s*if \(e\.defaultPrevented\) return/.test(readFileSync(new URL('../frontend/src/pages/portal/SidebarPortal.jsx', import.meta.url), 'utf8')))
  // ⌘I and ⌘J: a room each, by the key's place, before a service's own use of them (note's italic is a button).
  assert.deepEqual([{ metaKey: true, code: 'KeyI', key: 'ㅑ' }, { ctrlKey: true, code: 'KeyJ', key: 'j' }, { metaKey: true, shiftKey: true, code: 'KeyI' }, { code: 'KeyI', key: 'i' }].map(chatKey), ['i', 'j', '', ''])
  { const spi = readFileSync(new URL('../frontend/src/pages/portal/SidebarPortal.jsx', import.meta.url), 'utf8')
    const pci = readFileSync(new URL('../frontend/src/pages/portal/PortalChat.jsx', import.meta.url), 'utf8')
    assert.ok(/const talk = chatKey\(e\)\s*if \(talk\) \{\s*e\.preventDefault\(\)/.test(spi) && /'lilak:chat-key'/.test(spi) && /'lilak:chat-key'/.test(pci), 'the key is the chat\'s everywhere')
    // The + menu: a shot of the page behind (the chat hidden meanwhile, no System line), and the two latest captures.
    assert.ok(/onShoot=\{\(\) => takeShot\(true\)\}/.test(spi) && /if \(!quiet\) setShot/.test(spi), 'a shot for the chat leaves no notice')
    assert.ok(/const typing = [^\n]*!panel && \(picking \|\| cmdPicks/.test(pci) && /\{typing && !picking && cmdPicks\.length > 0 && \(/.test(pci), "a tile's panel over the /command list")
    assert.ok(/!hidingRef\.current && wrapRef\.current/.test(pci) && /!hidingRef\.current && document\.activeElement/.test(pci), 'not closed while hidden for a shot')
    assert.ok(/st === 405/.test(pci) && /pc_att_old_server/.test(pci), 'an older server is said so')
    assert.ok(/setHiding\(true\)/.test(pci) && /pc-hidden/.test(pci) && /slice\(0, 2\)/.test(pci) && /\/captures\/\$\{encodeURIComponent\(name\)\}\/attach/.test(pci), 'shot behind, two latest, attached') }
  assert.ok(/pc-hov/.test(pc) && !/className="pc-side"/.test(pc), 'reply / delete are tiles beside the box, not icons over it')
  assert.ok(/panel === 'lay'/.test(pc) && !/layOpen/.test(pc), 'settings open in the history\'s place')
  assert.ok(/URL\.createObjectURL\(f\)/.test(pc) && /revokeObjectURL\(a\.url\)/.test(pc) && /sendable\(atts\)/.test(pc), 'a picture to send previews from the file, its address never sent')
  assert.ok(!/style=\{placed\}/.test(pc) && /\.pc-at-lj \{ left: var\(--pc-left/.test(css), 'the chat stands against the sidebar')
  assert.ok(/-webkit-line-clamp: 4/.test(css) && /setWide\(m\.id\)/.test(pc) && /tile\('x', tr\('pc_more_close'\)/.test(pc) && !/panel === 'more'/.test(pc), 'past four lines: ⋯ opens it where it stands, × in the same place')
  assert.ok(/height: 'full', v: 3/.test(pc) && /!s\.v \? \{ height: 'full' \} : \{\}/.test(pc), 'the history runs to the screen edge by default, old saves moved once')
  const sp = readFileSync(new URL('../frontend/src/pages/portal/SidebarPortal.jsx', import.meta.url), 'utf8')
  const scss = readFileSync(new URL('../frontend/src/pages/portal/sidebar.css', import.meta.url), 'utf8')
  assert.ok(!/setFold\(false\)/.test(sp.slice(sp.indexOf('const openForCmd'), sp.indexOf('const enterCmd'))), 'going into command mode leaves the bar as it is')
  assert.ok(!/\.pl-root\.cmd \.pl-side[^{]*\{[^}]*box-shadow/.test(scss), 'no ring round the bar, only the card pointed at')
  assert.ok(/\.pc-size-s \{ --pc-box-h: 36px;/.test(css) && /\.pc-size-l \{ --pc-box-h: 56px;/.test(css), 'small and large change the boxes, not only the width')
  assert.ok(/onGo=\{chatGoTo\}/.test(sp) && /onClick=\{\(\) => chatGoTo\('capture'\)\}/.test(sp) && /setChatOpen\(false\)\n/.test(sp) && !/tone: 'wait' \}\)/.test(sp), 'chat /capture /live /prev /home and the capture button by the theme switch')
  assert.ok(/!p\.fill\.endsWith\(' '\)/.test(pc), 'Enter runs a command that takes nothing after it at once')
  assert.ok(!/pc-size-s \{ --pc-w/.test(css) && !/pc-size-l \{ --pc-w/.test(css), 'one width for every size')
  assert.ok(/\.pc-panel > \* \{ flex-shrink: 0; \}/.test(css), 'the / list scrolls to its end, cards not squeezed')
  assert.ok((sp.match(/captureShot\(/g) || []).length === 1 && /captureShot\(startCamera, forChat !== true\)\.then\(\(r\) => \{ shotDone\(r, forChat === true\)/.test(sp) && (sp.match(/(?<!function )takeShot\(\)|setTimeout\(takeShot, 300\)/g) || []).length === 3 && /if \(r\.ok\) \{ setFlash\(\(n\) => n \+ 1\); setTimeout\(\(\) => setFlash\(0\), 400\)/.test(sp), 'a capture blinks the screen once')
  // 2026-12-16: every way (button, ⌘S, s, /capture) leaves the same bubble up top, its tail at the bar.
  assert.ok(!/shotTop|\.pl-shot\.top/.test(sp + scss) && /const left = Math\.round\(mainRef/.test(sp) && /style=\{\{ left: shot\.left \}\}/.test(sp)
    && /\.pl-shot \{[^}]*top: 8px;[^}]*border-radius: 12px/.test(scss) && /\.pl-shot::before \{ left: -8px/.test(scss), 'one bubble up top, however it was taken')
  { const cs = readFileSync(new URL('../frontend/src/pages/portal/captureShot.js', import.meta.url), 'utf8')
    assert.ok(/return drawPage\(busy, note\)/.test(cs) && /await import\('modern-screenshot'\)/.test(cs) && /'pc-wrap', 'pc-dim', 'pl-shot', 'pl-flash'/.test(cs) && /fr\.contentDocument/.test(cs),
      'no screen sharing (http): the page draws itself, frames laid in, chat and notices left out') }
  { // 2026-12-14: Show in a group's panel on My sidebar wrote the shared default, so the card stayed hidden there.
    const rv = readFileSync(new URL('../frontend/src/pages/portal/RackView.jsx', import.meta.url), 'utf8')
    assert.ok(/own && onHideCard\s*\? projRow\(one, one \? one\.hidden : null, one \? \(h\) => hideCard\(one\.key, h\)/.test(rv)
      && /onHideCard=\{mineOn \? \(k, h\) => personal\.hideCard\(k, h\) : undefined\}/.test(sp), 'a group panel shows and hides on one\'s own sidebar there') }
  // 2026-12-15: a capture's notice: done goes after 1.5 s, a failure stays; both close on their ×.
  assert.ok(/shot\.tone !== 'ok' \|\| shot\.view \|\| shot\.hover\) return undefined.*\n\s*const t = setTimeout\(\(\) => setShot\(null\), 2000\)/.test(sp)
    && /onMouseEnter=\{\(\) => setShot\(\(v\) => v && \{ \.\.\.v, hover: true \}\)\}/.test(sp) && /onMouseLeave=\{\(\) => setShot\(\(v\) => v && \{ \.\.\.v, hover: false \}\)\}/.test(sp)
    && /className="pl-shot-x" onClick=\{\(\) => setShot\(null\)\}/.test(sp), 'capture notice: 2 s when done, held while pointed at, × to close')
  { // 2026-12-15: Screen captures opens folded and reads nothing until opened; twenty a page, paged from its bar.
    const cp = readFileSync(new URL('../frontend/src/pages/portal/Captures.jsx', import.meta.url), 'utf8')
    assert.ok(/const SHOW = 20\n/.test(cp) && /useEffect\(\(\) => \{ if \(open\) load\(\) \}, \[open\]\)/.test(cp)
      && /function CaptureViewer[\s\S]*?launcher\.get\('\/services\/note\/projects'\)/.test(cp) && /useState\(\(\) => !!pendingOpen\)/.test(cp) && /open=\{open\} onFold=/.test(cp)
      && /\.slice\(pg \* SHOW, pg \* SHOW \+ SHOW\)/.test(cp), 'captures: folded, lazy, twenty a page') }
  // 2026-12-15: the capture notice's View shows the shot large (the inbox's own large view) and holds the 1.5 s close.
  assert.ok(/shot\.tone !== 'ok' \|\| shot\.view \|\| shot\.hover\) return undefined/.test(sp) && /\{shot\?\.view && <ShotView name=\{shot\.name\} onClose=\{\(\) => setShot\(null\)\} \/>\}/.test(sp)
    && /export function ShotView[\s\S]*<CaptureViewer /.test(readFileSync(new URL('../frontend/src/pages/portal/Captures.jsx', import.meta.url), 'utf8')), 'capture notice: View')
  console.log('chat boxes ok')
}

// Every sidebar card is one line tall (2026-12-13): Previous / Two back say where they go on the name's line, not under it.
{
  const css = readFileSync(new URL('../frontend/src/pages/portal/sidebar.css', import.meta.url), 'utf8')
  const sub = css.match(/\.pl-sub \{[^}]*\}/g) || []
  assert.ok(sub.length && sub.every((r) => !/display:\s*block/.test(r)), 'the Previous card keeps its sub on one line')
  console.log('card heights ok')
}
// 2026-12-23: the bar's mark is the open service's icon, else the lilak.
{ const { markIcon } = await import('../frontend/src/pages/portal/groupcards.js')
  const note = { name: 'note', icon: 'notebook' }
  assert.equal(markIcon('service', note), 'notebook')
  assert.equal(markIcon('service', { name: 'x' }, (n, i) => i || `for-${n}`), 'for-x')
  for (const v of ['empty', 'settings', 'live', 'manage']) assert.equal(markIcon(v, note), 'lilak')
  assert.equal(markIcon('service', null), 'lilak')
  console.log('bar mark ok') }
// 2026-12-16: the page's own drawing leaves frames out; each frame is drawn once, by the loop.
{ const cs = (await import('node:fs')).readFileSync(new URL('../frontend/src/pages/portal/captureShot.js', import.meta.url), 'utf8')
  assert.ok(/const keepTop = \(n\) => n\.tagName !== 'IFRAME' && keep\(n\)/.test(cs) && /domToCanvas\(document\.body, \{ width: w, height: h, scale, filter: keepTop \}\)/.test(cs), 'frames drawn once') }
console.log('capture frames once ok')
// 2026-12-24: a service with no project had no row in Home's list at all (webpages on atomx).
{ const { emptyOnHome } = await import('../frontend/src/pages/portal/groupcards.js')
  const c = { name: 'webpages', multi_project: true }
  assert.equal(emptyOnHome(c, [], true), true)
  for (const [x, list, mgr] of [[c, [], false], [c, undefined, true], [c, null, true], [c, [{ name: 'a' }], true],
    [{ ...c, project_card: 'a' }, [], true], [{ name: 'mail', multi_project: false }, [], true]]) assert.equal(emptyOnHome(x, list, mgr), false)
  console.log('empty service on Home ok') }
// 2026-12-24: the bar's icons stand still as it folds and opens — a folded card keeps its border and its row the
// same height, and the compact bar's tile the same left margin. (Measured on screen; here the rules that broke it.)
{ const css = (await import('node:fs')).readFileSync(new URL('../frontend/src/pages/portal/sidebar.css', import.meta.url), 'utf8')
  assert.doesNotMatch(css, /\.pl-root\.mini \.pl-card \{[^}]*border(-width)?: ?0/, 'a folded card keeps its border')
  assert.match(css, /\.pl-root\.mini \.pl-row \{[^}]*width: 41px;[^}]*padding: 7px 6px;/, 'the folded row fits inside it')
  assert.match(css, /compact"\] \.pl-root \.pl-side \.pl-row \{ padding-left: 10px; \}/, 'compact, open')
  assert.match(css, /compact"\] \.pl-root\.mini \.pl-row \{ padding: 5px 6px 5px 10px; \}/, 'compact, folded')
  console.log('bar icons stand still ok') }
// 2026-12-24: a hidden group's cards hide with it, they do not fall into No group; one also in a shown group stays.
{ const { hiddenWithGroup } = await import('../frontend/src/pages/portal/groupcards.js')
  assert.deepEqual([...hiddenWithGroup([{ members: ['minicom'] }, { hidden: true, members: ['hv', 'minicom'] }, { loose: true, hidden: true }])], ['hv'])
  assert.equal(hiddenWithGroup(null).size, 0)
  console.log('hidden group cards ok') }
// 2026-12-24: a split service opened as the whole service is the service, not its first card (its project list showed that
// one project alone); and what came of a create or a drop is said where it was made.
{ const { cardAt } = await import('../frontend/src/pages/portal/groupcards.js')
  const pages = ['a', 'b'].map((p) => ({ name: 'webpages', project_card: p, multi_project: true, label: p, service_label: 'webpages' }))
  assert.deepEqual([cardAt(pages, { svc: 'webpages', proj: '' })].map((c) => [c.project_card, c.label]), [['', 'webpages']])
  const src = (f) => readFileSync(new URL(`../frontend/src/pages/portal/${f}.jsx`, import.meta.url), 'utf8')
  assert.match(src('SidebarPortal'), /setSel\(\{ svc: c\.project_card \? c\.name : cardKey\(c\), proj: '', whole: true \}\)/)
  assert.match(src('ServiceProjects'), /pl-made \$\{made\.state\}/)
  console.log('whole service, result of a drop ok') }

// 2026-12-26: the service pages seen last stay alive: going back finds the same frame, only those that asked are kept,
// the longest unseen goes first, and an address is never there twice.
import { accountOf, frameFor, framesSeen, FRAMES_ALIVE } from '../frontend/src/pages/portal/groupcards.js'
{
  const at = (x) => `/pp/${x}/p/`, keep = Object.fromEntries('abcdefg'.split('').map((x) => [at(x), true]))
  let seen = []
  for (const x of ['a', 'scope', 'b', 'a']) seen = framesSeen(seen, at(x), keep)
  assert.deepEqual(seen, [at('a'), at('b')])
  for (const x of 'cdefg') seen = framesSeen(seen, at(x), keep)
  assert.deepEqual(seen, ['g', 'f', 'e', 'd', 'c'].map(at))
  assert.equal(seen.length, FRAMES_ALIVE)
  const rec = `${at('a')}#open=r1`
  assert.equal(frameFor(at('a'), [rec]), rec)                       // opened on a record, come back to: the same page
  assert.equal(frameFor(rec, [at('a')]), rec)                       // a record asked for: a page of its own
  assert.equal(frameFor(at('b'), [rec]), at('b'))
  assert.deepEqual(framesSeen([at('a'), at('b')], rec, keep), [rec, at('b')])
  assert.equal(frameFor(null, [rec]), null)
  const tok = (c) => `h.${Buffer.from(JSON.stringify(c)).toString('base64url')}.s`
  assert.equal(accountOf(tok({ sub: '3', name: '한글 ÿ?>' })), '3')
  assert.notEqual(accountOf(tok({ sub: '3', iat: 1 })), accountOf(tok({ sub: '4', iat: 1 })))
  assert.equal(accountOf(tok({ sub: '3', iat: 1 })), accountOf(tok({ sub: '3', iat: 2 })))        // a renewed token
  assert.equal(accountOf(null), '')
}
console.log('kept frames ok')

// folding a bar: the frame in sight is laid out once each way, those out of sight not at all
import { frozenSizes, heldWidth } from '../frontend/src/pages/portal/groupcards.js'
{
  const run = (from, to) => { let h = null; return [...new Set([0.1, 0.5, 0.9].map(() => (h = heldWidth(h, from, to, true))))] }
  assert.deepEqual(run(800, 950), [950])                     // folding: the wider one at once, cut by the panel
  assert.deepEqual(run(950, 800), [950])                     // opening: as it was until the end
  assert.equal(heldWidth(950, 950, 800, false), null)        // at rest it follows the panel
  const a = { width: 800, height: 600 }, b = { width: 950, height: 600 }
  let z = frozenSizes({}, ['x', 'y'], 'x', a)
  assert.deepEqual(z, { y: a })
  z = frozenSizes(z, ['x', 'y'], 'x', b)
  assert.deepEqual(z, { y: a })                              // the panel changed; the hidden one did not
  assert.deepEqual(frozenSizes(z, ['x', 'y'], 'y', b), { x: b })
}
console.log('folding ok')

// Service mode: one band a service, in the order of its first card, whatever group each project is in.
{ const { serviceBands, projectCards, groupNames } = await import('../frontend/src/pages/portal/groupcards.js')
  const note = (p) => ({ name: 'note', multi_project: true, project_card: p, entry_project: p, label: p, service_label: 'notes' })
  const elog = { name: 'elog', label: 'elog', multi_project: true, projects_count: 3, entry_project: 'a' }
  const cs = [note('jungwoo'), { builtin: 'prev' }, elog, { name: 'hv', label: 'hv' }, note('spirit'), { name: 'new', multi_project: true, projects_count: 0 }]
  const bs = serviceBands(cs, () => 'plain')
  assert.deepEqual(bs.map((b) => b.g?.svc || cardKey(b.items[0])), ['note', '@prev', 'elog', 'hv', 'new'])
  const looks = { note: 'dock', elog: 'neon', hv: 'rack', new: 'neon' }
  assert.deepEqual(serviceBands(cs, (c) => looks[c.name] || 'plain').map((b) => b.g?.svc || cardKey(b.items[0])), ['hv', 'elog', 'new', 'note', '@prev'])
  assert.deepEqual([bs[0].g.name, bs[0].items.map((c) => c.label)], ['notes', ['jungwoo', 'spirit']])
  const ps = projectCards(elog, [{ name: 'a', can_enter: true }, { name: 'b', label: 'B', can_enter: true }, { name: 'shut', can_enter: false }])
  assert.deepEqual(ps.map((p) => [cardKey(p), p.label, p.entry_project]), [['elog/a', 'a', 'a'], ['elog/b', 'B', 'b']])      // only what may be entered
  assert.equal(projectCards(elog, undefined), undefined)
  const gs = [{ name: 'one', members: ['note/spirit', 'elog'] }, { name: 'two', members: ['note/spirit'] }, { name: 'No group', loose: true, members: ['note/jungwoo'] }]
  assert.deepEqual([note('spirit'), note('jungwoo'), ...ps].map((c) => groupNames(gs, c).join()), ['one,two', '', 'one', ''])      // the one card of a service is its main project
}

// Shortcuts (2027-01-02): a set's group shows a card of another group too (`links`), which stays the other's.
{
  const { homeGroup, ownMembers, hiddenWithGroup, groupNames, serviceBands, cardKey: key } = await import('../frontend/src/pages/portal/groupcards.js')
  const dev = { id: 'd', name: 'dev', members: ['jobboard/atomx', 'runboard/atomx'] }
  const ax = { id: 'a', name: 'atomx', members: ['runboard/atomx', 'lilak_flow/flows'], links: ['runboard/atomx'] }
  const rb = { name: 'runboard', multi_project: true, project_card: 'atomx' }
  assert.deepEqual(ownMembers(ax), ['lilak_flow/flows'])
  assert.equal(homeGroup([ax, dev], 'runboard/atomx').id, 'd')                    // whichever group comes first
  assert.equal(homeGroup([ax], 'runboard/atomx'), undefined)
  assert.deepEqual(groupNames([ax, dev], rb), ['dev'])
  assert.equal(serviceBands([rb], () => 'rack')[0].items.length, 1)               // service mode goes by cards: once
  assert.deepEqual([...hiddenWithGroup([{ ...dev, hidden: true }, ax])], ['jobboard/atomx'])   // its own group hidden: the shortcut shows it
  assert.deepEqual([...hiddenWithGroup([dev, { ...ax, hidden: true }])], ['lilak_flow/flows'])
  assert.deepEqual([...hiddenWithGroup([{ ...ax, hidden: true }])], ['lilak_flow/flows'])      // filed nowhere, a hidden shortcut: No group has it
  assert.equal(key(rb), 'runboard/atomx')
  console.log('shortcuts ok')
}

// A text's name stands once in each language file: a second one silently renames another screen (2027-01-02: p_shortcuts).
for (const l of ['ko', 'en']) {
  const names = [...readFileSync(new URL(`../frontend/src/i18n/${l}.js`, import.meta.url), 'utf8').matchAll(/(?:^ {2}|, )(pc?_\w+):/gm)].map((m) => m[1])
  assert.deepEqual(names.filter((n, i) => names.indexOf(n) !== i && n !== 'p_autostart'), [], `${l}.js: twice`)   // p_autostart: old, left as it is
}
console.log('text names ok')
