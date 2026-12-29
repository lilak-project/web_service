import { useCallback, useEffect, useId, useState } from 'react'
import { Button, Icon, tr } from 'lilak-ui'
import Select from 'lilak-ui/components/Select.jsx'
import { currentLang } from 'lilak-ui/i18n.jsx'
import { launcher } from '../../api'
import Captures from './Captures'
import ExpandBox from './ExpandBox'
import { opensMade } from './inboxmade.js'
import { Field, Panel, Pill, Row } from './Field'
import { notify } from './settingsMsg'
import { bundleCards, bundleTitle, oldestFirst } from './inboxBundle'

/**
 * The inboxes on the cover: what is waiting for a yes, from the inbox of every share
 * set the caller is in (GET /api/inbox/sources), each row naming its set when there
 * are more than one. The cover knows nothing about a candidate: each project's
 * GET /api/pending gives cards (title, kind, from, the buttons), opening one asks
 * GET /api/inbox/{id} for sections to draw, and a button posts its action to
 * /api/inbox/{id}/decide — the inbox makes the record where it goes. Home shows the
 * first five; the account menu all of them.
 */
const CHANGED = 'lilak:inbox-changed'
const auth = () => ({ Authorization: `Bearer ${localStorage.getItem('lilak_portal_token') || ''}`, 'X-Lang': currentLang() })
// A source is a set's inbox project, or the portal itself (`portal`: path approvals, access
// requests, address changes — app/routers/inbox.py answers the same three calls).
const pp = (src, path, opts = {}) => fetch(src.portal ? `/api/inbox/portal/${path}` : `/pp/${src.svc}/${src.proj}/api/${path}`, {
  ...opts, headers: { ...auth(), ...(opts.body ? { 'Content-Type': 'application/json' } : {}) },
}).then(async (r) => {
  const j = await r.json().catch(() => ({}))
  if (!r.ok) throw new Error(j.detail || `${r.status}`)
  return j
})
// What an approval made, opened where it is: the record in its service's frame (the sidebar's
// `lilak:open`, the same a link inside a service sends).
const openMade = (m) => window.postMessage({ type: 'lilak:open', svc: m.svc, proj: m.proj, id: String(m.id) }, window.location.origin)
const KIND = { activity: 'calendar', note: 'notebook', job: 'play', note_delete: 'trash', record_delete: 'trash', file_delete: 'trash', tags: 'tag', purchase: 'file', todo_done: 'check',
  path: 'folder', access: 'key', email: 'user', sync: 'link', issues: 'link', sender: 'robot', ports: 'gear', idle: 'gear', gcal: 'calendar' }

/** Every waiting candidate of the caller's inboxes (and, with `withDone`, what was decided,
 *  the latest first); read again every 15 s, when the page or its window comes back, and when a
 *  decision is made anywhere on it. */
export function useInbox(withDone = false) {
  const [st, setSt] = useState({ items: [], done: [], sources: [], ready: false })
  const read = useCallback(async () => {
    if (document.visibilityState !== 'visible') return
    const each = (sources, path) => Promise.all(sources.map((s) => pp(s, path)
      .then((d) => (d.items || []).map((c) => ({ ...c, src: s }))).catch(() => []))).then((l) => l.flat())
    try {
      const sources = (await launcher.get('/inbox/sources')).data || []
      const [items, done] = await Promise.all([each(sources, 'pending'), withDone ? each(sources, 'decided?limit=50') : []])
      done.sort((a, b) => String(b.decidedAt).localeCompare(String(a.decidedAt)))
      // Oldest on top, newest at the bottom: by the mail's (or proposal's) day; each inbox lists its
      // own newest first, so reversed first, which keeps the same day's in the order they came in.
      items.reverse().sort((a, b) => String(a.date || '').localeCompare(String(b.date || '')))
      setSt({ items, done, sources, ready: true })
    } catch { setSt((s) => ({ ...s, ready: true })) }
  }, [withDone])
  useEffect(() => {
    read()
    // ponytail: polled, no push channel; a server-sent nudge if 15 s is still too slow.
    const timer = setInterval(read, 15 * 1000)
    window.addEventListener('focus', read)          // back from another window: visibility never changed
    const saved = (e) => { if (e.origin === window.location.origin && e.data?.type === 'lilak:saved') read() }
    window.addEventListener(CHANGED, read)
    window.addEventListener('message', saved)
    document.addEventListener('visibilitychange', read)
    return () => {
      clearInterval(timer)
      window.removeEventListener(CHANGED, read)
      window.removeEventListener('message', saved)
      window.removeEventListener('focus', read)
      document.removeEventListener('visibilitychange', read)
    }
  }, [read])
  return st
}

