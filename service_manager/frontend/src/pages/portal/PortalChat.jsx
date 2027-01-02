import { copyText } from './copyText'
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { Avatar, Icon, MANAGER_COLOR, avatarFor, currentLang, tr } from 'lilak-ui'
import { launcher, errText } from '../../api'
import { KIND as ISSUE, openIssue } from './FeedbackView'
import { CMDS, OPTS, REF_RE, cmdOf, dueMark, keyRoom, parseReport, roomsFor, todoOf, vimMessage } from './chatcmd'
import { useBlobs, CAPTURES_CHANGED } from './Captures'
import ToolButton from './ToolButton'
import CloseX from './CloseX'
import { chatTimestamp, isNetworkError, oldNotice, pendingSince } from './codexWait'
import ChatTable from './ChatTable'
import { quickReplies } from './quickReplies'
import { csvRows, tableBlocks } from './chatTables'
import './chat.css'

// The newest to come in; not always the last one shown (room_sync.py).
const topId = (ms) => ms.reduce((n, m) => Math.max(n, m.id), 0)

// An author's colour: their account icon's (a manager's is black).
const colourOf = (m) => (m.author_admin ? MANAGER_COLOR : (m.author_color || avatarFor(m.author_username || m.author_name).profile_color))

/**
 * PortalChat — the chat as thin strips over whatever the cover is showing
 * (design C4: one line per message, the author's icon and colour at its left
 * edge, the time at the right, an agent's answer as a tinted line under it).
 * No page of its own: the input is a bubble coming out of the account icon at
 * the foot of the (folded) bar, and the conversation stacks above it. Outside
 * the bubbles every click goes through to the page underneath.
 *
 * Rooms: "portal" (everyone) or "svc/proj" (who may enter it), picked from the
 * chip on the input; the last one is the account's (prefs.chatRoom).
 * `@agent <task>` in a project room asks that project's platform agent; its
 * answer appears under the message when the worker has one.
 *
 * A chat room's own page (lilak_rack/chat) is this same chat, drawn inside the page (`page`: { room, el, view, talk };
 * view 'files' is its pictures and files alone, talk() goes back to the conversation).
 * `open` is the window over everything; it wins over the page while it is up.
 *
 * Open: ⌘I / ⌘J (a room each; again: the list of rooms), or Space in command mode (the portal's foldKey). Close: Esc.
 */
// Where the chat sits and how big it is: the viewer's own, kept in this browser.
// Corners are named the vi way: h left, l right, k up, j down (hj = bottom left).
const LAY_KEY = 'lilak-chat-layout'
// The history runs to the screen's edge by default (2026-12-14). A layout saved before that (no `v`)
// always carried height 'normal' whether chosen or not, so it moves to 'full' once; a choice made
// after (v: 2) stays.
const LAY0 = { pos: 'hj', size: 'm', width: 'auto', height: 'full', v: 3 }
const readLay = () => {
  try {
    const s = JSON.parse(localStorage.getItem(LAY_KEY) || '{}')
    return { ...LAY0, ...s, ...(!s.v ? { height: 'full' } : {}),
      ...(s.v === 3 || s.width === 'normal' ? {} : { width: 'auto' }), v: 3 }
  } catch { return LAY0 }
}
const store = {
  get: (k, d) => { try { return JSON.parse(localStorage.getItem(k)) ?? d } catch { return d } },
  set: (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)) } catch { /* private window */ } },
}
/** `/todo` and `/daily`: text at the end of today's Daily note in the note service, made the way
 *  the note page's `daily` button makes it when there is none yet. A to-do is a line of its own, and
 *  a `>> day` in it becomes its due day (see dueMark). → { title, line }: the note, and what went in. */
const WDAY = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']
async function addDaily(proj, text, todo) {
  const api = async (path, opt = {}) => {
    const r = await fetch(`/pp/note/${encodeURIComponent(proj)}/api${path}`,
      { credentials: 'same-origin', ...opt, headers: { 'Content-Type': 'application/json', ...(opt.headers || {}) } })
    const d = await r.json().catch(() => ({}))
    if (!r.ok) throw Object.assign(new Error(d.detail || `note ${r.status}`), { status: r.status })
    return d
  }
  const now = new Date()
  const day = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`
  const line = todo ? `- [ ] ${dueMark(text.replace(/\s*\n\s*/g, ' '), day)}` : text
  const list = await api('/notes')
  let note = (list.notes || []).find((n) => (n.title || '').startsWith(`Daily ${day}`))
  if (!note) {
    const title = `Daily ${day} (${WDAY[now.getDay()]})`
    note = await api('/notes', { method: 'POST', body: JSON.stringify({ title, template: (list.templates || []).includes('daily') ? 'daily' : null }) })
    if (!/(^|\s)#daily\b/.test(note.body || '')) {
      note = await api(`/notes/${note.id}`, { method: 'PUT', body: JSON.stringify({ baseVersion: note.version,
        body: note.body ? `${note.body.replace(/\n+$/, '')}\n\n#daily` : '#daily' }) })
    }
  }
  // Read, add to the end, write on that version; a note changed in between is read again.
  for (let i = 0; i < 3; i++) {
    const n = await api(`/notes/${note.id}`)
    try {
      await api(`/notes/${note.id}`, { method: 'PUT', body: JSON.stringify({ baseVersion: n.version, body: `${(n.body || '').replace(/\s+$/, '')}${todo ? '\n' : '\n\n'}${line}\n` }) })
      return { title: n.title, line }
    } catch (e) { if (e.status !== 409) throw e }
  }
  throw new Error('note busy')
}

const POLL_OPEN = 3000
const POLL_SHUT = 20000
const timeOf = (iso) => {
  const timestamp = chatTimestamp(iso)
  return Number.isFinite(timestamp)
    ? new Date(timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', timeZoneName: 'short' })
    : ''
}
const whenOf = (iso) => {
  const timestamp = chatTimestamp(iso)
  return Number.isFinite(timestamp) ? new Date(timestamp).toLocaleString(currentLang(), { dateStyle: 'medium', timeStyle: 'short' }) : ''
}
const sizeOf = (n) => (n == null ? '' : n < 1024 ? `${n} B` : n < 1048576 ? `${Math.round(n / 1024)} KB` : `${(n / 1048576).toFixed(1)} MB`)
const isImg = (a) => /^image\//.test(a.type || '') || /\.(png|jpe?g|gif|webp|svg)$/i.test(a.name || '')

// Keep the avatar column inside the scrolling list and put the handle in its gutter.
function HistoryScroll({ list }) {
  const bar = useRef(null)
  const fade = useRef(null)
  useEffect(() => () => clearTimeout(fade.current), [])
  useLayoutEffect(() => {
    const el = list.current, input = bar.current
    if (!el || !el.closest('.pc-dock')) return
    const reverse = getComputedStyle(el).flexDirection === 'column-reverse'
    const sync = () => {
      const h = el.clientHeight, max = el.scrollHeight - h
      input.hidden = max <= 0
      input.style.top = el.offsetTop + 'px'
      input.style.height = h + 'px'
      input.style.setProperty('--thumb', Math.max(24, h * h / el.scrollHeight) + 'px')
      input.max = max
      input.value = reverse ? max + el.scrollTop : el.scrollTop
    }
    const move = () => { el.scrollTop = Number(input.value) - (reverse ? Number(input.max) : 0) }
    const wheel = e => {
      if (e.ctrlKey) return
      e.preventDefault()
      el.scrollTop += e.deltaY * (e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? el.clientHeight : 1)
    }
    const observer = new ResizeObserver(sync)
    observer.observe(el)
    for (const child of el.children) observer.observe(child)
    const onScroll = () => {
      sync()
      input.classList.add('scrolling')
      clearTimeout(fade.current)
      fade.current = setTimeout(() => input.classList.remove('scrolling'), 650)
    }
    el.addEventListener('scroll', onScroll)
    input.addEventListener('input', move)
    input.addEventListener('wheel', wheel, { passive: false })
    sync()
    return () => {
      observer.disconnect()
      el.removeEventListener('scroll', onScroll)
      input.removeEventListener('input', move)
      input.removeEventListener('wheel', wheel)
    }
  })
  return <input hidden ref={bar} type="range" className="pc-history-scroll" aria-label={tr('pc_scroll')} />
}

const svcLabel = (r) => r.service_labels?.[currentLang()] || r.service_label
const prefsOf = (user) => { try { return JSON.parse(user?.preferences_json || '{}') || {} } catch { return {} } }

/** Body text with @mentions marked — the names of the room's members (`re`), as the
 *  server resolves them. Plain text otherwise: no markup is trusted. */
function Body({ text, re, highlight = value => value, quoted = false }) {
  if (!quoted && /^\s*[-*] \[[ xX]\] /m.test(text || '')) {
    return String(text).split('\n').map((l, i) => {
      const t = todoOf(l)
      return t ? <Todo key={i} t={t}><Body text={t.text} re={re} highlight={highlight} /></Todo>
        : <Body key={i} text={l + '\n'} re={re} highlight={highlight} />
    })
  }
  const parts = String(text || '').split(re)
  return <>{parts.map((p, i) => (i % 2 ? <b key={i} className={p.toLowerCase() === '@codex' ? 'pc-at pc-codex-chip' : 'pc-at'}>{highlight(p)}</b> : quoted ? highlight(p) : <Refs key={i} text={p} highlight={highlight} />))}</>
}
/** A to-do as a box and its due day. It shows what was written; ticking it is the note's. */
function Todo({ t, children }) {
  return (
    <span className={`pc-todo${t.done ? ' done' : ''}`}>
      <input type="checkbox" checked={t.done} disabled readOnly /><span>{children}</span>
      {t.due && <time dateTime={t.due}><Icon name="calendar" size={14} /> {t.due}</time>}
    </span>
  )
}
/** `#12` as a link to issue #12 on the Issues page. */
function Refs({ text, highlight = value => value }) {
  return String(text || '').split(REF_RE).map((p, i) => (i % 2
    ? <a key={i} href={`#issue-${p}`} className="pc-ref" onClick={(e) => { e.preventDefault(); openIssue({ number: p }) }}>{highlight('#' + p)}</a>
    : highlight(p)))
}
const escRe = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')

/** A picture large over the page: Esc or a press anywhere closes it; `onSave` adds the save button. */
export function Lightbox({ src, name, onClose, onSave }) {
  return (
    <div className="pc-lightbox" role="dialog" aria-label={name} tabIndex={-1} ref={(el) => el?.focus()}
      onClick={onClose}
      onKeyDown={(e) => { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); onClose() } }}>
      <img src={src} alt={name} />
      {onSave && <ToolButton label={tr('pc_img_save')} done="p_tool_saved" act={onSave} />}
    </div>
  )
}

