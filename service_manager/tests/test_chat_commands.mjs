// The chat's commands (frontend/src/pages/portal/chatcmd.js), without a browser.
//   node service_manager/tests/test_chat_commands.mjs
import assert from 'node:assert/strict'
import { CMDS, REF_RE, cmdOf, dueMark, parseReport, vimMessage } from '../frontend/src/pages/portal/chatcmd.js'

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
assert.deepEqual(['', 'on', 'off', 'maybe'].map(vimMessage), ['toggle', true, false, null])
console.log('chat commands ok')
