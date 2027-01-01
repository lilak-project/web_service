// The chat's commands (frontend/src/pages/portal/chatcmd.js), without a browser.
//   node service_manager/tests/test_chat_commands.mjs
import assert from 'node:assert/strict'
import { CMDS, REF_RE, cmdOf, dragTo, dueMark, keyRoom, onScreen, parseReport, roomsFor, todoOf, vimMessage } from '../frontend/src/pages/portal/chatcmd.js'

// Korean names and initial consonants call the same command (issue #10).
for (const [w, c] of [['issue', 'issue'], ['ISSUE', 'issue'], ['report', 'issue'], ['이슈', 'issue'], ['ㅇㅅ', 'issue'],
  ['할일', 'todo'], ['ㅎㅇ', 'todo'], ['이동', 'move'], ['크기', 'size'], ['높이', 'height'], ['지우기', 'clear'],
  ['방', 'room'], ['열기', 'open'], ['ㄷㅇ', 'help'], ['nope', ''], ['', '']]) assert.equal(cmdOf(w), c, w)
// No alias stands for two commands.
const all = CMDS.flatMap((c) => [c.name, ...(c.alias || [])])
assert.equal(new Set(all).size, all.length)

// /issue under any of its names.
assert.deepEqual(parseReport('/ㅇㅅ 버그 저장이 안 됨\n자세히'), { kind: 'bug', body: '저장이 안 됨\n자세히', subject: '저장이 안 됨' })
assert.equal(parseReport('/이슈 그냥 문의').kind, 'inquiry')

// #12 is an issue link; &#12; and a#12 are not (issue #22).
const refs = (t) => t.split(REF_RE).filter((_, i) => i % 2)
assert.deepEqual(refs('see #12 and #3, not a#4 or &#5;'), ['12', '3'])
assert.deepEqual(refs('#daily #7'), ['7'])

// Due days.
const D = '2026-11-20'
assert.equal(dueMark('a >> 2026-12-3', D), 'a » 2026-12-03')
assert.equal(dueMark('a >> .', D), 'a » 2026-11-20')
assert.equal(dueMark('a >> +11', D), 'a » 2026-12-01')
assert.equal(dueMark('a >> -1', D), 'a » 2026-11-19')
assert.equal(dueMark('a >> tomorrow', D), 'a >> tomorrow')
// /vim: toggle with no word, on/off as said, anything else refused (note vim, issue #9).
assert.equal(cmdOf('빔'), 'vim')
for (const [w, c] of [['캡쳐', 'capture'], ['ㅋㅊ', 'capture'], ['라이브', 'live'], ['ㄹㅇㅂ', 'live'], ['직전', 'prev'], ['ㅈㅈ', 'prev'], ['-1', 'prev'], ['홈', 'home'], ['ㅎ', 'home'], ['ㅎㅇ', 'todo']]) assert.equal(cmdOf(w), c, w)   // the portal's own moves
assert.deepEqual(['', 'on', 'off', 'maybe'].map(vimMessage), ['toggle', true, false, null])
// Dragged by its grip (atomx issue #5): follows the pointer, stays on screen, measured from its corner's side.
const box = { left: 100, top: 500, height: 200 }
assert.deepEqual(dragTo(box, 50, -100, true, 1200, 800), { x: 150, y: 200 })     // bottom corner: 800 - (400 + 200)
assert.deepEqual(dragTo(box, 50, -100, false, 1200, 800), { x: 150, y: 400 })    // top corner: from the top
// dragged far right, then the window shrank: drawn at the new edge, the saved place unchanged
assert.deepEqual(onScreen({ x: 1000, y: 700 }, 300, 200, 900, 600), { x: 600, y: 400 })
assert.deepEqual(onScreen({ x: 100, y: 50 }, 300, 200, 900, 600), { x: 100, y: 50 })
assert.deepEqual(dragTo(box, -500, 900, true, 1200, 800), { x: 0, y: 0 })         // off the left and bottom: held on screen
assert.deepEqual(dragTo(box, 5000, -900, false, 1200, 800), { x: 1080, y: 0 })   // a strip of it stays reachable
// The list of rooms, narrowed by what is typed; the rooms ⌘I and ⌘J open.
const names = { portal: '전체', 'chat/room1': '대화방 · 계획', 'note/spirit': '노트 · spirit' }
const found = (q) => roomsFor(Object.keys(names).map((key) => ({ key })), q, (k) => names[k]).map((r) => r.key)
assert.deepEqual([found(''), found('계획 대화'), found('SPIRIT'), found('없음')], [Object.keys(names), ['chat/room1'], ['note/spirit'], []])
assert.deepEqual([keyRoom({}, 'i'), keyRoom(null, 'j'), keyRoom({ j: 'chat/room1' }, 'j')], ['portal', 'system', 'chat/room1'])
// ⌘J on a service: a room of its group first, one with an agent before one without; ⌘I and a service in no group as before.
const near = [{ key: 'chat/a', groups: [{ name: 'spirit', reach: ['note/spirit', 'hv'] }] }, { key: 'chat/b', agent: 'claude', groups: [{ name: 'spirit', reach: ['note/spirit'] }] }, { key: 'portal' }]
assert.deepEqual([['j', 'note/spirit'], ['j', 'hv'], ['j', 'elog'], ['j', ''], ['i', 'note/spirit']].map(([k, here]) => keyRoom({ j: 'chat/z' }, k, near, here)),
  ['chat/b', 'chat/a', 'chat/z', 'chat/z', 'portal'])
assert.deepEqual(roomsFor(near, 'spirit', (k) => k).map((r) => r.key), ['chat/a', 'chat/b'])   // by its group's name
// A to-do is drawn as its box and its due day.
assert.deepEqual(todoOf('- [ ] 원고 » 2027-01-03'), { done: false, text: '원고', due: '2027-01-03' })
assert.deepEqual(todoOf('- [x] done'), { done: true, text: 'done', due: '' })
assert.equal(todoOf('- not one'), null)
assert.deepEqual(['daily', '데일리', 'ㄷㅇㄹ', 'ㄷㅇ'].map(cmdOf), ['daily', 'daily', 'daily', 'help'])
console.log('chat commands ok')