/** One opened candidate's sections, as the inbox gives them: a fact table, one row a section. */
const TEXT = { whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', maxHeight: 320, overflow: 'auto' }
const MONO = { ...TEXT, fontFamily: 'var(--font-mono)' }
const DIM = { color: 'var(--dock-text-secondary)' }
function Sections({ list, off, onPick, more, onMore, hours, onHours }) {
  const id = useId()
  return (
    <div className="set-card">
      {list.map((s, i) => (
        <Field key={i} label={tr(`p_ib_s_${s.k}`)} align="start">
          {s.k === 'items' ? (
            // Where it would go, one line each; a waiting one's can be left out (unticked).
            <div style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
              {s.rows.map((r) => (
                <div key={r.i} style={{ display: 'flex', gap: 8, alignItems: 'baseline' }}>
                  {s.pick && <input id={`${id}-${r.i}`} type="checkbox" checked={!off?.has(r.i)} onChange={() => onPick?.(r.i)} style={{ flex: 'none' }} />}
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: '2px 8px', alignItems: 'center', flex: 1, minWidth: 0, overflowWrap: 'anywhere' }}>
                    <label htmlFor={`${id}-${r.i}`} style={{ minWidth: 0, cursor: s.pick ? 'pointer' : 'default' }}>{r.title}</label>
                    <span style={DIM}>{r.where}</span>
                    <span style={{ background: 'var(--dock-info-bg)', color: 'var(--dock-info-text)', padding: '0 4px' }}>
                      {[...r.add, ...(r.more || [])].map((a) => `#${a}`).join(' ')}</span>
                    {/* More tags of the person's own for this one, put on with those proposed; its sender reads them back.
                        (No `more` in the row: an inbox from before this, which would drop them.) */}
                    {s.pick && r.more && <input value={more?.[r.i] || ''} disabled={off?.has(r.i)} onChange={(e) => onMore?.(r.i, e.target.value)}
                      placeholder={tr('p_ib_tag_more')} aria-label={`${tr('p_ib_tag_more')}: ${r.title}`} style={{ flex: '1 1 110px', maxWidth: 260, minWidth: 0, boxSizing: 'border-box' }} />}
                  </div>
                </div>
              ))}
            </div>
          ) : s.k === 'idle' ? (
            // Asked once, before the portal ever stops a project nobody uses: after how long, and which ones.
            <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
              <div>{tr('p_ib_idle_what')}</div>
              <label style={{ display: 'flex', flexWrap: 'wrap', gap: 6, alignItems: 'center' }}>
                <input type="number" min={0} max={s.max} value={hours ?? s.hours} onChange={(e) => onHours(e.target.value)}
                  aria-label={tr('p_idle_after')} style={{ width: 80 }} />
                <span style={DIM}>{tr('p_idle_unit', (hours ?? s.hours) === '' ? null : Number(hours ?? s.hours), s.hours)}</span>
              </label>
              {['may', 'auto', 'no'].map((g) => s[g].length > 0 && (
                <div key={g}><div style={DIM}>{tr(`p_ib_idle_${g}`)}</div><div style={MONO}>{s[g].join(', ')}</div></div>
              ))}
              <div style={DIM}>{tr('p_ib_idle_where')}</div>
            </div>
          ) : s.k === 'change' ? (
            <div>
              {s.title && <div style={DIM}>{s.title}</div>}
              <div style={{ display: 'grid', gridTemplateColumns: 'max-content 1fr 1fr', gap: '0 13px', alignItems: 'baseline' }}>
                {s.rows.map(([k, was, now]) => [
                  <span key={k} style={DIM}>{k}</span>,
                  <span key={`${k}o`} style={was !== now ? { ...DIM, textDecoration: 'line-through' } : DIM}>{was || '—'}</span>,
                  // What changes is the one thing lit; the rest says "the same".
                  <span key={`${k}n`} style={was !== now ? { background: 'var(--dock-info-bg)', color: 'var(--dock-info-text)', padding: '0 4px', justifySelf: 'start' } : DIM}>{was !== now ? now : '='}</span>,
                ])}
              </div>
            </div>
          ) : s.k === 'mail' ? (
            <div>
              {s.subject && <div>{s.subject}</div>}
              <div style={DIM}>
                {s.link && <a href={s.link} target="_blank" rel="noreferrer">{tr('p_ib_mail_open')}</a>}
                {s.attachments?.length > 0 && <span>{s.link ? ' · ' : ''}📎 {s.attachments.join(', ')}</span>}
              </div>
              {s.text && <div style={{ ...TEXT, marginTop: 4 }}>{s.text}</div>}
            </div>
          ) : (
            <div style={s.k === 'error' ? { color: 'var(--dock-danger-text, #b91c1c)' } : s.k === 'makes' || s.k === 'adds' || s.k === 'deletes' || s.k === 'moves' ? MONO : TEXT}>
              {s.title && <div style={DIM}>{s.title}</div>}
              {s.text}
            </div>
          )}
        </Field>
      ))}
    </div>
  )
}

const STATUS = { approved: 'ok', checked: undefined, discarded: 'bad', held: 'warn' }
const stillOpen = (c) => c.status === 'waiting' || c.status === 'held'      // held: answered with an opinion, not decided