export function Att({ a, room }) {
  const [url, setUrl] = useState(null)
  const [rows, setRows] = useState([])
  useEffect(() => {
    let u = null, alive = true
    if (/\.(csv|tsv)$/i.test(a.name) && a.size <= 1048576) {
      launcher.get(`/chat/files/${a.id}`, { params: { room }, responseType: 'blob' })
        .then(({ data }) => data.size <= 1048576 ? data.text() : '')
        .then(text => { if (alive) setRows(csvRows(text, /\.tsv$/i.test(a.name) ? '\t' : ',')) })
        .catch(() => {})
      return () => { alive = false }
    }
    if (!isImg(a)) return undefined
    launcher.get(`/chat/files/${a.id}`, { params: { room }, responseType: 'blob' })
      .then((r) => { if (alive) { u = URL.createObjectURL(r.data); setUrl(u) } }).catch(() => {})
    return () => { alive = false; if (u) URL.revokeObjectURL(u) }
  }, [a.id, room])
  const [big, setBig] = useState(false)                       // a picture shown large, over the page (#44)
  const save = async () => {
    try {
      const r = await launcher.get(`/chat/files/${a.id}`, { params: { room }, responseType: 'blob' })
      const u = URL.createObjectURL(r.data)
      const el = document.createElement('a'); el.href = u; el.download = a.name; el.click()
      setTimeout(() => URL.revokeObjectURL(u), 5000)
      return true
    } catch { return false }                                  // gone: the button says so
  }
  // A click shows it large (a lightbox) instead of saving it; saving is the button there.
  if (url) return <>
    <img className="pc-img" src={url} alt={a.name} onClick={() => setBig(true)} />
    {big && <Lightbox src={url} name={a.name} onClose={() => setBig(false)} onSave={save} />}
  </>
  const download = <button type="button" className="pc-file" onClick={save}><Icon name="attach" size={12} /> {a.name}</button>
  return rows.length ? <div className="pc-table-file"><ChatTable rows={rows} name={a.name} />{download}</div> : download
}

function useElapsedSeconds(since) {
  const [now, setNow] = useState(Date.now)
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [])
  return Math.max(0, Math.floor((now - since) / 1000))
}

function ReplyWait({ requestId, since, count, stop, stopping }) {
  const seconds = useElapsedSeconds(since)
  if (seconds < 3) return null
  return <div className="pc-rl pc-pinned-wait">
    <div className="pc-line pc-agent" role="timer">
      <span className="pc-kind"><Icon name="robot" size={16} /></span>
      <div className="pc-main">#{requestId} · {tr('pc_codex_wait', seconds, count)}
        {stop && <button type="button" className="pc-stop" disabled={stopping}
          title={tr('pc_stop_hint')} onClick={stop}>{tr(stopping ? 'pc_stopping' : 'pc_stop')}</button>}
      </div>
    </div>
    <div className="pc-acts" />
  </div>
}

/** The room's agent, over the input: a delivery that can still be taken back, the agent at work, or what waits to be handed over. */
function AgentBar({ agent, act, busy }) {
  const { run, talk, waiting, name } = agent
  // Counted here between two answers of the portal.
  const since = useMemo(() => Date.now() - (run?.seconds || 0) * 1000, [run])
  const seconds = Math.max(run?.seconds || 0, useElapsedSeconds(since))
  const left = Math.max(1, (run?.left || 0) - (seconds - (run?.seconds || 0)))
  const text = !agent.ready ? tr('pc_ag_lost', name)
    : run?.status === 'held' ? tr('pc_ag_held', name, left, run.by)
      : run ? tr('pc_ag_work', name, seconds)
        : talk && waiting > 0 ? tr('pc_ag_waiting', waiting) : ''
  if (!text) return null
  const [what, label] = !agent.ready ? [] : run?.status === 'held' ? ['stop', tr('p_cancel')]
    : run ? ['stop', tr(run.status === 'stopping' ? 'pc_stopping' : 'pc_stop')] : agent.can ? ['deliver', tr('pc_ag_deliver')] : []
  return <div className="pc-rl pc-pinned-wait">
    <div className="pc-line pc-agent" role="status">
      <span className="pc-kind"><Icon name="robot" size={16} /></span>
      <div className="pc-main"><span className="pc-text">{text}</span>
        {what && <button type="button" className={what === 'stop' ? 'pc-stop' : 'pc-hand'} disabled={busy || run?.status === 'stopping'} onClick={() => act(what)}>{label}</button>}
      </div>
    </div>
    <div className="pc-acts" />
  </div>
}

function NetworkStatus({ since }) {
  const seconds = useElapsedSeconds(since)
  return <div className="pc-line pc-agent failed pc-network">
    <span className="pc-kind"><Icon name="robot" size={16} /></span>
    <div className="pc-main">
      <span role="status">{tr('pc_network_retry')}</span>
      <span role="timer">{tr('pc_network_elapsed', seconds)}</span>
    </div>
  </div>
}

