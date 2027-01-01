/** The chat's commands, as plain functions (no React): what PortalChat.jsx runs and
 *  tests/test_chat_commands.mjs checks. */
export const OPTS = { pos: ['hj', 'lj', 'hk', 'lk'], size: ['s', 'm', 'l'], height: ['short', 'normal', 'full'] }

// The chat's /commands: listed while `/` is typed, completed with Tab or Enter.
// `alias`: the same command in Korean, as a word and as its initial consonants (/이슈, /ㅇㅅ).
export const CMDS = [
  { name: 'issue', opts: ['bug', 'idea', 'ask', 'local'], more: true, alias: ['report', '이슈', 'ㅇㅅ'] },
  { name: 'todo', more: true, alias: ['할일', 'ㅎㅇ'] },
  { name: 'daily', more: true, alias: ['데일리', 'ㄷㅇㄹ'] },
  { name: 'move', opts: OPTS.pos, alias: ['이동', 'ㅇㄷ'] },
  { name: 'size', opts: OPTS.size, alias: ['크기', 'ㅋㄱ'] },
  { name: 'height', opts: OPTS.height, alias: ['높이', 'ㄴㅇ'] },
  { name: 'clear', alias: ['지우기', 'ㅈㅇㄱ'] },
  { name: 'room', more: true, alias: ['방', 'ㅂ'] },
  { name: 'open', more: true, alias: ['열기', 'ㅇㄱ'] },
  { name: 'vim', opts: ['on', 'off'], alias: ['빔', 'ㅂㅇ'] },
  // Moves of the portal itself (2026-12-14): a picture of the page, the live wall, the service before, Home.
  { name: 'capture', alias: ['캡쳐', '캡처', 'ㅋㅊ'] },
  { name: 'live', alias: ['라이브', 'ㄹㅇㅂ'] },
  { name: 'prev', alias: ['직전', 'ㅈㅈ', '-1'] },
  { name: 'home', alias: ['홈', 'ㅎ'] },
  { name: 'help', alias: ['도움', 'ㄷㅇ'] },
]
/** What `/vim [on|off]` sends the service in view (`{ lilakVim }`): true, false, or 'toggle'; null for a bad word. */
export const vimMessage = (arg) => (!arg ? 'toggle' : arg === 'on' ? true : arg === 'off' ? false : null)
/** The command a typed word names (its name or an alias), or ''. */
export const cmdOf = (w) => {
  const x = String(w || '').toLowerCase()
  return (CMDS.find((c) => c.name === x || (c.alias || []).includes(x)) || {}).name || ''
}
/** The rooms a typed word fits, in the order given: every word of `q` is in the room's name or its key. */
export const roomsFor = (rooms, q, label) => {
  const words = String(q || '').normalize().toLowerCase().split(/\s+/).filter(Boolean)
  return rooms.filter((r) => { const name = `${label(r.key)} ${r.key} ${(r.groups || []).map((g) => g.name).join(' ')}`.normalize().toLowerCase(); return words.every((w) => name.includes(w)) })
}
/** Which room ⌘I / ⌘J opens (`keys`: the account's own choice, { i, j }): the people's one, the agent's one.
 *  ⌘J first looks for a room in the group of the service on screen (`here`: its card key), one with an agent before one without. */
export const keyRoom = (keys, k, rooms = [], here = '') => {
  const near = k === 'j' && here ? rooms.filter((r) => (r.groups || []).some((g) => g.reach.includes(here))) : []
  return (near.find((r) => r.agent) || near[0])?.key || keys?.[k] || (k === 'i' ? 'portal' : 'system')
}
/** `- [ ] text » 2027-01-03` → { done, text, due }; null for any other line. */
export const todoOf = (line) => {
  const m = /^\s*[-*] \[([ xX])\]\s+(.*)$/.exec(line)
  if (!m) return null
  const due = /(?:^|\s)(?:»|>>|📅)\s*(\d{4}-\d{2}-\d{2})(?=\s|$)/.exec(m[2])
  return { done: m[1] !== ' ', text: (due ? m[2].replace(due[0], '') : m[2]).trim(), due: due?.[1] || '' }
}
/** `#12` in a line: a link to that issue (not `&#12;`, not `a#12`). */
export const REF_RE = /(?<![\w&#])#(\d{1,5})\b/
export const KIND = { bug: 'bug', idea: 'recommendation', recommendation: 'recommendation', ask: 'inquiry', inquiry: 'inquiry',
  '버그': 'bug', '제안': 'recommendation', '문의': 'inquiry', local: 'local' }
/** `/issue [kind] text` (also `/report`, `/이슈`, `/ㅇㅅ`) → { kind, body, subject } (subject: the first line, cut at 60). */
export function parseReport(line) {
  const raw = line.trim().replace(/^\/\S+/, '').trim()
  const first = raw.split(/\s+/)[0] || ''
  const kind = KIND[first.toLowerCase()] || 'inquiry'
  const body = KIND[first.toLowerCase()] ? raw.slice(first.length).trim() : raw
  const line1 = body.split('\n')[0].trim()
  return { kind, body, subject: line1.length > 60 ? line1.slice(0, 59) + '…' : line1 }
}

/** `>> 2026-11-5`, `>>today`, `>> .`, `>> 오늘`, `>> 0`, `>> +3`, `>> -1` → `» 2026-11-05`:
 *  the form the note page draws as a due chip (its editor makes the same change as you type).
 *  A number is days from today. */
export const dueMark = (text, day) => text.replace(/(^|\s)(?:>>|»|📅)\s*(today|\.|오늘|\d{4}-\d{1,2}-\d{1,2}|[+-]?\d{1,3})(?=\s|$)/i,
  (_, sp, d) => {
    if (/^(today|\.|오늘)$/i.test(d)) d = '0'
    if (/^[+-]?\d{1,3}$/.test(d)) {
      const [y, m, dd] = day.split('-').map(Number)
      const t = new Date(y, m - 1, dd + Number(d))
      return `${sp}» ${t.getFullYear()}-${String(t.getMonth() + 1).padStart(2, '0')}-${String(t.getDate()).padStart(2, '0')}`
    }
    const [y, m, dd] = d.split('-')
    return `${sp}» ${y}-${m.padStart(2, '0')}-${dd.padStart(2, '0')}`
  })

/** Where the chat lands when dragged by its grip: its box `r0` (left, top, height) moved by
 *  (dx, dy), kept on a `vw`×`vh` screen. `x` from the left; `y` from the bottom for a j corner
 *  (`low`) or from the top for a k one, so it keeps growing the way its corner does. */
export const dragTo = (r0, dx, dy, low, vw, vh) => {
  const x = Math.max(0, Math.min(vw - 120, r0.left + dx))
  const top = Math.max(0, Math.min(vh - 60, r0.top + dy))
  return { x: Math.round(x), y: Math.round(low ? Math.max(0, vh - (top + r0.height)) : top) }
}

/** A saved place ({x, y}, as dragTo gives it) kept on a screen of vw × vh for a w × h chat:
 *  the window may have shrunk since it was dragged there. */
export const onScreen = (at, w, h, vw, vh) =>
  ({ x: Math.max(0, Math.min(at.x, vw - w)), y: Math.max(0, Math.min(at.y, vh - h)) })