/** What was said about a candidate (a hold's opinion and what followed), and a line to add to it. */
function Thread({ list, onSay, busy }) {
  const [v, setV] = useState('')
  const say = () => { if (v.trim()) { onSay(v.trim()); setV('') } }
  return (
    <div className="set-card">
      <Field label={tr('p_ib_s_comments')} align="start">
        <div style={{ display: 'flex', flexDirection: 'column', gap: 4, width: '100%' }}>
          {list.map((m, i) => (
            <div key={i} style={TEXT}>
              <span style={DIM}>{[m.by, m.via, String(m.at || '').slice(0, 16).replace('T', ' ')].filter(Boolean).join(' · ')}</span>
              <div>{m.text}</div>
            </div>
          ))}
          {onSay && (
            <span style={{ display: 'flex', gap: 6 }}>
              <input value={v} onChange={(e) => setV(e.target.value)} placeholder={tr('p_ib_comment_ph')} aria-label={tr('p_ib_comment_ph')}
                onKeyDown={(e) => { if (e.key === 'Enter') say() }}
                style={{ flex: 1, height: 30, padding: '0 8px', font: 'inherit', border: '1px solid var(--dock-input-border)',
                  background: 'var(--dock-input-bg)', color: 'var(--dock-text-primary)', borderRadius: 'var(--rack-radius, 0)' }} />
              <Button variant="secondary" disabled={busy || !v.trim()} onClick={say}>{tr('p_ib_comment_add')}</Button>
            </span>
          )}
        </div>
      </Field>
    </div>
  )
}
/** Where a yes makes it (service/project, its set), and — while it is open and new — another project
 *  of that service chosen from an in-page menu (the inbox saves it as the candidate's destProj). */
function Dest({ c, onMove, busy }) {
  const [places, setPlaces] = useState(null)
  const d = c.dest
  const label = (p, set) => `${d.svc}/${p}${set ? ` · ${set}` : ''}`
  const movable = !!d?.movable
  useEffect(() => {
    if (movable) pp(c.src, `inbox/${encodeURIComponent(c.id)}/places`).then((r) => setPlaces(r.items || []), () => setPlaces(null))
  }, [movable, c.id])  // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return null
  // In a card of its own, like the comments and the sections below it, so its label sits in their column.
  return (
    <div className="set-card">
    <Field label={tr('p_ib_s_dest')}>
      {d.movable ? (
        <span style={{ display: 'inline-flex' }}>
          <Select value={d.proj} disabled={busy} aria-label={tr('p_ib_s_dest')}
            onChange={(e) => e.target.value !== d.proj && onMove(e.target.value)}>
            {(places || [{ proj: d.proj, set: d.set }]).map((x) => <option key={x.proj} value={x.proj}>{label(x.proj, x.set)}</option>)}
          </Select>
        </span>
      ) : <span className="mono">{label(d.proj, d.set)}</span>}
      {/* Not chosen: the deciding person's home (Account → home), else the service's main project. */}
      {!d.chosen && d.movable && <span style={{ color: 'var(--dock-text-secondary)' }}>{tr(d.from === 'home' ? 'p_ib_dest_home' : 'p_ib_dest_default')}</span>}
    </Field>
    </div>
  )
}


const day = (iso) => String(iso || '').slice(0, 10)

/** Who sends to the inbox (GET /api/inbox/senders): one line a sender — what it sends, how many
 *  wait, are held and were decided, when it last sent, and where a hold's opinion goes back to.
 *  Pressing one shows only its candidates. For looking, not for switching anything off. */