export default function PortalChat({ open: over, onOpen, page, here = '', onClose, user, onUnread, go, cards = [], onMade, onOpenCard, onVim, onGo, onShoot }) {
  const [own, setRoom] = useState(() => prefsOf(user).chatRoom || 'portal')
  const inPage = !!page && !over
  const open = over || inPage
  const room = inPage ? page.room : own
  const [keys, setKeys] = useState(() => prefsOf(user).chatKeys || {})   // the rooms ⌘I and ⌘J open
  const [keyFor, setKeyFor] = useState('')                               // the key a room is being picked for
  const [rooms, setRooms] = useState([])
  // What stands in the history's place: '' the messages, 'atts' the files to send, 'rooms' the rooms to pick.
  const [steering, setSteering] = useState(null)
  const [steered, setSteered] = useState(new Set())
  async function steer(id) {
    if (steering !== null) return
    setSteering(id); setNotice('')
    try {
      await launcher.post('/chat/messages/' + id + '/steer', {})
      setSteered(prev => new Set([...prev, id]))
      setNotice(tr('pc_steer_done', id))
    } catch (e) {
      setNotice(e.response?.data?.detail || tr('pc_steer_unknown'))
    } finally { setSteering(null) }
  }
  const [find, setFind] = useState(null)
  const [findError, setFindError] = useState(false)
  const [ownPanel, setPanel] = useState('')
  const filesView = inPage && page.view === 'files'         // the page's pictures tab: that list, filling the page
  const panel = filesView ? 'room' : ownPanel
  useEffect(() => { setFind(null); setFindError(false) }, [room, open])
  useEffect(() => { if (panel) setFind(null) }, [panel])
  const [msgs, setMsgs] = useState([])
  const [me, setMe] = useState(null)
  const [text, setText] = useState('')
  // A /command typed out (`/issue `) becomes a label in front of the input; `text` is then
  // what follows it, and `line` the whole of it again.
  const [tag, setTag] = useState('')
  const line = tag ? `/${tag} ${text}` : text
  const setLine = (v) => {
    const m = /^\/(\S+)\s([\s\S]*)$/.exec(v || '')
    const c = m && cmdOf(m[1])
    if (c) { setTag(c); setText(m[2]) } else { setTag(''); setText(v || '') }
  }
  const picking = tag === 'room'                              // the list of rooms: what is typed narrows it
  const held = useRef(null)                                  // what was being written when it opened
  const semi = useRef(false)                                 // it was opened with `;`
  const drafts = useRef({})                                  // what is being written, room by room
  const [reply, setReply] = useState(null)
  const [thread, setThread] = useState(null)                 // the root message whose thread is open, beside the chat
  const [tText, setTText] = useState('')                     // what is being written in that thread
  const [mine, setLay] = useState(readLay)
  const lay = inPage ? { ...mine, pos: 'hj', width: 'full', height: 'full' } : mine
  useEffect(() => { page?.fit(mine.size) }, [page, mine.size])      // its tabs are as high as the box here
  const [cmdI, setCmdI] = useState(0)                        // the highlighted /command
  const [dropping, setDropping] = useState(false)
  // This viewer's own lines in the room's history (a /report sent, a /command's answer) and
  // where the history was cleared: kept in this browser, never sent to the room.
  const [locals, setLocals] = useState([])
  const [cleared, setCleared] = useState(0)
  const [atts, setAtts] = useState([])
  const [err, setErr] = useState('')
  const [networkSince, setNetworkSince] = useState(null)
  const disconnected = useCallback(() => {
    setNetworkSince((since) => since ?? Date.now())
    setErr('')
  }, [])
  const reportError = useCallback((e) => {
    if (isNetworkError(e)) disconnected()
    else setErr(errText(e, tr('p_failed')))
  }, [disconnected])
  const [busy, setBusy] = useState(false)
  const [adding, setAdding] = useState(null)                  // projects with no room yet, while opening one
  const [notice, setNotice] = useState('')                   // a /command's answer (not a message)
  const [members, setMembers] = useState([])                 // who can be @mentioned in this room
  const [at, setAt] = useState(null)                         // the @name being typed: { from, q, i }
  const [counts, setCounts] = useState({ rooms: {}, unread: 0, mentions: 0 })   // unread, kept on the account
  const [jump, setJump] = useState(null)
  const noMore = useRef(false)
  const fetchingOlder = useRef(null)
  const readTop = useRef({})
  const lastId = useRef(0)
  const listRef = useRef(null)
  const inputRef = useRef(null)
  // Measure after wrapping or a width change. Only the text area grows.
  useLayoutEffect(() => {
    const input = inputRef.current
    if (!open || !input || !input.closest('.pc-dock')) return
    const resize = () => {
      input.style.height = 'auto'
      input.style.height = input.scrollHeight + 'px'
    }
    resize()
    let width = input.clientWidth
    const observer = new ResizeObserver(() => {
      if (width !== input.clientWidth) { width = input.clientWidth; resize() }
    })
    observer.observe(input)
    return () => observer.disconnect()
  }, [open, inPage, text, find, lay.size, lay.width])
  const fileRef = useRef(null)
  const tInputRef = useRef(null)
  const tListRef = useRef(null)
  useEffect(() => { store.set(LAY_KEY, mine) }, [mine])
  useEffect(() => { setLocals(store.get('lilak-chat-local:' + room, [])); setCleared(store.get('lilak-chat-cleared:' + room, 0)) }, [room])
  const addLocal = (text, more = {}) => {
    const top = topId(msgs)
    const next = [...store.get('lilak-chat-local:' + room, []), { id: 'L' + Date.now(), after: top, text, time: new Date().toTimeString().slice(0, 5), ...more }].slice(-50)
    store.set('lilak-chat-local:' + room, next); setLocals(next)
  }

  const roomLabel = (k) => {
    if (k === 'portal') return tr('pc_room_all')
    if (k === 'system') return tr('pc_room_system')
    const r = rooms.find((x) => x.key === k)
    return r ? `${svcLabel(r)} · ${r.label}` : k
  }

  // The room's messages from the start, then only what is new.
  const load = useCallback(async (fresh) => {
    try {
      const { data } = await launcher.get('/chat/messages', { params: { room, after: fresh ? 0 : lastId.current } })
      setNetworkSince(null)
      setMe(data.me)
      const up = new Map((data.updates || []).map((m) => [m.id, m]))
      setMsgs((old) => {
        const base = (fresh ? [] : old).map((m) => up.get(m.id) || m)
        const seen = new Set(base.map((m) => m.id))
        const add = data.messages.filter((m) => !seen.has(m.id))
        const all = [...base, ...add]
        return add.some((m) => m.user_id === -1) ? all.sort((a, b) => (a.created_at < b.created_at ? -1 : a.created_at > b.created_at ? 1 : a.id - b.id)) : all      // from another server: where it was said, not where it came in
      })
      const top = topId(data.messages) || null
      if (top) lastId.current = Math.max(fresh ? 0 : lastId.current, top)
      else if (fresh) lastId.current = 0
      if (fresh) noMore.current = data.messages.length < 80
      setErr('')
      return top
    } catch (e) {
      // A project room this account can no longer enter: back to the portal room.
      // …or one nobody has opened (404).
      if ([403, 404].includes(e?.response?.status) && room !== 'portal') setRoom('portal')
      else reportError(e)
      return null
    }
  }, [room, reportError])

  useEffect(() => {
    if (!open) return
    const retry = () => load(false)
    if (!navigator.onLine) disconnected()
    window.addEventListener('offline', disconnected)
    window.addEventListener('online', retry)
    return () => {
      window.removeEventListener('offline', disconnected)
      window.removeEventListener('online', retry)
    }
  }, [open, load, disconnected])

  useEffect(() => { lastId.current = 0; noMore.current = false; fetchingOlder.current = null; setAt(null); setMsgs([]); load(true) }, [room]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!open) return
    launcher.get('/chat/members', { params: { room } }).then((r) => setMembers(r.data)).catch(() => setMembers([]))
  }, [open, room])
  const agentBusy = !!me?.agent && (me.agent.talk || !!me.agent.run)
  const [acting, setActing] = useState(false)
  async function agentDo(what) {
    if (acting) return
    setActing(true); setNotice('')
    try {
      if (what === 'deliver' && line.trim() && !line.trim().startsWith('/')) await send()     // what is being written goes with it
      const { data } = await (what === 'talk' ? launcher.put('/chat/agent/talk', { room, talk: !me.agent.talk }) : launcher.post('/chat/agent/' + what, { room }))
      setMe((m) => (m ? { ...m, agent: data } : m))
      await load(false)
    } catch (e) { reportError(e) } finally { setActing(false) }
  }
  const atRe = useMemo(() => {
    const names = [...new Set([...members.flatMap((u) => [u.username, u.name]), 'agent', 'all', 'codex'].filter(Boolean))]
    return new RegExp('(@(?:' + names.sort((a, b) => b.length - a.length).map(escRe).join('|') + ')(?![A-Za-z0-9_]))', 'gi')
  }, [members])
  // The portal says when the room has something new (SSE; by fetch, EventSource sends no token). Not from a page nobody
  // sees: a browser keeps few connections to one address.
  const [pushed, setPushed] = useState(false)
  useEffect(() => {
    if (!open) return
    let ctl, timer, over = false
    const again = () => { clearTimeout(timer); if (!over) timer = setTimeout(listen, 3000) }
    async function listen() {
      clearTimeout(timer)
      if (over || document.hidden) return
      const mine = ctl = new AbortController()
      let quiet
      const alive = () => { clearTimeout(quiet); quiet = setTimeout(() => mine.abort(), 40000) }     // a keepalive comes every 10 s
      try {
        alive()
        const r = await fetch('/launcher/api/chat/events?room=' + encodeURIComponent(room),
          { headers: { Authorization: launcher.defaults.headers.common.Authorization || '' }, signal: mine.signal })
        if (!r.ok || !r.headers.get('content-type')?.startsWith('text/event-stream')) return
        const reader = r.body.getReader(), text = new TextDecoder()
        for (;;) {
          const { done, value } = await reader.read()
          if (done) break
          alive(); setPushed(true)          // not before: a proxy may keep what it is sent to itself
          if (text.decode(value, { stream: true }).includes('data:')) load(false)
        }
      } catch { /* the portal restarts, or the page was left: asked every few seconds until it is back */ } finally {
        clearTimeout(quiet)
        if (ctl === mine) { setPushed(false); again() }
      }
    }
    const seen = () => { if (document.hidden) { const c = ctl; ctl = null; c?.abort(); setPushed(false) } else if (!ctl) listen() }
    listen()
    document.addEventListener('visibilitychange', seen)
    return () => { over = true; clearTimeout(timer); document.removeEventListener('visibilitychange', seen); const c = ctl; ctl = null; c?.abort(); setPushed(false) }
  }, [open, room, load])
  useEffect(() => {
    // A delivery can be taken back for three seconds: everyone in the room has to hear of it at once.
    const t = setInterval(() => load(false), !open || pushed ? POLL_SHUT : agentBusy ? 1000 : POLL_OPEN)
    return () => clearInterval(t)
  }, [open, load, agentBusy, pushed])
  // Asked before it is open too: ⌘J looks among them for the room of the service on screen.
  useEffect(() => {
    launcher.get('/chat/rooms').then((r) => setRooms(r.data)).catch(() => {})
    if (open) setTimeout(() => inputRef.current?.focus(), 30)
  }, [open, page?.room])

  // Unread is the account's (every room, any browser): asked now and then, and a room
  // open here is marked read up to its newest message.
  const askUnread = useCallback(() => launcher.get('/chat/unread').then((r) => setCounts(r.data)).catch(() => {}), [])
  useEffect(() => {
    askUnread()
    const t = setInterval(askUnread, open ? POLL_SHUT : 5000)
    return () => clearInterval(t)
  }, [askUnread, open])
  useEffect(() => {
    const top = topId(msgs)
    if (!open || !top || (readTop.current[room] || 0) >= top) return
    readTop.current[room] = top
    launcher.post('/chat/read', { room, id: top }).then(askUnread).catch(() => {})
  }, [msgs, open, room, askUnread])
  useEffect(() => { onUnread?.(counts.unread || 0, counts.mentions || 0) }, [counts]) // eslint-disable-line react-hooks/exhaustive-deps

  // Threads, worked out from what is loaded: a reply belongs to the first message up its
  // reply chain (a deleted one, or one not loaded, ends the chain there). The room shows
  // all messages in order. Thread counts and the side panel still use the root.
  // Deleted messages are not drawn at all.
  const live = useMemo(() => msgs.filter((m) => !m.deleted && m.id > cleared &&
    !(room === 'system' && oldNotice(m))), [msgs, cleared, room])
  const waits = useMemo(() => room === 'system' && me?.codex === 'connected' && open
    ? pendingSince(live) : new Map(), [live, room, me?.codex, open])
  const rootOf = useMemo(() => {
    const by = new Map(live.map((m) => [m.id, m]))
    const memo = new Map()
    const up = (m) => {
      if (memo.has(m.id)) return memo.get(m.id)
      const p = m.reply_to_id && by.get(m.reply_to_id)
      const r = p ? up(p) : m.id
      memo.set(m.id, r)
      return r
    }
    return (m) => up(m)
  }, [live])
  const replies = useMemo(() => {
    const n = {}
    for (const m of live) { const r = rootOf(m); if (r !== m.id) n[r] = (n[r] || 0) + 1 }
    return n
  }, [live, rootOf])
  // The viewer's own lines go in after the message that was newest when they were made.
  const view = useMemo(() => {
    const out = [], ls = [...locals].sort((x, y) => x.after - y.after)
    let i = 0
    for (const m of live) {
      while (i < ls.length && ls[i].after < m.id) out.push({ ...ls[i++], local: true })
      out.push(m)
    }
    while (i < ls.length) out.push({ ...ls[i++], local: true })
    return out
  }, [live, locals])
  const threadLines = thread ? live.filter((m) => m.id === thread || rootOf(m) === thread) : []
  const openThread = (m) => { setThread(rootOf(m)); setReply(null); setTimeout(() => tInputRef.current?.focus(), 0) }
  // Another room: what was being written stays with the one it was for.
  const lineNow = useRef('')
  lineNow.current = picking ? held.current || '' : line
  const was = useRef(room)
  useLayoutEffect(() => {
    if (was.current === room) return
    drafts.current[was.current] = lineNow.current
    was.current = room; held.current = null
    setLine(drafts.current[room] || ''); setThread(null); setReply(null)
  }, [room]) // eslint-disable-line react-hooks/exhaustive-deps
  useLayoutEffect(() => { const el = tListRef.current; if (el) el.scrollTop = el.scrollHeight }, [thread, threadLines.length, networkSince])

  // Render newest first, with the flex direction pointing away from the input.
  // Both positions start at scrollTop 0. Older pages extend the far end.
  const newest = () => { if (listRef.current) listRef.current.scrollTop = 0 }
  useLayoutEffect(newest, [room, lay.pos])
  const loadOlder = useCallback(async (el, force = false) => {
    const before = msgs[0]?.id
    if (!before || noMore.current || fetchingOlder.current || before <= cleared ||
        (!force && el.scrollHeight - el.clientHeight - Math.abs(el.scrollTop) > 160)) return
    const request = { room, before }
    fetchingOlder.current = request
    try {
      const { data } = await launcher.get('/chat/messages', { params: request })
      if (fetchingOlder.current !== request) return
      noMore.current = data.messages.length < 80
      setMsgs((old) => {
        const seen = new Set(old.map((m) => m.id))
        return [...data.messages.filter((m) => !seen.has(m.id)), ...old]
      })
    } catch (e) {
      if (fetchingOlder.current === request) {
        if (force) setFindError(true)
        setJump(null)
        if (!isNetworkError(e)) setNotice(tr('pc_history_error'))
      }
      if (isNetworkError(e)) disconnected()
    }
    finally { if (fetchingOlder.current === request) fetchingOlder.current = null }
  }, [room, msgs, cleared, disconnected])

  // Sent here by a page (`lilak:chat`): that room, the input started for it.
  useEffect(() => {
    if (!go) return
    if (go.room && go.room !== room) {
      setRoom(go.room)
      if (go.text) drafts.current[go.room] = go.text
    } else if (go.text) setLine(go.text)
    setTimeout(() => inputRef.current?.focus(), 30)
  }, [go?.n]) // eslint-disable-line react-hooks/exhaustive-deps

  const toRoom = (k) => {
    setRoom(k)
    launcher.put('/account/prefs', { chatRoom: k }).catch(() => {})
  }
  // The list of rooms, in the history's place: `/room`, `/방`, `;`, the tile, or a room's key pressed again.
  const openRooms = (bySemi = false) => {
    if (!picking) held.current = bySemi ? '' : line
    semi.current = bySemi
    setPanel(''); setFind(null); setAt(null); setAdding(null); setNotice(''); setTag('room'); setText('')
    launcher.get('/chat/rooms').then((r) => setRooms(r.data)).catch(() => {})
    setTimeout(() => inputRef.current?.focus(), 0)
  }
  const shutRooms = () => {
    setLine(held.current || ''); held.current = null; setAdding(null)
    if (keyFor) { setKeyFor(''); setPanel('lay') }
    setTimeout(() => inputRef.current?.focus(), 0)
  }
  const pickRoom = (k) => {
    shutRooms(); setNotice('')
    if (keyFor) {
      const next = { ...keys, [keyFor]: k }
      launcher.put('/account/prefs', { chatKeys: next }).then(() => setKeys(next)).catch(reportError)
      return
    }
    if (k === room) return
    if (k === page?.room) { onClose?.(); return }             // the page behind is that room
    toRoom(k)
    if (inPage) onOpen?.()
  }
  // ⌘I / ⌘J: that key's room; already there, the list of rooms (and once more shuts it).
  const onRoomKey = useRef(null)
  onRoomKey.current = (k) => {
    const to = keyRoom(keys, k, rooms, here)
    if (open && room === to) { if (picking) shutRooms(); else openRooms(); return }
    if (picking) shutRooms()
    setPanel(''); setFind(null)
    if (page?.room === to) { if (over) onClose?.(); setTimeout(() => inputRef.current?.focus(), 30); return }
    if (own !== to) toRoom(to)
    onOpen?.()
    setTimeout(() => inputRef.current?.focus(), 30)
  }
  useEffect(() => {
    const f = (e) => onRoomKey.current(e.detail)
    window.addEventListener('lilak:chat-key', f)
    return () => window.removeEventListener('lilak:chat-key', f)
  }, [])

  async function openRoom(r) {
    try {
      const { data } = await launcher.post('/chat/rooms', { service: r.service, project: r.project })
      setRooms((all) => (all.some((x) => x.key === data.key) ? all : [...all, data]))
      setAdding(null)
      pickRoom(data.key)
    } catch (e) { reportError(e) }
  }

  // A name no room has: a new chat room called that, in the group of the service on screen.
  async function makeRoom(label) {
    if (busy) return
    setBusy(true)
    try {
      const { data } = await launcher.post('/chat/rooms/new', { label, here })
      setRooms((all) => [...all, data])
      pickRoom(data.key); onMade?.()
      setNotice(data.groups.length ? tr('pc_room_made_in', data.label, data.groups[0].name) : tr('pc_room_made', data.label))
    } catch (e) { reportError(e) } finally { setBusy(false) }
  }

  // "This room": who is in it, its groups, and every picture and file written in it.
  const [info, setInfo] = useState(null)
  const [files, setFiles] = useState({ items: [], more: 0 })
  useEffect(() => {
    if (!open || panel !== 'room') return undefined
    let live = true
    setInfo(null); setFiles({ items: [], more: 0 })
    launcher.get('/chat/room', { params: { room } }).then((r) => live && setInfo(r.data)).catch((e) => live && reportError(e))
    launcher.get('/chat/attachments', { params: { room } }).then((r) => live && setFiles(r.data)).catch((e) => live && reportError(e))
    return () => { live = false }
  }, [open, panel, room, reportError])
  const moreFiles = () => launcher.get('/chat/attachments', { params: { room, before: files.more } })
    .then((r) => setFiles((f) => ({ items: [...f.items, ...r.data.items], more: r.data.more }))).catch(reportError)
  const roomCard = room.includes('/') && room !== page?.room ? cards.find((c) => c.name === 'chat' && c.project_card === room.split('/')[1]) : null

  // The system room reads `/commands` before anything is sent: they work the
  // portal itself and are answered here, not stored.
  const findCard = (q) => {
    const w = q.trim().toLowerCase()
    return cards.find((c) => [c.label, c.name, c.project_card].some((x) => x && x.toLowerCase() === w))
      || cards.find((c) => [c.label, c.name].some((x) => x && x.toLowerCase().includes(w)))
  }
  async function command(line) {
    const [word, ...rest] = line.slice(1).trim().split(/\s+/)
    const cmd = cmdOf(word) || word
    const arg = rest.join(' ').trim()
    if (cmd === 'issue') {
      // `/issue [bug|idea|ask|local] what happened…` → Issues, with what is attached; the
      // subject is the first line. It stays in this room's history, for this viewer.
      const r = parseReport(line)
      if (!r.body) return tr('pc_cmd_report_usage')
      try {
        const { data } = await launcher.post('/reports', { kind: r.kind, subject: r.subject, body: r.body, attachments: sendable(atts), chat_room: room })
        const n = atts.length
        setAtts([])
        addLocal(tr('pc_cmd_reported', tr('pc_kind_' + r.kind), r.subject) + (n ? ` · ${tr('pc_att_n', n)}` : ''), { issue: data?.id, kind: r.kind })
        return ''
      } catch (e) { return errText(e, tr('p_failed')) }
    }
    if (cmd === 'todo' || cmd === 'daily') {
      // `/todo [@set] text`: the note project of that share set, else this account's
      // own place (Settings → My account → Default place), else note's main project.
      const raw = line.trim().replace(/^\/\S+\s*/, '')          // as written: a daily text keeps its lines
      const at = /^@(\S+)\s+/.exec(raw)
      const text = at ? raw.slice(at[0].length).trim() : raw
      if (!text) return tr(cmd === 'todo' ? 'pc_cmd_todo_usage' : 'pc_cmd_daily_usage')
      let proj
      try {
        const { data } = await launcher.get('/account/home', { params: { service: 'note', set: at?.[1] || '' } })
        if (!data.project) return tr('pc_cmd_todo_noplace', data.set?.name || '')
        proj = data.project
      } catch (e) {
        if (e?.response?.status !== 404) return tr('pc_cmd_todo_fail', errText(e, tr('p_failed')))
        const all = await launcher.get('/account/home', { params: { service: 'note' } }).then((r) => r.data.sets || []).catch(() => [])
        return tr('pc_cmd_todo_noset', at[1], all.map((x) => '@' + x.name).join(' '))
      }
      try {
        const { title, line: put } = await addDaily(proj, text, cmd === 'todo')
        addLocal(put, { into: `${proj} · ${title}` })
        return ''
      } catch (e) { return tr('pc_cmd_todo_fail', String(e.message || e)) }
    }
    if (cmd in OPTS && cmd !== 'pos') {
      if (!OPTS[cmd].includes(arg)) return tr('pc_cmd_opts', cmd, OPTS[cmd].join(' | '))
      setLay((l) => ({ ...l, [cmd]: arg })); return ''
    }
    if (cmd === 'move') {
      if (!OPTS.pos.includes(arg)) return tr('pc_cmd_opts', 'move', OPTS.pos.join(' | '))
      setLay((l) => ({ ...l, pos: arg })); return ''
    }
    if (cmd === 'clear') {
      // The history, for this viewer: messages up to now and their own lines go from view.
      const top = topId(msgs)
      store.set('lilak-chat-cleared:' + room, top); setCleared(top)
      store.set('lilak-chat-local:' + room, []); setLocals([])
      return ''
    }
    if (cmd === 'open' && arg) {
      const c = findCard(arg)
      if (!c) return tr('pc_cmd_nocard', arg)
      onOpenCard?.(c)
      return tr('pc_cmd_opened', c.label || c.name)
    }
    if (['capture', 'live', 'prev', 'home'].includes(cmd)) {
      // The portal does these (SidebarPortal); it answers a dictionary key when it could not.
      const r = onGo?.(cmd)
      return r ? tr(r) : ''
    }
    if (cmd === 'vim') {
      // To the service in view (the note's editor answers it); nothing open, nothing to send to.
      const v = vimMessage(arg)
      if (v === null) return tr('pc_cmd_opts', 'vim', 'on | off')
      return onVim?.(v) ? '' : tr('pc_cmd_vim_none')
    }
    if (cmd === 'room' && !arg) { openRooms(); return '' }
    if (cmd === 'room') {
      const r = roomsFor(rooms, arg, roomLabel)[0]
      if (!r) return tr('pc_cmd_noroom', arg)
      pickRoom(r.key)
      return tr('pc_cmd_room', roomLabel(r.key))
    }
    return CMDS.map((c) => `/${c.name}${(c.alias || []).filter((x) => /[가-힣ㄱ-ㅎ]/.test(x)).map((x) => ' /' + x).join('')} — ${tr('pc_cmd_d_' + c.name)}`).join('\n')
  }

  async function send() {
    if (busy || picking || (!line.trim() && !atts.length)) return
    if (room === "system" && /^[#-] /.test(text.trim()) && !me?.system_notes) {
      setErr(tr("pc_note_unavailable")); return
    }
    // A /command, in any room: worked here, never sent as a message.
    if (line.trim().startsWith('/')) {
      const l = line.trim()
      setText(''); setTag(''); setAt(null)
      setNotice(await command(l))
      return
    }
    setNotice('')
    setBusy(true)
    try {
      const body = room === 'system' && me?.codex && atts.length && !text.trim() ? '@codex' : text
      const { data } = await launcher.post('/chat/messages', { room, body, reply_to_id: reply?.id || null, attachments: sendable(atts) })
      atts.forEach((a) => a.url && URL.revokeObjectURL(a.url))
      setText(''); setAtts([]); setPanel(''); setReply(null); setErr(''); setAt(null); newest()
      lastId.current = Math.max(lastId.current, data.id - 1)
      await load(false)
    } catch (e) { reportError(e) } finally { setBusy(false) }
  }
  async function sendChoice(id, label) {
    if (busy || room !== 'system') return
    setBusy(true)
    try {
      await launcher.post('/chat/messages', { room, body: label, reply_to_id: id, attachments: [] })
      newest()
      await load(false)
    } catch (e) { reportError(e) } finally { setBusy(false) }
  }
  async function sendThread() {
    if (busy || !tText.trim() || !thread) return
    setBusy(true)
    try {
      await launcher.post('/chat/messages', { room, body: tText, reply_to_id: thread, attachments: [] })
      setTText(''); setErr('')
      await load(false)
    } catch (e) { reportError(e) } finally { setBusy(false) }
  }
  async function addFiles(files) {
    for (const f of files) {
      const fd = new FormData(); fd.append('file', f)
      // A picture keeps a local address for its preview (never sent; let go when it leaves the list).
      try { const { data } = await launcher.post('/chat/upload', fd); setAtts((a) => [...a, { ...data, url: isImg(data) ? URL.createObjectURL(f) : null }]) }
      catch (e) { reportError(e) }
    }
  }
  // The + menu's captures: a shot of the page behind the chat (the chat is hidden while it is taken,
  // and the shot is this message's record, not also a System line), or one of the two latest.
  const [hiding, setHiding] = useState(false)
  const hidingRef = useRef(false)
  const [recent, setRecent] = useState([])
  const recentUrls = useBlobs(recent)
  useEffect(() => {
    if (panel !== 'atts') return
    launcher.get('/captures').then((r) => setRecent((r.data || []).slice(0, 2).map((c) => c.name))).catch(() => setRecent([]))
  }, [panel])
  useEffect(() => {
    // A capture deleted (Inbox, or a capture notice's view) leaves the + menu's recent too.
    const gone = (e) => { if (panel !== 'atts') return; launcher.get('/captures').then((r) => setRecent((r.data || []).slice(0, 2).map((c) => c.name))).catch(() => setRecent((n) => n.filter((x) => x !== e.detail))) }
    window.addEventListener(CAPTURES_CHANGED, gone)
    return () => window.removeEventListener(CAPTURES_CHANGED, gone)
  }, [panel])
  async function attachCapture(name) {
    try {
      const { data } = await launcher.post(`/captures/${encodeURIComponent(name)}/attach`)
      const pic = await launcher.get(`/captures/${encodeURIComponent(name)}`, { responseType: 'blob' }).then((r) => URL.createObjectURL(r.data), () => null)
      setAtts((a) => [...a, { ...data, url: pic }])
    } catch (e) {
      // 404/405: the portal runs code from before this menu (it needs a restart), not a missing picture.
      if (isNetworkError(e)) return disconnected()
      const st = e?.response?.status
      setErr(st === 405 || (st === 404 && !e?.response?.data?.detail?.includes?.('캡처')) ? tr('pc_att_old_server') : errText(e, tr('p_failed')))
    }
  }
  async function shootBehind() {
    if (!onShoot || hidingRef.current) return
    hidingRef.current = true; setHiding(true)
    await new Promise((ok) => requestAnimationFrame(() => requestAnimationFrame(() => setTimeout(ok, 120))))
    let r = null
    try { r = await onShoot() } catch { r = { ok: false, key: 'p_cap_shot_failed' } }
    finally {
      setHiding(false)
      setTimeout(() => { hidingRef.current = false; inputRef.current?.focus() }, 60)
    }
    // Taken: it is this message's attachment and the menu goes, so the line under the input shows it —
    // the menu left open made the shot look like one more thing to pick (2026-12-21). Not taken: back
    // in the menu, where it was asked.
    if (r?.ok) { await attachCapture(r.name); setPanel('') }
    else { if (r) setErr(tr(r.key)); setPanel('atts') }
  }
  const dropAtt = (a) => { if (a.url) URL.revokeObjectURL(a.url); setAtts((all) => all.filter((x) => x.id !== a.id)) }
  const [bigAtt, setBigAtt] = useState(null)
  const sendable = (list) => list.map(({ url, ...a }) => a)               // eslint-disable-line no-unused-vars
  async function del(m) {
    try { await launcher.delete(`/chat/messages/${m.id}`); setMsgs((all) => all.map((x) => (x.id === m.id ? { ...x, deleted: true, body: '', attachments: [] } : x))) }
    catch (e) { reportError(e) }
  }

  // @ completion: the room's members (and agent / all where they mean something).
  const onText = (e) => {
    const v = e.target.value
    if (!tag && !text && v === ';') { openRooms(true); return }
    // `;)` is not a room's name: it is text after all.
    if (picking && semi.current && v && !/^[\p{L}\p{N}]/u.test(v)) { held.current = null; setTag(''); setText(';' + v); return }
    if (picking) { setText(v); return }
    if (!tag && /^\/\S+\s/.test(v) && cmdOf(v.slice(1).split(/\s/)[0])) { setLine(v); setAt(null); return }
    setText(v)
    const m = /(^|\s)@([^\s@]*)$/.exec(v.slice(0, e.target.selectionStart))
    setAt(m ? { from: e.target.selectionStart - m[2].length - 1, q: m[2].toLowerCase(), i: 0 } : null)
  }
  const picks = !at ? [] : [
    ...(room === 'system' && me?.codex && at.from === 0 ? [{ key: 'codex', label: 'Codex' }] : []),
    ...members.filter((u) => u.id !== me?.id).map((u) => ({ key: u.username, label: u.name, u })),
    ...(room !== 'portal' && room !== 'system' && me?.agent?.can !== false ? [{ key: 'agent', label: me?.agent ? tr('pc_ag_call', me.agent.name) : tr('pc_at_agent') }] : []),
    ...(me?.admin ? [{ key: 'all', label: tr('pc_at_all') }] : []),
  ].filter((p) => p.key.toLowerCase().includes(at.q) || p.label.toLowerCase().includes(at.q)).slice(0, 6)
  const pick = (p) => {
    const el = inputRef.current
    const head = text.slice(0, at.from) + '@' + p.key + ' '
    setText(head + text.slice(el?.selectionStart ?? text.length)); setAt(null)
    setTimeout(() => { el?.focus(); el?.setSelectionRange(head.length, head.length) }, 0)
  }

  // While a /command is typed: the commands (or its options) that fit, and for /report what
  // will be sent — so it is plain before Enter whether the command is right.
  const cmdPicks = useMemo(() => {
    const t = line
    if (picking) {
      const found = roomsFor(rooms.length ? rooms : [{ key: 'portal' }], text, roomLabel).map((r) => ({ key: r.key, r }))
      const name = text.trim()
      const can = name && !keyFor && user?.role === 'manager' && rooms.length && cards.some((c) => c.name === 'chat') && !rooms.some((r) => r.label === name)
      return can ? [...found, { key: '+', make: name }] : found
    }
    if (!t.startsWith('/') || t.includes('\n')) return []
    const m = /^\/(\S*)(\s+(\S*))?$/.exec(t)
    if (!m) return []
    const q = m[1].toLowerCase()
    // The command the word names exactly comes first (/ㅎ is home, not /ㅎㅇ todo).
    if (m[2] === undefined) return CMDS.filter((c) => [c.name, ...(c.alias || [])].some((a) => a.startsWith(q)))
      .sort((a, b) => (cmdOf(b.name) && b.name === cmdOf(q)) - (cmdOf(a.name) && a.name === cmdOf(q)))
      .map((c) => ({ key: c.name, fill: '/' + c.name + (c.opts || c.more ? ' ' : ''), label: tr('pc_cmd_d_' + c.name) }))
    const c = CMDS.find((x) => x.name === cmdOf(q))
    return (c?.opts || []).filter((o) => o.startsWith((m[3] || '').toLowerCase()) && o !== m[3])
      .map((o) => ({ key: `${c.name} ${o}`, fill: `/${c.name} ${o}${c.more ? ' ' : ''}`, label: tr(`pc_opt_${c.name}_${o}`) }))
  }, [line, picking, rooms, keyFor]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { setCmdI(0) }, [cmdPicks.length, picking])
  useEffect(() => { if (picking) listRef.current?.querySelector('[aria-selected=true]')?.scrollIntoView({ block: 'nearest' }) }, [picking, cmdI])
  // A /command or @name list stands in the history's place — unless a tile's panel was opened over it
  // (the clip in /issue: its options gave way to nothing and the files could not be reached, 2026-12-16).
  const query = (find || '').trim().normalize().toLowerCase()
  const match = useMemo(() => query ? new RegExp('(' + escRe(query) + ')', 'giu') : null, [query])
  const highlight = value => !match || !value ? value : value.normalize().split(match).map((part, i) =>
    i % 2 ? <mark key={i}>{part}</mark> : part)
  const startFind = useCallback(() => {
    setThread(null); setPanel(''); setAt(null); setFindError(false)
    setFind(value => value ?? '')
    requestAnimationFrame(() => inputRef.current?.select())
  }, [])
  const endFind = () => { setFind(null); inputRef.current?.focus() }
  useEffect(() => {
    if (!open || hiding) return
    const shortcut = e => {
      if (!(e.ctrlKey || e.metaKey) || e.altKey || e.shiftKey || e.code !== 'KeyF' && e.key.toLowerCase() !== 'f') return
      e.preventDefault(); e.stopPropagation()
      if (filesView) page.talk()
      startFind()
    }
    window.addEventListener('keydown', shortcut, true)
    return () => window.removeEventListener('keydown', shortcut, true)
  }, [open, hiding, startFind, filesView, page])
  useEffect(() => { if (!filesView && find !== null) inputRef.current?.select() }, [filesView])
  const results = query ? view.filter(m => /^#\d+$/.test(query)
    ? '#' + m.id === query
    : [m.body, m.text, m.author_name, m.via, ...(m.attachments || []).map(a => a.name)]
      .some(v => v && v.normalize().toLowerCase().includes(query))) : view
  const older = msgs[0]?.id
  const searching = open && query && older > cleared && !noMore.current && !findError
  useEffect(() => {
    if (!searching) return
    const timer = setTimeout(() => loadOlder(null, true), 250)
    return () => clearTimeout(timer)
  }, [searching, older, query, loadOlder])
  useLayoutEffect(newest, [query])
  const goToOriginal = id => {
    if (filesView) page.talk()
    setFind(null); setThread(null); setPanel(''); setNotice('')
    setJump({ room, id })
  }
  useEffect(() => {
    if (!jump) return
    if (filesView) return                                    // the page is on its way back to the conversation
    if (!open || jump.room !== room || find !== null || panel) { setJump(null); return }
    const list = listRef.current
    const target = list?.querySelector('[data-chat-id="' + jump.id + '"] .pc-line')
    if (target) {
      target.focus({ preventScroll: true })
      target.scrollIntoView({ block: 'center', behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth' })
      // An inset shadow is covered by the avatar's opaque background.
      target.animate([
        { outlineColor: '#2563eb', offset: 0 },
        { outlineColor: '#2563eb', offset: .65 },
        { outlineColor: 'transparent' },
      ].map(frame => ({ ...frame, outlineStyle: 'solid', outlineWidth: '3px', outlineOffset: '-3px' })), 2000)
      setJump(null)
    } else if (jump.id <= cleared || !older || jump.id >= older || noMore.current) {
      setNotice(tr('pc_original_missing'))
      setJump(null)
    } else {
      loadOlder(null, true)
    }
  }, [jump, open, room, find, panel, older, cleared, loadOlder])
  const typing = !jump && find === null && !panel && (picking || cmdPicks.length > 0 || picks.length > 0)
  useEffect(() => {
    const el = listRef.current
    if (el && !typing && el.scrollHeight <= el.clientHeight) loadOlder(el)
  }, [open, panel, typing, loadOlder])
  const reportPreview = tag === 'issue' && text.trim() ? parseReport(line) : null
  const fill = (p) => { setLine(p.fill); setTimeout(() => { const el = inputRef.current; const n = el?.value.length || 0; el?.focus(); el?.setSelectionRange(n, n) }, 0) }

  const onKey = (e) => {
    if (find !== null && e.target === inputRef.current) {
      e.stopPropagation()
      if (!e.nativeEvent.isComposing) {
        if (e.key === 'Escape') { e.preventDefault(); endFind() }
        if (e.key === 'Enter') e.preventDefault()
      }
      return
    }
    if (e.key === 'Enter' && e.target.closest('button')) return
    if (cmdPicks.length && !e.nativeEvent.isComposing) {
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault(); setCmdI((i) => (i + (e.key === 'ArrowDown' ? 1 : cmdPicks.length - 1)) % cmdPicks.length); return
      }
      const p = cmdPicks[Math.min(cmdI, cmdPicks.length - 1)]
      if (p.make) { if ((e.key === 'Enter' && !e.shiftKey) || e.key === 'Tab') { e.preventDefault(); makeRoom(p.make); return } }
      else if (p.r) { if ((e.key === 'Enter' && !e.shiftKey) || e.key === 'Tab') { e.preventDefault(); pickRoom(p.key); return } }
      else {
      // Enter on a command that takes nothing after it (/home, /홈, /ㅈㅈ) runs it at once; others fill in first.
      if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing && !p.fill.endsWith(' ') && p.fill.trim() !== line.trim()) {
        e.preventDefault(); setText(''); setTag(''); setAt(null); command(p.fill).then(setNotice); return
      }
      if (e.key === 'Tab' || (e.key === 'Enter' && !e.shiftKey && p.fill.trim() !== line.trim())) { e.preventDefault(); fill(p); return }
      }
    }
    if (picking && e.key === 'Enter' && !e.target.closest('button')) { e.preventDefault(); return }   // no such room: nothing to send
    if (picks.length && !e.nativeEvent.isComposing) {
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault()
        setAt((a) => ({ ...a, i: (a.i + (e.key === 'ArrowDown' ? 1 : picks.length - 1)) % picks.length }))
        return
      }
      if (e.key === 'Enter' || e.key === 'Tab') { e.preventDefault(); pick(picks[Math.min(at.i, picks.length - 1)]); return }
    }
    // Backspace at the start of an empty input takes the label off, back to the typed command.
    if (e.key === 'Backspace' && tag && !text && e.target === inputRef.current) { e.preventDefault(); if (picking) shutRooms(); else setLine('/' + tag); return }
    if (e.key === 'PageUp' || e.key === 'PageDown') {
      const el = e.target === tInputRef.current ? tListRef.current : listRef.current
      if (!el) return
      e.preventDefault()
      const direction = e.key === 'PageUp' ? -1 : 1
      el.scrollBy({ top: direction * el.clientHeight * 0.85,
        behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth' })
      return
    }
    if (e.key === 'Escape') {
      // Ours first: each press peels one layer (a label, a pick, a reply, a thread); with none left the
      // chat closes and the portal goes into command mode, as Esc does everywhere else.
      e.preventDefault(); e.stopPropagation()
      if (picking) shutRooms(); else if (tag) { setTag(''); setText('') } else if (cmdPicks.length && text.length > 1) setText('/'); else if (at) setAt(null); else if (panel) setPanel(''); else if (reply) setReply(null); else if (thread) setThread(null); else onClose?.('esc')
      return
    }
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send() }
  }

  // One message as a strip (C4). `inThread`: drawn in the thread beside the chat.
  // A box and, beside it, its tiles (the writing bar's kind): in the history a column as wide as the
  // bar's tiles, so the boxes line up with the bar; `hov` tiles show while the pointer is on the row.
  const row = (line, tiles = null) => <div className="pc-rl">{line}<div className="pc-acts">{tiles}</div></div>
  const tile = (icon, label, onClick, { hov = false, on = false, n = null } = {}) => (
    <button type="button" className={`pc-tile${hov ? ' pc-hov' : ''}${on ? ' on' : ''}`} title={label} aria-label={label} onClick={onClick}>
      <Icon name={icon} size={18} />{n != null && <b className="pc-tn">{n}</b>}</button>
  )
  // Which messages run past four lines (measured as drawn), and the one shown whole.
  const [long, setLong] = useState({})
  const [wide, setWide] = useState(null)                     // the message opened whole, in its own place
  const measure = (el, id) => {
    if (!el) return
    const over = el.scrollHeight > el.clientHeight + 1
    if (!!long[id] !== over) setLong((l) => ({ ...l, [id]: over }))
  }
  const [told, setTold] = useState(null)                     // the message whose box says who and when, its icon pressed
  const strip = (m, inThread) => {
    // A line written by a program for its owner (an MCP token, e.g. Claude answering
    // @claude) is drawn as that program, not as the person.
    const note = room === 'system' && !m.via && /^[#-] /.test(m.body)
    const isCodex = room === 'system' && m.via === 'mcp-analysis'
    const { body, choices } = isCodex
      ? quickReplies(m.body) : { body: m.body, choices: [] }
    const handed = m.run?.room && /^\/deliver (\d+)$/.exec(body)
    const displayBody = handed ? tr('pc_ag_handed', handed[1]) : m.run?.room && body === '/tidy' ? tr('pc_ag_tidy') : note ? body.slice(2) : body
    const blocks = tableBlocks(displayBody)
    const col = m.via ? '#7f77dd' : colourOf(m)
    return (
      <div key={m.id} className="pc-group" data-chat-id={m.id}>
        {row(
        <div tabIndex={-1} className={`pc-line${note ? ' pc-note' : ''}${m.via && body.startsWith('[진행]') ? ' pc-progress' : ''}${!inThread && wide === m.id ? ' pc-whole' : ''}${!m.via && m.user_id === me?.id ? ' mine' : ' pc-incoming'}${m.user_id !== me?.id && (m.mentions || []).some((x) => x === 0 || x === me?.id) ? ' at-me' : ''}`} style={{ '--pc-col': col }}
          title={`${m.via ? tr('pc_via', m.via, m.author_name) : m.author_name} · ${timeOf(m.created_at)}`}>
          <span className="pc-kind">
            <button type="button" className="pc-face" title={tr('pc_who')} aria-label={tr('pc_who')} aria-pressed={told === m.id}
              onClick={() => setTold((v) => (v === m.id ? null : m.id))}>{m.via
              ? <span className="pc-dot"><Icon name="robot" size={16} color="#fff" /></span>
              : <Avatar icon={m.author_shape} color={col} seed={m.author_username || m.author_name} size={28} />}</button>
            {!inThread && <button type="button" className="pc-message-id" title={tr('pc_copy_id')}
              onClick={async e => {
                e.stopPropagation()
                const button = e.currentTarget
                const ok = await copyText('#' + m.id)
                button.animate([{ color: ok ? '#16804b' : '#bf3333' }, { color: 'inherit' }], 800)
              }}>{highlight('#' + m.id)}</button>}
          </span>
          <div className="pc-main">
          {told === m.id ? <div className="pc-body pc-told">
            <b>{m.via && !m.via.startsWith('agent-') ? tr('pc_via', m.via, m.author_name) : m.author_name}</b>
            {m.author_username && <span>@{m.author_username}</span>}<span>#{m.id}</span><time>{whenOf(m.created_at)}</time>
          </div> : <div className="pc-body">
            {query && [m.author_name, m.via, ...(m.attachments || []).map(a => a.name)].filter(v =>
              v && v.normalize().toLowerCase().includes(query)).map((v, i) => <small key={i}>{highlight(v)} </small>)}
            {!inThread && me?.steer && waits.has(m.id) && m.user_id === me?.id &&
              <button type="button" className="pc-steer" title={tr('pc_steer_hint')}
                disabled={steering !== null || steered.has(m.id)} onClick={() => steer(m.id)}>
                {steered.has(m.id) ? tr('pc_steered') : steering === m.id ? '…' : 'Steer'}
              </button>}
            {note && <small className="pc-note-label">{tr('pc_note_label')}</small>}
            {m.reply_to_id && <button type="button" className="pc-quote pc-original"
              title={tr('pc_original') + ' #' + m.reply_to_id} onClick={() => goToOriginal(m.reply_to_id)}>
              ↳ {m.reply_to_author}: <Body quoted text={m.reply_to_body || '…'} re={atRe} highlight={highlight} />
            </button>}
            {/* Four lines at most here; past that a "more" tile opens the whole text (see long). */}
            {blocks ? blocks.map((block, i) => typeof block === 'string'
              ? <div key={i} className="pc-text"><Body text={block} re={atRe} highlight={highlight} /></div>
              : <ChatTable key={i} rows={block} renderCell={highlight} />) :
            <span className={`pc-text${query || inThread || wide === m.id ? '' : ' pc-clamp'}`} ref={query || inThread || wide === m.id ? undefined : (el) => measure(el, m.id)}><Body text={displayBody} re={atRe} highlight={highlight} /></span>}
            {choices.length > 0 && <div className="pc-choices">
              {choices.map((label, index) => <button key={index} type="button" disabled={busy}
                title={tr('pc_send')} onClick={() => sendChoice(m.id, label)}>
                {highlight(label)}<Icon name="send" size={14} />
              </button>)}
            </div>}
            {(m.attachments || []).length > 0 && <div className="pc-atts">{m.attachments.map((a) => <Att key={a.id} a={a} room={room} />)}</div>}
          </div>}
          </div>
        </div>,
        <>
          {/* The thread's tile stays while it has replies (its count on it); reply and delete show on hover. */}
          {/* Past four lines: ⋯ opens it whole right where it is (a step smaller); × in the same place folds it. */}
          {!query && !inThread && long[m.id] && (wide === m.id
            ? tile('x', tr('pc_more_close'), () => setWide(null), { on: true })
            : tile('more', tr('pc_more'), () => setWide(m.id)))}
          {!inThread && replies[m.id] > 0 && tile('chats', tr('pc_replies', replies[m.id]), () => (thread === m.id ? setThread(null) : openThread(m)), { on: thread === m.id, n: replies[m.id] })}
          {!inThread && tile('reply', tr('pc_reply'), () => openThread(m), { hov: true })}
          {(m.user_id === me?.id || me?.admin) && tile('trash', tr('pc_delete'), () => del(m), { hov: true })}
        </>)}
        {m.run && !(m.run.room && !['failed', 'cancelled', 'stopped'].includes(m.run.status)) && row(
          <div className={`pc-line pc-agent ${m.run.status}`}>
            <span className="pc-kind"><span className="pc-dot"><Icon name="robot" size={16} color="#fff" /></span></span>
            <div className="pc-main" title={`agent · ${tr('pc_run_' + m.run.status)}`}>
              <div className="pc-body"><span className="pc-text">{m.run.result || (m.run.room ? tr('pc_run_' + m.run.status) : '…')}</span></div>
            </div>
          </div>)}
      </div>
    )
  }


  // Files dropped anywhere on the chat are attached, as the clip button does.
  const dropProps = {
    onDragOver: (e) => { if ([...(e.dataTransfer?.types || [])].includes('Files')) { e.preventDefault(); setDropping(true) } },
    onDragLeave: (e) => { if (!e.currentTarget.contains(e.relatedTarget)) setDropping(false) },
    onDrop: (e) => { e.preventDefault(); setDropping(false); const f = [...(e.dataTransfer?.files || [])]; if (f.length) addFiles(f) },
  }

  const wrapRef = useRef(null)
  // Focus going back to the page (a service frame, the bar) closes the chat (#42).
  useEffect(() => {
    if (!over) return undefined
    // Not while hidden for a shot: the hidden bar lets go of the focus, and drawing the page can move it
    // (atomx closed the chat behind its own shot, 2026-12-16). The chat comes back as it was.
    const away = (e) => { if (!hidingRef.current && wrapRef.current && !wrapRef.current.contains(e.target)) onClose?.() }
    const blur = () => setTimeout(() => { if (!hidingRef.current && document.activeElement?.tagName === 'IFRAME') onClose?.() }, 0)
    document.addEventListener('focusin', away)
    window.addEventListener('blur', blur)
    return () => { document.removeEventListener('focusin', away); window.removeEventListener('blur', blur) }
  }, [over, onClose])

  // Keep one timer outside the scrollable history, next to the composer.
  const firstPending = waits.keys().next().value
  const threadPending = threadLines.filter(m => waits.has(m.id))
  const [stopping, setStopping] = useState(false)
  const stopTask = useCallback(async (ids) => {
    if (stopping || !ids.length) return
    setStopping(true); setNotice('')
    try {
      await launcher.post('/chat/interrupt', ids)
      await load(false)
    } catch (e) {
      const detail = e.response?.data?.detail
      setNotice(typeof detail === 'string' ? detail : tr('pc_stop_unknown'))
    } finally { setStopping(false) }
  }, [stopping, load])
  const canStop = me?.interrupt && waits.size > 0 && networkSince == null
  useEffect(() => {
    if (!canStop) return
    const shortcut = e => {
      if (e.key !== 'Escape' || !(e.ctrlKey || e.metaKey) || e.isComposing) return
      e.preventDefault(); e.stopPropagation()
      if (!e.repeat) stopTask([...waits.keys()])
    }
    window.addEventListener('keydown', shortcut, true)
    return () => window.removeEventListener('keydown', shortcut, true)
  }, [canStop, waits, stopTask])
  if (!open) return null
  const networkRow = networkSince != null && (
    <div className="pc-group">{row(<NetworkStatus since={networkSince} />)}</div>
  )
  const drawn = (<>
    {/* The page behind is dimmed while the chat is up (#41); a press on it closes the chat (#42). */}
    {over && <div className={`pc-dim${hiding ? ' pc-hidden' : ''}`} onPointerDown={() => onClose?.()} />}
    <div ref={wrapRef} className={`pc-wrap${inPage ? ' pc-page' : ''}${filesView ? ' pc-filesview' : ''} ${lay.pos.endsWith("k") ? "pc-top" : "pc-bottom"} pc-at-${lay.pos} pc-width-${lay.width} pc-size-${lay.size} pc-h-${lay.height}${dropping ? ' dropping' : ''}${hiding ? ' pc-hidden' : ''}`} onKeyDown={onKey} {...dropProps}>
    <div className="pc-root">
      {/* What is being typed picks from a list in the history's place too: /commands, then @names. */}
      {typing && picking && (
        <div className="pc-list pc-panel" role="listbox" aria-label={tr('pc_room_pick')} ref={listRef}>
          {keyFor && <div className="pc-line pc-empty"><span className="pc-kind"><span className="pc-glyph">⌘</span></span><div className="pc-main">{tr('pc_key_pick', keyFor.toUpperCase())}</div></div>}
          {cmdPicks.map(({ key, r, make }, i) => make ? (
            <button key={key} type="button" role="option" aria-selected={i === cmdI} disabled={busy} className={`pc-line pc-pick${i === cmdI ? ' on' : ''}`} onClick={() => makeRoom(make)}>
              <span className="pc-kind"><Icon name="plus" size={20} /></span><div className="pc-main"><span className="pc-text">{tr('pc_room_make', make)}</span></div>
            </button>
          ) : (
            <button key={key} type="button" role="option" aria-selected={i === cmdI} className={`pc-line pc-pick${i === cmdI ? ' on' : ''}`} onClick={() => pickRoom(key)}>
              <span className="pc-kind"><Icon name={key === 'portal' ? 'users' : key === 'system' || r.agent ? 'robot' : 'chats'} size={20} /></span>
              <div className="pc-main"><span className="pc-text">
                {key === 'portal' ? tr('pc_room_all') : key === 'system' ? tr('pc_room_system') : <><span className="svc">{svcLabel(r)}</span> {r.label}</>}
              </span>
              {r.groups?.length > 0 && <span className="svc">{r.groups.map((g) => g.name).join(', ')}</span>}
              {key === room && !keyFor && <span className="svc">{tr('pc_room_here')}</span>}
              {counts.rooms?.[key] && key !== room && (
                <b className="pc-n">{counts.rooms[key].mentions ? `@${counts.rooms[key].mentions} ` : ''}{counts.rooms[key].unread || ''}</b>
              )}</div>
            </button>
          ))}
          {!cmdPicks.length && <div className="pc-line pc-empty"><span className="pc-kind"><Icon name="info" size={18} /></span><div className="pc-main">{tr('pc_cmd_noroom', text.trim())}</div></div>}
          {/* A project's room is there once someone opens it. */}
          {(adding || []).map((r) => (
            <button key={r.key} type="button" className="pc-line pc-pick" onClick={() => openRoom(r)}>
              <span className="pc-kind"><Icon name="plus" size={20} /></span>
              <div className="pc-main"><span className="pc-text"><span className="svc">{svcLabel(r)}</span> {r.label}</span></div>
            </button>
          ))}
          {adding?.length === 0 && <div className="pc-line pc-empty"><span className="pc-kind"><Icon name="info" size={18} /></span><div className="pc-main">{tr('pc_room_none')}</div></div>}
          {!adding && !text.trim() && (
            <button type="button" className="pc-line pc-pick" onClick={() => launcher.get('/chat/rooms/new').then((r) => setAdding(r.data)).catch((e) => reportError(e))}>
              <span className="pc-kind"><Icon name="plus" size={20} /></span><div className="pc-main"><span className="pc-text">{tr('pc_room_open')}</span></div>
            </button>
          )}
        </div>
      )}
      {typing && !picking && cmdPicks.length > 0 && (
        <div className="pc-list pc-panel" role="listbox">
          {cmdPicks.map((p, i) => (
            <button key={p.key} type="button" role="option" aria-selected={i === cmdI} className={`pc-line pc-pick${i === cmdI ? ' on' : ''}`}
              onMouseDown={(e) => { e.preventDefault(); fill(p) }}>
              <span className="pc-kind pc-glyph">/</span>
              <div className="pc-main"><b className="pc-cmdname">/{p.key}</b><span className="svc">{p.label}</span></div>
            </button>
          ))}
        </div>
      )}
      {typing && !cmdPicks.length && picks.length > 0 && (
        <div className="pc-list pc-panel" role="listbox">
          {picks.map((p, i) => (
            <button key={p.key} type="button" role="option" aria-selected={i === at.i} className={`pc-line pc-pick${i === at.i ? ' on' : ''}`}
              onMouseDown={(e) => { e.preventDefault(); pick(p) }}>
              <span className="pc-kind">{p.u
                ? <Avatar icon={p.u.shape} color={p.u.admin ? MANAGER_COLOR : (p.u.color || avatarFor(p.u.username).profile_color)} seed={p.u.username} size={28} />
                : <span className="pc-glyph">@</span>}</span>
              <div className="pc-main"><b className="pc-cmdname">@{p.key}</b>{p.label !== p.key && <span className="svc">{p.label}</span>}</div>
            </button>
          ))}
        </div>
      )}
      {/* The attach and room tiles open their list here, in the history's place, one card per line. */}
      {!typing && panel === 'atts' && (
        <div className="pc-list pc-panel">
          {/* A picture shows itself (from the file here, not sent yet); pressed, it opens large. */}
          {atts.map((a) => <div key={a.id}>{row(
            <div className="pc-line" title={a.name}>
              <span className="pc-kind">{a.url
                ? <img className="pc-thumb" src={a.url} alt={a.name} onClick={() => setBigAtt(a)} />
                : <Icon name="file" size={20} />}</span>
              <div className="pc-main"><span className="pc-text">{a.name}</span><span className="pc-size">{sizeOf(a.size)}</span></div>
            </div>,
            tile('x', tr('pc_att_remove'), () => dropAtt(a)))}</div>)}
          {row(
            <button type="button" className="pc-line pc-pick" onClick={() => fileRef.current?.click()}>
              <span className="pc-kind"><Icon name="plus" size={20} /></span><div className="pc-main"><span className="pc-text">{tr('pc_att_add')}</span></div>
            </button>)}
          {onShoot && row(
            <button type="button" className="pc-line pc-pick" onClick={shootBehind}>
              <span className="pc-kind"><Icon name="camera" size={20} /></span><div className="pc-main"><span className="pc-text">{tr('pc_att_shot')}</span></div>
            </button>)}
          {recent.map((n) => <div key={n}>{row(
            <button type="button" className="pc-line pc-pick" title={n} onClick={() => attachCapture(n)}>
              <span className="pc-kind"><Icon name="images" size={20} /></span>
              <div className="pc-main pc-recent">{recentUrls[n] && <img src={recentUrls[n]} alt={n} />}<span className="pc-size">{tr('pc_att_recent')} · {n}</span></div>
            </button>)}</div>)}
        </div>
      )}
      {!typing && panel === 'room' && (
        <div className="pc-list pc-panel">
          {info && !filesView && row(
            <div className="pc-line">
              <span className="pc-kind"><Icon name="users" size={20} /></span>
              <div className="pc-main"><span className="pc-text">{tr('pc_info_people', info.people.length)}</span>
                <span className="svc pc-names">{info.people.map((u) => u.name).join(', ')}</span></div>
            </div>)}
          {info && !filesView && room.startsWith('chat/') && row(
            <div className="pc-line">
              <span className="pc-kind"><Icon name="squares-four" size={20} /></span>
              <div className="pc-main"><span className="pc-text">{tr('pc_info_groups')}</span>
                <span className="svc pc-names">{info.groups.map((g) => g.name).join(', ') || tr('pc_info_nogroup')}</span></div>
            </div>)}
          {roomCard && row(
            <button type="button" className="pc-line pc-pick" onClick={() => { setPanel(''); onClose?.(); onOpenCard?.({ ...roomCard, entry_project: roomCard.project_card }) }}>
              <span className="pc-kind"><Icon name="sliders" size={20} /></span><div className="pc-main"><span className="pc-text">{tr('pc_info_page')}</span></div>
            </button>)}
          {files.items.some(isImg) && row(<div className="pc-line"><span className="pc-kind"><Icon name="images" size={20} /></span><div className="pc-main pc-gallery">
            {files.items.filter(isImg).map((a) => <Att key={`${a.message} ${a.id}`} a={a} room={room} />)}</div></div>)}
          {files.items.filter((a) => !isImg(a)).map((a) => <div key={`${a.message} ${a.id}`}>{row(
            <div className="pc-line">
              <span className="pc-kind"><Icon name="file" size={20} /></span>
              <div className="pc-main"><Att a={a} room={room} /><span className="pc-size">{sizeOf(a.size)} · {a.author}</span></div>
            </div>, tile('chats', tr('pc_original') + ' #' + a.message, () => goToOriginal(a.message)))}</div>)}
          {files.more > 0 && row(
            <button type="button" className="pc-line pc-pick" onClick={moreFiles}>
              <span className="pc-kind"><Icon name="more" size={20} /></span><div className="pc-main"><span className="pc-text">{tr('pc_info_more')}</span></div>
            </button>)}
          {info && !files.items.length && <div className="pc-line pc-empty"><span className="pc-kind"><Icon name="info" size={18} /></span><div className="pc-main">{tr('pc_info_nofiles')}</div></div>}
        </div>
      )}
      {!typing && panel === 'lay' && (
        <div className="pc-list pc-panel">
          {/* Position controls the vertical edge independently of width. */}
          {[['pc_lay_pos', 'squares-four', [['hk', tr('pc_lay_top')], ['hj', tr('pc_lay_bottom')]], lay.pos.endsWith('k') ? 'hk' : 'hj', 'pos'],
            ['pc_lay_size', 'square-half', OPTS.size.map((o) => [o, tr('pc_opt_size_' + o)]), lay.size, 'size'],
            ['pc_lay_width', 'square-half', [['auto', tr('pc_width_auto')], ['normal', tr('pc_width_normal')], ['full', tr('pc_width_full')]], lay.width, 'width'],
            ['pc_lay_height', 'rows', OPTS.height.map((o) => [o, tr('pc_opt_height_' + o)]), lay.height, 'height'],
          ].filter((r) => !inPage || r[4] === 'size').map(([k, icon, opts, cur, field]) => <div key={k}>{row(
            <div className="pc-line">
              <span className="pc-kind"><Icon name={icon} size={20} /></span>
              <div className="pc-main"><span className="pc-text">{tr(k)}</span>
                <span className="pc-opts">{opts.map(([o, label]) => (
                  <button key={o} type="button" className={`pc-tile${cur === o ? ' on' : ''}`} onClick={() => setLay((l) => ({ ...l, [field]: o }))}>{label}</button>
                ))}</span></div>
            </div>)}</div>)}
          {['i', 'j'].map((k) => <div key={k}>{row(
            <div className="pc-line">
              <span className="pc-kind"><Icon name="chats" size={20} /></span>
              <div className="pc-main"><span className="pc-text">{tr('pc_key', k.toUpperCase())}</span>
                <span className="pc-opts"><button type="button" className="pc-tile" title={tr('pc_key_change')}
                  onClick={() => { openRooms(); setKeyFor(k) }}>{roomLabel(keyRoom(keys, k))}</button></span></div>
            </div>)}</div>)}
        </div>
      )}
      {!typing && !panel && (<>
      <div className="pc-list pc-history" ref={listRef} onScroll={(e) => loadOlder(e.currentTarget)}>
        {!thread && networkRow}
        {networkSince == null && me && rooms.length > 0 && !query && view.length === 0 && <div className="pc-line pc-empty"><span className="pc-kind"><Icon name="info" size={18} /></span>
          <div className="pc-main">{tr('pc_empty', roomLabel(room))}</div></div>}
        {results.slice().reverse().map((m) => (m.local
          // A line of the viewer's own (a /report sent): an issue's mark, or a note's.
          // An issue's box wears its kind's mark from the issue list (ask → the inquiry's; older lines had no kind: inquiry).
          ? <div key={m.id} className="pc-group">{row(<div className={`pc-line pc-local${m.issue != null ? ' pc-issue' : ''}`}
              style={m.issue != null ? { '--pc-col': (ISSUE[m.kind] || ISSUE.inquiry).color } : undefined}
              title={m.issue != null ? `${tr('pc_issue_open')} · ${m.time}` : m.time}
              onClick={m.issue != null ? () => openIssue({ id: m.issue }) : undefined}>
            <span className="pc-kind">{m.issue != null
              ? <Icon name={(ISSUE[m.kind] || ISSUE.inquiry).icon} size={20} color={(ISSUE[m.kind] || ISSUE.inquiry).color} />
              : <Icon name="info" size={20} />}</span>
            <div className="pc-main"><span className="pc-text">{m.into
              ? <><Body text={m.text} re={atRe} highlight={highlight} /><small className="pc-into">{tr('pc_put', m.into)}</small></>
              : <Refs text={m.text} highlight={highlight} />}</span></div></div>)}</div>
          : strip(m, false)))}
      </div>
      <HistoryScroll list={listRef} />
      </>)}
      {!thread && (typing || panel) && networkRow}
      {!filesView && find === null && networkSince == null && firstPending != null &&
        <ReplyWait key={firstPending} requestId={firstPending} since={waits.get(firstPending)} count={waits.size} stopping={stopping}
          stop={canStop ? () => stopTask([...waits.keys()]) : undefined} />}
      {!filesView && find === null && networkSince == null && me?.agent && <AgentBar agent={me.agent} act={agentDo} busy={acting || busy} />}
      <div className="pc-input">
        {reportPreview && (
          <div className="pc-preview">
            {reportPreview.body
              ? tr('pc_report_preview', tr('pc_kind_' + reportPreview.kind), reportPreview.subject, atts.length)
              : tr('pc_cmd_report_usage')}
          </div>
        )}
        {networkSince == null && room === 'system' && ['offline', 'daemon'].includes(me?.codex) && (
          <div className="pc-notice pc-codex-offline" role="status">
            <strong>{tr(me.codex === 'daemon' ? 'pc_codex_daemon' : 'pc_codex_offline')}</strong>
            <div>{tr('pc_codex_restart')}</div>
            <code>~/.local/bin/codex app-server daemon start &amp;&amp; systemctl --user restart lilak-codex-chat</code>
          </div>
        )}
        {notice && <div className="pc-notice">{notice}</div>}
        {bigAtt && <Lightbox src={bigAtt.url} name={bigAtt.name} onClose={() => setBigAtt(null)} />}
        {/* What this message carries, while the attach menu (which lists them itself) is shut. */}
        {atts.length > 0 && panel !== 'atts' && (
          <div className="pc-attline">
            {atts.map((a) => (
              <span key={a.id} className="pc-attchip" title={a.name}>
                {a.url ? <img src={a.url} alt={a.name} onClick={() => setBigAtt(a)} /> : <Icon name="file" size={14} />}
                <span className="pc-attname">{a.name}</span>
                <CloseX onClick={() => dropAtt(a)} title={tr('pc_att_remove')} />
              </span>
            ))}
          </div>
        )}
        {reply && <div className="pc-quote">{tr('pc_replying', reply.author_name)}: {reply.body.slice(0, 80)} <CloseX onClick={() => setReply(null)} title={tr('p_cancel')} /></div>}
        <div className="pc-compose">
          <div className="pc-row">
            {/* My own icon in front, in a square like a message box's. */}
            <span className="pc-kind"><Avatar icon={user?.profile_shape} color={me?.admin ? MANAGER_COLOR : user?.profile_color}
              seed={user?.username} size={30} /></span>
            {find === null && tag && (
              <span className="pc-cmdtag" title={tr('pc_cmd_d_' + tag)}>/{tag}
                <CloseX onClick={() => { if (picking) { shutRooms(); return } setTag(''); setText(''); inputRef.current?.focus() }} title="Esc" />
              </span>
            )}
            <textarea ref={inputRef} rows={1} value={find ?? text}
              onChange={find === null ? onText : e => { setFind(e.target.value); setFindError(false) }}
              aria-label={find === null ? tr('pc_input') : tr('pc_find')}
              onPaste={find !== null ? undefined : (e) => { const f = [...(e.clipboardData?.files || [])]; if (f.length) { e.preventDefault(); addFiles(f) } }}
              placeholder={find !== null ? tr('pc_find_ph') : tag ? tr('pc_cmd_d_' + tag) : room === 'portal' ? tr('pc_ph_all') : room === 'system' ? tr(me?.system_notes ? (me.codex ? 'pc_note_codex' : 'pc_note') : 'pc_ph_system') : me?.agent ? tr(!me.agent.can ? 'pc_ph_noagent' : me.agent.talk ? 'pc_ph_talk' : 'pc_ph_agent', me.agent.name) : tr('pc_ph_project')} />
            {find !== null ? <>
              <small className="pc-find-count" role="status">{query && (tr('pc_find_count', results.length) + (searching ? '…' : ''))}</small>
              {findError && <button type="button" onClick={() => setFindError(false)}>{tr('pc_find_retry')}</button>}
              <CloseX onClick={endFind} title={tr('pc_find_close')} />
            </> : (
            <button type="button" className="pc-send" disabled={busy || picking || (!line.trim() && !atts.length)}
              title={tr('pc_send')} aria-label={tr('pc_send')} onClick={() => { inputRef.current?.focus(); send() }}>
              <Icon name="send" size={18} />
            </button>
            )}
          </div>
          <div className="pc-tools">
            <button type="button" className={`pc-icon pc-room${picking ? ' on' : ''}`} onClick={() => (picking ? shutRooms() : openRooms())}
              title={`${tr('pc_room_pick')} · ${roomLabel(room)}`} aria-label={`${tr('pc_room_pick')} · ${roomLabel(room)}`}>
              <Icon name="chats" size={18} />
              {Object.keys(counts.rooms || {}).some((k) => k !== room) && <i className="pc-dot2" />}
            </button>
            <button type="button" className={`pc-icon pc-room${panel === 'atts' ? ' on' : ''}`} onClick={() => setPanel((v) => (v === 'atts' ? '' : 'atts'))}
              title={tr('pc_attach')} aria-label={tr('pc_attach')}><Icon name="attach" size={18} />
              {atts.length > 0 && <b className="pc-badge">{atts.length}</b>}</button>
            {me?.agent && <button type="button" className={`pc-icon${me.agent.talk ? ' on' : ''}`} aria-pressed={me.agent.talk} disabled={acting} onClick={() => agentDo('talk')}
              title={tr(me.agent.talk ? 'pc_ag_talk_on' : 'pc_ag_talk_off', me.agent.name)} aria-label={tr('pc_ag_talk')}><Icon name="users" size={18} /></button>}
            <button type="button" className="pc-icon pc-find-toggle" aria-pressed={find !== null}
              aria-label="Find" title={`${tr('pc_find')} (Ctrl+F / ⌘F)`} onClick={find === null ? startFind : endFind}><Icon name="search" size={18} /></button>
            {!inPage && <button type="button" className={`pc-icon${panel === 'room' ? ' on' : ''}`} onClick={() => { if (picking) shutRooms(); setPanel((v) => (v === 'room' ? '' : 'room')) }}
              title={tr('pc_info')} aria-label={tr('pc_info')}><Icon name="images" size={18} /></button>}
            <button type="button" className={`pc-icon${panel === 'lay' ? ' on' : ''}`} onClick={() => setPanel((v) => (v === 'lay' ? '' : 'lay'))} title={tr('pc_lay')} aria-label={tr('pc_lay')}><Icon name="sliders" size={17} /></button>
          </div>
          <input ref={fileRef} type="file" multiple hidden onChange={(e) => { addFiles([...e.target.files]); e.target.value = '' }} />
        </div>
        {err && <div className="pc-err">{err}</div>}
      </div>
    </div>
    {thread && !filesView && (
      <div className="pc-tpanel">
        <div className="pc-bar">
          <b className="pc-tt"><Icon name="chats" size={12} /> {tr('pc_thread')}</b>
          {tile('x', `${tr('pc_thread_close')} (Esc)`, () => setThread(null))}
        </div>
        <div className="pc-tlist" ref={tListRef}>{threadLines.map((m) => strip(m, true))}{networkRow}</div>
        {networkSince == null && threadPending.length > 0 &&
          <ReplyWait key={threadPending[0].id} requestId={threadPending[0].id} since={waits.get(threadPending[0].id)} count={threadPending.length} stopping={stopping}
            stop={canStop ? () => stopTask(threadPending.map(m => m.id)) : undefined} />}
        <div className="pc-row">
          <textarea ref={tInputRef} rows={1} value={tText} onChange={(e) => setTText(e.target.value)} placeholder={tr('pc_thread_ph')}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); e.stopPropagation(); sendThread() }
              if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); setThread(null); inputRef.current?.focus() }
            }} />
          <button type="button" className="pc-tile" disabled={busy} onClick={sendThread} title={tr('pc_send')} aria-label={tr('pc_send')}><Icon name="send" size={18} /></button>
        </div>
      </div>
    )}
    </div>
  </>)
  return inPage ? createPortal(drawn, page.el) : drawn
}