function Senders({ only, onOnly, stamp, isManager }) {
  const [rows, setRows] = useState(null)
  const [adm, setAdm] = useState(null)                   // a manager's: tokens, kinds, the registered ones
  const [f, setF] = useState(null)                       // the registration being written: { token_id, name, kinds, reads, reads_at }
  const [n, setN] = useState(0)
  const [armed, setArmed] = useState(null)               // the row whose unregister was pressed once
  useEffect(() => { launcher.get('/inbox/senders').then((r) => setRows(r.data || [])).catch(() => setRows([])) }, [stamp, n])
  useEffect(() => { if (isManager) launcher.get('/admin/senders').then((r) => setAdm(r.data)).catch(() => {}) }, [isManager, n])
  if (!rows) return null
  const fail = (e) => notify(e?.response?.data?.detail || tr('p_failed'), 'bad')
  const again = () => { setF(null); setN((x) => x + 1); window.dispatchEvent(new Event(CHANGED)) }
  const save = () => launcher.post('/admin/senders', { ...f, kinds: f.kinds.split(/[\s,]+/).filter(Boolean) }).then(again).catch(fail)
  const drop = (id) => launcher.delete(`/admin/senders/${id}`).then(again).catch(fail)
  const edit = (x) => setF({ token_id: x.token_id, name: x.name, kinds: x.kinds.join(', '), reads: x.reads, reads_at: x.reads_at || '' })
  const box = { height: 30, padding: '0 8px', font: 'inherit', border: '1px solid var(--dock-input-border)',
    background: 'var(--dock-input-bg)', color: 'var(--dock-text-primary)', borderRadius: 'var(--rack-radius, 0)' }
  const tokenId = (name) => adm?.tokens.find((t) => t.name === name)?.id
  const reads = (x) => (x.reads === 'schedule' ? (x.reads_at || tr('p_ib_reads_schedule')) : tr(`p_ib_reads_${x.reads}`))
  return (
    <Panel bare fold open={false} title={tr('p_ib_senders')} hint={String(rows.length)}
      right={(only || adm) ? (
        <span style={{ display: 'inline-flex', gap: 6 }} onClick={(e) => e.stopPropagation()}>
          {only && <Button variant="secondary" onClick={() => onOnly(null)}>{tr('p_ib_senders_all')}</Button>}
          {adm && !f && <Button variant="secondary" onClick={() => setF({ token_id: '', name: '', kinds: 'note', reads: 'session', reads_at: '' })}>{tr('p_ib_reg_add')}</Button>}
        </span>
      ) : null}>
      {/* A manager registers a token as a sender, or changes one: its name, what it sends, when it reads an answer. */}
      {f && adm && (
        <Row>
          <Select value={f.token_id} onChange={(e) => setF({ ...f, token_id: Number(e.target.value) })} style={box} aria-label={tr('p_ib_from_token')}>
            <option value="">{tr('p_ib_from_token')}…</option>
            {adm.tokens.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
          </Select>
          <input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder={tr('p_ib_reg_name')} aria-label={tr('p_ib_reg_name')} style={{ ...box, width: 150 }} />
          <input value={f.kinds} onChange={(e) => setF({ ...f, kinds: e.target.value })} placeholder={adm.kinds.join(', ')} aria-label={tr('p_ib_reg_kinds')} title={adm.kinds.join(', ')} style={{ ...box, width: 170 }} />
          <Select value={f.reads} onChange={(e) => setF({ ...f, reads: e.target.value })} style={box} aria-label={tr('p_ib_reg_reads')}>
            {adm.reads.map((x) => <option key={x} value={x}>{tr(`p_ib_reads_${x}`)}</option>)}
          </Select>
          {f.reads === 'schedule' && <input value={f.reads_at} onChange={(e) => setF({ ...f, reads_at: e.target.value })} placeholder={tr('p_ib_reg_when')} aria-label={tr('p_ib_reg_when')} style={{ ...box, width: 140 }} />}
          <span className="sp" />
          <Button variant="primary" disabled={!f.token_id || !f.name.trim()} onClick={save}>{tr('p_save')}</Button>
          <Button variant="secondary" onClick={() => setF(null)}>{tr('p_cancel')}</Button>
        </Row>
      )}
      {rows.length === 0 && <Row className="empty">{tr('p_ib_senders_none')}</Row>}
      {/* One block a sender, in words: who it is, where a hold's comment goes and when it is read,
          and what it sent. Spelled out rather than squeezed into columns. */}
      {rows.map((r) => {
        const k = `${r.type}/${r.name}`
        const reg = r.registered
        const ok = reg?.status === 'approved'
        const name = r.type === 'mail' ? tr('p_ib_from_mail_name') : ok ? reg.name : r.name
        const reply = r.type === 'token'
          ? (ok ? tr('p_ib_say_reads', reads(reg)) : reg ? tr(`p_ib_reg_${reg.status}`) : tr('p_ib_say_unreg'))
          : r.back === 'none' ? tr('p_ib_say_nowhere') : tr('p_ib_say_back', tr(`p_ib_back_${r.back}`))
        const open = [r.waiting > 0 && tr('p_ib_say_waiting', r.waiting), r.held > 0 && tr('p_ib_say_held', r.held)].filter(Boolean)
        return (
          <div key={k} className={`set-row${only?.k === k ? ' on' : ''}`}
            style={{ display: 'grid', gridTemplateColumns: '1fr auto', gap: '4px 12px', alignItems: 'start', cursor: 'pointer' }}
            onClick={() => onOnly(only?.k === k ? null : { k, ids: new Set(r.ids), name: r.name })}>
            <span style={{ display: 'inline-flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
              <Pill>{tr(`p_ib_from_${r.type}`)}</Pill>
              <b style={{ fontWeight: 'var(--rack-weight, 600)' }}>{name}</b>
              {r.type === 'token' && name !== r.name && <span className="sub">{tr('p_ib_say_token', r.name)}</span>}
              {r.type === 'token' && !ok && <Pill tone={reg?.status === 'rejected' || !reg ? 'bad' : 'warn'}>{reg ? tr(`p_ib_reg_${reg.status}`) : tr('p_ib_reg_none')}</Pill>}
            </span>
            <span style={{ display: 'inline-flex', gap: 6, gridRow: 'span 3' }} onClick={(e) => e.stopPropagation()}>
              {adm && !reg && r.type === 'token' && tokenId(r.name) && (
                <Button variant="secondary" onClick={() => setF({ token_id: tokenId(r.name), name: r.name, kinds: r.kinds.join(', ') || 'note', reads: 'session', reads_at: '' })}>
                  {tr('p_ib_reg_add')}</Button>
              )}
              {adm && reg && (<>
                <Button variant="secondary" onClick={() => edit(reg)}>{tr('p_ib_reg_edit')}</Button>
                {/* Two presses: the first arms it, the second unregisters. */}
                <Button variant="dangerSoft" onClick={() => (armed === k ? (setArmed(null), drop(reg.token_id)) : setArmed(k))}
                  onBlur={() => setArmed((a) => (a === k ? null : a))}>
                  {armed === k ? tr('p_ib_reg_drop_sure') : tr('p_ib_reg_drop')}</Button>
              </>)}
            </span>
            <span className="sub">↩ {reply}</span>
            <span className="sub">
              {tr('p_ib_say_sends', r.kinds.map((x) => tr(`p_ib_k_${x}`)).join(', ') || '—')}
              {' · '}{open.length ? open.join(', ') : tr('p_ib_say_none_open')}
              {' · '}{tr('p_ib_say_done', r.done, r.last || '')}
            </span>
          </div>
        )
      })}
    </Panel>
  )
}

export default function InboxView({ limit, onAll, decided = false, isManager = false }) {
  const all = useInbox(decided)
  // The registered senders by token name: a card names its sender and says when an answer is read.
  const [known, setKnown] = useState({})
  useEffect(() => { launcher.get('/inbox/registered').then((r) => setKnown(r.data || {})).catch(() => {}) }, [all.items.length])
  // A candidate carries its sender as it was when sent (`sendsAs`, stamped by MCP); one from before that is looked up
  // by its token's name (`sender.via` and `from` are both "MCP <token name>").
  const tokenOf = (c) => String(c.sender?.via || c.from || '').replace(/^MCP\s+/, '').trim()
  const senderOf = (c) => (c.sendsAs ? { name: c.sendsAs.name, reads: c.sendsAs.mode, reads_at: c.sendsAs.reads } : known[tokenOf(c)])
  const answer = (x) => (x.reads === 'never' ? tr('p_ib_ans_never') : x.reads === 'schedule' ? tr('p_ib_ans_at', x.reads_at || tr('p_ib_reads_schedule')) : tr('p_ib_ans_session'))
  const [only, setOnly] = useState(null)                // one sender's candidates: { k, ids, name }
  const mineOf = (list) => (only ? list.filter((c) => only.ids.has(`${c.src.portal ? '' : c.src.svc}/${c.src.portal ? '' : c.src.proj}/${c.id}`)) : list)
  const { sources, ready } = all
  const [byAge, setByAge] = useState(false)             // listed by when each was made, the oldest on top
  const items = byAge ? oldestFirst(mineOf(all.items)) : mineOf(all.items), done = mineOf(all.done)
  const [open, setOpen] = useState(() => new Set())     // the cards open (several at once)
  const [detail, setDetail] = useState({})
  const [busy, setBusy] = useState(null)
  const [off, setOff] = useState({})                      // per candidate: the items left out (tags)
  const keyOf = (c) => `${c.src.svc}/${c.src.proj}/${c.id}`
  // A bundle of jobs counts as one line, also against `limit` (Home's few).
  const lines = bundleCards(items)
  const cut = (l) => (limit ? l.slice(0, limit) : l)
  const shownLines = cut(lines)
  const shown = shownLines.flatMap((x) => x.items || [x])
  const many = sources.length > 1

  const load = (c, again = false) => {
    const k = keyOf(c)
    if (detail[k] && !again) return
    pp(c.src, `inbox/${encodeURIComponent(c.id)}`)
      .then((d) => setDetail((m) => ({ ...m, [k]: d.sections || [] })),
        (e) => setDetail((m) => ({ ...m, [k]: [{ k: 'error', text: String(e.message || e) }] })))
  }
  const toggle = (c) => {
    const k = keyOf(c)
    setOpen((o) => { const n = new Set(o); if (n.has(k)) n.delete(k); else { n.add(k); load(c) } return n })
  }
  // Every card open at once (or all shut): read the whole inbox without pressing each.
  const allOpen = shown.length > 0 && shown.every((c) => open.has(keyOf(c)))
  const openAll = () => {
    if (allOpen) { setOpen(new Set()); setByAge(false); return }
    openThese(shown)
  }
  const openThese = (cards) => { cards.forEach((c) => load(c)); setOpen(new Set(cards.map(keyOf))) }
  // The same, listed by when each was made (Home's few are then the oldest made); "close all" puts the usual order back.
  const openOldest = () => { setByAge(true); openThese(cut(bundleCards(oldestFirst(items))).flatMap((x) => x.items || [x])) }
  const pickOf = (k) => {
    const rows = (detail[k] || []).find((s) => s.k === 'items' && s.pick)?.rows
    return rows && off[k]?.size ? rows.map((r) => r.i).filter((i) => !off[k].has(i)) : undefined
  }
  const flip = (k) => (i) => setOff((m) => {
    const s = new Set(m[k] || [])
    if (s.has(i)) s.delete(i); else s.add(i)
    return { ...m, [k]: s }
  })
  const [more, setMore] = useState({})                    // per candidate: { item: the tags typed beside it }
  const [hours, setHours] = useState(undefined)           // the idle card's hours, when changed on it
  const [titling, setTitling] = useState(null)           // { k, v }: naming an untitled note instead of binning it
  const [holding, setHolding] = useState(null)           // { k, v }: the opinion a hold is given with
  // One more line on a candidate's thread, its state as it was.
  const comment = async (c, text) => {
    setBusy(keyOf(c))
    try {
      await pp(c.src, `inbox/${encodeURIComponent(c.id)}/comment`, { method: 'POST', body: JSON.stringify({ text }) })
      window.dispatchEvent(new Event(CHANGED))
    } catch (e) { notify(String(e.message || e), 'bad') }
    setBusy(null)
  }
  const move = async (c, proj) => {
    setBusy(keyOf(c))
    try {
      await pp(c.src, `inbox/${encodeURIComponent(c.id)}/dest`, { method: 'POST', body: JSON.stringify({ proj }) })
      setDetail((m) => { const n = { ...m }; delete n[keyOf(c)]; return n })     // what it makes may read the new place
      window.dispatchEvent(new Event(CHANGED))
      load(c, true)
    } catch (e) { notify(String(e.message || e), 'bad') }
    setBusy(null)
  }
  const titleOf = (c) => (c.kind === 'idle' ? tr('p_idle') : c.title || c.subject || '')
  const decide = async (c, action, extra = {}) => {
    setBusy(keyOf(c))
    try {
      const pick = pickOf(keyOf(c))
      await pp(c.src, `inbox/${encodeURIComponent(c.id)}/decide`, { method: 'POST', body: JSON.stringify({ action, ...(pick ? { pick } : {}), ...(more[keyOf(c)] ? { more: more[keyOf(c)] } : {}), ...extra }) })
      notify(tr('p_ib_done', titleOf(c)), 'ok')
      setOpen((o) => { const n = new Set(o); n.delete(keyOf(c)); return n })
      setDetail((m) => { const n = { ...m }; delete n[keyOf(c)]; return n })     // opened again, it is the decided one
      window.dispatchEvent(new Event(CHANGED))
      if (c.src.portal) window.dispatchEvent(new Event('portal:requests'))     // the menu's own counts follow
    } catch (e) {
      notify(String(e.message || e), 'bad')
      if (c.does) window.dispatchEvent(new Event(CHANGED))                     // another plan by now: show that one
    }
    setBusy(null)
  }

  // Job candidates sent together (inboxBundle): one row; open, each one under it with a box for
  // whether "approve all" takes it. Approve all is the person's one press, then one decide per
  // candidate, in the order they were sent — so jobrun queues them in that order, and each keeps
  // its own decision time and record. Agents have no way to it (no MCP tool calls decide).
  const [bopen, setBopen] = useState(() => new Set())
  const [skip, setSkip] = useState(() => new Set())       // candidate keys left out of approve all
  const [bulk, setBulk] = useState(null)                  // { b, i, n } while approving a bundle
  const approveAll = async (b, list) => {
    let ok = 0
    const bad = []
    for (const [i, c] of list.entries()) {
      setBulk({ b, i: i + 1, n: list.length })
      try {
        await pp(c.src, `inbox/${encodeURIComponent(c.id)}/decide`, { method: 'POST', body: JSON.stringify({ action: 'approve' }) })
        ok++
      } catch (e) { bad.push(`${c.title || c.id}: ${e.message || e}`) }
    }
    setBulk(null)
    notify(bad.length ? tr('p_ib_bulk_failed', ok, bad.length, bad[0]) : tr('p_ib_bulk_done', ok), bad.length ? 'bad' : 'ok')
    window.dispatchEvent(new Event(CHANGED))
  }
  const bundleRow = (x) => {
    const b = x.bundle
    const isOpen = bopen.has(b)
    const take = x.items.filter((c) => !skip.has(keyOf(c)) && !c.blocked)
    const going = bulk?.b === b
    const dates = [...new Set(x.items.map((c) => c.date).filter(Boolean))]
    return (
      <ExpandBox key={b} open={isOpen} outerProps={{ className: isOpen ? 'on' : undefined }}
        onToggle={() => setBopen((s) => { const n = new Set(s); if (n.has(b)) n.delete(b); else n.add(b); return n })}
        padding="6px 13px" titleWeight="var(--rack-weight)"
        icon={<Icon name={KIND.job} size={18} color="var(--dock-text-secondary)" />}
        oneLine title={tr('p_ib_bundle', bundleTitle(x.items), x.items.length)}
        badges={<span style={{ display: 'inline-flex', gap: 8, minWidth: 0 }} title={tr('p_ib_bundle_hint')}>
          <Pill title={tr('p_ib_k_job')}>{tr('p_ib_k_job')}</Pill>
          <Pill tone="warn" title={`${tr('p_ib_st_waiting')} ${x.items.length}`}>{`${tr('p_ib_st_waiting')} ${x.items.length}`}</Pill>
          {many && <Pill title={x.items[0].src.set}>{x.items[0].src.set}</Pill>}
        </span>}
        subtitle={[x.items[0].from, dates.length > 1 ? `${dates[0]} – ${dates[dates.length - 1]}` : dates[0],
          x.items[0].dest && `→ ${x.items[0].dest.svc}/${x.items[0].dest.proj}`, `${x.items[0].job.recipe} · ${x.items[0].job.project}`].filter(Boolean).join(' · ')}
        right={(
          <span style={{ display: 'inline-flex', gap: 6, alignItems: 'center' }} onClick={(e) => e.stopPropagation()}>
            <Button variant="primary" disabled={!take.length || !!bulk}
              onClick={() => approveAll(b, take)}>{going ? tr('p_ib_bulk_going', bulk.i, bulk.n) : tr('p_ib_a_approve_all', take.length)}</Button>
          </span>
        )}>
        {x.items.map((c) => (
          <div key={keyOf(c)} style={{ display: 'flex', alignItems: 'flex-start', gap: 8 }}>
            <input type="checkbox" checked={!skip.has(keyOf(c))} disabled={!!bulk} aria-label={tr('p_ib_bundle_in')} title={tr('p_ib_bundle_in')}
              style={{ marginTop: 12 }}
              onChange={() => setSkip((s) => { const n = new Set(s); const k = keyOf(c); if (n.has(k)) n.delete(k); else n.add(k); return n })} />
            <div style={{ flex: 1, minWidth: 0 }}>{row(c)}</div>
          </div>
        ))}
      </ExpandBox>
    )
  }

  const row = (c) => {
    const k = keyOf(c)
    const icon = KIND[c.kind] || 'bell'
    const go = c.actions.find((a) => a !== 'discard' && a !== 'restore' && a !== 'hold')
    const input = { height: 30, minWidth: 220, padding: '0 8px', font: 'inherit', border: '1px solid var(--dock-input-border)',
      background: 'var(--dock-input-bg)', color: 'var(--dock-text-primary)', borderRadius: 'var(--rack-radius, 0)' }
    return (
      <ExpandBox key={k} open={open.has(k)} onToggle={() => toggle(c)} outerProps={{ className: open.has(k) ? 'on' : undefined }}
        padding="6px 13px" titleWeight="var(--rack-weight)"
        icon={<Icon name={icon} size={18} color="var(--dock-text-secondary)" />}
        // One line, as every RACK row: a long name (a job's parameters) is cut, whole on hover.
        oneLine title={titleOf(c) || '—'}
        badges={<span style={{ display: 'inline-flex', gap: 8, minWidth: 0 }}>
          {c.status !== 'waiting' && <Pill tone={STATUS[c.status]} title={tr(`p_ib_st_${c.status}`)}>{tr(`p_ib_st_${c.status}`)}</Pill>}
          <Pill title={tr(`p_ib_k_${c.kind}`)}>{tr(`p_ib_k_${c.kind}`)}</Pill>
          {c.mode && stillOpen(c) && <Pill tone="warn" title={tr(`p_ib_m_${c.mode}`)}>{tr(`p_ib_m_${c.mode}`)}</Pill>}
          {(c.comments || []).length > 0 && <Pill>💬 {c.comments.length}</Pill>}
          {many && <Pill title={c.src.set}>{c.src.set}</Pill>}
        </span>}
        subtitle={(stillOpen(c) ? [senderOf(c) ? `${senderOf(c).name} · ${answer(senderOf(c))}` : c.from, c.date,
          c.dest && `→ ${c.dest.svc}/${c.dest.proj}`, c.blocked]
          : [c.from, day(c.decidedAt), c.made && tr('p_ib_made', c.made.label || `${c.made.svc}/${c.made.proj}`)]).filter(Boolean).join(' · ')}
        right={(
          <span style={{ display: 'inline-flex', gap: 6, alignItems: 'center' }} onClick={(e) => e.stopPropagation()}>
            {/* An untitled note matters: give it a title and keep it, rather than bin it. */}
            {c.retitle && (titling?.k === k ? (<>
              <input autoFocus value={titling.v} placeholder={tr('p_ib_title_ph')} aria-label={tr('p_ib_title_ph')}
                onChange={(e) => setTitling({ k, v: e.target.value })}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && titling.v.trim()) { decide(c, 'retitle', { title: titling.v.trim() }); setTitling(null) }
                  if (e.key === 'Escape') { e.stopPropagation(); setTitling(null) }
                }}
                style={{ height: 30, minWidth: 200, padding: '0 8px', font: 'inherit', border: '1px solid var(--dock-input-border)',
                  background: 'var(--dock-input-bg)', color: 'var(--dock-text-primary)', borderRadius: 'var(--rack-radius, 0)' }} />
              <Button variant="primary" disabled={!titling.v.trim() || busy === k}
                onClick={() => { decide(c, 'retitle', { title: titling.v.trim() }); setTitling(null) }}>{tr('p_ib_a_retitle_save')}</Button>
              <Button variant="secondary" onClick={() => setTitling(null)}>{tr('p_cancel')}</Button>
            </>) : (
              <Button variant="secondary" disabled={busy === k} onClick={() => setTitling({ k, v: '' })}>{tr('p_ib_a_retitle')}</Button>
            ))}
            {/* The third answer: hold it with an opinion, for whoever asked to read and ask again. */}
            {holding?.k === k && (<>
              <input autoFocus value={holding.v} placeholder={tr('p_ib_hold_ph')} aria-label={tr('p_ib_hold_ph')} style={input}
                onChange={(e) => setHolding({ k, v: e.target.value })}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && holding.v.trim()) { decide(c, 'hold', { text: holding.v.trim() }); setHolding(null) }
                  if (e.key === 'Escape') { e.stopPropagation(); setHolding(null) }
                }} />
              <Button variant="primary" disabled={!holding.v.trim() || busy === k}
                onClick={() => { decide(c, 'hold', { text: holding.v.trim() }); setHolding(null) }}>{tr('p_ib_a_hold_save')}</Button>
              <Button variant="secondary" onClick={() => setHolding(null)}>{tr('p_cancel')}</Button>
            </>)}
            {titling?.k !== k && holding?.k !== k && go && <Button variant={c.does?.delete ? 'danger' : 'primary'} disabled={!!c.blocked || busy === k} title={c.blocked || undefined}
              onClick={() => decide(c, go, c.kind === 'idle' && hours !== undefined ? { hours: hours === '' ? null : Number(hours) } : {})}>{c.does ? tr('p_ib_a_does', c.does) : tr(`p_ib_a_${go}`)}</Button>}
            {/* A sender that reads no answer: a hold's opinion would reach nobody, so it is not offered. */}
            {titling?.k !== k && holding?.k !== k && c.actions.includes('hold') && senderOf(c)?.reads !== 'never' && <Button variant="secondary" disabled={busy === k}
              onClick={() => setHolding({ k, v: '' })}>{tr('p_ib_a_hold')}</Button>}
            {titling?.k !== k && holding?.k !== k && c.actions.includes('discard') && <Button variant="dangerSoft" disabled={busy === k}
              onClick={() => decide(c, 'discard')}>{tr('p_ib_a_discard')}</Button>}
            {c.actions.includes('restore') && <Button variant="secondary" disabled={busy === k}
              onClick={() => decide(c, 'restore')}>{tr('p_ib_a_restore')}</Button>}
            {opensMade(c) && <Button variant="secondary" title={tr('p_ib_open_made_hint', `${c.made.svc}/${c.made.proj}`)} onClick={() => openMade(c.made)}>{tr('p_ib_open_made')}</Button>}
          </span>
        )}>
        {stillOpen(c) && <Dest c={c} busy={busy === k} onMove={(proj) => move(c, proj)} />}
        {/* A waiting Google sync (does) is activities' own, not a candidate kept here: nothing to comment on. */}
        {!c.does && ((c.comments || []).length > 0 || stillOpen(c)) && (
          <Thread list={c.comments || []} busy={busy === k} onSay={stillOpen(c) ? (text) => comment(c, text) : undefined} />
        )}
        {detail[k] ? <Sections list={detail[k]} off={off[k]} onPick={flip(k)} hours={hours} onHours={setHours}
          more={more[k]} onMore={(i, v) => setMore((m) => ({ ...m, [k]: { ...m[k], [i]: v } }))} /> : <Row className="empty">{tr('p_ib_loading')}</Row>}
      </ExpandBox>
    )
  }

  return (
    <div className="ib-page">
      <Panel bare title={only ? `${tr('p_inbox')} — ${only.name}` : tr('p_inbox')} hint={items.length ? `${items.length}` : undefined}
        right={(shown.length > 0 || onAll) ? (
          <span style={{ display: 'inline-flex', gap: 6, flexWrap: 'wrap' }}>
            {shown.length > 0 && <Button variant="secondary" aria-pressed={byAge} title={tr('p_ib_open_oldest_hint')} onClick={openOldest}>{tr('p_ib_open_oldest')}</Button>}
            {shown.length > 0 && <Button variant="secondary" style={{ minWidth: 96 }} onClick={openAll}>{tr(allOpen ? 'p_ib_close_all' : 'p_ib_open_all')}</Button>}
            {onAll && <Button variant="secondary" onClick={onAll}>{tr('p_inbox_all')}</Button>}
          </span>
        ) : null}>
        {shown.length > 0 && <div className="set-list">{shownLines.map((x) => (x.items ? bundleRow(x) : row(x)))}</div>}
        {ready && !items.length && <Row className="empty">{tr('p_inbox_none')}</Row>}
        {limit && lines.length > limit && <Row className="empty">{tr('p_inbox_more', lines.length - limit)}</Row>}
      </Panel>
      {/* What was decided, the latest first: approved, checked, and discarded (kept 10 days, can come back). */}
      {decided && (
        <Panel bare fold open={false} title={tr('p_ib_decided')} hint={done.length ? `${done.length}` : undefined}>
          {done.length > 0 ? <div className="set-list">{done.map(row)}</div>
            : ready && <Row className="empty">{tr('p_ib_decided_none')}</Row>}
        </Panel>
      )}
      {/* The captures this account took (command-mode s): its own, nobody else's. */}
      {decided && <Captures />}
      {/* Who sends here, last: it is looked up now and then, the candidates are what the page is for. */}
      {decided && <Senders only={only} onOnly={setOnly} stamp={all.items.length + all.done.length} isManager={isManager} />}
    </div>
  )
}
